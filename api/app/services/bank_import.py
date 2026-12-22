"""R-32: read a bank statement CSV. Every problem is reported with its row number, all at once."""

import csv
import io
import uuid
from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.reconciliation import BankLine
from app.models import BankStatement, BankTransaction
from app.models.enums import ActorType
from app.services import audit

COLUMNS = ("date", "amount", "reference", "counterparty")
MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 5_000
MAX_TEXT = 500
MAX_AMOUNT = Decimal("999999999999.99")  # NUMERIC(14,2)
MAX_ERRORS_SHOWN = 50


class StatementInvalid(Exception):
    def __init__(self, errors: list[str]) -> None:
        shown = errors[:MAX_ERRORS_SHOWN]
        if len(errors) > MAX_ERRORS_SHOWN:
            shown.append(f"... and {len(errors) - MAX_ERRORS_SHOWN} more problems")
        super().__init__("; ".join(shown))
        self.errors = shown


def _date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"date {value!r} is not a date like 2026-12-31") from None


def _amount(value: str) -> Decimal:
    try:
        amount = Decimal(value.replace(",", ""))
    except InvalidOperation:
        raise ValueError(f"amount {value!r} is not a number") from None
    if not amount.is_finite():
        raise ValueError(f"amount {value!r} is not a number")
    if amount != amount.quantize(Decimal("0.01")):
        raise ValueError(f"amount {value!r} has more than 2 decimals")
    if amount == 0:
        raise ValueError("amount is 0")
    if abs(amount) > MAX_AMOUNT:
        raise ValueError(f"amount {value!r} is too large")
    return amount.quantize(Decimal("0.01"))


def _text(row: dict[str, str | None], name: str) -> str:
    value = (row.get(name) or "").strip()
    if len(value) > MAX_TEXT:
        raise ValueError(f"{name} is longer than {MAX_TEXT} characters")
    return value


def _line(row: dict[str, str | None]) -> tuple[BankLine | None, list[str]]:
    problems, values = [], {}
    for name, read in (("date", _date), ("amount", _amount)):
        raw = (row.get(name) or "").strip()
        if not raw:
            problems.append(f"{name} is empty")
            continue
        try:
            values[name] = read(raw)
        except ValueError as exc:
            problems.append(str(exc))
    for name in ("reference", "counterparty"):
        try:
            values[name] = _text(row, name)
        except ValueError as exc:
            problems.append(str(exc))
    if problems:
        return None, problems
    return BankLine(
        values["date"], values["amount"], values["reference"], values["counterparty"]
    ), []


def parse_statement(data: bytes) -> list[BankLine]:
    """The lines of the statement, or StatementInvalid with every problem found.

    Row numbers are the file's line numbers: the header is row 1. Extra columns are ignored.
    """
    if len(data) > MAX_BYTES:
        raise StatementInvalid([f"The file is larger than {MAX_BYTES // (1024 * 1024)} MB"])
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise StatementInvalid(["The file is not UTF-8 text"]) from None
    reader = csv.DictReader(io.StringIO(text, newline=""))
    header = [(name or "").strip().lower() for name in (reader.fieldnames or [])]
    missing = [name for name in COLUMNS if name not in header]
    if missing:
        raise StatementInvalid(
            [f"Missing columns: {', '.join(missing)}. Needed: {', '.join(COLUMNS)}"]
        )
    reader.fieldnames = header

    lines: list[BankLine] = []
    errors: list[str] = []
    for number, row in enumerate(reader, start=2):
        if not any((value or "").strip() for value in row.values() if isinstance(value, str)):
            continue  # blank line
        if None in row:  # more cells than columns
            errors.append(f"row {number}: more cells than columns")
            continue
        if len(lines) + len(errors) >= MAX_ROWS:
            raise StatementInvalid([f"The file has more than {MAX_ROWS} rows"])
        line, problems = _line(row)
        if line:
            lines.append(line)
        errors.extend(f"row {number}: {problem}" for problem in problems)
    if errors:
        raise StatementInvalid(errors)
    if not lines:
        raise StatementInvalid(["The file has no rows"])
    return lines


async def save_statement(
    session: AsyncSession, filename: str, lines: list[BankLine], user_id: uuid.UUID
) -> BankStatement:
    """Store the statement with every line `unmatched`; the reconcile graph does the rest."""
    statement = BankStatement(filename=filename[:255], uploaded_by=user_id, row_count=len(lines))
    session.add(statement)
    await session.flush()
    session.add_all(
        BankTransaction(
            statement_id=statement.id,
            txn_date=line.txn_date,
            amount=line.amount,
            reference=line.reference or None,
            counterparty=line.counterparty or None,
        )
        for line in lines
    )
    await audit.log(
        session,
        ActorType.USER,
        user_id,
        "bank_statement",
        statement.id,
        "bank.imported",
        after={"filename": statement.filename, "rows": len(lines)},
    )
    return statement

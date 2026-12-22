"""R-32: bank statement CSV validation. Every bad row is named by its row number."""

from datetime import date
from decimal import Decimal

import pytest

from app.services.bank_import import MAX_ROWS, StatementInvalid, parse_statement

HEADER = "date,amount,reference,counterparty\n"


def problems(text: str | bytes) -> list[str]:
    with pytest.raises(StatementInvalid) as caught:
        parse_statement(text.encode() if isinstance(text, str) else text)
    return caught.value.errors


def test_r32_csv_valid_file_with_bom_extra_column_and_blank_lines():
    text = (
        "\ufeffDate, Amount ,Reference,Counterparty,Balance\n2026-12-14,-1250.37,INV 1,ACME,9\n\n"
    )
    text += '2026-12-15,"1,000.50",,\n'
    lines = parse_statement(text.encode())
    assert [(line.txn_date, line.amount) for line in lines] == [
        (date(2026, 12, 14), Decimal("-1250.37")),
        (date(2026, 12, 15), Decimal("1000.50")),
    ]
    assert (lines[0].reference, lines[0].counterparty, lines[1].reference) == ("INV 1", "ACME", "")


def test_r32_csv_missing_columns():
    assert problems("date,amount,memo\n2026-12-14,-5,x\n") == [
        "Missing columns: reference, counterparty. Needed: date, amount, reference, counterparty"
    ]


def test_r32_csv_bad_rows_are_listed_with_row_numbers():
    text = HEADER + (
        "2026-12-14,-10.00,a,b\n"  # row 2 fine
        "14/12/2026,-10.00,a,b\n"  # row 3
        "2026-12-14,ten,a,b\n"  # row 4
        "2026-12-14,-1.005,a,b\n"  # row 5
        "2026-12-14,0,a,b\n"  # row 6
        ",,a,b\n"  # row 7
        "2026-12-14,-1,a,b,extra\n"  # row 8
    )
    assert problems(text) == [
        "row 3: date '14/12/2026' is not a date like 2026-12-31",
        "row 4: amount 'ten' is not a number",
        "row 5: amount '-1.005' has more than 2 decimals",
        "row 6: amount is 0",
        "row 7: date is empty",
        "row 7: amount is empty",
        "row 8: more cells than columns",
    ]


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (HEADER, "The file has no rows"),
        (b"", "Missing columns: date, amount, reference, counterparty."),
        (b"date,amount\n\xff\xfe", "The file is not UTF-8 text"),
        (HEADER + "2026-12-14,NaN,a,b\n", "row 2: amount 'NaN' is not a number"),
        (HEADER + "2026-12-14,-1e20,a,b\n", "row 2: amount '-1e20' is too large"),
    ],
)
def test_r32_csv_other_problems(data, message):
    assert problems(data)[0].startswith(message)


def test_r32_csv_too_many_rows():
    text = HEADER + "2026-12-14,-1.00,a,b\n" * (MAX_ROWS + 1)
    assert problems(text) == [f"The file has more than {MAX_ROWS} rows"]


def test_r32_csv_long_error_lists_are_cut():
    errors = problems(HEADER + "x,-1,a,b\n" * 60)
    assert len(errors) == 51 and errors[-1] == "... and 10 more problems"

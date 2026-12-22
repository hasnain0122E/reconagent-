"""G-06, R-38: every number in AI text must appear in the facts or tool results of that run."""

import json
import re
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic_core import to_jsonable_python

DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
NUMBER = re.compile(r"(?<![\w.])(\$?)(\d[\d,]*(?:\.\d+)?)(%?)")
SMALL_COUNT = 10  # "line 2", "3 items": plain small whole numbers need no source
TOLERANCE = Decimal("0.01")


def _parse(text: str) -> Decimal | None:
    try:
        return Decimal(text.replace(",", ""))
    except InvalidOperation:
        return None


def numbers_in(text: str) -> list[tuple[str, Decimal, bool]]:
    """(as written, value, is_money_or_percent) for each number; dates are left out."""
    found = []
    for match in NUMBER.finditer(DATE.sub(" ", text)):
        value = _parse(match.group(2).rstrip(","))
        if value is not None:
            found.append((match.group(0), value, bool(match.group(1) or match.group(3))))
    return found


def _source_text(source: Any) -> str:
    return source if isinstance(source, str) else json.dumps(to_jsonable_python(source))


def ungrounded(text: str, sources: Iterable[Any]) -> list[str]:
    """Numbers in the text that no source contains (within one cent)."""
    known = [value for source in sources for _, value, _ in numbers_in(_source_text(source))]
    missing = []
    for written, value, marked in numbers_in(text):
        if not marked and value == value.to_integral_value() and value <= SMALL_COUNT:
            continue
        if not any(abs(value - other) <= TOLERANCE for other in known):
            missing.append(written)
    return missing


def cited_numbers(text: str, sources: dict[str, Any]) -> list[dict[str, str]]:
    """Each number in the text with the name of the first source that contains it."""
    cited = []
    for written, value, _ in numbers_in(text):
        for name, source in sources.items():
            if any(
                abs(value - other) <= TOLERANCE for _, other, _ in numbers_in(_source_text(source))
            ):
                cited.append({"value": written, "source": name})
                break
    return cited

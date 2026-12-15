"""Small helpers: Decimal money, dates, hashing. Money is never a float."""

from __future__ import annotations

import datetime as _dt
import hashlib
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

CENT = Decimal("0.01")


class InputError(ValueError):
    """Raised when an input file is unusable as a whole (missing columns, bad JSON...)."""


def to_decimal(value: object, field: str = "value") -> Decimal:
    if isinstance(value, float):
        raise InputError(f"{field}: floats are not accepted for money; pass a string such as \"8.00\"")
    if isinstance(value, bool) or value is None:
        raise InputError(f"{field}: missing or invalid number")
    try:
        d = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise InputError(f"{field}: '{value}' is not a number")
    if not d.is_finite():
        raise InputError(f"{field}: '{value}' is not a finite number")
    return d


def money(d: Decimal) -> Decimal:
    return d.quantize(CENT, rounding=ROUND_HALF_UP)


def fmt(d: Decimal) -> str:
    return f"{money(d):.2f}"


def parse_date(value: object, field: str = "date") -> _dt.date:
    try:
        return _dt.date.fromisoformat(str(value).strip())
    except ValueError:
        raise InputError(f"{field}: '{value}' is not a YYYY-MM-DD date")


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()

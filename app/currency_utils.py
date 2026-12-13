import re
from decimal import Decimal, InvalidOperation
from math import isfinite

from app.exceptions import InvalidInputError


_MONEY_PATTERN = re.compile(r"\d+\.\d{2}")


def parse_amount(value):
    if not isinstance(value, str) or _MONEY_PATTERN.fullmatch(value) is None:
        raise InvalidInputError("amount")
    return Decimal(value)


def to_float(value):
    amount = float(parse_amount(value))
    if not isfinite(amount):
        raise InvalidInputError("amount")
    return amount


def round_rupees(value):
    return round(to_float(value), 2)


def as_money(value):
    if isinstance(value, str):
        amount = parse_amount(value)
    else:
        try:
            amount = Decimal(str(value))
        except InvalidOperation as error:
            raise InvalidInputError("amount") from error
    if not amount.is_finite():
        raise InvalidInputError("amount")
    return f"{amount:.2f}"

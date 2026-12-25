from datetime import date
from decimal import Decimal, InvalidOperation

MAX_INT = 2_147_483_647


def text_field(form, name, label, maximum=100):
    value = form.get(name, "").strip()
    if not value or len(value) > maximum:
        raise ValueError(f"{label} must contain 1–{maximum} characters.")
    return value


def integer(form, name, label, minimum=1, maximum=MAX_INT, default=""):
    try:
        value = int(form.get(name, default))
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a whole number.") from None
    if not minimum <= value <= maximum:
        raise ValueError(f"{label} must be between {minimum} and {maximum}.")
    return value


def percentage(form, name, label, default=""):
    try:
        value = Decimal(form.get(name, default))
        if value.is_finite() and 0 <= value <= 100 and value == value.quantize(Decimal(".01")):
            return value
    except (InvalidOperation, TypeError, ValueError):
        pass
    raise ValueError(f"{label} must be between 0 and 100, with up to two decimal places.")


def date_field(form, name, label, *, optional=False):
    value = form.get(name, "")
    if optional and not value:
        return None
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() == value and parsed.year >= 1000:
            return parsed
    except ValueError:
        pass
    raise ValueError(f"Enter a valid {label} in YYYY-MM-DD format.")

"""Parse complete day schedules. Don't guess ambiguous times or currencies."""

import re
from decimal import Decimal

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
DAY_NAMES = {alias: i for i, day in enumerate(DAYS) for alias in (day, day[:3])}
DAY_NAMES.update(tues=1, weds=2, thur=3, thurs=3)
DAY = "(?:" + "|".join(DAY_NAMES) + ")"
TIME = r"(?:[01]?\d|2[0-3])(?::[0-5]\d)?\s*(?:am|pm)?"
PRICE = re.compile(
    r"(?<![\w.])(?:(CAD|USD|EUR|GBP)\s*)?([$€£])?\s*(\d+(?:\.\d{1,2})?)(?![\w.])", re.I
)


def price(value: str) -> dict[str, str | None]:
    match = PRICE.fullmatch(value)
    if not match:
        raise ValueError
    code, symbol, amount = match.groups()
    currency = {"€": "EUR", "£": "GBP"}.get(symbol)
    if code:
        if (currency and currency != code.upper()) or (
            symbol == "$" and code.upper() not in {"USD", "CAD"}
        ):
            raise ValueError
        currency = code.upper()
    return {"amount": format(Decimal(amount), ".2f"), "currency": currency}


def quoted_price(line: str, value: str) -> dict[str, str | None]:
    """Parse a complete price line without inferring a currency or accepting a range."""
    if line != value:
        raise ValueError("price_mismatch")
    if not PRICE.fullmatch(line):
        raise ValueError("ambiguous_pair")
    try:
        return price(line)
    except ValueError:
        raise ValueError("price_mismatch") from None


def clock(value: str) -> str:
    value = value.strip()
    suffix = value[-2:] if value.endswith(("am", "pm")) else ""
    hour, _, minute = value.removesuffix(suffix).strip().partition(":")
    h = int(hour)
    if suffix:
        if not 1 <= h <= 12:
            raise ValueError
        h = h % 12 + (12 if suffix == "pm" else 0)
    elif not minute and 1 <= h <= 12:
        raise ValueError
    return f"{h:02}:{minute or '00'}"


def hours(line: str) -> dict[str, list[dict[str, str]]]:
    line = re.sub(r"([ap])\.m\.?", r"\1m", line.lower().strip()).replace("–", "-").replace("—", "-")
    if re.match(r"^dinner\s*-\s*nightly from ", line):
        line = re.sub(r"(\d{1,2}(?::\d{2})?)\s*-\s*(\d{1,2}(?::\d{2})?pm)$", r"\1pm-\2", line)
    line = re.sub(r"^(?:lunch|brunch|dinner)\s*-\s*", "", line)
    line = re.sub(r"^nightly from ", "mon-sun ", line)
    line = re.sub(r"^weekdays:\s*", "mon-fri ", line)
    line = re.sub(r"^weekends:\s*", "sat-sun ", line)
    match = re.fullmatch(rf"({DAY})(?:\s*(-|to|and|&)\s*({DAY}))?\s*[:-]?\s+(.+)", line.rstrip("."))
    if not match:
        raise ValueError
    first, join, last, periods = match.groups()
    start = DAY_NAMES[first]
    days = [start]
    if last:
        end = DAY_NAMES[last]
        if join in ("-", "to"):
            days.extend((start + i) % 7 for i in range(1, (end - start) % 7 + 1))
        else:
            days.append(end)
    slots = []
    if periods != "closed":
        for part in re.split(r"\s*(?:,|;| and )\s*", periods):
            pair = re.fullmatch(rf"({TIME})\s*(?:-|to)\s*({TIME})", part)
            if not pair:
                raise ValueError
            opening, closing = map(clock, pair.groups())
            if opening == closing:
                raise ValueError
            slots.append({"open": opening, "close": closing})
    return {DAYS[i]: slots for i in days}

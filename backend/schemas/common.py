import re

TICKER_PATTERN = re.compile(r"^[A-Z][A-Z0-9.-]{0,14}$")


def normalize_ticker(value: str) -> str:
    """Trim and uppercase a ticker or raise ValueError for an invalid symbol.

    Accept 1 to 15 characters starting with a letter, followed by letters,
    digits, dots or hyphens.
    """
    normalized = value.strip().upper()
    if not TICKER_PATTERN.fullmatch(normalized):
        raise ValueError(f"invalid ticker: {value}")
    return normalized

"""Deterministic checks: money and percentages must be backed by search text."""

import re

UNAVAILABLE = "Data unavailable"

_FIGURE = re.compile(
    r"(?P<cur>US\$|\$|₹|€|£|\bUSD\b|\bINR\b|\bRs\.?|\bEUR\b|\bGBP\b)?\s*"
    r"(?P<num>\d+(?:,\d{2,3})*(?:\.\d+)?)\s*"
    r"(?P<unit>(?:trillion|billion|million|crore|lakh|thousand|bn|mn|[tbmk])\b|%)?",
    re.IGNORECASE,
)
_SCALE = {
    "trillion": 1e12, "t": 1e12, "billion": 1e9, "bn": 1e9, "b": 1e9,
    "million": 1e6, "mn": 1e6, "m": 1e6, "crore": 1e7, "lakh": 1e5,
    "thousand": 1e3, "k": 1e3,
}
_CURRENCY = {"$": "USD", "us$": "USD", "usd": "USD", "₹": "INR", "inr": "INR",
             "rs": "INR", "€": "EUR", "eur": "EUR", "£": "GBP", "gbp": "GBP"}

_RAISE = re.compile(r"\b(raise[ds]?|raising|funding|round|series [a-k]|seed)\b", re.IGNORECASE)
_ROUND_NAME = re.compile(r"\b(pre-seed|seed|series [a-k])\b", re.IGNORECASE)
_NOT_EQUITY = re.compile(
    r"\b(debt|bonds?|loans?|credit (?:line|facility)|valuation|valued|revenue|"
    r"sales|profit|loss|gmv|arr)\b",
    re.IGNORECASE,
)
# A figure glued to more digits or symbols, e.g. "$7.5$1B" or "$3B5".
_GLUED = re.compile(r"[$₹€£]\s*\d[\d.,]*(?:[BMK])?(?:[$₹€£]|(?<=[BMK])\d)[\d.,$₹€£BMK]*")


def figures(text):
    """Return (match, key) for every money or percentage figure in text."""
    found = []
    for m in _FIGURE.finditer(str(text or "")):
        unit = (m["unit"] or "").lower()
        cur = _CURRENCY.get((m["cur"] or "").lower().rstrip("."))
        if unit == "%":
            key = ("%", float(m["num"].replace(",", "")))
        elif cur or unit in _SCALE and len(unit) > 1:
            # A bare "5m" may mean metres or minutes, so it needs a currency.
            key = (cur, float(m["num"].replace(",", "")) * _SCALE.get(unit, 1))
        else:
            continue
        found.append((m, key))
    return found


def _same(a, b):
    currencies_ok = a[0] == b[0] or (a[0] != "%" and b[0] != "%" and None in (a[0], b[0]))
    return currencies_ok and abs(a[1] - b[1]) <= 0.01 * max(a[1], b[1])


def verify_funding(value, search_text):
    """Keep a funding value only if an equity-funding clause supports it."""
    # A round name with no usable amount is still worth keeping.
    name = _ROUND_NAME.search(str(value))
    fallback = UNAVAILABLE
    if name and re.search(rf"\b{re.escape(name[0])}\b", search_text, re.IGNORECASE):
        fallback = name[0]
    wanted = figures(value)
    if not wanted:
        return fallback
    key = wanted[0][1]
    for clause in re.split(r"(?<=[.!?;])\s+|\n", search_text):
        if not _RAISE.search(clause):
            continue
        for match, found in figures(clause):
            # Judge the words right around this amount, not the whole sentence.
            before = re.split(r",| at | with ", clause[: match.start()])[-1][-30:]
            after = re.split(r",| at | with ", clause[match.end():])[0][:25]
            if _same(key, found) and not _NOT_EQUITY.search(before + " " + after):
                return str(value).strip()
    return fallback


def scrub_report(md_report, search_text):
    """Replace malformed or unsupported figures in the written report."""
    md_report = _GLUED.sub(UNAVAILABLE, md_report)
    supported = [key for _, key in figures(search_text)]
    for match, key in reversed(figures(md_report)):
        if not any(_same(key, s) for s in supported):
            start = match.start("cur") if match["cur"] else match.start("num")
            md_report = md_report[:start] + UNAVAILABLE + md_report[match.end():]
    return md_report

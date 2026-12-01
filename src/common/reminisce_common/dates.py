"""Date helpers shared by the collector, the processor and the synthetic generator.

Family dates are free-form but limited to four shapes: 'YYYY', 'YYYY-MM', 'YYYY-MM-DD' and
'YYYYs' (a decade). The processor labels each event with a life period; the generator and its
validator must use the same rule, or "recent" would mean different things in different places.
"""

import re
from datetime import date

# The "today" of the life-period rule ("recent" = the last 10 years). It is fixed, not the
# calendar date, so a memory's label never changes with the year: training builds features
# from dataset files and serving from the graph, and both must label events the same way.
# Moving it is a feature change: rebuild the dataset and retrain the recall model.
REF_DATE = date(2026, 1, 1)


def year_of(approx_date: str | None) -> int | None:
    """Leading 4-digit year of a date string, if any (lenient: used on model output)."""
    match = re.match(r"\s*(\d{4})", approx_date or "")
    return int(match.group(1)) if match else None


def parse_year(approx_date: str | None) -> int | None:
    """Year from 'YYYY', 'YYYY-MM', 'YYYY-MM-DD' or 'YYYYs'; None if absent.

    Strict: raises ValueError for any other shape (used to validate family input).
    """
    if not approx_date:
        return None
    match = re.fullmatch(r"(\d{4})(s|-\d{2}|-\d{2}-\d{2})?", approx_date.strip())
    if not match:
        raise ValueError(
            f"unrecognised date {approx_date!r} (use YYYY, YYYY-MM, YYYY-MM-DD or YYYYs)"
        )
    return int(match.group(1))


def date_precision(approx_date: str | None) -> str:
    """'day' | 'month' | 'year' | 'decade' | 'unknown' from the date string's shape."""
    if not approx_date:
        return "unknown"
    value = approx_date.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return "day"
    if re.fullmatch(r"\d{4}-\d{2}", value):
        return "month"
    if re.fullmatch(r"\d{4}s", value):
        return "decade"
    if re.fullmatch(r"\d{4}", value):
        return "year"
    return "unknown"


def life_period(
    approx_date: str | None, focal_birth_year: int | None, today: date | None = None
) -> str:
    """Which part of the focal person's life an event falls in.

    By age at the event: <18 childhood, <35 young adult, otherwise midlife — except that
    midlife events from the last 10 years are "recent". (Checking age first matters for
    young focal people: for a 20-year-old, everything is within the last 10 years.)
    `today` defaults to REF_DATE; only the synthetic generator passes its own year.
    """
    year = year_of(approx_date)
    if year is None or focal_birth_year is None:
        return "unknown"
    today = today or REF_DATE
    age = year - focal_birth_year
    if age < 18:
        return "childhood"
    if age < 35:
        return "young_adult"
    return "recent" if year >= today.year - 10 else "midlife"

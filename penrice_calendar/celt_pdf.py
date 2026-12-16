"""Read and independently validate the school's official CELT calendar grids.

The PDF colours describe weekdays: white is teaching, grey is closed, and
gold is INSET. If the published layout or colour scheme changes, refuse to
infer dates from an unrecognised grid.
"""

import calendar
import datetime as dt
import io
import re
from dataclasses import dataclass

import pdfplumber


@dataclass(frozen=True)
class AcademicCalendar:
    year: int
    teaching: frozenset[dt.date]
    inset: frozenset[dt.date]
    closed: frozenset[dt.date]


def weekdays(start: dt.date, end: dt.date) -> set[dt.date]:
    return {
        start + dt.timedelta(days=i)
        for i in range((end - start).days + 1)
        if (start + dt.timedelta(days=i)).weekday() < 5
    }


def classify_colour(colour):
    if colour is None or colour == 1.0:
        return "teaching"
    if isinstance(colour, (int, float)) and 0.4 <= colour <= 0.7:
        return "closed"
    if isinstance(colour, (tuple, list)) and len(colour) == 3:
        if all(abs(a - b) < 0.03 for a, b in zip(colour, (1.0, 0.753, 0.0))):
            return "inset"
    raise ValueError(f"Unrecognised academic calendar cell colour: {colour!r}")


def _middle(word, axis: str):
    return (word["x0"] + word["x1"]) / 2 if axis == "x" else (word["top"] + word["bottom"]) / 2


def _month_cells(page, table, year: int, month: int) -> dict[dt.date, str]:
    x0, top, x1, bottom = table.bbox
    words = [
        w
        for w in page.extract_words()
        if x0 <= _middle(w, "x") <= x1 and top <= _middle(w, "y") <= bottom
    ]
    labels = ("Wk", "Mo", "Tu", "We", "Th", "Fr", "Sa", "Su")
    headers = {w["text"]: w for w in words if w["text"] in labels}
    if set(headers) != set(labels):
        raise ValueError(f"Missing weekday headers in CELT PDF for {year}-{month:02}")
    centres = [_middle(headers[label], "x") for label in labels]
    rects = [r for r in page.rects if r["fill"] and r["width"] > 10 and r["height"] > 10]
    cells = {}
    for word in words:
        text = word["text"]
        if not re.fullmatch(r"\d{1,2}", text) or word["top"] <= headers["Mo"]["bottom"]:
            continue
        x, y = _middle(word, "x"), _middle(word, "y")
        column = min(range(8), key=lambda i: abs(centres[i] - x))
        if not 1 <= column <= 5:
            continue  # week number and weekends do not define teaching days
        try:
            day = dt.date(year, month, int(text))
        except ValueError:
            # Some grids include a preceding month's date in the first row.
            # The weekday completeness check below still rejects missing days.
            continue
        if day.weekday() != column - 1 or day in cells:
            raise ValueError(f"Incorrect or duplicate weekday in CELT PDF: {day}")
        colours = {
            classify_colour(r["non_stroking_color"])
            for r in rects
            if r["x0"] < x < r["x1"] and r["top"] < y < r["bottom"]
        } or {"teaching"}
        if len(colours) != 1:
            raise ValueError(f"Conflicting cell colours in CELT PDF: {day}")
        cells[day] = colours.pop()
    expected = weekdays(
        dt.date(year, month, 1), dt.date(year, month, calendar.monthrange(year, month)[1])
    )
    if set(cells) != expected:
        raise ValueError(f"Missing weekday cells in CELT PDF for {year}-{month:02}")
    return cells


def parse_pdf(data: bytes, academic_year: int) -> AcademicCalendar:
    cells = {}
    months = set()
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        text = "\n".join(p.extract_text() or "" for p in pdf.pages)
        heading = re.search(
            r"CELT Academic Calendar\s+(\d{4})\s*[-–/ ]\s*(\d{2}|\d{4})\b", text, re.I
        )
        if (
            not heading
            or int(heading[1]) != academic_year
            or heading[2] not in (str(academic_year + 1), f"{(academic_year + 1) % 100:02}")
        ):
            raise ValueError(f"Wrong academic year in CELT PDF: expected {academic_year}")
        for p in pdf.pages:
            for table in p.find_tables():
                rows = table.extract()
                title = (rows[0][0] or "") if rows and rows[0] else ""
                m = re.fullmatch(r"([A-Za-z]+) (20\d{2})", title.strip())
                if not m:
                    continue
                month = dt.datetime.strptime(m[1], "%B").month
                year = int(m[2])
                if (year, month) in months:
                    raise ValueError(f"Duplicate month in CELT PDF: {year}-{month:02}")
                months.add((year, month))
                cells.update(_month_cells(p, table, year, month))
    expected_months = {(academic_year, m) for m in range(9, 13)} | {
        (academic_year + 1, m) for m in range(1, 9)
    }
    if months != expected_months:
        raise ValueError(f"Incomplete academic calendar PDF for {academic_year}")
    result = AcademicCalendar(
        academic_year,
        *(
            frozenset(d for d, kind in cells.items() if kind == typ)
            for typ in ("teaching", "inset", "closed")
        ),
    )
    teaching_count = re.search(r"^Teaching Days:\s*(\d+)\s*$", text, re.I | re.M)
    inset_count = re.search(r"^INSET Days:\s*(\d+)\s*$", text, re.I | re.M)
    if not teaching_count or int(teaching_count[1]) != len(result.teaching):
        raise ValueError(f"Teaching day total does not match PDF grid for {academic_year}")
    if not inset_count or int(inset_count[1]) != len(result.inset):
        raise ValueError(f"INSET day total does not match PDF grid for {academic_year}")
    return result

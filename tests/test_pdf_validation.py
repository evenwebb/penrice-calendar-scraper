import datetime as dt
from unittest.mock import Mock

import pytest

from celt_pdf import AcademicCalendar, _month_cells, classify_colour, weekdays
from generate_ics import CalendarEvent, calendar_events, generate_ical, reconcile_calendars


def D(value):
    return dt.date.fromisoformat(value)


def E(start, end, label):
    return CalendarEvent(D(start), D(end), label)


def school_events():
    return [
        E("2027-09-01", "2027-09-01", "INSET Day"),
        E("2027-09-02", "2027-09-02", "INSET Day"),
        E("2027-09-03", "2027-09-03", "Term Begins"),
        E("2027-10-18", "2027-10-29", "Autumn Half Term"),
        E("2027-12-22", "2027-12-22", "Final Day of Term"),
        E("2028-01-05", "2028-01-05", "Term Begins"),
        E("2028-02-14", "2028-02-18", "Spring Half Term"),
        E("2028-03-31", "2028-03-31", "Final Day of Term"),
        E("2028-04-03", "2028-04-17", "Easter Holidays"),
        E("2028-04-18", "2028-04-18", "Term Begins"),
        E("2028-05-29", "2028-06-02", "Summer Half Term"),
        E("2028-07-21", "2028-07-21", "Final Day of Term"),
    ]


def pdf_calendar():
    # Independently constructed from the six published teaching blocks.
    blocks = [
        ("2027-09-03", "2027-10-15"),
        ("2027-11-01", "2027-12-22"),
        ("2028-01-05", "2028-02-11"),
        ("2028-02-21", "2028-03-31"),
        ("2028-04-18", "2028-05-26"),
        ("2028-06-05", "2028-07-21"),
    ]
    teaching = frozenset(
        set().union(*(weekdays(D(s), D(e)) for s, e in blocks)) - {D("2028-05-01")}
    )
    inset = frozenset(map(D, ("2027-09-01", "2027-09-02", "2028-01-04")))
    closed = frozenset(weekdays(D("2027-09-01"), D("2028-08-31")) - teaching - inset)
    assert len(teaching) == 190
    return AcademicCalendar(2027, teaching, inset, closed)


def test_pdf_adds_omitted_inset_bank_holiday_and_last_summer_break():
    source = school_events()
    added = reconcile_calendars(source, {2027: pdf_calendar()}, {D("2028-05-01")})
    assert E("2028-01-04", "2028-01-04", "INSET Day") in added
    assert E("2028-05-01", "2028-05-01", "Bank Holiday") in added
    assert E("2028-07-22", "2028-08-31", "Summer Holidays") in added
    combined = calendar_events(source + added)
    assert E("2027-12-23", "2028-01-03", "Christmas Holidays") in combined
    assert not any(e.summary == "Christmas Holidays" and e.end == D("2028-01-04") for e in combined)
    ics = generate_ical(source + added)
    assert ics.count("SUMMARY:Penrice Inset Day") == 3
    assert "DTSTART;VALUE=DATE:20280501" in ics
    assert "DTEND;VALUE=DATE:20280901" in ics


def test_missing_half_term_or_wrong_end_date_causes_failure():
    source = [e for e in school_events() if e.summary != "Spring Half Term"]
    with pytest.raises(ValueError, match="Teaching weekdays disagree"):
        reconcile_calendars(source, {2027: pdf_calendar()}, {D("2028-05-01")})
    source = [
        e if e.start != D("2028-03-31") else E("2028-03-30", "2028-03-30", "Final Day of Term")
        for e in school_events()
    ]
    with pytest.raises(ValueError, match="Teaching weekdays disagree"):
        reconcile_calendars(source, {2027: pdf_calendar()}, {D("2028-05-01")})


def test_pdf_does_not_label_an_unconfirmed_closure_as_bank_holiday():
    with pytest.raises(ValueError, match="Teaching weekdays disagree"):
        reconcile_calendars(school_events(), {2027: pdf_calendar()}, set())


def test_colour_scheme_is_checked():
    assert classify_colour(None) == "teaching"
    assert classify_colour(0.502) == "closed"
    assert classify_colour((1, 0.753, 0)) == "inset"
    with pytest.raises(ValueError, match="Unrecognised"):
        classify_colour((0, 1, 0))


def test_grid_rejects_missing_weekday_cells():
    # A synthetic PDF page/table with only the headers, no day cells.
    page = Mock()
    page.extract_words.return_value = [
        {"text": k, "x0": i * 20, "x1": i * 20 + 10, "top": 10, "bottom": 20}
        for i, k in enumerate(("Wk", "Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"))
    ]
    page.rects = []
    table = Mock(bbox=(0, 0, 160, 160))
    with pytest.raises(ValueError, match="Missing weekday cells"):
        _month_cells(page, table, 2027, 9)

import datetime
from unittest.mock import patch

import pytest

import generate_ics as scraper


def test_celt_lists_keep_explicit_dates_and_inset_days():
    html = """
    <div class="content__region">
      <h4>2027–28 term dates for CELT schools</h4>
      <h5><strong>Autumn term</strong></h5><ul>
        <li>03&nbsp;September to 22 December 2027</li>
        <li>INSET days: 01, 02 September 2027</li>
        <li><strong>Half term</strong> 18 October to 29 October 2027</li>
      </ul>
      <h5>Spring term</h5><ul>
        <li>05 January to 31 March 2028</li>
        <li><strong>Easter holidays</strong> 03 April to 17 April 2028</li>
      </ul>
      <h5>Summer term</h5><ul>
        <li>18 April to 21 July 2028</li>
      </ul>
    </div>
    """
    events = scraper.process_events(scraper.extract_lines_from_html(html))
    assert len(events) == 10
    assert (datetime.date(2028, 7, 21), "Final Day of Term") in [
        (event.start, event.summary) for event in events
    ]
    output = scraper.generate_ical(events)
    assert output.count("SUMMARY:Penrice Easter Holiday") == 1
    assert output.count("SUMMARY:Penrice Inset Day") == 2
    assert "DTSTART;VALUE=DATE:20280403" in output
    assert "DTEND;VALUE=DATE:20280418" in output


def test_empty_scrape_exits_nonzero():
    with patch.object(scraper, "extract_lines", return_value=[]):
        with pytest.raises(SystemExit) as exc:
            scraper.main()
    assert exc.value.code == 1


def test_missing_advertised_year_rejected():
    html = """
    <div class="content__region">
      <h4>2031-32 term dates for CELT schools</h4>
      <h5>Autumn term</h5><ul><li>3 September to 20 December 2031</li></ul>
      <h5>Spring term</h5><ul><li>5 January to 31 March 2032</li></ul>
      <h5>Summer term</h5><ul><li>18 April to 21 July 2032</li></ul>
      <h4>2032–33 term dates for CELT schools</h4>
      <h5>Autumn term</h5><ul><li>3 September to 20 December 2032</li></ul>
    </div>
    """
    with pytest.raises(ValueError, match="Incomplete published academic year 2032/2033"):
        scraper.extract_lines_from_html(html)


def test_only_past_dates_fails():
    with patch.object(scraper, "extract_lines", return_value=["1 January 2000 Term Begins"]):
        with pytest.raises(SystemExit) as exc:
            scraper.main()
    assert exc.value.code == 1


def test_feed_reuses_canonical_timestamp_and_reconciles_mirror(tmp_path):
    first, mirror = tmp_path / "docs.ics", tmp_path / "root.ics"
    original = "BEGIN:VCALENDAR\r\nDTSTAMP:20310101T000000Z\r\nEND:VCALENDAR\r\n"
    new = original.replace("20310101", "20310102")
    first.write_bytes(original.encode())
    mirror.write_bytes(new.encode())
    canonical = scraper.write_calendar(str(first), new)
    scraper.write_calendar(str(mirror), canonical, retain_timestamps=False)
    assert first.read_bytes() == mirror.read_bytes() == original.encode()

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

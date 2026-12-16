import datetime as dt
import hashlib
import json
from unittest.mock import patch

import pytest
from test_pdf_validation import pdf_calendar

from pdf_cache import PdfCache

YEAR = 2027
URL = "https://www.penriceacademy.org/attachments/download.asp?file=154&type=pdf"
DATA = b"original PDF bytes"


def seeded(path):
    cache = PdfCache(path)
    with patch("celt_pdf.parse_pdf", return_value=pdf_calendar()) as parse:
        assert cache.resolve(YEAR, URL, DATA) == pdf_calendar()
        parse.assert_called_once_with(DATA, YEAR)
    cache.save()
    return cache


def test_unchanged_pdf_reuses_verified_dates_and_hash(tmp_path):
    path = tmp_path / "cache.json"
    seeded(path)
    original = path.read_bytes()
    mtime = path.stat().st_mtime_ns
    with patch("celt_pdf.parse_pdf") as parse:
        cache = PdfCache(path)
        assert cache.resolve(YEAR, URL, DATA) == pdf_calendar()
        parse.assert_not_called()
    cache.save()
    assert path.read_bytes() == original
    assert path.stat().st_mtime_ns == mtime
    entry = json.loads(original)["academic_years"][str(YEAR)]
    assert entry["pdf_sha256"] == hashlib.sha256(DATA).hexdigest()
    assert entry["source_url"] == URL
    assert len(entry["extraction"]["teaching"]) == 190


def test_changed_pdf_is_reparsed_and_only_saved_after_explicit_verification(tmp_path):
    path = tmp_path / "cache.json"
    seeded(path)
    original = path.read_bytes()
    cache = PdfCache(path)
    with patch("celt_pdf.parse_pdf", return_value=pdf_calendar()) as parse:
        cache.resolve(YEAR, URL, b"changed PDF")
        parse.assert_called_once_with(b"changed PDF", YEAR)
    assert path.read_bytes() == original  # validation has not yet committed the cache
    cache.save()
    assert (
        json.loads(path.read_bytes())["academic_years"][str(YEAR)]["pdf_sha256"]
        == hashlib.sha256(b"changed PDF").hexdigest()
    )


def test_unreadable_changed_pdf_never_falls_back_or_replaces_cache(tmp_path):
    path = tmp_path / "cache.json"
    seeded(path)
    original = path.read_bytes()
    with patch("celt_pdf.parse_pdf", side_effect=ValueError("unknown layout")):
        with pytest.raises(ValueError, match="unknown layout"):
            PdfCache(path).resolve(YEAR, URL, b"unreadable new PDF")
    assert path.read_bytes() == original


def test_missing_current_year_fails_but_ended_year_can_be_archived(tmp_path):
    path = tmp_path / "cache.json"
    cache = seeded(path)
    original = path.read_bytes()
    with pytest.raises(ValueError, match="disappeared"):
        cache.ensure_years_not_lost({2028}, dt.date(2028, 7, 1))
    cache.ensure_years_not_lost({2028}, dt.date(2028, 9, 1))
    assert path.read_bytes() == original


def test_corrupted_extraction_is_not_trusted(tmp_path):
    path = tmp_path / "cache.json"
    seeded(path)
    raw = json.loads(path.read_text())
    raw["academic_years"][str(YEAR)]["extraction"]["teaching"].pop()
    path.write_text(json.dumps(raw))
    with patch("celt_pdf.parse_pdf", return_value=pdf_calendar()) as parse:
        assert PdfCache(path).resolve(YEAR, URL, DATA) == pdf_calendar()
        parse.assert_called_once_with(DATA, YEAR)


def test_changed_parser_reparses_same_pdf(tmp_path):
    path = tmp_path / "cache.json"
    seeded(path)
    with (
        patch("pdf_cache.PARSER_SHA256", "new parser"),
        patch("celt_pdf.parse_pdf", return_value=pdf_calendar()) as parse,
    ):
        assert PdfCache(path).resolve(YEAR, URL, DATA) == pdf_calendar()
        parse.assert_called_once_with(DATA, YEAR)


def test_deleted_pdf_link_fails_run_and_preserves_published_feed(tmp_path):
    from unittest.mock import Mock

    import generate_ics as scraper

    path = tmp_path / "cache.json"
    seeded(path)
    previous_cache = path.read_bytes()
    output = tmp_path / "penrice.ics"
    output.write_text("previous valid calendar")
    html = """
    <div class="content__region">
      <h4>2027-28 term dates for CELT schools</h4>
      <h5>Autumn term</h5><ul><li>3 September to 22 December 2027</li></ul>
      <h5>Spring term</h5><ul><li>5 January to 31 March 2028</li></ul>
      <h5>Summer term</h5><ul><li>18 April to 21 July 2028</li></ul>
    </div>
    """
    with (
        patch.object(scraper, "PDF_CACHE_PATH", path),
        patch.object(scraper, "OUTPUT_DIR", str(tmp_path)),
        patch.object(scraper, "fetch_with_retries", return_value=Mock(text=html)),
    ):
        with pytest.raises(SystemExit) as exc:
            scraper.main()
        assert exc.value.code == 1
    assert output.read_text() == "previous valid calendar"
    assert path.read_bytes() == previous_cache


def test_legacy_cache_loads_and_migrates_to_data_directory(tmp_path):
    previous = tmp_path / "celt_pdf_cache.json"
    entries = {"2027": {"marker": "verified data retained"}}
    previous.write_text(json.dumps({"schema_version": 1, "academic_years": entries}))
    current = tmp_path / "data" / "celt_pdf_cache.json"
    cache = PdfCache(current, fallback_path=previous)
    assert cache.entries == entries
    cache.save()
    assert PdfCache(current).entries == entries
    assert previous.exists()

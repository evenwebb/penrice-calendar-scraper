"""Persist verified CELT PDF extractions, keyed by PDF and parser hashes."""

import datetime as dt
import hashlib
import json
import logging
import os
from pathlib import Path

from . import celt_pdf
from .celt_pdf import AcademicCalendar, weekdays

log = logging.getLogger(__name__)
SCHEMA_VERSION = 1
PARSER_SHA256 = hashlib.sha256(Path(celt_pdf.__file__).read_bytes()).hexdigest()


def _digest(data) -> str:
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _encode(calendar: AcademicCalendar) -> dict:
    return {
        key: sorted(day.isoformat() for day in getattr(calendar, key))
        for key in ("teaching", "inset", "closed")
    }


def _decode(year: int, data: dict) -> AcademicCalendar:
    groups = []
    for key in ("teaching", "inset", "closed"):
        values = data[key]
        if not isinstance(values, list):
            raise ValueError(f"Invalid cached {key} dates")
        days = frozenset(dt.date.fromisoformat(value) for value in values)
        if len(days) != len(values):
            raise ValueError(f"Duplicate cached {key} dates")
        groups.append(days)
    teaching, inset, closed = groups
    expected = weekdays(dt.date(year, 9, 1), dt.date(year + 1, 8, 31))
    if (
        not teaching
        or teaching & inset
        or teaching & closed
        or inset & closed
        or teaching | inset | closed != expected
    ):
        raise ValueError("Cached calendar does not partition every weekday")
    return AcademicCalendar(year, teaching, inset, closed)


class PdfCache:
    """Load the last verified academic calendars without publishing stale data."""

    def __init__(self, path: Path, *, fallback_path: Path | None = None):
        self.path = path
        source = fallback_path if fallback_path and not path.exists() else path
        try:
            raw = json.loads(source.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raw = {"schema_version": SCHEMA_VERSION, "academic_years": {}}
        if (
            not isinstance(raw, dict)
            or raw.get("schema_version") != SCHEMA_VERSION
            or not isinstance(raw.get("academic_years"), dict)
        ):
            raise ValueError("Unrecognised PDF extraction cache; preserve it for inspection")
        self.entries = raw["academic_years"]
        if any(
            not re_full_year(key) or not isinstance(value, dict)
            for key, value in self.entries.items()
        ):
            raise ValueError("Invalid academic year in PDF extraction cache")

    def ensure_years_not_lost(self, published_years: set[int], today: dt.date) -> None:
        """Old academic years may disappear, but a live/future one may not."""
        missing = {
            int(key)
            for key in self.entries
            if dt.date(int(key) + 1, 8, 31) >= today and int(key) not in published_years
        }
        if missing:
            raise ValueError(
                f"Previously verified current/future academic year(s) disappeared: {sorted(missing)}; cached dates retained"
            )

    def resolve(self, year: int, url: str, data: bytes) -> AcademicCalendar:
        # Always hash a fresh, successful HTTP response. A missing or invalid
        # PDF must never be replaced silently by an old extraction.
        sha256 = hashlib.sha256(data).hexdigest()
        entry = self.entries.get(str(year), {})
        if (
            entry.get("pdf_sha256") == sha256
            and entry.get("parser_sha256") == PARSER_SHA256
            and entry.get("source_url") == url
        ):
            try:
                payload = entry["extraction"]
                if _digest(payload) != entry["extraction_sha256"]:
                    raise ValueError("Extraction checksum mismatch")
                calendar = _decode(year, payload)
            except (KeyError, TypeError, ValueError, OverflowError) as exc:
                log.warning(
                    "Cached extraction for %s is invalid; re-parsing current PDF: %s", year, exc
                )
            else:
                log.info(
                    "PDF SHA-256 unchanged for %s/%s; reused verified extraction", year, year + 1
                )
                return calendar
        log.info("Parsing new or changed PDF for %s/%s", year, year + 1)
        calendar = celt_pdf.parse_pdf(data, year)
        extraction = _encode(calendar)
        _decode(year, extraction)
        self.entries[str(year)] = {
            "source_url": url,
            "pdf_sha256": sha256,
            "parser_sha256": PARSER_SHA256,
            "extraction_sha256": _digest(extraction),
            "extraction": extraction,
        }
        return calendar

    def save(self) -> None:
        """Commit only after every current source and extracted date validates."""
        content = (
            json.dumps(
                {"schema_version": SCHEMA_VERSION, "academic_years": self.entries},
                indent=2,
                sort_keys=True,
            )
            + "\n"
        )
        try:
            if self.path.read_text(encoding="utf-8") == content:
                return
        except FileNotFoundError:
            pass
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(content, encoding="utf-8")
        os.replace(tmp, self.path)


def re_full_year(value: str) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 4
        and value.isascii()
        and value.isdigit()
        and 1900 <= int(value) <= 9998
    )

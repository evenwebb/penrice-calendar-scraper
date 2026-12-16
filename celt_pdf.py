"""Compatibility entry point for :mod:`penrice_calendar.celt_pdf`."""

import sys

from penrice_calendar import celt_pdf as implementation

sys.modules[__name__] = implementation

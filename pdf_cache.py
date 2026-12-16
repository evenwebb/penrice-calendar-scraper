"""Compatibility entry point for :mod:`penrice_calendar.pdf_cache`."""

import sys

from penrice_calendar import pdf_cache as implementation

sys.modules[__name__] = implementation

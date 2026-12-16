"""Compatibility entry point for :mod:`penrice_calendar.scraper`."""

import sys

from penrice_calendar import scraper as implementation

if __name__ == "__main__":
    implementation.main()
else:
    sys.modules[__name__] = implementation

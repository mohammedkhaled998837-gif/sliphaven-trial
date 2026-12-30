#!/usr/bin/env python3
"""Cut a release. The only way a tag is made: python scripts/release.py VERSION."""

from __future__ import annotations

import sys

from sliphaven.release import main

if __name__ == "__main__":
    sys.exit(main())

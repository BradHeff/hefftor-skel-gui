#!/usr/bin/env python3
# =================================================================
# =                  Author: Brad Heffernan                       =
# =================================================================
"""Restore Defaults (hefftor-skel-gui) entry point."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from skel.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(sys.argv))

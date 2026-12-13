#!/usr/bin/env python3
# =================================================================
# =                  Author: Brad Heffernan                       =
# =================================================================
"""GDM Login Tool entry point."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from gdmtool.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(sys.argv))

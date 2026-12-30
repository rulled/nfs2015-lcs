#!/usr/bin/env python3
"""Public build entry point for the deterministic NFS 2015 LCS Edition package."""
from __future__ import annotations

import sys

from lcs_installer import main

if __name__ == "__main__":
    raise SystemExit(main(["build", *sys.argv[1:]]))

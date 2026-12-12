"""Entry point for `python -m editorial_gates`."""

from __future__ import annotations

import sys

from editorial_gates.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

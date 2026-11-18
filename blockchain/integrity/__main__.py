"""Entrypoint for `python -m integrity`."""

import sys
from .verify import main

if __name__ == "__main__":
    sys.exit(main())

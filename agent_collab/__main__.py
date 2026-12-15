"""Module entrypoint for `python -m agent_collab`."""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())

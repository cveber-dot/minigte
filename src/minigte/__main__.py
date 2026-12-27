"""Allow running the package with ``python -m minigte``."""

import sys

from ._cli import main

if __name__ == "__main__":
    sys.exit(main())

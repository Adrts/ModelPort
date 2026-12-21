"""Allow running the desktop application with `python -m modelport`."""
from __future__ import annotations

from modelport.ui.main import main

if __name__ == "__main__":
    raise SystemExit(main())

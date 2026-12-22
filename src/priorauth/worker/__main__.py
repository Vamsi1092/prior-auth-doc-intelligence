"""`uv run python -m priorauth.worker [--once]`"""

from priorauth.worker.main import main

raise SystemExit(main())

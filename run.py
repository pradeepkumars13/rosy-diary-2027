"""Entry point to run the ROSY DIARY Flask development server."""

from __future__ import annotations

import os

from app import create_app

app = create_app(os.getenv("FLASK_ENV", "development"))

if __name__ == "__main__":
    debug_mode = bool(app.config.get("DEBUG", False))
    app.run(host="127.0.0.1", port=5000, debug=debug_mode)

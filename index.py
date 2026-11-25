"""Vercel entrypoint for Kitchloop's FastAPI application and built React client."""
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).parent / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402

app.frontend("/", directory="dist", fallback="index.html")

# appenv.py — thin shim kept for backward compatibility.
# All env loading is centralised in backend/app/config.py.
# Priority: real env vars > .env > env.yaml  (enforced by app.config)
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve() / "backend"))

def load_app_env() -> None:
    import app.config  # noqa: F401 — triggers the canonical load sequence
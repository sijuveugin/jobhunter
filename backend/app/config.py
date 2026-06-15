"""Central configuration. Everything works in DEV mode with zero GCP setup;
set the env vars to flip each integration to production mode.

Loading order (last writer wins):
  1. env.yaml  — committed defaults, safe to push to git
  2. .env       — local overrides, gitignored (secrets, personal GCP project, etc.)
  3. Real environment variables — always take highest precedence
"""
import os
import pathlib

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]   # jobhunter/

def _load_env_yaml(path: pathlib.Path) -> None:
    """Load env.yaml into os.environ; existing env vars are NOT overwritten."""
    if not path.exists():
        return
    try:
        import yaml  # pyyaml
        with open(path) as f:
            data = yaml.safe_load(f) or {}
        for key, val in data.items():
            if key not in os.environ:
                os.environ[key] = str(val)
    except Exception as e:
        print(f"[config] Could not load {path}: {e}")

def _load_dotenv(path: pathlib.Path) -> None:
    """.env overrides env.yaml but not real environment variables."""
    if not path.exists():
        return
    try:
        from dotenv import load_dotenv
        load_dotenv(dotenv_path=path, override=False)  # won't clobber real env vars
    except ImportError:
        # manual fallback if python-dotenv is not installed
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, val = line.partition("=")
                key = key.strip()
                val = val.strip().strip('"').strip("'")
                if key not in os.environ:
                    os.environ[key] = val

# Load order (last writer wins):
#   real env vars  >  .env  >  env.yaml
# We achieve this by loading .env first (override=False keeps real env vars),
# then env.yaml only for keys not yet set by either real env or .env.

# 1. Load local overrides (.env is gitignored) — won't clobber real env vars
_load_dotenv(_REPO_ROOT / ".env")
# 2. Load committed defaults — only fills keys still missing
_load_env_yaml(_REPO_ROOT / "env.yaml")

# Route google-genai SDK (and ADK) through Vertex AI when requested.
# Vertex AI uses Application Default Credentials + GOOGLE_CLOUD_PROJECT;
if os.getenv("GENAI_USE_VERTEXAI", "").upper() == "TRUE":
    os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "1"
    # Ensure the SDK uses a regional endpoint — "global" does not serve gemini-2.0-flash.
    os.environ.setdefault("GOOGLE_CLOUD_LOCATION", os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1"))

class Settings:
    APP_NAME = "JobHunter"
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")
    DEV_MODE = os.getenv("DEV_MODE", "1") == "1"          # dev login, local storage

    # PostgreSQL — Cloud SQL (always)
    DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
    DB_PORT = int(os.getenv("DB_PORT", "5432"))
    DB_NAME = os.getenv("DB_NAME", "jobhunterdb")
    DB_USER = os.getenv("DB_USER", "postgres")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")
    # Instance connection name: used for Unix socket on Cloud Run (K_SERVICE is set),
    # and as informational reference locally (TCP via Cloud SQL Auth Proxy).
    DB_INSTANCE_CONNECTION_NAME = os.getenv("DB_INSTANCE_CONNECTION_NAME", "")
    # Table names — each defined individually in env.yaml
    DB_TABLE_USERS        = os.getenv("DB_TABLE_USERS",        "users")
    DB_TABLE_WATCHLIST    = os.getenv("DB_TABLE_WATCHLIST",    "watchlist")
    DB_TABLE_USER_COMPANY = os.getenv("DB_TABLE_USER_COMPANY", "user_company")
    DB_TABLE_JOBS         = os.getenv("DB_TABLE_JOBS",         "jobs")
    DB_TABLE_APPLICATIONS = os.getenv("DB_TABLE_APPLICATIONS", "applications")

    # GCP backends (optional)
    GCP_PROJECT = os.getenv("GOOGLE_CLOUD_PROJECT", "")
    GCP_LOCATION = os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1")  # Vertex AI region
    GCS_BUCKET = os.getenv("GCS_BUCKET", "")              # resumes live here

    # Gemini / ADK — Vertex AI only (GENAI_USE_VERTEXAI must be TRUE)
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
    GENAI_USE_VERTEXAI = os.getenv("GENAI_USE_VERTEXAI", "").upper() == "TRUE"

    # Poller
    POLL_INTERVAL_MINUTES = int(os.getenv("POLL_INTERVAL_MINUTES", "30"))
    DEFAULT_MIN_MATCH = int(os.getenv("DEFAULT_MIN_MATCH", "80"))

settings = Settings()

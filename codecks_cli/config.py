"""
codecks-cli shared configuration, constants, and module-level state.
Standalone module — no imports from other project files.
"""

import os
import tempfile

# ---------------------------------------------------------------------------
# .env path and helpers
# ---------------------------------------------------------------------------

_PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_PACKAGE_DIR)

ENV_PATH = os.path.join(_PROJECT_ROOT, ".env")


def load_env():
    env = {}
    if os.path.exists(ENV_PATH):
        try:
            with open(ENV_PATH) as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        key, val = line.split("=", 1)
                        env[key.strip()] = val.strip()
        except OSError:
            pass
    # Fallback to os.environ for known keys (supports Docker env_file / env vars).
    # .env file values take precedence when present.
    for key in (
        "CODECKS_TOKEN",
        "CODECKS_DEFAULT_DECK",
        "CODECKS_ACCOUNT",
        "CODECKS_USER_ID",
        "CODECKS_PROJECTS",
        "CODECKS_PROJECT_ALIASES",
        "CODECKS_MILESTONES",
        "CODECKS_HTTP_TIMEOUT_SECONDS",
        "CODECKS_HTTP_MAX_RETRIES",
        "CODECKS_HTTP_RETRY_BASE_SECONDS",
        "CODECKS_HTTP_MAX_RESPONSE_BYTES",
        "CODECKS_HTTP_LOG",
        "CODECKS_HTTP_LOG_SAMPLE_RATE",
        "CODECKS_MCP_RESPONSE_MODE",
        "CODECKS_CACHE_TTL_SECONDS",
        "CODECKS_AGENT",
        "GDD_GOOGLE_DOC_URL",
        "GOOGLE_CLIENT_ID",
        "GOOGLE_CLIENT_SECRET",
    ):
        if key not in env and key in os.environ:
            env[key] = os.environ[key]
    return env


def save_env_value(key, value):
    """Update or add a key in the .env file (atomic write-then-rename).

    Line breaks in *value* become spaces: the file holds one ``KEY=value`` per
    line, so a multi-line value would otherwise be read back as extra settings.
    """
    value = " ".join(str(value).splitlines())
    lines = []
    found = False
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH) as f:
            lines = f.readlines()
    for i, line in enumerate(lines):
        if line.strip().startswith(f"{key}="):
            # No break: load_env() keeps the last duplicate, so update them all.
            lines[i] = f"{key}={value}\n"
            found = True
    if not found:
        if lines and not lines[-1].endswith("\n"):
            lines[-1] += "\n"
        lines.append(f"{key}={value}\n")
    # Write to temp file then rename for crash-safety.
    env_dir = os.path.dirname(ENV_PATH) or "."
    fd, tmp_path = tempfile.mkstemp(dir=env_dir, prefix=".env_tmp_")
    try:
        with os.fdopen(fd, "w") as f:
            f.writelines(lines)
        # Atomic rename (overwrites on POSIX; Windows needs remove first).
        try:
            os.replace(tmp_path, ENV_PATH)
        except OSError:
            # Fallback for very old Windows versions without os.replace().
            if os.path.exists(ENV_PATH):
                os.remove(ENV_PATH)
            os.rename(tmp_path, ENV_PATH)
    except Exception:
        # Clean up temp file on any failure.
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise
    # Restrict to owner-only on Unix/Mac. No-op on Windows.
    try:
        os.chmod(ENV_PATH, 0o600)
    except (OSError, NotImplementedError):
        pass


def add_name_mapping(existing: str, item_id: str, name: str) -> str:
    """Append ``item_id=name`` to a comma-separated .env mapping value.

    A comma separates entries, so commas in *name* become spaces: otherwise one
    name would be read back as several entries.
    """
    entry = f"{item_id}={' '.join(name.replace(',', ' ').split())}"
    return f"{existing},{entry}" if existing else entry


def _env_bool(key: str, default: bool = False) -> bool:
    """Parse common boolean env formats."""
    raw = env.get(key)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(key: str, default: int) -> int:
    """Parse integer env values with fallback."""
    raw = env.get(key)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(key: str, default: float) -> float:
    """Parse float env values with fallback."""
    raw = env.get(key)
    if raw is None or raw == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

VERSION = "0.6.0"
CONTRACT_SCHEMA_VERSION = "1.0"

# The cardstatus enum. "blocked" and "in_review" are NOT members: Codecks
# derives those UI states from open conversations, so they are rejected both
# as writes (HTTP 400) and as query filters (invalid enum value cardstatus).
# Verified against a live account 2026-11-10.
VALID_STATUSES = {"not_started", "started", "done"}
VALID_PRIORITIES = {"a", "b", "c", "null"}
PRI_LABELS = {"a": "high", "b": "med", "c": "low"}
VALID_SORT_FIELDS = {"status", "priority", "effort", "deck", "title", "owner", "updated", "created"}
VALID_CARD_TYPES = {"hero", "doc"}

BASE_URL = "https://api.codecks.io"

# ---------------------------------------------------------------------------
# Module-level state (loaded from .env)
# ---------------------------------------------------------------------------

env = load_env()

SESSION_TOKEN = env.get("CODECKS_TOKEN", "")
ACCOUNT = env.get("CODECKS_ACCOUNT", "")
USER_ID = env.get("CODECKS_USER_ID", "")
DEFAULT_DECK = env.get("CODECKS_DEFAULT_DECK", "")
HTTP_TIMEOUT_SECONDS = _env_int("CODECKS_HTTP_TIMEOUT_SECONDS", 30)
HTTP_MAX_RETRIES = _env_int("CODECKS_HTTP_MAX_RETRIES", 2)
HTTP_RETRY_BASE_SECONDS = _env_float("CODECKS_HTTP_RETRY_BASE_SECONDS", 1.0)
HTTP_MAX_RESPONSE_BYTES = _env_int("CODECKS_HTTP_MAX_RESPONSE_BYTES", 5_000_000)
HTTP_LOG_ENABLED = _env_bool("CODECKS_HTTP_LOG", False)
HTTP_LOG_SAMPLE_RATE = min(1.0, max(0.0, _env_float("CODECKS_HTTP_LOG_SAMPLE_RATE", 1.0)))
MCP_RESPONSE_MODE = env.get("CODECKS_MCP_RESPONSE_MODE", "legacy").strip().lower()
if MCP_RESPONSE_MODE not in {"legacy", "envelope"}:
    MCP_RESPONSE_MODE = "legacy"

# ---------------------------------------------------------------------------
# Cache file path (project snapshot for fast agent startup)
# ---------------------------------------------------------------------------

CACHE_FILE = ".pm_cache.json"
CACHE_PATH = os.path.join(_PROJECT_ROOT, CACHE_FILE)
CACHE_TTL_SECONDS = _env_int("CODECKS_CACHE_TTL_SECONDS", 60)

STORE_DB_FILE = ".pm_store.db"
STORE_DB_PATH = os.path.join(_PROJECT_ROOT, STORE_DB_FILE)

# ---------------------------------------------------------------------------
# GDD-related paths and Google OAuth constants
# ---------------------------------------------------------------------------

GDD_DOC_URL = env.get("GDD_GOOGLE_DOC_URL", "")
GDD_CACHE_PATH = os.path.join(_PROJECT_ROOT, ".gdd_cache.md")

GOOGLE_CLIENT_ID = env.get("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = env.get("GOOGLE_CLIENT_SECRET", "")
GDD_TOKENS_PATH = os.path.join(_PROJECT_ROOT, ".gdd_tokens.json")
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GOOGLE_SCOPE = "https://www.googleapis.com/auth/drive.readonly"

# ---------------------------------------------------------------------------
# Runtime cache (populated lazily by query helpers)
# ---------------------------------------------------------------------------

_cache: dict[str, object] = {}
RUNTIME_STRICT = False
RUNTIME_DRY_RUN = False
RUNTIME_QUIET = False
RUNTIME_VERBOSE = False
RUNTIME_AGENT_MODE = False

# ---------------------------------------------------------------------------
# Re-export exceptions for backward compatibility
# ---------------------------------------------------------------------------

from codecks_cli.exceptions import CliError, SetupError  # noqa: E402, F401

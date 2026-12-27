from __future__ import annotations

from urllib.parse import urlparse, urlunparse

from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_postgres_url(url: str) -> str:
    """Normalize PostgreSQL URLs to use SQLAlchemy's psycopg (v3) driver while preserving SSL params."""
    stripped = url.strip()
    if stripped.startswith("postgres://"):
        stripped = "postgresql+psycopg://" + stripped[len("postgres://") :]
    elif stripped.startswith("postgresql://"):
        stripped = "postgresql+psycopg://" + stripped[len("postgresql://") :]
    elif stripped.startswith("postgresql+psycopg2://"):
        stripped = "postgresql+psycopg://" + stripped[len("postgresql+psycopg2://") :]
    return stripped


def canonical_db_identity(url: str) -> tuple[str, int, str]:
    """Return (canonical_host, port, dbname) normalizing Neon pooled and direct hostnames."""
    parsed = urlparse(normalize_postgres_url(url))
    host = (parsed.hostname or "").lower()
    # Normalize Neon pooled endpoint hostnames (e.g. ep-foo-pooler.region.neon.tech -> ep-foo.region.neon.tech)
    host = host.replace("-pooler.", ".")
    port = parsed.port or 5432
    dbname = (parsed.path or "").lstrip("/").lower()
    return (host, port, dbname)


def ensure_distinct_test_database(prod_url: str, test_url: str) -> None:
    """Fail fast if TEST_DATABASE_URL points to the same database/branch as DATABASE_URL."""
    if not test_url or not test_url.strip():
        raise RuntimeError("TEST_DATABASE_URL must be configured to run tests.")
    if not prod_url or not prod_url.strip():
        return
    if canonical_db_identity(prod_url) == canonical_db_identity(test_url):
        raise RuntimeError(
            "Refusing to run tests: TEST_DATABASE_URL resolves to the same database endpoint "
            "as DATABASE_URL (after normalizing pooled vs direct hostnames)."
        )


def redact_database_url(url: str) -> str:
    """Return URL with credentials redacted (safe for logs/diagnostics)."""
    parsed = urlparse(url)
    host = parsed.hostname or ""
    port = f":{parsed.port}" if parsed.port else ""
    return urlunparse((parsed.scheme, f"***@{host}{port}", parsed.path, "", "", ""))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = "development"
    database_url: str
    test_database_url: str | None = None

    jwt_secret: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    confirmation_ttl_seconds: int = 300
    high_value_threshold_rupees: int = 2000

    lifecycle_placed_seconds: int = 15
    lifecycle_accepted_seconds: int = 45
    lifecycle_preparing_seconds: int = 90
    lifecycle_out_for_delivery_seconds: int = 150

    mcp_issuer_url: str = "http://127.0.0.1:8000"
    mcp_allowed_hosts: str = "127.0.0.1:*,localhost:*,[::1]:*"
    mcp_allowed_origins: str = "http://127.0.0.1:*,http://localhost:*,http://[::1]:*"
    frontend_origins: str = "http://127.0.0.1:5173,http://localhost:5173"
    order_stream_poll_seconds: float = 1.5

    @property
    def frontend_origins_list(self) -> list[str]:
        return [item.strip() for item in self.frontend_origins.split(",") if item.strip()]

    # Gemini API & Genie Agent (Phase 5)
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.1-flash-lite"
    gemini_fallback_model: str = "gemini-3.5-flash"
    gemini_timeout_seconds: float = 25.0
    gemini_max_retries: int = 2

    genie_mcp_url: str = "http://127.0.0.1:8000/mcp"
    genie_max_model_calls_per_turn: int = 6
    genie_max_tool_calls_per_turn: int = 12
    genie_turn_deadline_seconds: float = 60.0
    genie_max_history_messages: int = 20

    # Rate limiting & proxy trust (single-instance bounded in-memory)
    rate_limit_enabled: bool = True
    rate_limit_eval_token_per_min: int = 30
    rate_limit_signup_per_min: int = 10
    rate_limit_login_per_min: int = 20
    rate_limit_genie_per_min: int = 15
    rate_limit_genie_max_concurrent: int = 2
    rate_limit_max_keys: int = 10000
    trust_proxy_headers: bool = False

    @property
    def mcp_allowed_hosts_list(self) -> list[str]:
        return [item.strip() for item in self.mcp_allowed_hosts.split(",") if item.strip()]

    @property
    def mcp_allowed_origins_list(self) -> list[str]:
        return [item.strip() for item in self.mcp_allowed_origins.split(",") if item.strip()]

    @property
    def sqlalchemy_database_url(self) -> str:
        return normalize_postgres_url(self.database_url)

    @property
    def sqlalchemy_test_database_url(self) -> str | None:
        if not self.test_database_url:
            return None
        return normalize_postgres_url(self.test_database_url)

    def validate_production_settings(self) -> list[str]:
        """Validate security-critical settings when APP_ENV=production.

        Raises RuntimeError on missing/weak required secrets, DB URL, CORS, or MCP config;
        returns non-fatal warnings for legitimate same-container loopback MCP communication.
        """
        warnings: list[str] = []
        if self.app_env.strip().lower() != "production":
            return warnings

        secret = (self.jwt_secret or "").strip()
        if len(secret) < 32 or "CHANGE_ME" in secret.upper():
            raise RuntimeError(
                "Production startup blocked: JWT_SECRET must be at least 32 characters "
                "and must not be a placeholder."
            )

        db_url = (self.database_url or "").strip()
        if not db_url or "USER:PASSWORD@HOST" in db_url or "CHANGE_ME" in db_url.upper():
            raise RuntimeError(
                "Production startup blocked: DATABASE_URL is missing or uses a placeholder."
            )

        if not self.gemini_api_key or "CHANGE_ME" in self.gemini_api_key.upper():
            raise RuntimeError(
                "Production startup blocked: GEMINI_API_KEY is missing or uses a placeholder."
            )

        def _all_local(items: list[str]) -> bool:
            return not items or all("127.0.0.1" in x or "localhost" in x or "[::1]" in x for x in items)

        if _all_local(self.frontend_origins_list):
            raise RuntimeError(
                "Production startup blocked: FRONTEND_ORIGINS must include your deployed frontend origin."
            )
        if _all_local(self.mcp_allowed_hosts_list):
            raise RuntimeError(
                "Production startup blocked: MCP_ALLOWED_HOSTS must include your deployed backend host."
            )
        if _all_local(self.mcp_allowed_origins_list):
            raise RuntimeError(
                "Production startup blocked: MCP_ALLOWED_ORIGINS must include your deployed frontend/backend origins."
            )

        mcp_url = (self.genie_mcp_url or "").strip()
        if not mcp_url or not mcp_url.rstrip("/").endswith("/mcp"):
            raise RuntimeError(
                "Production startup blocked: GENIE_MCP_URL must be configured and end with /mcp."
            )
        if "127.0.0.1" in mcp_url or "localhost" in mcp_url:
            warnings.append(
                "GENIE_MCP_URL uses loopback (valid only for same-container internal MCP communication; "
                "ensure 127.0.0.1:* remains in MCP_ALLOWED_HOSTS)."
            )
        return warnings


settings = Settings()

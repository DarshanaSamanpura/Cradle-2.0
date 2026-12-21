"""Runtime settings — single source of truth for backend configuration.

Loaded from ``backend/.env`` via pydantic-settings. Every other module reads
from a ``Settings`` instance rather than os.environ directly so tests can
construct deterministic settings objects.

DERIVED FROM AGENT.md §7 (Architecture) and §1 (languages).
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


#: The JWT secret .env.example ships. Refused outside APP_ENV=LOCAL in per-user mode.
DEFAULT_JWT_SECRET = "change-me-in-production"  # nosec B105 - the placeholder to refuse


class Settings(BaseSettings):
    """Backend runtime config. ``.env`` overrides defaults."""

    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE) if _ENV_FILE.exists() else None,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Agent identity
    agent_name: str = "Acorn"
    agent_hostname: str = "behaviol.misc.acorn"
    agent_languages: str = "en"  # comma-separated; parsed via .languages property

    # Architecture (set by `make init`)
    fabric_strategy: Literal["single", "per-user"] = "single"

    # Deployment environment — used to namespace fabric names so DEV/QA/PROD
    # deployments sharing the same HippoDb server don't collide.
    # Accepted values: LOCAL | DEV | QA | PROD (case-insensitive, stored upper).
    app_env: str = "LOCAL"

    # Optional explicit fabric name prefix. When set, overrides the automatic
    # "{APP_ENV}_{AGENT_NAME}" prefix. Must not contain spaces.
    # e.g. FABRIC_NAME=myproject → fabrics become "myproject_shared" / "myproject_user_<id>"
    fabric_name: str = ""

    @field_validator("app_env")
    @classmethod
    def _valid_app_env(cls, v: str) -> str:
        v = v.strip().upper()
        allowed = {"LOCAL", "DEV", "QA", "PROD"}
        if v not in allowed:
            raise ValueError(f"APP_ENV must be one of {sorted(allowed)}, got {v!r}")
        return v

    @field_validator("fabric_name")
    @classmethod
    def _no_spaces_in_fabric_name(cls, v: str) -> str:
        if " " in v:
            raise ValueError("FABRIC_NAME must not contain spaces")
        return v

    # HippoDb engine
    hippodb_url: str = "http://localhost:7700"
    hippodb_api_key: str = ""
    embedding_url: str = "http://localhost:8081"

    # App DB (users / sessions) — PostgreSQL from Cradle v2.0.0 onward.
    #
    # Empty by default, deliberately: only per-user mode opens a connection, and
    # a plausible-looking default like postgresql://...@localhost/cradle would
    # silently point a fresh agent at whatever database already answers on 5432.
    # Unset means "fail at startup naming the variable", which is the only safe
    # behaviour for a connection string. backend/.env.example carries a real
    # example, and `make init` asks for it.
    app_db_url: str = ""

    # Event bus + audit — see docs/reference/AUTHORIZATION.md §7.
    # "memory" is single-process; "redis" needs REDIS_URL. Empty by default for
    # the same reason as APP_DB_URL: unset fails at startup, naming the variable.
    event_bus: Literal["memory", "redis"] = "memory"
    redis_url: str = ""
    # Connections per backend process. Size it as: concurrent requests you expect
    # + SEAT_WORKERS + 2 (job runner, audit sink). Models never hold one (#47).
    app_db_pool_size: int = Field(default=10, ge=2)
    event_bus_maxlen: int = Field(default=10_000, ge=1)
    audit_sink: Literal["postgres", "none"] = "postgres"

    # In-memory permission cache, per process, invalidated by database triggers
    # through LISTEN/NOTIFY — see docs/decisions/CRADLE-DECISIONS.md #5. Principals held
    # per process; 0 turns caching off and resolves every call from the database.
    authz_cache_size: int = Field(default=10_000, ge=0)

    # The job runner (agent/jobs.py): inbox deadline escalation, and later the
    # seats' sweeps. Seconds between ticks, per process; 0 turns it off.
    jobs_interval_seconds: int = Field(default=60, ge=0)

    # The seat runtime (agent/seats/runtime.py): worker threads running agents
    # per process, the wake-up queue's size, how long a claim's lease lasts, and
    # how often each process re-reads the declared subscriptions.
    seat_workers: int = Field(default=4, ge=0)
    seat_queue_size: int = Field(default=1000, ge=1)
    seat_claim_lease_minutes: int = Field(default=15, ge=1)
    seat_subscription_refresh_seconds: float = Field(default=5.0, ge=0)
    # Sweeps: how long after a run on a case the sweep leaves it alone, and how
    # many waiting cases it takes per seat per tick.
    seat_sweep_backoff_minutes: int = Field(default=60, ge=0)
    seat_sweep_batch: int = Field(default=100, ge=1)
    # A case whose sweep runs keep writing nothing is left alone twice as long
    # after each, up to this many hours (agent/seats/sweep.py, CRADLE-DECISIONS.md #91).
    seat_sweep_backoff_max_hours: int = Field(default=24, ge=1)
    # How many days every agent run's record is kept (agent/seats/runs.py,
    # CRADLE-DECISIONS.md #89).
    seat_runs_keep_days: int = Field(default=30, ge=1)
    # What an agent seat does at its compute (tokens) budget's cap: "stop" — no new
    # run or model round until the period turns or the cap is raised — or
    # "measure", counted only. A seat may override it (agent/authz/compute.py,
    # CRADLE-DECISIONS.md #90).
    compute_at_cap: Literal["stop", "measure"] = "stop"
    # The Screen Assistant (agent/seats/screen_assistant.py, CRADLE-DECISIONS.md #99):
    # one per company beneath its System Administrator, behind the Assistant panel.
    # False opens none and turns the panel away. Its calls a day, set when opened.
    screen_assistant: bool = True
    screen_assistant_calls_per_day: int = Field(default=2000, ge=1)
    # Buddies (agent/seats/buddies.py, CRADLE-DECISIONS.md #114): every person on the
    # chart gets a chat-only personal agent. False opens no more (those open stay).
    # Calls a day for a buddy on the chart and off it, unless an administrator sets
    # the company's, a group's or a person's.
    buddies: bool = True
    buddy_calls_per_day: int = Field(default=300, ge=0)
    buddy_outside_calls_per_day: int = Field(default=50, ge=0)
    # Where the documents a project's agent/knowledge.py names are read from
    # (agent/seats/documents.py, CRADLE-DECISIONS.md #103). Unset: the repository
    # holding backend/ — a container that copies only backend/ must set it.
    knowledge_root: Path | None = None
    # How many calls that write (and so raise events) one agent seat may make in a
    # minute — 0 for no limit — and in how many refused minutes within an hour
    # Cradle stops the seat (agent/authz/event_rate.py, CRADLE-DECISIONS.md #93).
    # Counted per process.
    agent_events_per_minute: int = Field(default=60, ge=0)
    agent_events_breaker: int = Field(default=3, ge=0)
    # Where the organization's day, week and month start (an IANA name, e.g.
    # Asia/Colombo): an agent's daily, weekly and monthly budgets count in it
    # (agent/authz/ledger.py, CRADLE-DECISIONS.md #71). One for the deployment.
    business_timezone: str = "UTC"
    # Scheduled work (services/org_schedules/): no recurrence more often than this,
    # at most this many live schedules per agent seat, and the time zone a schedule
    # is read in when it names none — empty: BUSINESS_TIMEZONE.
    schedule_min_interval_minutes: int = Field(default=15, ge=1)
    schedule_max_per_seat: int = Field(default=25, ge=1)
    schedule_default_timezone: str = ""

    @field_validator("business_timezone", "schedule_default_timezone")
    @classmethod
    def _real_time_zone(cls, v: str, info: ValidationInfo) -> str:
        v = v.strip()
        if not v and info.field_name == "schedule_default_timezone":
            return v  # empty: BUSINESS_TIMEZONE
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"{(info.field_name or '').upper()} must be an IANA time zone "
                             f"such as Asia/Colombo, got {v!r}") from None
        return v

    @property
    def schedule_timezone(self) -> str:
        """The time zone a schedule naming none is read in."""
        return self.schedule_default_timezone.strip() or self.business_timezone
    # Every agent may manage its own schedules in chat (toolkits/schedules.py).
    # False: agents no longer inherit it; a manager can still delegate it to one.
    agent_scheduling: bool = True

    # Audit retention (agent/events/retention.py): days an audit record is kept,
    # by when the action happened. 0 keeps everything — the period is each
    # project's decision from AGENT.md §10, never the template's.
    audit_retention_days: int = Field(default=0, ge=0)
    audit_retention_batch: int = Field(default=5000, ge=1)

    # Auth
    jwt_secret: str = Field(default=DEFAULT_JWT_SECRET)
    jwt_ttl_hours: int = 72
    bcrypt_rounds: int = 12

    # LLM — provider-agnostic (LiteLLM format, e.g. "anthropic/claude-opus-5-5")
    model: str = "anthropic/claude-opus-5-5"

    # Provider API keys — set whichever MODEL (or LLM_ROUTING_MODELS) references
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    xai_api_key: str = ""
    google_api_key: str = ""
    gemini_api_key: str = ""
    cohere_api_key: str = ""
    mistral_api_key: str = ""

    # Multi-model routing (optional — see docs/llm-routing.md)
    llm_routing_models: str = ""  # JSON: {"provider/model": "what it handles best"}
    llm_router_model: str = ""    # cheap model that picks the route each turn

    # Real token-by-token streaming (requires hippodb-agent-sdk>=1.2.4 —
    # see docs/protocols/SDK-LINKAGE.md "Streaming"). The reference chat
    # handler (agent/runtime/) passes it to BaseAgent and drains the
    # "text_delta" events while agent.chat() runs.
    enable_streaming: bool = False

    # Agent runtime (agent/runtime/, AGENT.md §7 → Models). An empty model
    # falls back to MODEL (and to routing, when configured).
    seat_model: str = ""
    setup_assistant_model: str = ""
    approval_classifier_model: str = ""
    # Turns document sections and questions into vectors for document search
    # (agent/runtime/embeddings.py). Empty: seats get their documents' contents
    # and read a section by name instead.
    embedding_model: str = ""
    # Timeouts around the SDK boundary (docs/protocols/SDK-LINKAGE.md): building a
    # session, one chat turn, one agent seat's run on an event, one LLM call.
    sdk_init_timeout_s: float = Field(default=45.0, gt=0)
    chat_turn_timeout_s: float = Field(default=120.0, gt=0)
    seat_run_timeout_s: float = Field(default=300.0, gt=0)
    llm_call_timeout_s: float = Field(default=90.0, gt=0)

    # Server
    host: str = "0.0.0.0"
    port: int = 8000

    @property
    def has_llm_config(self) -> bool:
        """True if at least one LLM provider API key is configured."""
        return bool(
            self.anthropic_api_key
            or self.openai_api_key
            or self.xai_api_key
            or self.google_api_key
            or self.gemini_api_key
            or self.cohere_api_key
            or self.mistral_api_key
        )

    @property
    def languages(self) -> tuple[str, ...]:
        """Parse comma-separated languages into a tuple."""
        return tuple(s.strip() for s in self.agent_languages.split(",") if s.strip())

    @property
    def is_per_user(self) -> bool:
        return self.fabric_strategy == "per-user"

    def deployment_problems(self) -> list[str]:
        """What makes these settings unsafe outside a developer's machine. Empty for
        APP_ENV=LOCAL and for single-fabric mode, which issues no tokens."""
        if self.app_env == "LOCAL" or not self.is_per_user:
            return []
        problems: list[str] = []
        if self.jwt_secret == DEFAULT_JWT_SECRET or len(self.jwt_secret) < 32:
            problems.append(
                "JWT_SECRET is the shipped placeholder or shorter than 32 characters — anyone "
                "could sign a token. Set a random one: python -c \"import secrets; "
                "print(secrets.token_hex(32))\"")
        return problems


_cached: Settings | None = None


def get_settings() -> Settings:
    """Module-level cached Settings — used by FastAPI deps. Tests construct
    their own Settings instances and bypass the cache.
    """
    global _cached
    if _cached is None:
        _cached = Settings()
    return _cached


def reset_settings_cache() -> None:
    """Clear the module-level cache. Used by tests after monkeypatching env."""
    global _cached
    _cached = None

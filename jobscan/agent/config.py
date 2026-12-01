"""Configuration for the agentic control plane.

The scanner and the application queue stay deterministic.  This module only
describes *how* bounded agent workers are allowed to run: which database they
own, how many may run at once, what a single task may cost, and whether the
apply side is allowed to do more than prepare a reviewable plan.

All defaults are fail-closed.  In particular ``apply.submit`` is false and
``apply.enabled`` is false unless the operator opts in explicitly.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "config" / "agent.json"
DEFAULT_DB = ROOT / "data" / "agent.sqlite3"
DEFAULT_SCAN_DB = ROOT / "data" / "jobscan.sqlite3"
DEFAULT_APPLY_DB = ROOT / "data" / "applications.sqlite3"

VALID_MODES = {"shadow", "review", "auto"}
VALID_RUNNERS = {"opencode", "pi-durable"}


class ConfigError(ValueError):
    """Raised when agent configuration is structurally invalid."""


def _path(value: Any, default: Path) -> Path:
    text = str(value or "").strip()
    if not text:
        return default
    path = Path(text).expanduser()
    if not path.is_absolute():
        path = ROOT / path
    return path


def _bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _int(value: Any, default: int, *, minimum: int = 0) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, parsed)


def _float(value: Any, default: float, *, minimum: float = 0.0) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, parsed)


def _strings(value: Any, default: tuple[str, ...]) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        return default
    items = tuple(str(item).strip() for item in value if str(item).strip())
    return items or default


@dataclass(frozen=True)
class SearchSettings:
    enabled: bool = True
    titles: tuple[str, ...] = field(default_factory=lambda: (
        "software engineer", "machine learning engineer", "data engineer",
        "data scientist", "embedded engineer", "graduate engineer",
    ))
    channels: tuple[str, ...] = ("ddgs",)
    query: str = ""
    max_leads: int = 12
    max_proposals: int = 6
    max_searches: int = 6
    max_age_days: int = 14


@dataclass(frozen=True)
class ApplySettings:
    enabled: bool = False
    mode: str = "review"
    submit: bool = False
    max_per_day: int = 3
    require_receipt: bool = True
    predump: bool = True
    tailor_resume: bool = True
    infer_vague_questions: bool = True
    max_steps: int = 8
    allow_verify_code: bool = True
    allow_account_creation: bool = False
    auto_submit_portals: tuple[str, ...] = ()


@dataclass(frozen=True)
class ResumeBuilderSettings:
    enabled: bool = True
    bank_path: Path = ROOT / "config" / "resume_bank.json"
    output_dir: Path = ROOT / "data" / "resumes"
    pdflatex_bin: str = "pdflatex"


@dataclass(frozen=True)
class DurableSettings:
    """Where and how the pi-durable worker runs one model turn.

    No secret ever lives here: the provider reads its API key from the
    environment (opencode-go reads ``OPENCODE_API_KEY``), and only the env
    var's *name* would ever be configured.
    """

    db_path: Path = ROOT / "data" / "agent-durable.sqlite3"
    package_dir: Path = ROOT / "jobscan" / "agent" / "durable"
    node_bin: str = "node"
    provider: str = ""
    model: str = ""
    tool_timeout_seconds: int = 150
    browse_cli: Path = Path("/home/kavin/browse/cli/dist/cli.mjs")
    browse_enabled: bool = True
    browse_execute_timeout_seconds: int = 120


@dataclass(frozen=True)
class AgentConfig:
    enabled: bool = True
    db_path: Path = DEFAULT_DB
    scan_db: Path = DEFAULT_SCAN_DB
    apply_db: Path = DEFAULT_APPLY_DB
    companies: Path = ROOT / "config" / "companies.json"
    reports_dir: Path = ROOT / "reports"
    apply_config: Path = ROOT / "config" / "apply.json"
    profile: Path = ROOT / "application_config.json"
    policy: Path = ROOT / "application_policy.json"
    opencode_bin: str = "opencode"
    model: str = ""
    search_agent: str = "jobscan-search"
    apply_agent: str = "jobscan-apply"
    timeout_seconds: int = 900
    max_concurrent: int = 2
    max_tasks_per_tick: int = 2
    max_attempts: int = 3
    lease_seconds: int = 1200
    heartbeat_seconds: int = 30
    daily_task_limit: int = 24
    daily_cost_limit: float = 5.0
    standalone: bool = False
    dry_run: bool = False
    retry_backoff_seconds: int = 120
    max_prompt_chars: int = 60_000
    extra_args: tuple[str, ...] = ()
    search: SearchSettings = field(default_factory=SearchSettings)
    apply: ApplySettings = field(default_factory=ApplySettings)
    resume_builder: ResumeBuilderSettings = field(default_factory=ResumeBuilderSettings)
    runner: str = "opencode"
    durable: DurableSettings = field(default_factory=DurableSettings)

    def public(self) -> dict[str, Any]:
        """A serialisable view that is safe to print."""
        return {
            "enabled": self.enabled,
            "db_path": str(self.db_path),
            "scan_db": str(self.scan_db),
            "apply_db": str(self.apply_db),
            "opencode_bin": self.opencode_bin,
            "model": self.model or "(default)",
            "search_agent": self.search_agent,
            "apply_agent": self.apply_agent,
            "timeout_seconds": self.timeout_seconds,
            "max_concurrent": self.max_concurrent,
            "max_tasks_per_tick": self.max_tasks_per_tick,
            "max_attempts": self.max_attempts,
            "lease_seconds": self.lease_seconds,
            "daily_task_limit": self.daily_task_limit,
            "daily_cost_limit": self.daily_cost_limit,
            "dry_run": self.dry_run,
            "runner": self.runner,
            "durable": {
                "db_path": str(self.durable.db_path),
                "package_dir": str(self.durable.package_dir),
                "provider": self.durable.provider or "(unset)",
                "model": self.durable.model or "(unset)",
                "browse_enabled": self.durable.browse_enabled,
            },
            "search": {
                "enabled": self.search.enabled,
                "max_leads": self.search.max_leads,
                "max_proposals": self.search.max_proposals,
                "max_searches": self.search.max_searches,
                "channels": list(self.search.channels),
            },
            "apply": {
                "enabled": self.apply.enabled,
                "mode": self.apply.mode,
                "submit": self.apply.submit,
                "max_per_day": self.apply.max_per_day,
                "tailor_resume": self.apply.tailor_resume,
                "infer_vague_questions": self.apply.infer_vague_questions,
                "max_steps": self.apply.max_steps,
                "allow_verify_code": self.apply.allow_verify_code,
                "allow_account_creation": self.apply.allow_account_creation,
                "auto_submit_portals": list(self.apply.auto_submit_portals),
            },
            "resume_builder": {
                "enabled": self.resume_builder.enabled,
                "bank_path": str(self.resume_builder.bank_path),
                "output_dir": str(self.resume_builder.output_dir),
            },
        }

    def with_overrides(self, **kwargs: Any) -> AgentConfig:
        return replace(self, **kwargs)


def _section(payload: dict[str, Any], name: str) -> dict[str, Any]:
    value = payload.get(name)
    return value if isinstance(value, dict) else {}


def load_config(path: str | Path | None = None) -> AgentConfig:
    """Load ``config/agent.json`` with environment overrides.

    A missing or malformed file is a hard error for non-default paths and a
    defaults fallback for the default path, so a fresh checkout still boots.
    """
    selected = path or os.environ.get("JOBSCAN_AGENT_CONFIG") or ""
    target = Path(selected).expanduser() if selected else DEFAULT_CONFIG
    if selected and not target.is_absolute():
        target = (ROOT / target).resolve()
    payload: dict[str, Any] = {}
    if target.is_file():
        try:
            loaded = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise ConfigError(f"agent config is unreadable: {error}") from error
        if not isinstance(loaded, dict):
            raise ConfigError("agent config must be a JSON object")
        payload = loaded
    elif path and Path(path).expanduser() != DEFAULT_CONFIG:
        raise ConfigError(f"agent config not found: {target}")

    search_raw = _section(payload, "search")
    apply_raw = _section(payload, "apply")
    resume_raw = _section(payload, "resume_builder")
    opencode_raw = _section(payload, "opencode")
    budgets_raw = _section(payload, "budgets")
    durable_raw = _section(payload, "durable")

    search = SearchSettings(
        enabled=_bool(search_raw.get("enabled"), True),
        titles=_strings(search_raw.get("titles"), SearchSettings().titles),
        channels=_strings(search_raw.get("channels"), SearchSettings().channels),
        query=str(search_raw.get("query") or ""),
        max_leads=_int(search_raw.get("max_leads"), 12, minimum=1),
        max_proposals=_int(search_raw.get("max_proposals"), 6, minimum=1),
        max_searches=_int(search_raw.get("max_searches"), 6, minimum=1),
        max_age_days=_int(search_raw.get("max_age_days"), 14, minimum=1),
    )

    mode = str(apply_raw.get("mode") or "review").strip().lower()
    if mode not in VALID_MODES:
        raise ConfigError(f"apply.mode must be one of {sorted(VALID_MODES)}")
    submit = _bool(apply_raw.get("submit"), False)
    if submit and mode != "auto":
        raise ConfigError("apply.submit requires apply.mode='auto'")

    runner = str(payload.get("runner") or "opencode").strip().lower()
    if runner not in VALID_RUNNERS:
        raise ConfigError(f"runner must be one of {sorted(VALID_RUNNERS)}")

    apply_settings = ApplySettings(
        enabled=_bool(apply_raw.get("enabled"), False),
        mode=mode,
        submit=submit,
        max_per_day=_int(apply_raw.get("max_per_day"), 3, minimum=1),
        require_receipt=_bool(apply_raw.get("require_receipt"), True),
        predump=_bool(apply_raw.get("predump"), True),
        tailor_resume=_bool(apply_raw.get("tailor_resume"), True),
        infer_vague_questions=_bool(apply_raw.get("infer_vague_questions"), True),
        max_steps=_int(apply_raw.get("max_steps"), 8, minimum=1),
        allow_verify_code=_bool(apply_raw.get("allow_verify_code"), True),
        allow_account_creation=_bool(apply_raw.get("allow_account_creation"), False),
        auto_submit_portals=_strings(apply_raw.get("auto_submit_portals"), ()),
    )

    resume_settings = ResumeBuilderSettings(
        enabled=_bool(resume_raw.get("enabled"), True),
        bank_path=_path(resume_raw.get("bank_path"), ResumeBuilderSettings().bank_path),
        output_dir=_path(resume_raw.get("output_dir"), ResumeBuilderSettings().output_dir),
        pdflatex_bin=str(resume_raw.get("pdflatex_bin") or "pdflatex"),
    )

    durable_settings = DurableSettings(
        db_path=_path(durable_raw.get("db_path"), DurableSettings().db_path),
        package_dir=_path(durable_raw.get("package_dir"), DurableSettings().package_dir),
        node_bin=str(durable_raw.get("node_bin") or "node"),
        provider=str(durable_raw.get("provider") or "").strip(),
        model=str(durable_raw.get("model") or "").strip(),
        tool_timeout_seconds=_int(durable_raw.get("tool_timeout_seconds"), 150, minimum=10),
        browse_cli=_path(durable_raw.get("browse_cli"), DurableSettings().browse_cli),
        browse_enabled=_bool(durable_raw.get("browse_enabled"), True),
        browse_execute_timeout_seconds=_int(
            durable_raw.get("browse_execute_timeout_seconds"), 120, minimum=10
        ),
    )

    config = AgentConfig(
        enabled=_bool(payload.get("enabled"), True),
        db_path=_path(payload.get("db_path"), DEFAULT_DB),
        scan_db=_path(payload.get("scan_db"), DEFAULT_SCAN_DB),
        apply_db=_path(payload.get("apply_db"), DEFAULT_APPLY_DB),
        companies=_path(payload.get("companies"), ROOT / "config" / "companies.json"),
        reports_dir=_path(payload.get("reports_dir"), ROOT / "reports"),
        apply_config=_path(payload.get("apply_config"), ROOT / "config" / "apply.json"),
        profile=_path(payload.get("profile"), ROOT / "application_config.json"),
        policy=_path(payload.get("policy"), ROOT / "application_policy.json"),
        opencode_bin=str(opencode_raw.get("bin") or "opencode"),
        model=str(opencode_raw.get("model") or ""),
        search_agent=str(opencode_raw.get("search_agent") or "jobscan-search"),
        apply_agent=str(opencode_raw.get("apply_agent") or "jobscan-apply"),
        timeout_seconds=_int(opencode_raw.get("timeout_seconds"), 900, minimum=30),
        max_concurrent=_int(budgets_raw.get("max_concurrent"), 2, minimum=1),
        max_tasks_per_tick=_int(budgets_raw.get("max_tasks_per_tick"), 2, minimum=1),
        max_attempts=_int(budgets_raw.get("max_attempts"), 3, minimum=1),
        lease_seconds=_int(budgets_raw.get("lease_seconds"), 1200, minimum=60),
        heartbeat_seconds=_int(budgets_raw.get("heartbeat_seconds"), 30, minimum=5),
        daily_task_limit=_int(budgets_raw.get("daily_task_limit"), 24, minimum=1),
        daily_cost_limit=_float(budgets_raw.get("daily_cost_limit"), 5.0),
        standalone=_bool(opencode_raw.get("standalone"), False),
        dry_run=_bool(opencode_raw.get("dry_run"), False),
        retry_backoff_seconds=_int(budgets_raw.get("retry_backoff_seconds"), 120, minimum=10),
        max_prompt_chars=_int(opencode_raw.get("max_prompt_chars"), 60_000, minimum=2_000),
        extra_args=_strings(opencode_raw.get("extra_args"), ()),
        search=search,
        apply=apply_settings,
        resume_builder=resume_settings,
        runner=runner,
        durable=durable_settings,
    )

    # Environment variables are for one-off operations and cron wrappers; the
    # file remains the authoritative policy surface.
    overrides: dict[str, Any] = {}
    if os.environ.get("JOBSCAN_AGENT_DB"):
        overrides["db_path"] = _path(os.environ["JOBSCAN_AGENT_DB"], config.db_path)
    if os.environ.get("JOBSCAN_AGENT_DISABLED"):
        overrides["enabled"] = not _bool(os.environ["JOBSCAN_AGENT_DISABLED"], False)
    if os.environ.get("JOBSCAN_OPENCODE_BIN"):
        overrides["opencode_bin"] = os.environ["JOBSCAN_OPENCODE_BIN"]
    if os.environ.get("JOBSCAN_AGENT_MODEL"):
        overrides["model"] = os.environ["JOBSCAN_AGENT_MODEL"]
    if os.environ.get("JOBSCAN_AGENT_DRY_RUN"):
        overrides["dry_run"] = _bool(os.environ["JOBSCAN_AGENT_DRY_RUN"], config.dry_run)
    if os.environ.get("JOBSCAN_AGENT_TIMEOUT"):
        overrides["timeout_seconds"] = _int(
            os.environ["JOBSCAN_AGENT_TIMEOUT"], config.timeout_seconds, minimum=30
        )
    if overrides:
        config = replace(config, **overrides)

    if config.max_tasks_per_tick > config.max_concurrent:
        config = replace(config, max_tasks_per_tick=config.max_concurrent)
    # Fail closed at load time, not mid-task: an unconfigured durable runner
    # must never be discovered by a worker that already holds a lease.
    if config.runner == "pi-durable" and not (
        config.durable.provider and config.durable.model
    ):
        raise ConfigError(
            "runner=pi-durable requires durable.provider and durable.model in config/agent.json"
        )
    if config.apply.submit:
        policy = _load_policy(config.policy)
        if not policy.get("full_auto_submit"):
            raise ConfigError(
                "apply.submit is enabled but application_policy.json full_auto_submit is false"
            )
    return config


def _load_policy(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def apply_env_file(path: str | Path | None = None) -> list[str]:
    """Load ``KEY=VALUE`` lines from the repo's ``.env`` into ``os.environ``.

    Only keys that are not already set are applied: a real environment always
    wins over the file.  Returns the names of the applied keys only - values
    never enter logs, results, or return values.  Secrets stay in the
    environment; the file is a convenience for shells and cron wrappers that
    do not export variables.
    """
    target = Path(path or (ROOT / ".env")).expanduser()
    if not target.is_file():
        return []
    try:
        lines = target.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    applied: list[str] = []
    for line in lines:
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        key, _, raw = text.partition("=")
        key = key.strip()
        value = raw.strip().strip('"').strip("'")
        if not key or key in os.environ:
            continue
        os.environ[key] = value
        applied.append(key)
    return applied

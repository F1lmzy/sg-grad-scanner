from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ADAPTER_NAMES = {
    "greenhouse", "lever", "workable", "smartrecruiters", "workday",
    "successfactors", "phenom", "eightfold", "oracle", "icims", "ashby",
    "breezy", "jobvite", "personio", "recruitee", "teamtailor", "bamboohr",
    "jazzhr", "workatsea", "bytedance", "custom_html",
}


@dataclass(frozen=True)
class SourceSpec:
    company: str
    adapter: str
    board: str
    enabled: bool = True
    required: bool = True
    careers_url: str = ""
    tier: str = "warm"
    poll_interval_minutes: int = 120
    params: dict[str, Any] = field(default_factory=dict, hash=False)
    notes: str = ""

    @property
    def key(self) -> tuple[str, str]:
        return self.adapter, self.board

    def param(self, name: str, default: Any = None) -> Any:
        return self.params.get(name, default)


class ConfigError(ValueError):
    pass


def _as_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def load_config(path: str | Path) -> list[SourceSpec]:
    path = Path(path)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"config not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigError(f"config is not valid JSON: {path}: {exc}") from exc

    rows = payload.get("sources") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise ConfigError("config must contain a 'sources' list")

    specs: list[SourceSpec] = []
    errors: list[str] = []
    seen: dict[tuple[str, str], str] = {}
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            errors.append(f"source[{index}] is not an object")
            continue
        company = str(row.get("company") or "").strip()
        adapter = str(row.get("adapter") or "").strip().lower()
        board = str(row.get("board") or "").strip()
        enabled = _as_bool(row.get("enabled"), True)
        required = _as_bool(row.get("required"), True)
        if not company:
            errors.append(f"source[{index}] has no company")
        if adapter not in ADAPTER_NAMES:
            errors.append(f"source[{index}] unknown adapter: {adapter!r}")
        if enabled and not board:
            errors.append(f"source[{index}] ({company}) is enabled but has no board")
        if not enabled and not str(row.get("notes") or row.get("disabled_reason") or "").strip():
            errors.append(f"source[{index}] ({company}) is disabled without a reason")
        params = row.get("params") or {}
        if not isinstance(params, dict):
            errors.append(f"source[{index}] params must be an object")
            params = {}
        tier = str(row.get("tier") or "warm").strip().lower()
        if tier not in {"hot", "warm", "cold"}:
            errors.append(f"source[{index}] ({company}) invalid tier: {tier!r}")
            tier = "warm"
        default_interval = {"hot": 10, "warm": 120, "cold": 1440}.get(tier, 120)
        try:
            poll_interval = max(1, int(row.get("poll_interval_minutes") or default_interval))
        except (TypeError, ValueError):
            errors.append(f"source[{index}] ({company}) invalid poll_interval_minutes")
            poll_interval = default_interval
        spec = SourceSpec(
            company=company,
            adapter=adapter,
            board=board,
            enabled=enabled,
            required=required,
            careers_url=str(row.get("careers_url") or ""),
            tier=tier,
            poll_interval_minutes=poll_interval,
            params=params,
            notes=str(row.get("notes") or row.get("disabled_reason") or ""),
        )
        if enabled:
            marker = (adapter, board)
            if marker in seen:
                errors.append(
                    f"duplicate enabled board {adapter}:{board} for "
                    f"{seen[marker]!r} and {company!r}"
                )
            seen[marker] = company
        specs.append(spec)
    if errors:
        raise ConfigError("invalid config:\n- " + "\n- ".join(errors))
    return specs


def enabled_specs(specs: list[SourceSpec]) -> list[SourceSpec]:
    return [spec for spec in specs if spec.enabled]

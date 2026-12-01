"""Candidate profile and policy loading, validation and artifact selection.

``application_config.json`` is the user-editable source of truth for values.
``application_policy.json`` is the fail-closed policy (email, sponsorship,
upload allowlist, account/code approvals).  Nothing here writes to either file.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "application_config.json"
DEFAULT_POLICY = ROOT / "application_policy.json"

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PLACEHOLDER_RE = re.compile(r"\[[^\]]+\]|\b(?:to fill|tbd|todo|lorem ipsum)\b", re.I)


class ProfileError(ValueError):
    """Raised when the profile/policy cannot be used safely."""


@dataclass
class DoctorReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    checks: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors

    def add_error(self, message: str) -> None:
        self.errors.append(message)

    def add_warning(self, message: str) -> None:
        self.warnings.append(message)

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "errors": self.errors,
            "warnings": self.warnings,
            "checks": self.checks,
        }


def _read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ProfileError(f"file not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ProfileError(f"invalid JSON in {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ProfileError(f"{path} must contain a JSON object")
    return payload


def _canonical_hash(payload: dict[str, Any]) -> str:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _mode(path: Path) -> int:
    try:
        return stat.S_IMODE(path.stat().st_mode)
    except OSError:
        return 0


def _is_true(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _flatten_strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _flatten_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _flatten_strings(item)


@dataclass
class Profile:
    config: dict[str, Any]
    policy: dict[str, Any]
    config_path: Path = DEFAULT_CONFIG
    policy_path: Path = DEFAULT_POLICY
    config_hash: str = ""
    policy_hash: str = ""

    @classmethod
    def load(
        cls,
        config_path: str | Path | None = None,
        policy_path: str | Path | None = None,
    ) -> "Profile":
        config_file = Path(config_path or os.environ.get("JOBSCAN_PROFILE") or DEFAULT_CONFIG)
        policy_file = Path(policy_path or os.environ.get("JOBSCAN_POLICY") or DEFAULT_POLICY)
        config = _read_json(config_file)
        policy = _read_json(policy_file)
        return cls(
            config=config,
            policy=policy,
            config_path=config_file,
            policy_path=policy_file,
            config_hash=_canonical_hash(config),
            policy_hash=_canonical_hash(policy),
        )

    # -- dotted access -------------------------------------------------
    def get(self, path: str, default: Any = None) -> Any:
        value: Any = self.config
        for part in str(path or "").split("."):
            if not part:
                continue
            if not isinstance(value, dict) or part not in value:
                return default
            value = value[part]
        return value

    def policy_get(self, path: str, default: Any = None) -> Any:
        value: Any = self.policy
        for part in str(path or "").split("."):
            if not part:
                continue
            if not isinstance(value, dict) or part not in value:
                return default
            value = value[part]
        return value

    # -- common typed values ------------------------------------------
    @property
    def application_email(self) -> str:
        return str(
            self.policy.get("application_email")
            or self.get("contact.email")
            or ""
        ).strip()

    @property
    def account_creation_email(self) -> str:
        return str(
            self.policy.get("account_creation_email")
            or self.application_email
        ).strip()

    @property
    def needs_sponsorship(self) -> bool:
        return _is_true(self.get("work_authorization.needs_sponsorship"))

    @property
    def sponsorship_answer(self) -> str:
        return str(
            self.get("work_authorization.sponsorship_answer")
            or ("Yes, I require sponsorship" if self.needs_sponsorship else "No")
        ).strip()

    @property
    def full_auto_submit(self) -> bool:
        return _is_true(self.policy.get("full_auto_submit"))

    @property
    def field_overrides(self) -> dict[str, str]:
        raw = self.get("field_overrides") or {}
        if not isinstance(raw, dict):
            return {}
        return {
            str(key): str(value)
            for key, value in raw.items()
            if not str(key).startswith("_")
        }

    @property
    def approved_uploads(self) -> list[Path]:
        raw = self.policy.get("approved_uploads")
        if not isinstance(raw, list):
            return []
        out: list[Path] = []
        for entry in raw:
            text = str(entry or "").strip()
            if not text:
                continue
            path = Path(text).expanduser()
            if path.is_file():
                out.append(path.resolve())
        return out

    def is_approved_upload(self, path: str | Path) -> bool:
        candidate = Path(path).expanduser()
        if not candidate.is_file():
            return False
        if candidate.resolve() in set(self.approved_uploads):
            return True
        if _is_true(self.policy.get("allow_tailored_resumes")):
            from .resume_builder import DEFAULT_OUTPUT_DIR, is_verified_tailored_resume

            tailored_dir = Path(
                str(self.policy.get("tailored_resumes_dir") or DEFAULT_OUTPUT_DIR)
            ).expanduser()
            if is_verified_tailored_resume(candidate, allowed_dir=tailored_dir):
                return True
        return False

    # -- resume selection ---------------------------------------------
    def resume_variants(self) -> dict[str, dict[str, Any]]:
        raw = self.get("uploads.resume_variants") or {}
        if not isinstance(raw, dict):
            return {}
        return {
            str(name): value
            for name, value in raw.items()
            if isinstance(value, dict) and value.get("pdf")
        }

    def select_resume(self, title: str = "", description: str = "") -> Path | None:
        """Pick the most specific approved resume variant, or the default.

        Matching is intentionally simple and deterministic: count the variant's
        ``use_when`` keywords that appear in the role title or description.  A
        tie or an unclear fit falls back to the generalist resume.
        """
        default = Path(str(self.get("uploads.resume_pdf") or "")).expanduser()
        haystack = f"{title or ''}\n{description or ''}".casefold()
        scored: list[tuple[int, str, Path]] = []
        for name, variant in self.resume_variants().items():
            path = Path(str(variant.get("pdf") or "")).expanduser()
            if not path.is_file():
                continue
            keywords = [
                part.strip().casefold()
                for part in re.split(r",|\bor\b|;", str(variant.get("use_when") or ""))
                if part.strip()
            ]
            score = sum(1 for keyword in keywords if keyword and keyword in haystack)
            if score:
                scored.append((score, name, path))
        if scored:
            top = max(score for score, _, _ in scored)
            winners = [(score, name, path) for score, name, path in scored if score == top]
            if len(winners) == 1:
                return winners[0][2].resolve()
        if default.is_file():
            return default.resolve()
        return None

    def transcript_path(self) -> Path | None:
        path = Path(str(self.get("uploads.transcript_pdf") or "")).expanduser()
        return path.resolve() if path.is_file() else None

    # -- validation ----------------------------------------------------
    def doctor(self) -> DoctorReport:
        report = DoctorReport()
        report.checks["config_path"] = str(self.config_path)
        report.checks["policy_path"] = str(self.policy_path)
        report.checks["config_hash"] = self.config_hash
        report.checks["policy_hash"] = self.policy_hash

        for group in ("identity", "contact", "education", "work_authorization", "uploads"):
            if not isinstance(self.get(group), dict):
                report.add_error(f"missing profile group: {group}")
        for path, label in (
            ("identity.legal_name", "legal name"),
            ("identity.first_name", "first name"),
            ("identity.last_name", "last name"),
            ("contact.email", "email"),
            ("contact.phone_digits_only", "phone"),
            ("education.degree", "degree"),
            ("education.school", "school"),
            ("education.grad_month_year", "graduation month/year"),
        ):
            value = self.get(path)
            if not str(value or "").strip():
                report.add_error(f"missing {label} ({path})")

        email = str(self.get("contact.email") or "").strip()
        if email and not EMAIL_RE.fullmatch(email):
            report.add_error(f"contact.email is not a valid email: {email}")
        policy_email = str(self.policy.get("application_email") or "").strip()
        if email and policy_email and email.casefold() != policy_email.casefold():
            report.add_error(
                "contact.email does not match application_policy.json "
                f"application_email ({email} != {policy_email})"
            )
        if not self.application_email:
            report.add_error("no application email configured")

        if not isinstance(self.policy.get("approved_uploads"), list):
            report.add_error("application_policy.json has no approved_uploads list")
        missing_uploads = [
            str(entry) for entry in (self.policy.get("approved_uploads") or [])
            if str(entry or "").strip()
            and not Path(str(entry)).expanduser().is_file()
        ]
        if missing_uploads:
            report.add_warning("approved uploads missing on disk: " + ", ".join(missing_uploads))

        default_resume = self.get("uploads.resume_pdf")
        if not default_resume:
            report.add_error("uploads.resume_pdf is not set")
        elif not Path(str(default_resume)).expanduser().is_file():
            report.add_error(f"default resume is missing: {default_resume}")
        elif not self.is_approved_upload(str(default_resume)):
            report.add_error("default resume is not in the policy approved_uploads list")

        for name, variant in self.resume_variants().items():
            path = Path(str(variant.get("pdf") or "")).expanduser()
            if not path.is_file():
                report.add_warning(f"resume variant {name} is missing: {path}")
            elif not self.is_approved_upload(path):
                report.add_error(f"resume variant {name} is not in approved_uploads")
            if not str(variant.get("use_when") or "").strip():
                report.add_warning(f"resume variant {name} has no use_when rule")

        transcript = self.get("uploads.transcript_pdf")
        if transcript and not Path(str(transcript)).expanduser().is_file():
            report.add_warning(f"transcript configured but missing: {transcript}")

        salary_policy = str(self.get("salary.expectations_policy") or "").strip().casefold()
        expected = self.get("salary.expected_monthly_sgd")
        if salary_policy in {"", "open"} and expected not in (None, "", 0):
            report.add_warning(
                "salary.expectations_policy is Open but expected_monthly_sgd is set; "
                "numeric salary answers would be rejected by preflight"
            )

        for path in self._pending_values():
            report.add_warning(f"profile still lists pending value: {path}")

        for path in ("identity.legal_name", "contact.email", "contact.phone_display"):
            value = str(self.get(path) or "")
            if PLACEHOLDER_RE.search(value):
                report.add_error(f"placeholder left in {path}: {value!r}")

        if not isinstance(self.policy.get("full_auto_submit"), bool):
            report.add_warning("application_policy.json full_auto_submit is not a boolean")
        if _is_true(self.policy.get("full_auto_submit")) and not self.policy.get("application_email"):
            report.add_error("full_auto_submit is enabled but application_email is missing")

        for path, label in ((self.config_path, "profile"), (self.policy_path, "policy")):
            mode = _mode(path)
            report.checks[f"{label}_mode"] = oct(mode)
            if mode & 0o077:
                report.add_warning(
                    f"{path} is mode {oct(mode)}; chmod 600 to protect PII"
                )

        report.checks["approved_uploads"] = [str(path) for path in self.approved_uploads]
        report.checks["resume_variants"] = sorted(self.resume_variants())
        report.checks["needs_sponsorship"] = self.needs_sponsorship
        report.checks["full_auto_submit"] = self.full_auto_submit
        return report

    def _pending_values(self) -> list[str]:
        raw = self.config.get("_pending_user_values")
        if not isinstance(raw, list):
            return []
        return [str(item) for item in raw if str(item or "").strip()]

    def assert_valid(self) -> None:
        report = self.doctor()
        if not report.ok:
            raise ProfileError("; ".join(report.errors))


def load_profile(
    config_path: str | Path | None = None,
    policy_path: str | Path | None = None,
) -> Profile:
    return Profile.load(config_path, policy_path)

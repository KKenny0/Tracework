#!/usr/bin/env python3
"""Shared Tracework raw storage helper.

This script keeps path resolution and raw-entry appends deterministic so skills
can focus on writing high-quality change signals.
"""

from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
import errno
import tempfile
import time
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

try:
    import yaml  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    yaml = None


LOCK_REGION_BYTES = 1
WINDOWS_LOCK_TIMEOUT_SECONDS = 4.0
WINDOWS_LOCK_RETRY_INTERVAL_SECONDS = 0.05


def write_json_atomic(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        temporary.chmod(0o600)
        temporary.replace(path)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def prepare_lock_file(handle: Any) -> None:
    """Initialize the byte region after mutual exclusion is acquired."""
    handle.seek(0, os.SEEK_END)
    size = handle.tell()
    if size < LOCK_REGION_BYTES:
        handle.write(b"\0" * (LOCK_REGION_BYTES - size))
        handle.flush()
    handle.seek(0)


def lock_json_handle(handle: Any) -> None:
    """Acquire a short-lived cross-platform JSON lock."""
    if os.name == "nt":
        import msvcrt

        deadline = time.monotonic() + WINDOWS_LOCK_TIMEOUT_SECONDS
        while True:
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, LOCK_REGION_BYTES)
                return
            except OSError as error:
                if error.errno not in {errno.EACCES, errno.EAGAIN}:
                    raise
                if time.monotonic() >= deadline:
                    raise
                time.sleep(WINDOWS_LOCK_RETRY_INTERVAL_SECONDS)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)


def unlock_json_handle(handle: Any) -> None:
    """Release a lock acquired by lock_json_handle."""
    if os.name == "nt":
        import msvcrt

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, LOCK_REGION_BYTES)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextmanager
def json_lock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock_path = path.with_suffix(path.suffix + ".lock")
    descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    os.chmod(lock_path, 0o600)
    with os.fdopen(descriptor, "r+b") as handle:
        lock_json_handle(handle)
        try:
            prepare_lock_file(handle)
            yield path
        finally:
            unlock_json_handle(handle)


VALID_TYPES = {"feature", "fix", "refactor", "decision", "risk"}
VALID_SOURCES = {"session-recap", "arch-doc"}
VALID_STATUSES = {"done", "ongoing", "risk", "decision"}
VALID_CAPTURE_DEPTHS = {"lite", "standard", "deep"}
REPOSITORY_SNAPSHOT_TYPE = "repository_snapshot"
REQUIRED_FIELDS = ("timestamp", "type", "summary", "context", "source")
VALID_ARCHETYPES = {"decision", "build", "investigation", "repair", "maintenance"}
ARCHETYPE_REQUIRED_FIELDS = {
    "decision": ("motivation", "exploration_paths"),
    "build": ("motivation", "impact"),
    "investigation": ("exploration_paths", "open_questions"),
    "repair": ("motivation", "root_cause"),
    "maintenance": (),
}
VALID_ARTIFACT_TYPES = {
    "arch-doc",
    "design-doc",
    "plan-doc",
    "agents-rule",
    "prompt-contract",
    "schema-contract",
    "checklist",
    "roadmap",
    "review",
    "other",
}
VALID_ARTIFACT_STATUSES = {"active", "draft", "superseded", "obsolete", "missing"}
REQUIRED_ARTIFACT_FIELDS = (
    "id",
    "project_slug",
    "artifact_type",
    "title",
    "path",
    "created_at",
    "updated_at",
    "source",
    "status",
)
ARTIFACT_LIST_FIELDS = (
    "topics",
    "decision_threads",
    "open_questions",
    "risk_refs",
    "evidence_refs",
    "supersedes",
)
VALID_REPORTING_OUTCOME_KINDS = {"outcome", "progress", "activity"}
VALID_REPORTING_IMPACT_BOUNDARIES = {"observed", "expected", "unknown"}
VALID_REPORTING_EVIDENCE_BOUNDARIES = {"verified", "recorded", "limited"}
VALID_REPORTING_HARD_SIGNAL_KINDS = {
    "risk",
    "open_question",
    "abandoned_alternative",
    "candidate_rule_signal",
}
VALID_ARTIFACT_SOURCE_AVAILABILITY = {"available", "missing", "moved", "unknown"}
VALID_ARTIFACT_DELETION_BEHAVIOR = {"summary_remains_usable", "source_required"}
VALID_ARTIFACT_CLAIM_BOUNDARIES = {
    "navigation_only",
    "recorded_context",
    "direct_evidence",
}
VALID_COMMITMENT_STATES = {"confirmed", "proposed"}
VALID_COMMITMENT_STATUSES = {"open", "met", "advanced", "blocked", "replanned", "not_started"}
VALID_LIFECYCLE_STATES = {
    "open_question": {"open", "answered", "resolved", "obsolete", "promoted_to_decision"},
    "risk": {"open", "identified", "mitigated", "accepted", "obsolete"},
    "decision": {"proposed", "chosen", "revised", "superseded"},
    "artifact": {"draft", "active", "superseded", "obsolete", "missing"},
}
FORBIDDEN_REPORTING_ID_KEYS = {"o_id", "w_id", "d_id", "e_id", "report_id", "trace_id"}
REPORT_LOCAL_ID_RE = re.compile(r"^[OWDE]\d+$")


def load_yaml_config(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    raw = path.read_text(encoding="utf-8")
    if yaml is not None:
        try:
            data = yaml.safe_load(raw) or {}
        except yaml.YAMLError as exc:
            raise ValueError(f"invalid YAML config: {path}") from exc
        if not isinstance(data, dict):
            raise ValueError(f"config is not a mapping: {path}")
        return data
    return parse_simple_yaml(raw)


def parse_simple_yaml(raw: str) -> dict[str, Any]:
    """Parse the small nested mapping shape used by Tracework configs.

    The fallback is intentionally not a general YAML parser. It supports
    indentation-based mappings and scalar values, which covers Tracework's
    profile, output, artifact-index, and session-scan settings without adding a
    mandatory PyYAML dependency.
    """
    result: dict[str, Any] = {}
    stack: list[tuple[int, Any]] = [(-1, result)]
    list_keys = {"repos", "categories", "patterns"}

    def scalar(value: str) -> Any:
        if " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        if (value.startswith('"') and value.endswith('"')) or (
            value.startswith("'") and value.endswith("'")
        ):
            return value[1:-1]
        if value.startswith(('"', "'", '{', '}', '&', '*', '!', '|', '>')):
            raise ValueError('unsupported or malformed YAML scalar')
        lowered = value.lower()
        if lowered in {"true", "false"}:
            return lowered == "true"
        if lowered in {"null", "~"}:
            return None
        if re.fullmatch(r"-?\d+", value):
            return int(value)
        if value.startswith("[") and value.endswith("]"):
            try:
                parsed = json.loads(value)
                if isinstance(parsed, list):
                    return parsed
            except json.JSONDecodeError as exc:
                raise ValueError('unsupported YAML list; use a block list or JSON array') from exc
        if value.startswith('['):
            raise ValueError('malformed YAML list')
        return value

    previous_indent, can_nest = -1, True
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if '\t' in line[:len(line) - len(line.lstrip())] or (indent > previous_indent and not can_nest):
            raise ValueError('invalid YAML indentation')
        previous_indent, can_nest = indent, False
        while stack[-1][0] >= indent:
            stack.pop()
        owner = stack[-1][1]

        if stripped.startswith("-"):
            if not isinstance(owner, list):
                raise ValueError('unexpected YAML list item')
            item = stripped[1:].strip()
            if not item:
                raise ValueError('unsupported empty YAML list item')
            if ":" in item:
                key, value = item.split(":", 1)
                nested_item = {key.strip(): scalar(value.strip()) if value.strip() else {}}
                owner.append(nested_item)
                stack.append((indent, nested_item))
                can_nest = True
            else:
                owner.append(scalar(item))
            continue

        if ":" not in stripped or not isinstance(owner, dict):
            raise ValueError('expected YAML mapping entry')
        key, value = stripped.split(":", 1)
        key = key.strip()
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_-]*', key) or key in owner:
            raise ValueError('unsupported or duplicate YAML key')
        value = value.strip()
        if not value:
            nested: Any = [] if key in list_keys else {}
            owner[key] = nested
            stack.append((indent, nested))
            can_nest = True
            continue
        if value in {"|", ">"}:
            raise ValueError('unsupported YAML block scalar')
        owner[key] = scalar(value)
    return result


def find_project_config(cwd: Path) -> Path | None:
    current = cwd.resolve()
    global_path = Path.home().resolve() / ".tracework" / "config.yaml"
    for directory in (current, *current.parents):
        candidate = directory / ".tracework" / "config.yaml"
        if candidate != global_path and candidate.exists():
            return candidate
    return None


def merge_configs(global_cfg: dict[str, Any], project_cfg: dict[str, Any]) -> dict[str, Any]:
    merged = dict(global_cfg)
    for key, value in project_cfg.items():
        if key == "session_scan" and isinstance(value, dict):
            # One shared index must have the same lifetime regardless of which project triggers cleanup.
            value = {k: v for k, v in value.items() if k != "retention_days"}
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            nested = dict(merged[key])
            nested.update(value)
            merged[key] = nested
        else:
            merged[key] = value
    return merged


def resolve_config(cwd: Path) -> tuple[dict[str, Any], list[str]]:
    sources: list[str] = []
    global_path = Path.home() / ".tracework" / "config.yaml"
    project_path = find_project_config(cwd)

    global_cfg = load_yaml_config(global_path)
    if global_cfg:
        sources.append(str(global_path))

    project_cfg: dict[str, Any] = {}
    if project_path is not None:
        project_cfg = load_yaml_config(project_path)
        sources.append(str(project_path))

    cfg = merge_configs(global_cfg, project_cfg)

    if cfg.get("knowledge_vault"):
        cfg["knowledge_vault"] = str(Path(cfg["knowledge_vault"]).expanduser().resolve())
    return cfg, sources


def iso_week(value: str | None = None) -> str:
    if value:
        date_value = dt.date.fromisoformat(value)
    else:
        date_value = dt.date.today()
    year, week, _ = date_value.isocalendar()
    return f"{year}-W{week:02d}"


def _deepest_registry_matches(
    resolved_cwd: Path,
    vault: Path | None,
) -> tuple[int, list[tuple[dict[str, Any], Path]]]:
    """Return (max_depth, [(row, reg_root), ...]) for absolute registry rows covering resolved_cwd."""
    if vault is None:
        return -1, []
    reg_path = vault / "raw" / "projects.json"
    if not reg_path.exists():
        return -1, []
    rows = json.loads(reg_path.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise ValueError("project registry must be an array")
    best_depth = -1
    matches: list[tuple[dict[str, Any], Path]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        path_val = row.get("path")
        if not isinstance(path_val, str) or not path_val.strip():
            continue
        candidate = Path(path_val).expanduser()
        if not candidate.is_absolute():
            continue
        try:
            reg_root = candidate.resolve()
        except OSError:
            continue
        if resolved_cwd == reg_root or reg_root in resolved_cwd.parents:
            depth = len(reg_root.parts)
            if depth > best_depth:
                best_depth = depth
                matches = [(row, reg_root)]
            elif depth == best_depth:
                matches.append((row, reg_root))
    return best_depth, matches


def resolve_scope(cwd: Path, requested: str | None, purpose: str, vault_override: Path | None = None) -> dict[str, Any]:
    """Resolve a reporting lane without reading work records or transcripts."""
    if purpose not in {"report", "session"}:
        raise ValueError("purpose must be report or session")
    if requested is not None:
        validate_non_empty_string("scope", requested)
        return {"scope": requested.strip(), "scope_source": "explicit", "reason": "user_requested"}

    resolved_cwd = cwd.expanduser().resolve()
    cfg, _ = resolve_config(resolved_cwd)
    if vault_override is not None:
        cfg['knowledge_vault'] = str(vault_override)
    profile = cfg.get("profile", {})
    if not isinstance(profile, dict):
        raise ValueError("profile must be a mapping")
    default = profile.get("default_reporting_group")
    if default is not None:
        validate_non_empty_string("profile.default_reporting_group", default)
        return {"scope": default.strip(), "scope_source": "configured", "reason": "default_reporting_group"}

    vault = Path(str(cfg["knowledge_vault"])).expanduser().resolve() if cfg.get("knowledge_vault") else None
    project_config = find_project_config(resolved_cwd)
    local_root = project_config.parent.parent.resolve() if project_config else None
    root = local_root if local_root else next(
        (path for path in (resolved_cwd, *resolved_cwd.parents) if (path / ".git").exists()),
        resolved_cwd,
    )
    project_profile = load_yaml_config(project_config).get("profile", {}) if project_config else {}
    if not isinstance(project_profile, dict):
        raise ValueError("project profile must be a mapping")
    local_depth = len(local_root.parts) if local_root is not None else -1
    reg_best_depth, reg_matches = _deepest_registry_matches(resolved_cwd, vault)
    if reg_best_depth > local_depth:
        groups = {
            row.get("reporting_group") for row, _ in reg_matches
            if isinstance(row.get("reporting_group"), str)
        }
        if len(groups) > 1:
            raise ValueError("conflicting reporting groups for current project")
        group = next(iter(groups), None)
        reason = "project_registry"
    else:
        group = project_profile.get("reporting_group")
        reason = "project_config"
        if group is None and reg_matches:
            groups = {
                row.get("reporting_group") for row, reg_root in reg_matches
                if same_path(str(reg_root), root) and isinstance(row.get("reporting_group"), str)
            }
            if len(groups) > 1:
                raise ValueError("conflicting reporting groups for current project")
            group = next(iter(groups), None)
            reason = "project_registry"
    if group is not None:
        validate_non_empty_string("profile.reporting_group", group)
        if group.strip() != "unassigned":
            return {"scope": group.strip(), "scope_source": "project", "reason": reason}
    return {
        "scope": "local" if purpose == "report" else None,
        "scope_source": "implicit-local" if purpose == "report" else "unresolved",
        "reason": "current_project_unassigned",
    }


def slugify(name: str) -> str:
    slug = re.sub(r"[\s_]+", "-", name.strip().lower())
    slug = re.sub(r"[^a-z0-9-]+", "-", slug)
    slug = re.sub(r"-+", "-", slug).strip("-")
    return slug or "project"


def same_path(left: str, right: Path) -> bool:
    left_path = Path(left).expanduser()
    right_path = right.expanduser()
    try:
        return left_path.resolve() == right_path.resolve()
    except OSError:
        return left_path.absolute() == right_path.absolute()


def project_slug(cwd: Path, vault: Path | None = None) -> str:
    resolved_cwd = cwd.expanduser().resolve()
    cfg, _ = resolve_config(resolved_cwd)
    resolved_vault = (
        vault.expanduser().resolve()
        if vault is not None
        else (Path(str(cfg["knowledge_vault"])).expanduser().resolve() if cfg.get("knowledge_vault") else None)
    )
    local_cfg_path = find_project_config(resolved_cwd)
    local_root = local_cfg_path.parent.parent.resolve() if local_cfg_path is not None else None
    local_depth = len(local_root.parts) if local_root is not None else -1

    try:
        reg_best_depth, reg_matches = _deepest_registry_matches(resolved_cwd, resolved_vault)
    except (OSError, ValueError, json.JSONDecodeError):
        reg_best_depth, reg_matches = -1, []

    if reg_best_depth > local_depth:
        if len(reg_matches) > 1:
            raise ValueError("conflicting project registrations for current directory")
        reg_row, reg_root = reg_matches[0]
        slug_val = reg_row.get("slug")
        if isinstance(slug_val, str) and slug_val.strip():
            return slug_val.strip()
        return slugify(reg_root.name)

    configured = cfg.get("project_slug")
    if isinstance(configured, str) and configured.strip():
        return configured.strip()

    if reg_matches and (local_root is None or reg_best_depth == local_depth):
        if len(reg_matches) > 1:
            raise ValueError("conflicting project registrations for current directory")
        reg_row, _ = reg_matches[0]
        slug_val = reg_row.get("slug")
        if isinstance(slug_val, str) and slug_val.strip():
            return slug_val.strip()

    return slugify(resolved_cwd.name)


def _parse_session_timestamp(value: Any) -> dt.datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    normalized = value.strip().replace("Z", "+00:00")
    try:
        parsed = dt.datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.datetime.now().astimezone().tzinfo)
    return parsed


def resolve_cwd_project_identity(
    cwd: Path,
    vault_override: Path | None = None,
) -> dict[str, Any]:
    """Resolve canonical project root, slug, name, and reporting_group for a cwd.

    Precedence:
    - Deeper root wins between local `.tracework/config.yaml` and absolute paths in
      `{vault}/raw/projects.json` (prevents an ancestor `.tracework/config.yaml` from
      shadowing a deeper registry-only personal project, and prevents an unassigned
      child `.tracework/config.yaml` from falling through to an ancestor registry row).
    - On equal root, local `.tracework/config.yaml` strictly wins for `reporting_group`.
    - Duplicate conflicting paths in `projects.json` fail closed (`ambiguous_project`).
    - Malformed/unreadable config fails closed (`project_metadata_unavailable`).
    """
    try:
        from tracework_state import validate_slug

        resolved_cwd = cwd.expanduser().resolve()
        cfg, _ = resolve_config(resolved_cwd)
        vault_val = vault_override or cfg.get("knowledge_vault")
        vault = Path(str(vault_val)).expanduser().resolve() if vault_val else None

        local_cfg_path = find_project_config(resolved_cwd)
        local_root = local_cfg_path.parent.parent.resolve() if local_cfg_path is not None else None
        local_data = load_yaml_config(local_cfg_path) if local_cfg_path is not None else {}

        reg_best_depth, reg_matches = _deepest_registry_matches(resolved_cwd, vault)
        if len(reg_matches) > 1:
            return {"reporting_group": "unassigned", "error": "ambiguous_project", "cwd": str(resolved_cwd)}

        reg_row, reg_root = reg_matches[0] if reg_matches else (None, None)
        local_depth = len(local_root.parts) if local_root is not None else -1

        if local_root is not None and local_depth >= reg_best_depth:
            local_profile = local_data.get("profile") if isinstance(local_data.get("profile"), dict) else {}
            group_val = local_profile.get("reporting_group")
            group = group_val.strip() if isinstance(group_val, str) and group_val.strip() else "unassigned"
            raw_configured_slug = local_data.get("project_slug")
            configured_slug = None
            if raw_configured_slug is not None:
                if not isinstance(raw_configured_slug, str):
                    raise ValueError("project_slug must be a string")
                configured_slug = validate_slug(raw_configured_slug.strip())
            same_reg = reg_row is not None and reg_root is not None and same_path(str(reg_root), local_root)
            raw_reg_slug = reg_row.get("slug") if same_reg else None
            reg_slug = None
            if raw_reg_slug is not None:
                if not isinstance(raw_reg_slug, str):
                    raise ValueError("project registry slug must be a string")
                reg_slug = validate_slug(raw_reg_slug.strip())
            if configured_slug and reg_slug and configured_slug != reg_slug:
                return {"reporting_group": "unassigned", "error": "project_metadata_unavailable", "cwd": str(resolved_cwd)}
            raw_slug = configured_slug or reg_slug or validate_slug(slugify(local_root.name))
            name_val = local_profile.get("project_name")
            if not (isinstance(name_val, str) and name_val.strip()) and same_reg:
                name_val = reg_row.get("name")
            name = name_val.strip() if isinstance(name_val, str) and name_val.strip() else local_root.name
            return {
                "project_root": str(local_root),
                "project_slug": raw_slug,
                "project_name": name,
                "reporting_group": group,
                "knowledge_vault": str(vault) if vault is not None else None,
            }

        if reg_row is not None and reg_root is not None:
            group_val = reg_row.get("reporting_group")
            group = group_val.strip() if isinstance(group_val, str) and group_val.strip() else "unassigned"
            slug_val = reg_row.get("slug")
            if slug_val is not None:
                if not isinstance(slug_val, str):
                    raise ValueError("project registry slug must be a string")
                raw_slug = validate_slug(slug_val.strip())
            else:
                raw_slug = validate_slug(slugify(reg_root.name))
            name_val = reg_row.get("name")
            name = name_val.strip() if isinstance(name_val, str) and name_val.strip() else reg_root.name
            return {
                "project_root": str(reg_root),
                "project_slug": raw_slug,
                "project_name": name,
                "reporting_group": group,
                "knowledge_vault": str(vault) if vault is not None else None,
            }

        return {"reporting_group": "unassigned", "cwd": str(resolved_cwd)}
    except (ValueError, OSError, UnicodeDecodeError, TypeError, json.JSONDecodeError):
        return {"reporting_group": "unassigned", "error": "project_metadata_unavailable", "cwd": str(cwd)}


def detect_unscanned_sessions(
    cwd: Path,
    scope: str | None,
    start: str,
    end: str,
    allowed_slugs: set[str],
    vault_override: Path | None = None,
) -> list[dict[str, Any]]:
    cfg, _ = resolve_config(cwd)
    section = cfg.get("session_scan")
    if not isinstance(section, dict) or section.get("enabled") is not True:
        return []
    if not allowed_slugs or scope is None:
        return []

    override = os.environ.get("TRACEWORK_SESSION_INDEX")
    idx_root = (
        Path(override).expanduser().resolve()
        if override
        else Path.home() / ".tracework" / "session-index"
    )
    if not idx_root.exists():
        return []

    vault_val = vault_override or cfg.get("knowledge_vault")
    vault = Path(str(vault_val)).expanduser().resolve() if vault_val else None
    start_date = dt.date.fromisoformat(start)
    end_date = dt.date.fromisoformat(end)
    unscanned_sessions: list[dict[str, Any]] = []

    for path in sorted(idx_root.glob("*/*.json")):
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(manifest, dict) or manifest.get("schema_version") != "tracework.session_index.v1":
            continue
        runtime = manifest.get("runtime")
        session_id = manifest.get("session_id")
        if not isinstance(runtime, str) or not runtime or not isinstance(session_id, str) or not session_id:
            continue

        history = manifest.get("cwd_history")
        if not isinstance(history, list) or not history:
            continue
        profiles: dict[tuple[str, str, str], tuple[str, str]] = {}
        invalid_history = False
        for item in history:
            if not isinstance(item, dict) or not isinstance(item.get("cwd"), str) or not item["cwd"].strip():
                continue
            ident = resolve_cwd_project_identity(Path(item["cwd"]), vault_override=vault)
            if ident.get("error"):
                invalid_history = True
                break
            proj_root = str(ident.get("project_root") or ident.get("cwd") or "")
            slg_str = str(ident.get("project_slug") or "")
            grp_str = str(ident.get("reporting_group") or "unassigned")
            profiles[(proj_root, slg_str, grp_str)] = (slg_str, grp_str)
        if invalid_history or len(profiles) != 1:
            continue
        slug, group = next(iter(profiles.values()))
        if not slug or slug not in allowed_slugs:
            continue
        if scope != "all" and group != scope:
            continue

        first_dt = _parse_session_timestamp(manifest.get("first_seen_at"))
        last_dt = _parse_session_timestamp(manifest.get("last_seen_at"))
        if first_dt is None or last_dt is None:
            continue
        first_d = first_dt.astimezone().date()
        last_d = last_dt.astimezone().date()
        overlap_start = max(start_date, first_d)
        overlap_end = min(end_date, last_d)
        if overlap_start > overlap_end:
            continue

        scanned = manifest.get("scanned_through")
        scanned_map = scanned if isinstance(scanned, dict) else {}
        unscanned_dates: list[str] = []
        day = overlap_start
        while day <= overlap_end:
            d_str = day.isoformat()
            w_val = scanned_map.get(d_str)
            w_dt = _parse_session_timestamp(w_val) if isinstance(w_val, str) else None
            if w_dt is None or (last_d == day and w_dt < last_dt):
                unscanned_dates.append(d_str)
            day += dt.timedelta(days=1)

        if unscanned_dates:
            unscanned_sessions.append(
                {
                    "runtime": runtime,
                    "session_id": session_id,
                    "project_slug": slug,
                    "reporting_group": group,
                    "unscanned_dates": unscanned_dates,
                }
            )
    return unscanned_sessions


def read_report(cwd: Path, report: str, start: str, end: str,
                scope: str | None = None, project_slugs: list[str] | None = None,
                vault_override: Path | None = None, as_of: str | None = None) -> dict[str, Any]:
    """Select projects before reading raw; return partial evidence without writes."""
    from tracework_state import read_view, timestamp, validate_slug

    if report not in {'daily', 'weekly', 'monthly'}:
        raise ValueError('invalid report kind')
    for bound in (start, end):
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', bound):
            raise ValueError('period dates must be YYYY-MM-DD')
        dt.date.fromisoformat(bound)
    if start > end:
        raise ValueError('start is after end')
    if as_of:
        timestamp(as_of)
    selected = None if project_slugs is None else {validate_slug(s) for s in project_slugs}
    cwd = cwd.expanduser().resolve()
    result: dict[str, Any] = {
        'schema_version': 'tracework.report_view.v1',
        'period': {'start': start, 'end': end, 'as_of': as_of},
        'scope': None, 'scope_source': 'unresolved', 'reason': 'metadata_unavailable',
        'status': 'complete', 'write_policy': 'conversation_only',
        'groups': {}, 'failures': [], 'excluded': {}, 'diagnostics': [],
    }

    def exclude(reason: str, incomplete: bool = False) -> None:
        result['excluded'][reason] = result['excluded'].get(reason, 0) + 1
        if incomplete:
            result['status'] = 'partial'

    # Metadata errors never fall back to a broader scope or expose project names.
    try:
        cfg, _ = resolve_config(cwd)
        value = vault_override or cfg.get('knowledge_vault')
        vault = Path(value).expanduser().resolve() if value else None
        config_path = find_project_config(cwd)
        root = config_path.parent.parent if config_path else next(
            (p for p in (cwd, *cwd.parents) if (p / '.git').exists()), cwd)
        registry_path = vault / 'raw/projects.json' if vault else None
        registry = json.loads(registry_path.read_text(encoding='utf-8')) if registry_path and registry_path.exists() else []
        if not isinstance(registry, list) or any(not isinstance(p, dict) for p in registry):
            raise ValueError('invalid project registry')
        candidates = []
        for row in registry:
            slug = validate_slug(row.get('slug'))
            path_value = row.get('path')
            if path_value is not None:
                validate_non_empty_string('project path', path_value)
                if not Path(path_value).expanduser().is_absolute():
                    raise ValueError('project path must be absolute')
            candidates.append({**row, 'slug': slug,
                               'path': str(Path(path_value).expanduser().resolve()) if path_value else None})

        daily = cfg.get('daily_note', {}) if report == 'daily' else {}
        if not isinstance(daily, dict):
            raise ValueError('daily_note must be a mapping')
        repos = daily.get('repos')
        if repos is not None and (not isinstance(repos, list) or any(not isinstance(p, str) or not p.strip() for p in repos)):
            raise ValueError('daily_note.repos must be a list of paths')
        repo_paths = None if repos is None else {str((root / Path(p).expanduser()).resolve()) for p in repos}
        # Explicit repo metadata can identify otherwise unregistered projects.
        for path_value in sorted({str(root)} | (repo_paths or set())):
            if any(p['path'] == path_value for p in candidates):
                continue
            candidates.append({'path': path_value, 'slug': None})

        for project in candidates:
            project['_slugs'] = {project['slug']} if project['slug'] else set()
            try:
                local = load_yaml_config(Path(project['path']) / '.tracework/config.yaml') if project['path'] else {}
                profile = local.get('profile', {})
                if not isinstance(profile, dict):
                    raise ValueError('profile must be a mapping')
                configured_slug = (cfg if project['path'] == str(root) else local).get('project_slug')
                if configured_slug is not None:
                    validate_slug(configured_slug)
                    project['_slugs'].add(configured_slug)
                if project['slug'] and configured_slug and project['slug'] != configured_slug:
                    raise ValueError('project slug conflicts with registry')
                project['slug'] = project['slug'] or configured_slug or slugify(Path(project['path']).name)
                project['_slugs'].add(project['slug'])
                group = profile.get('reporting_group', project.get('reporting_group', 'unassigned'))
                validate_non_empty_string('reporting_group', group)
                project['reporting_group'] = group.strip()
                project['name'] = project.get('name') or profile.get('project_name') or project['slug']
                if vault and local.get('knowledge_vault') and Path(local['knowledge_vault']).expanduser().resolve() != vault:
                    project['error'] = 'different_vault'
            except (ValueError, OSError, TypeError):
                project['error'] = 'project_metadata_unavailable'

        # Orphan filenames are metadata only. Their bodies are eligible only in all
        # (or when a current-project config has already established ownership).
        if vault:
            known = set().union(*(p['_slugs'] for p in candidates))
            for path in sorted((vault / 'raw/weeks').glob('*/*.json')):
                if path.stem not in known:
                    candidates.append({'slug': validate_slug(path.stem), 'path': None,
                                       'name': path.stem, 'reporting_group': 'unassigned'})
                    known.add(path.stem)
        slug_counts = Counter(s for p in candidates for s in p.get('_slugs', {p['slug']}))
        path_counts = Counter(p['path'] for p in candidates if p['path'] is not None)
        for project in candidates:
            if any(slug_counts[s] > 1 for s in project.get('_slugs', {project['slug']})) or path_counts[project['path']] > 1:
                project['error'] = 'ambiguous_project'
        result.update(resolve_scope(cwd, scope, 'report', vault))
    except (ValueError, OSError, TypeError):
        result.update(status='blocked', reason='metadata_unavailable')
        result['diagnostics'].append('Cannot determine report scope or project ownership; no raw was read.')
        return result

    local_only = result['scope_source'] == 'implicit-local'
    if vault and not local_only:
        result['write_policy'] = 'normal'
    for project in candidates:
        slug, path_value = project['slug'], project['path']
        if local_only and path_value != str(root):
            continue
        if selected is not None and slug not in selected:
            continue
        if repo_paths is not None and path_value not in repo_paths:
            continue
        if project.get('error'):
            if (project['error'] == 'different_vault' and not local_only
                    and result['scope'] != 'all'
                    and project['reporting_group'] not in {'unassigned', result['scope']}):
                exclude('outside_scope')
                continue
            exclude(project['error'], incomplete=True)
            continue
        group = project['reporting_group']
        if not local_only and result['scope'] != 'all' and (group == 'unassigned' or group != result['scope']):
            exclude('unassigned' if group == 'unassigned' else 'outside_scope')
            continue
        item = {key: project[key] for key in ('slug', 'name', 'path', 'reporting_group')}
        try:
            item['view'] = read_view(vault, slug, start, end, as_of) if vault else None
            if vault is not None and item['view'] is not None:
                commitments = read_project_commitments(vault, slug, start, end, as_of)
                if commitments:
                    item['commitments'] = commitments
        except (ValueError, OSError, TypeError, KeyError, AttributeError):
            result['failures'].append({'slug': slug, 'reporting_group': group, 'reason': 'raw_read_failed'})
            result['status'] = 'partial'
            continue
        result['groups'].setdefault('local' if local_only else group, []).append(item)
    if selected is not None:
        for _ in selected - {p['slug'] for p in candidates}:
            exclude('unknown_project', incomplete=True)
    if result['status'] == 'partial' and result['write_policy'] == 'normal':
        result['write_policy'] = 'explicit_save_only'
    selected_slugs = {p['slug'] for rows in result['groups'].values() for p in rows}
    unscanned = detect_unscanned_sessions(cwd, result['scope'], start, end, selected_slugs, vault_override=vault)
    if unscanned:
        result['unscanned_sessions'] = unscanned
    return result


def warn(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


def has_value(entry: dict[str, Any], field: str) -> bool:
    value = entry.get(field)
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, list):
        return len(value) > 0
    return value is not None


def validate_string_list(entry: dict[str, Any], field: str) -> None:
    if field in entry:
        if not isinstance(entry[field], list) or not all(
            isinstance(item, str) for item in entry[field]
        ):
            raise ValueError(f"entry {field} must be a list of strings when present")


def validate_non_empty_string(owner: str, value: Any) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{owner} must be a non-empty string when present")


def validate_string_list_value(owner: str, value: Any) -> None:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"{owner} must be a list of strings when present")


def validate_source_entry_refs_value(owner: str, refs: Any) -> None:
    if not isinstance(refs, list):
        raise ValueError(f"{owner} must be a list when present")
    for index, ref in enumerate(refs):
        if not isinstance(ref, dict):
            raise ValueError(f"{owner}[{index}] must be an object")
        for field in ("week", "path", "timestamp", "entry_id"):
            if field in ref:
                validate_non_empty_string(f"{owner}[{index}].{field}", ref[field])
        if "entry_index" in ref and not isinstance(ref["entry_index"], int):
            raise ValueError(f"{owner}[{index}].entry_index must be an integer when present")


def validate_reporting(entry: dict[str, Any]) -> None:
    if "reporting" not in entry:
        return
    reporting = entry["reporting"]
    if not isinstance(reporting, dict):
        raise ValueError("entry reporting must be an object when present")

    for forbidden_key in FORBIDDEN_REPORTING_ID_KEYS:
        if forbidden_key in reporting:
            raise ValueError(f"entry reporting must not store report-local id key '{forbidden_key}'")

    outcome = reporting.get("outcome_candidate")
    if outcome is not None:
        if not isinstance(outcome, dict):
            raise ValueError("entry reporting.outcome_candidate must be an object when present")
        for forbidden_key in FORBIDDEN_REPORTING_ID_KEYS | {"id"}:
            val = outcome.get(forbidden_key)
            if (forbidden_key in FORBIDDEN_REPORTING_ID_KEYS and forbidden_key in outcome) or (
                isinstance(val, str) and REPORT_LOCAL_ID_RE.fullmatch(val.strip())
            ):
                raise ValueError("entry reporting.outcome_candidate must not store report-local O#/W#/D#/E# ids")
        kind = outcome.get("kind")
        if kind is not None and kind not in VALID_REPORTING_OUTCOME_KINDS:
            raise ValueError(
                "entry reporting.outcome_candidate.kind must be one of: "
                + ", ".join(sorted(VALID_REPORTING_OUTCOME_KINDS))
            )
        for field in ("statement", "rationale"):
            if field in outcome:
                validate_non_empty_string(f"entry reporting.outcome_candidate.{field}", outcome[field])

    impact_boundary = reporting.get("impact_boundary")
    if impact_boundary is not None and impact_boundary not in VALID_REPORTING_IMPACT_BOUNDARIES:
        raise ValueError(
            "entry reporting.impact_boundary must be one of: "
            + ", ".join(sorted(VALID_REPORTING_IMPACT_BOUNDARIES))
        )

    evidence_boundary = reporting.get("evidence_boundary")
    if evidence_boundary is not None and evidence_boundary not in VALID_REPORTING_EVIDENCE_BOUNDARIES:
        raise ValueError(
            "entry reporting.evidence_boundary must be one of: "
            + ", ".join(sorted(VALID_REPORTING_EVIDENCE_BOUNDARIES))
        )

    for field in ("evidence_gap", "work_stream"):
        if field in reporting:
            validate_non_empty_string(f"entry reporting.{field}", reporting[field])

    if "module_scope" in reporting:
        validate_string_list_value("entry reporting.module_scope", reporting["module_scope"])

    if "carry_forward" in reporting:
        carry_forward = reporting["carry_forward"]
        if isinstance(carry_forward, list):
            validate_string_list_value("entry reporting.carry_forward", carry_forward)
        elif isinstance(carry_forward, dict):
            for key, value in carry_forward.items():
                if not isinstance(key, str) or not key.strip():
                    raise ValueError("entry reporting.carry_forward keys must be non-empty strings")
                if isinstance(value, list):
                    validate_string_list_value(f"entry reporting.carry_forward.{key}", value)
                else:
                    validate_non_empty_string(f"entry reporting.carry_forward.{key}", value)
        else:
            raise ValueError("entry reporting.carry_forward must be a list or object when present")

    if "hard_signals" in reporting:
        hard_signals = reporting["hard_signals"]
        if not isinstance(hard_signals, list):
            raise ValueError("entry reporting.hard_signals must be a list when present")
        for index, signal in enumerate(hard_signals):
            if isinstance(signal, str):
                if not signal.strip():
                    raise ValueError(f"entry reporting.hard_signals[{index}] must be non-empty")
                continue
            if not isinstance(signal, dict):
                raise ValueError(f"entry reporting.hard_signals[{index}] must be a string or object")
            kind = signal.get("kind")
            if kind is not None and kind not in VALID_REPORTING_HARD_SIGNAL_KINDS:
                raise ValueError(
                    f"entry reporting.hard_signals[{index}].kind must be one of: "
                    + ", ".join(sorted(VALID_REPORTING_HARD_SIGNAL_KINDS))
                )
            for field in ("statement", "subject", "evidence_gap", "recurrence_key"):
                if field in signal:
                    validate_non_empty_string(
                        f"entry reporting.hard_signals[{index}].{field}", signal[field]
                    )


def validate_artifact_context(entry: dict[str, Any]) -> None:
    if "artifact_context" not in entry:
        return
    contexts = entry["artifact_context"]
    if not isinstance(contexts, list):
        raise ValueError("entry artifact_context must be a list when present")
    required = ("artifact_path", "scope", "delta", "source_of_truth")
    for index, context in enumerate(contexts):
        if not isinstance(context, dict):
            raise ValueError(f"entry artifact_context[{index}] must be an object")
        missing = [field for field in required if field not in context]
        if missing:
            raise ValueError(
                f"entry artifact_context[{index}] missing required fields: "
                + ", ".join(missing)
            )
        for field in ("artifact_path", "scope", "delta"):
            if not isinstance(context[field], str) or not context[field].strip():
                raise ValueError(
                    f"entry artifact_context[{index}].{field} must be a non-empty string"
                )
        if not Path(context["artifact_path"]).expanduser().is_absolute():
            raise ValueError(
                f"entry artifact_context[{index}].artifact_path must be absolute: "
                + context["artifact_path"]
            )
        for field in ("open_questions", "source_of_truth"):
            if field in context:
                if not isinstance(context[field], list) or not all(
                    isinstance(item, str) for item in context[field]
                ):
                    raise ValueError(
                        f"entry artifact_context[{index}].{field} must be a list of strings"
                    )


def validate_source_refs(entry: dict[str, Any]) -> None:
    if "source_refs" not in entry:
        return
    refs = entry["source_refs"]
    if not isinstance(refs, list):
        raise ValueError("entry source_refs must be a list when present")
    for index, ref in enumerate(refs):
        if not isinstance(ref, dict):
            raise ValueError(f"entry source_refs[{index}] must be an object")
        for field in ("type", "ref"):
            if not isinstance(ref.get(field), str) or not ref[field].strip():
                raise ValueError(f"entry source_refs[{index}].{field} must be a non-empty string")
        for field in ("path", "url", "note", "timestamp"):
            if field in ref and (not isinstance(ref[field], str) or not ref[field].strip()):
                raise ValueError(f"entry source_refs[{index}].{field} must be a non-empty string when present")
        if ref["type"] == REPOSITORY_SNAPSHOT_TYPE:
            if not re.fullmatch(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})", ref["ref"]):
                raise ValueError(
                    f"entry source_refs[{index}].ref must be a full Git object id for repository_snapshot"
                )
            path = ref.get("path")
            if not isinstance(path, str) or not Path(path).expanduser().is_absolute():
                raise ValueError(
                    f"entry source_refs[{index}].path must be an absolute repository root for repository_snapshot"
                )


def validate_lifecycle_transition(entry: dict[str, Any]) -> None:
    if "lifecycle_transition" not in entry:
        return
    transition = entry["lifecycle_transition"]
    if not isinstance(transition, dict):
        raise ValueError("entry lifecycle_transition must be an object when present")
    for field in ("subject", "from", "to", "reason"):
        if field in transition and (
            not isinstance(transition[field], str) or not transition[field].strip()
        ):
            raise ValueError(f"entry lifecycle_transition.{field} must be a non-empty string when present")
    subject = transition.get("subject")
    if isinstance(subject, str) and ":" in subject:
        kind = subject.split(":", 1)[0].strip()
        allowed = VALID_LIFECYCLE_STATES.get(kind)
        if allowed is not None:
            for bound_field in ("from", "to"):
                state_val = transition.get(bound_field)
                if state_val is not None and state_val not in allowed:
                    raise ValueError(
                        f"entry lifecycle_transition.{bound_field} for '{kind}' must be one of: "
                        + ", ".join(sorted(allowed))
                    )


def validate_artifact_summary(summary: Any) -> None:
    if not isinstance(summary, dict):
        raise ValueError("artifact artifact_summary must be an object when present")
    for field in ("scope", "non_scope"):
        if field in summary:
            validate_non_empty_string(f"artifact artifact_summary.{field}", summary[field])
    for field in ("key_decisions", "open_questions"):
        if field in summary:
            validate_string_list_value(f"artifact artifact_summary.{field}", summary[field])
    if "key_claims" in summary:
        claims = summary["key_claims"]
        if not isinstance(claims, list):
            raise ValueError("artifact artifact_summary.key_claims must be a list when present")
        for index, claim in enumerate(claims):
            if isinstance(claim, str):
                if not claim.strip():
                    raise ValueError(f"artifact artifact_summary.key_claims[{index}] must be non-empty")
                continue
            if not isinstance(claim, dict):
                raise ValueError(f"artifact artifact_summary.key_claims[{index}] must be a string or object")
            if "claim" in claim:
                validate_non_empty_string(
                    f"artifact artifact_summary.key_claims[{index}].claim", claim["claim"]
                )
            boundary = claim.get("evidence_boundary")
            if boundary is not None and boundary not in VALID_ARTIFACT_CLAIM_BOUNDARIES:
                raise ValueError(
                    f"artifact artifact_summary.key_claims[{index}].evidence_boundary "
                    "must be one of: "
                    + ", ".join(sorted(VALID_ARTIFACT_CLAIM_BOUNDARIES))
                )
            if "evidence_refs" in claim:
                validate_string_list_value(
                    f"artifact artifact_summary.key_claims[{index}].evidence_refs",
                    claim["evidence_refs"],
                )
            if "source_entry_refs" in claim:
                validate_source_entry_refs_value(
                    f"artifact artifact_summary.key_claims[{index}].source_entry_refs",
                    claim["source_entry_refs"],
                )


def validate_artifact_last_seen(last_seen: Any) -> None:
    if not isinstance(last_seen, dict):
        raise ValueError("artifact last_seen must be an object when present")
    for field in ("at", "content_hash"):
        if field in last_seen:
            validate_non_empty_string(f"artifact last_seen.{field}", last_seen[field])
    if "exists" in last_seen and not isinstance(last_seen["exists"], bool):
        raise ValueError("artifact last_seen.exists must be a boolean when present")


def validate_artifact_dossier(artifact: dict[str, Any]) -> None:
    if "source_entry_refs" in artifact:
        validate_source_entry_refs_value("artifact source_entry_refs", artifact["source_entry_refs"])
    if "artifact_summary" in artifact:
        validate_artifact_summary(artifact["artifact_summary"])
    if "last_seen" in artifact:
        validate_artifact_last_seen(artifact["last_seen"])
    source_availability = artifact.get("source_availability")
    if source_availability is not None and source_availability not in VALID_ARTIFACT_SOURCE_AVAILABILITY:
        raise ValueError(
            "artifact source_availability must be one of: "
            + ", ".join(sorted(VALID_ARTIFACT_SOURCE_AVAILABILITY))
        )
    deletion_behavior = artifact.get("deletion_behavior")
    if deletion_behavior is not None and deletion_behavior not in VALID_ARTIFACT_DELETION_BEHAVIOR:
        raise ValueError(
            "artifact deletion_behavior must be one of: "
            + ", ".join(sorted(VALID_ARTIFACT_DELETION_BEHAVIOR))
        )


def validate_entry(entry: Any) -> dict[str, Any]:
    if not isinstance(entry, dict):
        raise ValueError("entry must be a JSON object")
    missing = [field for field in REQUIRED_FIELDS if field not in entry]
    if missing:
        raise ValueError(f"entry missing required fields: {', '.join(missing)}")
    if entry["type"] not in VALID_TYPES:
        raise ValueError(f"entry type must be one of: {', '.join(sorted(VALID_TYPES))}")
    if entry["source"] not in VALID_SOURCES:
        raise ValueError(f"entry source must be one of: {', '.join(sorted(VALID_SOURCES))}")
    for field in ("timestamp", "summary", "context", "source", "type"):
        if not isinstance(entry[field], str) or not entry[field].strip():
            raise ValueError(f"entry field must be a non-empty string: {field}")
    for field in (
        "related_docs",
        "evidence_refs",
        "decision_threads",
        "exploration_paths",
        "abandoned_alternatives",
        "open_questions",
        "sync_suggestions",
    ):
        validate_string_list(entry, field)
    if "related_docs" in entry:
        relative_docs = [
            item for item in entry["related_docs"] if not Path(item).expanduser().is_absolute()
        ]
        if relative_docs:
            raise ValueError(
                "entry related_docs must contain absolute paths: "
                + ", ".join(relative_docs)
            )
    for field in ("project_area", "work_stream", "impact", "motivation", "root_cause"):
        if field in entry and (
            not isinstance(entry[field], str) or not entry[field].strip()
        ):
            raise ValueError(f"entry {field} must be a non-empty string when present")
    if "capture_depth" in entry and (
        not isinstance(entry["capture_depth"], str)
        or entry["capture_depth"] not in VALID_CAPTURE_DEPTHS
    ):
        raise ValueError(
            "entry capture_depth must be one of: "
            + ", ".join(sorted(VALID_CAPTURE_DEPTHS))
        )
    if 'correction' in entry:
        from tracework_state import validate_correction
        validate_correction(entry['correction'])
    validate_source_refs(entry)
    validate_lifecycle_transition(entry)
    validate_reporting(entry)
    if "status" in entry and entry["status"] not in VALID_STATUSES:
        raise ValueError(f"entry status must be one of: {', '.join(sorted(VALID_STATUSES))}")
    if "archetype" in entry and entry["archetype"] not in VALID_ARCHETYPES:
        raise ValueError(
            f"entry archetype must be one of: {', '.join(sorted(VALID_ARCHETYPES))}"
        )
    validate_artifact_context(entry)
    if entry["source"] == "arch-doc":
        warn("entry source 'arch-doc' is legacy-only; new producers should use 'session-recap'")
    if entry["source"] == "session-recap" and "archetype" not in entry:
        warn("session-recap entry missing archetype; adaptive-depth consumers may treat it as legacy")
    archetype = entry.get("archetype")
    if isinstance(archetype, str) and archetype in ARCHETYPE_REQUIRED_FIELDS:
        for field in ARCHETYPE_REQUIRED_FIELDS[archetype]:
            if not has_value(entry, field):
                warn(f"{archetype} entry missing recommended field: {field}")
    return entry


def load_entries(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    raw_entries = data if isinstance(data, list) else [data]
    return [validate_entry(entry) for entry in raw_entries]


def _append_entry_list(
    entries: list[dict[str, Any]],
    cwd: Path,
    date_value: str | None,
    vault_override: Path | None,
    slug_override: str | None,
) -> dict[str, Any]:
    cfg, _ = resolve_config(cwd)
    vault = (vault_override or Path(str(cfg["knowledge_vault"]))).resolve()
    from tracework_state import validate_slug, validate_correction, effective_records, entry_hash, entry_id
    slug = validate_slug(slug_override if slug_override is not None else project_slug(cwd, vault))
    week = iso_week(date_value)
    corrections = [entry for entry in entries if 'correction' in entry]
    if corrections:
        if len(entries) != 1:
            raise ValueError('append one correction at a time')
        ref = validate_correction(corrections[0]['correction'])
        week = ref['week']

    # timestamp is work time; captured_at is ingestion time. Historical recovery
    # must provide a timezone-aware source timestamp matching the explicit date.
    now_iso = dt.datetime.now().astimezone().isoformat()
    for entry in entries:
        if corrections:
            entry["captured_at"] = now_iso
            continue
        if date_value:
            occurred = dt.datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00"))
            if occurred.tzinfo is None or occurred.date() != dt.date.fromisoformat(date_value):
                raise ValueError("historical timestamp must include timezone and match --date")
        else:
            entry["timestamp"] = now_iso
        entry["captured_at"] = now_iso

    target_dir = vault / "raw" / "weeks" / week
    target_file = target_dir / f"{slug}.json"
    if target_file.resolve() != target_file:
        raise ValueError("raw storage symlinks cannot establish project ownership")
    target_dir.mkdir(parents=True, exist_ok=True)

    with json_lock(target_file):
        existing: list[Any] = []
        if target_file.exists():
            existing_data = json.loads(target_file.read_text(encoding="utf-8"))
            if not isinstance(existing_data, list):
                raise ValueError(f"target file is not a JSON array: {target_file}")
            existing = existing_data

        if corrections:
            correction = entries[0]['correction']
            ref = correction['target_ref']
            if ref['entry_index'] >= len(existing):
                raise ValueError('correction target missing')
            target = existing[ref['entry_index']]
            if not isinstance(target, dict) or target.get('timestamp') != ref['timestamp'] or entry_hash(target) != correction['target_hash']:
                raise ValueError('correction target timestamp/hash changed')
            if date_value and target['timestamp'][:10] != date_value:
                raise ValueError('correction --date must retain target work date')
            records = [dict(e, _source_week=week, _source_index=i, _source_path=str(target_file))
                       for i, e in enumerate(existing) if isinstance(e, dict)]
            effective, _, diagnostics = effective_records(records, slug)
            key = f"raw:{slug}:{week}:{ref['entry_index']}"
            if diagnostics or key not in {entry_id(e, slug) for e in effective}:
                raise ValueError('correction target is not an unambiguous effective chain tail')
            entries[0]['timestamp'] = target['timestamp']
        existing.extend(entries)
        write_json_atomic(target_file, existing)
    return {
        "week": week,
        "slug": slug,
        "vault": str(vault),
        "path": str(target_file),
        "entries_appended": len(entries),
        "total_entries": len(existing),
    }


def append_entries(
    entry_path: Path,
    cwd: Path,
    date_value: str | None,
    vault_override: Path | None,
    slug_override: str | None,
) -> dict[str, Any]:
    entries = load_entries(entry_path)
    return _append_entry_list(entries, cwd, date_value, vault_override, slug_override)


def validate_artifact(artifact: Any) -> dict[str, Any]:
    if not isinstance(artifact, dict):
        raise ValueError("artifact must be a JSON object")
    missing = [field for field in REQUIRED_ARTIFACT_FIELDS if field not in artifact]
    if missing:
        raise ValueError(f"artifact missing required fields: {', '.join(missing)}")
    for field in REQUIRED_ARTIFACT_FIELDS:
        if field == "status":
            continue
        if not isinstance(artifact[field], str) or not artifact[field].strip():
            raise ValueError(f"artifact field must be a non-empty string: {field}")
    if artifact["artifact_type"] not in VALID_ARTIFACT_TYPES:
        raise ValueError(
            "artifact artifact_type must be one of: "
            + ", ".join(sorted(VALID_ARTIFACT_TYPES))
        )
    if artifact["status"] not in VALID_ARTIFACT_STATUSES:
        raise ValueError(
            "artifact status must be one of: "
            + ", ".join(sorted(VALID_ARTIFACT_STATUSES))
        )
    if not Path(artifact["path"]).expanduser().is_absolute():
        raise ValueError(f"artifact path must be absolute: {artifact['path']}")
    for field in ARTIFACT_LIST_FIELDS:
        if field in artifact:
            if not isinstance(artifact[field], list) or not all(
                isinstance(item, str) for item in artifact[field]
            ):
                raise ValueError(f"artifact {field} must be a list of strings when present")
    if "repo_relative_path" in artifact and (
        not isinstance(artifact["repo_relative_path"], str)
        or not artifact["repo_relative_path"].strip()
    ):
        raise ValueError("artifact repo_relative_path must be a non-empty string when present")
    if "superseded_by" in artifact and artifact["superseded_by"] is not None:
        if not isinstance(artifact["superseded_by"], str) or not artifact["superseded_by"].strip():
            raise ValueError("artifact superseded_by must be a non-empty string or null")
    validate_artifact_dossier(artifact)
    return artifact


def load_artifact(path: Path) -> dict[str, Any]:
    return validate_artifact(json.loads(path.read_text(encoding="utf-8")))


def _upsert_artifact_data(
    artifact: dict[str, Any],
    cwd: Path,
    vault_override: Path | None,
    slug_override: str | None,
) -> dict[str, Any]:
    from tracework_state import validate_slug

    cfg, _ = resolve_config(cwd)
    vault = (vault_override or Path(str(cfg["knowledge_vault"]))).expanduser().resolve()
    slug = validate_slug(slug_override if slug_override is not None else project_slug(cwd, vault))
    target_dir = vault / "raw" / "artifacts"
    target_file = target_dir / f"{slug}.json"
    if target_file.is_symlink() or target_file.resolve() != target_file:
        raise ValueError("raw storage symlinks cannot establish project ownership")
    target_dir.mkdir(parents=True, exist_ok=True)

    with json_lock(target_file):
        existing: list[Any] = []
        if target_file.exists():
            existing_data = json.loads(target_file.read_text(encoding="utf-8"))
            if not isinstance(existing_data, list):
                raise ValueError(f"target file is not a JSON array: {target_file}")
            existing = existing_data

        action = "created"
        for index, item in enumerate(existing):
            if isinstance(item, dict) and item.get("id") == artifact["id"]:
                existing[index] = artifact
                action = "updated"
                break
        else:
            existing.append(artifact)

        write_json_atomic(target_file, existing)
    return {
        "slug": slug,
        "path": str(target_file),
        "artifact_id": artifact["id"],
        "action": action,
        "total_artifacts": len(existing),
    }


def upsert_artifact(
    artifact_path: Path,
    cwd: Path,
    vault_override: Path | None,
    slug_override: str | None,
) -> dict[str, Any]:
    artifact = load_artifact(artifact_path)
    return _upsert_artifact_data(artifact, cwd, vault_override, slug_override)


def validate_commitment(item: Any, default_slug: str | None = None) -> dict[str, Any]:
    from tracework_state import timestamp, validate_slug

    if not isinstance(item, dict):
        raise ValueError("commitment must be a JSON object")
    target_week = item.get("target_week")
    if not isinstance(target_week, str) or not re.fullmatch(r"\d{4}-W\d{2}", target_week):
        raise ValueError("commitment target_week must match YYYY-Www")
    dt.date.fromisocalendar(int(target_week[:4]), int(target_week[6:]), 1)

    statement = item.get("statement")
    validate_non_empty_string("commitment statement", statement)

    commitment_state = item.get("commitment_state")
    if commitment_state not in VALID_COMMITMENT_STATES:
        raise ValueError(
            "commitment commitment_state must be one of: "
            + ", ".join(sorted(VALID_COMMITMENT_STATES))
        )

    slug_value = item["project_slug"] if "project_slug" in item else default_slug
    slug = validate_slug(slug_value)

    if "id" in item and item["id"] is not None:
        validate_non_empty_string("commitment id", item["id"])
        commitment_id = item["id"].strip()
    else:
        commitment_id = f"{slug}:{target_week}:{slugify(statement)[:32]}"

    for field in ("closure_criterion", "source"):
        if field in item and item[field] is not None:
            validate_non_empty_string(f"commitment {field}", item[field])

    if "status" in item and item["status"] is not None:
        if item["status"] not in VALID_COMMITMENT_STATUSES:
            raise ValueError(
                "commitment status must be one of: "
                + ", ".join(sorted(VALID_COMMITMENT_STATUSES))
            )

    if "recorded_at" in item and item["recorded_at"] is not None:
        validate_non_empty_string("commitment recorded_at", item["recorded_at"])
        timestamp(item["recorded_at"])
        recorded_at = item["recorded_at"]
    else:
        recorded_at = dt.datetime.now().astimezone().isoformat()

    normalized = dict(item)
    normalized["id"] = commitment_id
    normalized["project_slug"] = slug
    normalized["target_week"] = target_week
    normalized["statement"] = statement.strip()
    normalized["commitment_state"] = commitment_state
    normalized["recorded_at"] = recorded_at
    return normalized


def upsert_commitments(
    commitments_input: Path | list[dict[str, Any]] | dict[str, Any],
    cwd: Path,
    vault_override: Path | None = None,
    slug_override: str | None = None,
) -> dict[str, Any]:
    from tracework_state import validate_slug

    cwd = cwd.expanduser().resolve()
    cfg, _ = resolve_config(cwd)
    vault = (vault_override or Path(str(cfg["knowledge_vault"]))).expanduser().resolve()
    slug = validate_slug(slug_override if slug_override is not None else project_slug(cwd, vault))

    if isinstance(commitments_input, Path):
        loaded = json.loads(commitments_input.read_text(encoding="utf-8"))
    else:
        loaded = commitments_input

    if isinstance(loaded, dict):
        raw_items: list[Any] = [loaded]
    elif isinstance(loaded, list):
        raw_items = loaded
    else:
        raise ValueError("commitments must be a JSON object or array")

    items = [validate_commitment(item, default_slug=slug) for item in raw_items]
    target_dir = vault / "raw" / "commitments"
    target_file = target_dir / f"{slug}.json"
    if target_file.resolve() != target_file:
        raise ValueError("raw storage symlinks cannot establish project ownership")
    target_dir.mkdir(parents=True, exist_ok=True)

    with json_lock(target_file):
        existing: list[Any] = []
        if target_file.exists():
            existing_data = json.loads(target_file.read_text(encoding="utf-8"))
            if not isinstance(existing_data, list):
                raise ValueError(f"target file is not a JSON array: {target_file}")
            existing = existing_data

        for item in items:
            for index, row in enumerate(existing):
                if isinstance(row, dict) and (
                    row.get("id") == item["id"]
                    or (
                        row.get("target_week") == item["target_week"]
                        and row.get("statement") == item["statement"]
                    )
                ):
                    existing[index] = item
                    break
            else:
                existing.append(item)

        write_json_atomic(target_file, existing)
    return {
        "slug": slug,
        "path": str(target_file),
        "upserted": len(items),
        "total_commitments": len(existing),
    }


def read_project_commitments(
    vault: Path,
    slug: str,
    start: str | None = None,
    end: str | None = None,
    as_of: str | None = None,
) -> list[dict[str, Any]]:
    from tracework_state import timestamp, validate_slug

    validate_slug(slug)
    target_file = Path(vault).resolve() / "raw" / "commitments" / f"{slug}.json"
    if not target_file.exists() and not target_file.is_symlink():
        return []
    if target_file.resolve() != target_file:
        raise ValueError("raw storage symlinks cannot establish project ownership")
    data = json.loads(target_file.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"commitments file is not an array: {target_file}")

    cutoff = timestamp(as_of) if as_of else None
    start_date = dt.date.fromisoformat(start) if start else None
    end_date = dt.date.fromisoformat(end) if end else None
    prev_week_monday = (
        dt.date.fromisocalendar(*start_date.isocalendar()[:2], 1) - dt.timedelta(days=7)
        if start_date
        else None
    )

    result: list[dict[str, Any]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        if cutoff is not None:
            rec = item.get("recorded_at")
            if rec:
                if timestamp(rec) > cutoff:
                    continue
        if start_date is not None or end_date is not None:
            tw = item.get("target_week")
            if not isinstance(tw, str) or not re.fullmatch(r"\d{4}-W\d{2}", tw):
                continue
            w_start = dt.date.fromisocalendar(int(tw[:4]), int(tw[6:]), 1)
            w_end = dt.date.fromisocalendar(int(tw[:4]), int(tw[6:]), 7)
            if prev_week_monday is not None and w_end < prev_week_monday:
                continue
            if end_date is not None and w_start > end_date:
                continue
        result.append(item)
    return result


def _lookup_registry_by_slug(vault: Path | None, slug: str) -> dict[str, Any] | None:
    if vault is None:
        return None
    registry_path = vault / "raw" / "projects.json"
    if not registry_path.exists():
        return None
    try:
        projects = json.loads(registry_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(projects, list):
        return None
    for row in projects:
        if isinstance(row, dict) and row.get("slug") == slug:
            return row
    return None


def register_project(
    cwd: Path,
    vault_override: Path | None,
    name: str | None,
    slug_override: str | None,
    priority: str | None,
    reporting_group: str | None,
    no_path: bool = False,
) -> dict[str, Any]:
    from tracework_state import validate_slug

    cfg, _ = resolve_config(cwd)
    vault = vault_override or Path(str(cfg["knowledge_vault"]))
    slug = validate_slug(slug_override if slug_override is not None else project_slug(cwd, vault))
    project_name = name or slug.replace("-", " ").title()
    configured_group = cfg.get("profile", {}).get("reporting_group") if isinstance(cfg.get("profile"), dict) else None
    if reporting_group is not None:
        validate_non_empty_string("reporting_group", reporting_group)
    if configured_group is not None and not no_path:
        validate_non_empty_string("reporting_group", configured_group)
    project_path = None if no_path else str(cwd.resolve())

    target_dir = vault / "raw"
    target_dir.mkdir(parents=True, exist_ok=True)
    target_file = target_dir / "projects.json"

    with json_lock(target_file):
        existing: list[dict[str, Any]] = []
        if target_file.exists():
            data = json.loads(target_file.read_text(encoding="utf-8"))
            if not isinstance(data, list):
                raise ValueError(f"target file is not a JSON array: {target_file}")
            existing = data

        path_idx: int | None = None
        slug_idx: int | None = None
        for index, item in enumerate(existing):
            if not isinstance(item, dict):
                continue
            item_path = item.get("path")
            if (not no_path) and isinstance(item_path, str) and item_path.strip() and same_path(item_path, cwd):
                if path_idx is None:
                    path_idx = index
            if item.get("slug") == slug:
                if slug_idx is None:
                    slug_idx = index

        if path_idx is not None and slug_idx is not None and path_idx != slug_idx:
            raise ValueError(f"project slug {slug!r} already belongs to another registered project")

        if path_idx is None and slug_idx is not None and not no_path:
            existing_path = existing[slug_idx].get("path")
            if isinstance(existing_path, str) and existing_path.strip() and not same_path(existing_path, cwd):
                raise ValueError(f"project slug {slug!r} is already registered at a different path: {existing_path}")

        target_idx = path_idx if path_idx is not None else slug_idx
        updated = target_idx is not None
        final_path = project_path

        if target_idx is not None:
            item = existing[target_idx]
            existing_group = item.get("reporting_group") if isinstance(item.get("reporting_group"), str) and item["reporting_group"].strip() else None
            # Preserve existing reporting_group when attaching a path to an existing pathless project
            # unless an explicit --reporting-group override was provided.
            if reporting_group:
                resolved_group = reporting_group.strip()
            elif path_idx is None and slug_idx is not None:
                resolved_group = existing_group or (configured_group.strip() if (not no_path and isinstance(configured_group, str) and configured_group.strip()) else None)
            else:
                resolved_group = (configured_group.strip() if (not no_path and isinstance(configured_group, str) and configured_group.strip()) else None) or existing_group

            if not name and isinstance(item.get("name"), str) and item["name"].strip():
                project_name = item["name"].strip()
            item["name"] = project_name
            item["slug"] = slug
            if project_path is not None:
                item["path"] = project_path
                final_path = project_path
            else:
                final_path = item.get("path")
                if "path" not in item:
                    item["path"] = None
            if priority:
                item["priority"] = priority
            if resolved_group:
                item["reporting_group"] = resolved_group
        else:
            resolved_group = reporting_group.strip() if reporting_group else (
                configured_group.strip() if (not no_path and isinstance(configured_group, str) and configured_group.strip()) else None
            )
            entry: dict[str, Any] = {
                "name": project_name,
                "slug": slug,
                "path": project_path,
            }
            if priority:
                entry["priority"] = priority
            if resolved_group:
                entry["reporting_group"] = resolved_group
            existing.append(entry)

        write_json_atomic(target_file, existing)
    return {
        "action": "updated" if updated else "registered",
        "name": project_name,
        "slug": slug,
        "path": final_path,
        "reporting_group": resolved_group or "unassigned",
        "total_projects": len(existing),
    }


def _resolve_git_snapshot(cwd: Path) -> dict[str, str] | None:
    try:
        top = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=True,
        )
        head = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD^{commit}"],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=True,
        )
        top_str = top.stdout.strip()
        commit_str = head.stdout.strip()
        if top_str and commit_str:
            return {
                "type": REPOSITORY_SNAPSHOT_TYPE,
                "ref": commit_str,
                "path": str(Path(top_str).expanduser().resolve()),
            }
    except (subprocess.SubprocessError, OSError, ValueError):
        pass
    return None


def prepare_capture(
    cwd: Path,
    date_value: str | None = None,
    vault_override: Path | None = None,
    slug_override: str | None = None,
) -> dict[str, Any]:
    from tracework_state import read_view, validate_slug

    cwd = cwd.expanduser().resolve()
    cfg, sources = resolve_config(cwd)
    vault_val = vault_override or cfg.get("knowledge_vault")
    vault = Path(vault_val).expanduser().resolve() if vault_val else None
    slug = validate_slug(slug_override if slug_override is not None else project_slug(cwd, vault))

    identity = resolve_cwd_project_identity(cwd, vault_override=vault)
    project_config = find_project_config(cwd)
    root = Path(identity["project_root"]) if isinstance(identity.get("project_root"), str) else (
        project_config.parent.parent if project_config else next(
            (path for path in (cwd, *cwd.parents) if (path / ".git").exists()),
            cwd,
        )
    )
    registry_row = _lookup_registry_by_slug(vault, slug) if slug_override else None
    reporting_group = _resolve_project_reporting_group(cwd, vault, slug_override=slug_override)

    if date_value is not None:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_value):
            raise ValueError("date must be YYYY-MM-DD")
        dt.date.fromisoformat(date_value)
        target_date = date_value
        repository_snapshot = None
    else:
        target_date = dt.date.today().isoformat()
        if slug_override:
            reg_path = registry_row.get("path") if isinstance(registry_row, dict) else None
            cwd_own_slug = project_slug(cwd, vault)
            if (isinstance(reg_path, str) and reg_path.strip() and same_path(reg_path, root)) or (
                registry_row is None and slug_override == cwd_own_slug
            ):
                repository_snapshot = _resolve_git_snapshot(cwd)
            else:
                repository_snapshot = None
        else:
            repository_snapshot = _resolve_git_snapshot(cwd)

    target_week = iso_week(target_date)
    active_work_streams: list[str] = []
    open_states: list[dict[str, Any]] = []
    active_commitments: list[dict[str, Any]] = []
    continuity_checked = False

    if vault is not None and reporting_group != "unassigned":
        end_date = dt.date.fromisoformat(target_date)
        start_28d = (end_date - dt.timedelta(days=27)).isoformat()
        view = read_view(vault, slug, start_28d, target_date)
        seen_streams: set[str] = set()
        for entry in view.get("entries", []):
            if not isinstance(entry, dict):
                continue
            reporting = entry.get("reporting") if isinstance(entry.get("reporting"), dict) else {}
            ws = entry.get("work_stream") or reporting.get("work_stream")
            if isinstance(ws, str) and ws.strip() and ws.strip() not in seen_streams:
                seen_streams.add(ws.strip())
                active_work_streams.append(ws.strip())
        open_states = [
            state for state in view.get("states", [])
            if isinstance(state, dict) and state.get("state") in {"open", "identified", "proposed", "conflict"}
        ]
        active_commitments = read_project_commitments(vault, slug, start_28d, target_date)
        continuity_checked = True

    return {
        "config": cfg,
        "sources": sources,
        "vault": str(vault) if vault is not None else None,
        "project_slug": slug,
        "reporting_group": reporting_group,
        "target_date": target_date,
        "target_week": target_week,
        "repository_snapshot": repository_snapshot,
        "active_work_streams": active_work_streams,
        "open_states": open_states,
        "active_commitments": active_commitments,
        "continuity_checked": continuity_checked,
    }


def _resolve_project_reporting_group(
    cwd: Path,
    vault: Path | None,
    slug_override: str | None = None,
) -> str:
    if slug_override is not None:
        if vault is not None:
            matched = _lookup_registry_by_slug(vault, slug_override)
            if isinstance(matched, dict):
                matched_path = matched.get("path")
                if isinstance(matched_path, str) and matched_path.strip():
                    try:
                        candidate = Path(matched_path).expanduser()
                        if candidate.is_absolute():
                            local_cfg_path = candidate / ".tracework" / "config.yaml"
                            if local_cfg_path.is_file():
                                local_cfg = load_yaml_config(local_cfg_path)
                                local_profile = local_cfg.get("profile") if isinstance(local_cfg.get("profile"), dict) else {}
                                local_group = local_profile.get("reporting_group")
                                return local_group.strip() if isinstance(local_group, str) and local_group.strip() else "unassigned"
                    except (ValueError, OSError, UnicodeDecodeError):
                        return "unassigned"
                reg_group = matched.get("reporting_group")
                if isinstance(reg_group, str) and reg_group.strip():
                    return reg_group.strip()
                return "unassigned"
        if slug_override != project_slug(cwd, vault):
            return "unassigned"

    identity = resolve_cwd_project_identity(cwd, vault_override=vault)
    group = identity.get("reporting_group")
    return group.strip() if isinstance(group, str) and group.strip() else "unassigned"


def _select_top_summary(entries: list[dict[str, Any]]) -> str:
    if not entries:
        return ""
    for entry in entries:
        if entry.get("archetype") == "decision":
            return str(entry.get("summary") or "")
    for entry in entries:
        impact = entry.get("impact")
        if isinstance(impact, str) and impact.strip():
            return str(entry.get("summary") or "")
    return str(entries[0].get("summary") or "")


def _has_durable_locator(artifact: dict[str, Any]) -> bool:
    if artifact.get("source_availability") == "missing":
        return False
    last_seen = artifact.get("last_seen")
    if isinstance(last_seen, dict) and last_seen.get("exists") is False:
        return False
    path_val = artifact.get("path")
    if isinstance(path_val, str) and path_val.strip() and Path(path_val).expanduser().exists():
        return True
    for ref in artifact.get("evidence_refs") or []:
        if isinstance(ref, str) and (ref.startswith(("http://", "https://", "commit:")) or re.fullmatch(r"[0-9a-fA-F]{7,64}", ref)):
            return True
    return False


def format_capture_receipt(
    slug: str,
    week_label: str,
    entries: list[dict[str, Any]],
    artifacts: list[dict[str, Any]],
    commitments: list[dict[str, Any]],
    reporting_group: str,
    capture_depth: str | None,
    risks: int,
    open_questions: int,
    abandoned_alternatives: int,
    mode: str = "session",
) -> str:
    depth_label = capture_depth or "standard"
    count = len(entries)
    maintenance_only = bool(entries) and all(e.get("archetype") == "maintenance" for e in entries)
    if count > 0:
        lines = [
            f"已记录 {count} 条进展 -> {slug} ({week_label})",
            f"depth={depth_label}",
        ]
    else:
        lines = [
            f"已记录 {len(commitments)} 条目标 / {len(artifacts)} 个 artifact -> {slug} ({week_label})",
            f"depth={depth_label}",
        ]
    top_summary = _select_top_summary(entries)
    if not top_summary and commitments:
        top_summary = str(commitments[0].get("statement") or "")
    if top_summary:
        lines.extend(["", top_summary])
    parts: list[str] = []
    if mode == "checkpoint":
        if risks > 0 or abandoned_alternatives > 0:
            if risks > 0:
                parts.append(f"{risks} 个风险" if maintenance_only else f"⚠️ {risks} 个风险")
            if open_questions > 0:
                parts.append(f"{open_questions} 个开放问题" if maintenance_only else f"❓ {open_questions} 个开放问题")
            if abandoned_alternatives > 0:
                parts.append(f"{abandoned_alternatives} 个放弃方案" if maintenance_only else f"🔄 {abandoned_alternatives} 个放弃方案")
        elif open_questions > 0:
            parts.append(f"{open_questions} 个开放问题" if maintenance_only else f"❓ {open_questions} 个开放问题")
    else:
        if risks > 0:
            parts.append(f"{risks} 个风险" if maintenance_only else f"⚠️ {risks} 个风险")
        if open_questions > 0:
            parts.append(f"{open_questions} 个开放问题" if maintenance_only else f"❓ {open_questions} 个开放问题")
        if abandoned_alternatives > 0:
            parts.append(f"{abandoned_alternatives} 个放弃方案" if maintenance_only else f"🔄 {abandoned_alternatives} 个放弃方案")
    if parts:
        lines.append(" · ".join(parts))
    for artifact in artifacts:
        if artifact.get("deletion_behavior") == "source_required" and not _has_durable_locator(artifact):
            title = artifact.get("title") or artifact.get("id") or "artifact"
            lines.append(f"⚠️ {title} 缺少 durable locator；删除唯一 local source 后将无法重建精确架构或设计机制")
    scope = reporting_group if reporting_group and reporting_group != "unassigned" else "local"
    if mode == "checkpoint":
        lines.append("→ 已记入本周证据")
    elif scope == "local":
        lines.append("→ 已记入本周 local 证据；配置 reporting_group 后可进入 work/personal 分区报告")
    else:
        lines.append(f"→ 可进入本周 {scope} 报告主线候选；需要时运行 /tracework:weekly 或「写周报」")
    return "\n".join(lines)


def commit_capture(
    payload_path: Path,
    cwd: Path,
    date_value: str | None = None,
    vault_override: Path | None = None,
    slug_override: str | None = None,
    cleanup: bool = True,
    mode: str | None = None,
) -> dict[str, Any]:
    from tracework_state import validate_slug

    cwd = cwd.expanduser().resolve()
    cfg, _ = resolve_config(cwd)
    vault = (vault_override or Path(str(cfg["knowledge_vault"]))).expanduser().resolve()
    slug = validate_slug(slug_override if slug_override is not None else project_slug(cwd, vault))
    reporting_group = _resolve_project_reporting_group(cwd, vault, slug_override=slug_override)

    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    payload_mode = None
    if isinstance(payload, list):
        raw_entries = payload
        raw_artifacts: list[Any] = []
        raw_commitments: list[Any] = []
        do_register = True
    elif isinstance(payload, dict):
        payload_mode = payload.get("mode")
        is_bundle = any(
            k in payload for k in ("entries", "artifacts", "commitments", "register_project")
        ) and not all(k in payload for k in REQUIRED_FIELDS)
        if is_bundle:
            raw_entries = payload.get("entries") if payload.get("entries") is not None else []
            raw_artifacts = payload.get("artifacts") if payload.get("artifacts") is not None else []
            raw_commitments = payload.get("commitments") if payload.get("commitments") is not None else []
            if not isinstance(raw_entries, list):
                raise ValueError("capture bundle entries must be a list")
            if not isinstance(raw_artifacts, list):
                raise ValueError("capture bundle artifacts must be a list")
            if not isinstance(raw_commitments, list):
                raise ValueError("capture bundle commitments must be a list")
            do_register = payload.get("register_project", True) is not False
        else:
            raw_entries = [payload]
            raw_artifacts = []
            raw_commitments = []
            do_register = True
    else:
        raise ValueError("capture payload must be a JSON object or array")

    resolved_mode = (mode or payload_mode or "session")
    if resolved_mode not in {"session", "checkpoint"}:
        raise ValueError("commit-capture mode must be 'session' or 'checkpoint'")

    validated_entries = [validate_entry(entry) for entry in raw_entries]
    validated_artifacts = [validate_artifact(artifact) for artifact in raw_artifacts]
    validated_commitments = [validate_commitment(item, default_slug=slug) for item in raw_commitments]

    entries_result: dict[str, Any] | None = None
    if validated_entries:
        entries_result = _append_entry_list(validated_entries, cwd, date_value, vault, slug)

    artifact_cfg = cfg.get("artifact_index")
    artifact_enabled = artifact_cfg.get("enabled", True) is not False if isinstance(artifact_cfg, dict) else True
    artifacts_results: list[dict[str, Any]] = []
    if validated_artifacts and artifact_enabled:
        artifacts_results = [_upsert_artifact_data(artifact, cwd, vault, slug) for artifact in validated_artifacts]

    commitments_result: dict[str, Any] | None = None
    if validated_commitments:
        commitments_result = upsert_commitments(validated_commitments, cwd, vault, slug)

    source_warnings: list[str] = []
    registration: dict[str, Any] | None = None
    if do_register:
        try:
            existing_by_slug = _lookup_registry_by_slug(vault, slug) if slug_override else None
            if existing_by_slug is not None:
                registration = {
                    "action": "existing",
                    "name": existing_by_slug.get("name") or slug,
                    "slug": slug,
                    "path": existing_by_slug.get("path"),
                    "reporting_group": reporting_group,
                }
            else:
                cwd_own_slug = project_slug(cwd, vault)
                pathless = bool(slug_override) and (
                    slug_override != cwd_own_slug or find_project_config(cwd) is None
                )
                registration = register_project(cwd, vault, None, slug, None, None, no_path=pathless)
        except Exception as exc:
            source_warnings.append(f"register_project skipped: {exc}")

    risks = sum(1 for e in validated_entries if e.get("type") == "risk" or e.get("status") == "risk")
    open_questions = sum(len(e.get("open_questions") or []) for e in validated_entries)
    abandoned_alternatives = sum(len(e.get("abandoned_alternatives") or []) for e in validated_entries)
    depths = [e.get("capture_depth") for e in validated_entries if e.get("capture_depth")]
    depth_rank = {"lite": 0, "standard": 1, "deep": 2}
    capture_depth = max(depths, key=lambda d: depth_rank.get(d, -1)) if depths else None
    top_summary = _select_top_summary(validated_entries)
    signal_counts = {
        "risks": risks,
        "open_questions": open_questions,
        "abandoned_alternatives": abandoned_alternatives,
        "capture_depth": capture_depth,
        "top_summary": top_summary,
        "source_warnings": source_warnings,
    }

    week_label = entries_result["week"] if entries_result else iso_week(date_value)
    receipt = (
        f"Vault updated ({slug}, {week_label}): "
        f"{len(validated_entries)} entries, {len(artifacts_results)} artifacts, "
        f"{len(validated_commitments)} commitments "
        f"[risks={risks}, open_questions={open_questions}, abandoned_alternatives={abandoned_alternatives}]"
    )
    formatted_receipt = format_capture_receipt(
        slug=slug,
        week_label=week_label,
        entries=validated_entries,
        artifacts=validated_artifacts,
        commitments=validated_commitments,
        reporting_group=reporting_group,
        capture_depth=capture_depth,
        risks=risks,
        open_questions=open_questions,
        abandoned_alternatives=abandoned_alternatives,
        mode=resolved_mode,
    )

    if cleanup:
        try:
            payload_path.unlink()
        except FileNotFoundError:
            pass

    return {
        "slug": slug,
        "reporting_group": reporting_group,
        "mode": resolved_mode,
        "vault": str(vault),
        "entries_result": entries_result,
        "artifacts_results": artifacts_results,
        "commitments_result": commitments_result,
        "registration": registration,
        "signal_counts": signal_counts,
        "receipt": receipt,
        "formatted_receipt": formatted_receipt,
        "cleaned_up": bool(cleanup),
    }


def build_schema() -> dict[str, Any]:
    return {
        "schema_version": "tracework.schema.v1",
        "vault_layout": {
            "registry": "raw/projects.json",
            "weeks": "raw/weeks/YYYY-WNN/{slug}.json",
            "artifacts": "raw/artifacts/{slug}.json",
            "commitments": "raw/commitments/{slug}.json",
            "months": "raw/months/YYYY-MM/{signals,skeleton}.json",
        },
        "entry": {
            "required_fields": list(REQUIRED_FIELDS),
            "optional_fields": [
                "capture_depth",
                "archetype",
                "status",
                "project_area",
                "work_stream",
                "impact",
                "motivation",
                "root_cause",
                "related_docs",
                "evidence_refs",
                "decision_threads",
                "exploration_paths",
                "abandoned_alternatives",
                "open_questions",
                "sync_suggestions",
                "source_refs",
                "lifecycle_transition",
                "artifact_context",
                "reporting",
                "correction",
            ],
            "types": sorted(VALID_TYPES),
            "sources": sorted(VALID_SOURCES),
            "new_entry_source": "session-recap",
            "statuses": sorted(VALID_STATUSES),
            "capture_depths": sorted(VALID_CAPTURE_DEPTHS),
            "archetypes": sorted(VALID_ARCHETYPES),
            "archetype_expected_fields": {k: list(v) for k, v in ARCHETYPE_REQUIRED_FIELDS.items()},
            "reporting": {
                "outcome_kinds": sorted(VALID_REPORTING_OUTCOME_KINDS),
                "impact_boundaries": sorted(VALID_REPORTING_IMPACT_BOUNDARIES),
                "evidence_boundaries": sorted(VALID_REPORTING_EVIDENCE_BOUNDARIES),
                "hard_signal_kinds": sorted(VALID_REPORTING_HARD_SIGNAL_KINDS),
                "forbidden_keys": sorted(FORBIDDEN_REPORTING_ID_KEYS),
            },
            "lifecycle_states": {k: sorted(v) for k, v in VALID_LIFECYCLE_STATES.items()},
            "artifact_context_required_fields": ["artifact_path", "scope", "delta", "source_of_truth"],
            "nested_shapes": {
                "reporting": {
                    "outcome_candidate": {"kind": "outcome|progress|activity", "statement": "string"},
                    "impact_boundary": "observed|expected|unknown",
                    "evidence_boundary": "verified|recorded|limited",
                    "evidence_gap": "string",
                },
                "source_refs": [
                    {
                        "type": "commit|repository_snapshot|issue|eval|doc|conversation|other",
                        "ref": "string (full SHA for repository_snapshot)",
                        "path": "string? (absolute path; required for repository_snapshot)",
                        "url": "string?",
                        "note": "string?",
                        "timestamp": "ISO8601?",
                    }
                ],
                "lifecycle_transition": {
                    "subject": "string (e.g. risk:raw:..., open_question:raw:..., decision:..., artifact:...)",
                    "from": "string",
                    "to": "string",
                    "reason": "string",
                },
                "artifact_context": [
                    {
                        "artifact_path": "string (absolute)",
                        "scope": "string",
                        "delta": "string",
                        "open_questions": ["string"],
                        "source_of_truth": ["string"],
                    }
                ],
                "correction": {
                    "operation": "replace|retract",
                    "target_ref": {"week": "YYYY-WNN", "entry_index": "int", "timestamp": "ISO8601"},
                    "target_hash": "sha256 hex",
                    "reason": "string",
                },
            },
        },
        "artifact": {
            "required_fields": list(REQUIRED_ARTIFACT_FIELDS),
            "optional_fields": [
                "repo_relative_path",
                *ARTIFACT_LIST_FIELDS,
                "source_entry_refs",
                "artifact_summary",
                "last_seen",
                "source_availability",
                "deletion_behavior",
                "superseded_by",
            ],
            "types": sorted(VALID_ARTIFACT_TYPES),
            "statuses": sorted(VALID_ARTIFACT_STATUSES),
            "source_availability": sorted(VALID_ARTIFACT_SOURCE_AVAILABILITY),
            "deletion_behavior": sorted(VALID_ARTIFACT_DELETION_BEHAVIOR),
            "claim_boundaries": sorted(VALID_ARTIFACT_CLAIM_BOUNDARIES),
            "nested_shapes": {
                "artifact_summary": {
                    "scope": "string",
                    "non_scope": "string",
                    "key_claims": [{"claim": "string", "evidence_boundary": "navigation_only|recorded_context|direct_evidence", "evidence_refs": ["string"]}],
                    "key_decisions": ["string"],
                    "open_questions": ["string"],
                },
                "last_seen": {"at": "ISO8601", "exists": "bool", "content_hash": "string?"},
                "source_entry_refs": [{"week": "YYYY-WNN", "path": "string", "timestamp": "ISO8601", "entry_index": "int"}],
            },
        },
        "commitment": {
            "required_fields": ["target_week", "statement", "commitment_state", "source"],
            "optional_fields": ["closure_criterion", "status"],
            "states": sorted(VALID_COMMITMENT_STATES),
            "statuses": sorted(VALID_COMMITMENT_STATUSES),
            "sources": ["capture_goal", "weekly_lock"],
        },
    }


def command_schema(_args: argparse.Namespace) -> int:
    print_json(build_schema())
    return 0


def print_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def command_week(args: argparse.Namespace) -> int:
    print(iso_week(args.date))
    return 0


def command_resolve_config(args: argparse.Namespace) -> int:
    cfg, sources = resolve_config(Path(args.cwd))
    print_json({"config": cfg, "sources": sources})
    return 0


def command_project_slug(args: argparse.Namespace) -> int:
    vault = Path(args.vault).expanduser().resolve() if args.vault else None
    print(project_slug(Path(args.cwd), vault))
    return 0


def command_resolve_scope(args: argparse.Namespace) -> int:
    print_json(resolve_scope(Path(args.cwd).expanduser().resolve(), args.scope, args.purpose))
    return 0


def command_read_report(args: argparse.Namespace) -> int:
    result = read_report(Path(args.cwd), args.report, args.start, args.end,
                         args.scope, args.project_slug,
                         Path(args.vault) if args.vault else None, args.as_of)
    print_json(result)
    return 2 if result['status'] == 'blocked' else 0


def command_append_entry(args: argparse.Namespace) -> int:
    vault = Path(args.vault).expanduser().resolve() if args.vault else None
    result = append_entries(
        entry_path=Path(args.entry).expanduser().resolve(),
        cwd=Path(args.cwd).expanduser().resolve(),
        date_value=args.date,
        vault_override=vault,
        slug_override=args.slug,
    )
    print_json(result)
    return 0


def command_upsert_artifact(args: argparse.Namespace) -> int:
    vault = Path(args.vault).expanduser().resolve() if args.vault else None
    result = upsert_artifact(
        artifact_path=Path(args.artifact).expanduser().resolve(),
        cwd=Path(args.cwd).expanduser().resolve(),
        vault_override=vault,
        slug_override=args.slug,
    )
    print_json(result)
    return 0


def command_register_project(args: argparse.Namespace) -> int:
    vault = Path(args.vault).expanduser().resolve() if args.vault else None
    result = register_project(
        cwd=Path(args.cwd).expanduser().resolve(),
        vault_override=vault,
        name=args.name,
        slug_override=args.slug,
        priority=args.priority,
        reporting_group=args.reporting_group,
        no_path=args.no_path,
    )
    print_json(result)
    return 0


def command_upsert_commitments(args: argparse.Namespace) -> int:
    vault = Path(args.vault).expanduser().resolve() if args.vault else None
    result = upsert_commitments(
        commitments_input=Path(args.commitments).expanduser().resolve(),
        cwd=Path(args.cwd).expanduser().resolve(),
        vault_override=vault,
        slug_override=args.slug,
    )
    print_json(result)
    return 0


def command_prepare_capture(args: argparse.Namespace) -> int:
    vault = Path(args.vault).expanduser().resolve() if args.vault else None
    result = prepare_capture(
        cwd=Path(args.cwd).expanduser().resolve(),
        date_value=args.date,
        vault_override=vault,
        slug_override=args.slug,
    )
    print_json(result)
    return 0


def command_commit_capture(args: argparse.Namespace) -> int:
    vault = Path(args.vault).expanduser().resolve() if args.vault else None
    result = commit_capture(
        payload_path=Path(args.payload).expanduser().resolve(),
        cwd=Path(args.cwd).expanduser().resolve(),
        date_value=args.date,
        vault_override=vault,
        slug_override=args.slug,
        cleanup=not args.no_cleanup,
        mode=args.mode,
    )
    print_json(result)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Tracework raw storage helper")
    subparsers = parser.add_subparsers(dest="command", required=True)

    week_parser = subparsers.add_parser("week", help="Print ISO week string")
    week_parser.add_argument("--date", help="Date in YYYY-MM-DD format")
    week_parser.set_defaults(func=command_week)

    config_parser = subparsers.add_parser("resolve-config", help="Resolve Tracework config")
    config_parser.add_argument("--cwd", default=os.getcwd(), help="Project working directory")
    config_parser.set_defaults(func=command_resolve_config)

    scope_parser = subparsers.add_parser("resolve-scope", help="Resolve report or session scope without reading evidence")
    scope_parser.add_argument("--cwd", default=os.getcwd(), help="Project working directory")
    scope_parser.add_argument("--scope", help="Explicit user-requested group or all")
    scope_parser.add_argument("--purpose", choices=["report", "session"], required=True)
    scope_parser.set_defaults(func=command_resolve_scope)

    report_parser = subparsers.add_parser('read-report', help='Read scoped effective facts without writes')
    report_parser.add_argument('--cwd', default=os.getcwd())
    report_parser.add_argument('--report', choices=['daily', 'weekly', 'monthly'], required=True)
    report_parser.add_argument('--start', required=True, help='YYYY-MM-DD')
    report_parser.add_argument('--end', required=True, help='YYYY-MM-DD')
    report_parser.add_argument('--scope', help='Explicit user-selected group or all')
    report_parser.add_argument('--project-slug', action='append', help='Restrict to this project; repeat as needed')
    report_parser.add_argument('--vault', help='Knowledge vault override')
    report_parser.add_argument('--as-of', help='Explicit knowledge cutoff ISO timestamp')
    report_parser.set_defaults(func=command_read_report)

    slug_parser = subparsers.add_parser("project-slug", help="Resolve project slug")
    slug_parser.add_argument("--cwd", default=os.getcwd(), help="Project working directory")
    slug_parser.add_argument("--vault", help="Knowledge vault override")
    slug_parser.set_defaults(func=command_project_slug)

    append_parser = subparsers.add_parser("append-entry", help="Append raw entry JSON")
    append_parser.add_argument("--entry", required=True, help="Path to entry JSON object or array")
    append_parser.add_argument("--cwd", default=os.getcwd(), help="Project working directory")
    append_parser.add_argument("--date", help="Date in YYYY-MM-DD format for target ISO week")
    append_parser.add_argument("--vault", help="Knowledge vault override")
    append_parser.add_argument("--slug", help="Project slug override")
    append_parser.set_defaults(func=command_append_entry)

    artifact_parser = subparsers.add_parser("upsert-artifact", help="Upsert artifact index JSON")
    artifact_parser.add_argument("--artifact", required=True, help="Path to artifact JSON object")
    artifact_parser.add_argument("--cwd", default=os.getcwd(), help="Project working directory")
    artifact_parser.add_argument("--vault", help="Knowledge vault override")
    artifact_parser.add_argument("--slug", help="Project slug override")
    artifact_parser.set_defaults(func=command_upsert_artifact)

    register_parser = subparsers.add_parser("register-project", help="Register project in projects.json")
    register_parser.add_argument("--cwd", default=os.getcwd(), help="Project working directory")
    register_parser.add_argument("--vault", help="Knowledge vault override")
    register_parser.add_argument("--name", help="Human-readable project name")
    register_parser.add_argument("--slug", help="Project slug override")
    register_parser.add_argument("--priority", choices=["core", "supporting", "exploratory"])
    register_parser.add_argument("--reporting-group", help="Reporting partition such as work or personal")
    register_parser.add_argument("--no-path", action="store_true", help="Register a planning-only project without a local repository path")
    register_parser.set_defaults(func=command_register_project)

    commitments_parser = subparsers.add_parser("upsert-commitments", help="Upsert project commitments JSON")
    commitments_parser.add_argument("--commitments", required=True, help="Path to commitment JSON object or array")
    commitments_parser.add_argument("--cwd", default=os.getcwd(), help="Project working directory")
    commitments_parser.add_argument("--vault", help="Knowledge vault override")
    commitments_parser.add_argument("--slug", help="Project slug override")
    commitments_parser.set_defaults(func=command_upsert_commitments)

    prepare_parser = subparsers.add_parser("prepare-capture", help="Resolve capture config, git snapshot, and continuity state")
    prepare_parser.add_argument("--cwd", default=os.getcwd(), help="Project working directory")
    prepare_parser.add_argument("--date", help="Optional target date in YYYY-MM-DD format")
    prepare_parser.add_argument("--vault", help="Knowledge vault override")
    prepare_parser.add_argument("--slug", help="Project slug override")
    prepare_parser.set_defaults(func=command_prepare_capture)

    commit_parser = subparsers.add_parser("commit-capture", help="Atomically commit capture entries, artifacts, and commitments")
    commit_parser.add_argument("--payload", required=True, help="Path to capture payload JSON")
    commit_parser.add_argument("--cwd", default=os.getcwd(), help="Project working directory")
    commit_parser.add_argument("--date", help="Optional historical date in YYYY-MM-DD format")
    commit_parser.add_argument("--vault", help="Knowledge vault override")
    commit_parser.add_argument("--slug", help="Project slug override")
    commit_parser.add_argument("--no-cleanup", action="store_true", help="Keep payload file after successful commit")
    commit_parser.add_argument("--mode", choices=["session", "checkpoint"], help="Capture receipt mode (default: session)")
    commit_parser.set_defaults(func=command_commit_capture)

    schema_parser = subparsers.add_parser("schema", help="Print live JSON schema and allowed enums")
    schema_parser.set_defaults(func=command_schema)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

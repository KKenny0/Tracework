#!/usr/bin/env python3
"""Index, discover metadata for, and normalize local agent sessions for Tracework Capture Day.

The Stop hook and list-day/list-period discovery are strictly metadata-only:
transcript bodies are never emitted during listing and are read only after
scope classification (and user confirmation in Capture Day) passes.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import datetime as dt
import glob
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

import tracework_raw


SCHEMA_VERSION = "tracework.session_index.v1"
MAX_CHUNK_BYTES = 64 * 1024
RUNTIME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,31}$")
NOISE_PREFIXES = (
    "<recommended_plugins>",
    "# AGENTS.md instructions for ",
    "<environment_context>",
    "<permissions instructions>",
    "<apps_instructions>",
    "<skill>",
    "<system-reminder>",
    "<task-notification>",
)


def now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def parse_timestamp(value: Any) -> dt.datetime | None:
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


def timestamp_key(value: str | None) -> float:
    parsed = parse_timestamp(value)
    return parsed.timestamp() if parsed else float("-inf")


def safe_id(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-") or "session"


def validate_runtime(value: str) -> str:
    if not isinstance(value, str) or not RUNTIME_RE.fullmatch(value.strip()):
        raise ValueError(f"invalid runtime identifier: {value!r}")
    return value.strip()


def validate_session_id(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("session_id must be a non-empty string")
    cleaned = value.strip()
    if any(ch in cleaned for ch in ("/", "\\", "\x00", "*", "?", "[", "]")) or ".." in cleaned:
        raise ValueError(f"invalid session_id: {value!r}")
    return cleaned


def index_root() -> Path:
    override = os.environ.get("TRACEWORK_SESSION_INDEX")
    if override:
        return Path(override).expanduser().resolve()
    return Path.home() / ".tracework" / "session-index"


def runtime_name() -> str:
    explicit = os.environ.get("TRACEWORK_SESSION_RUNTIME")
    if explicit and RUNTIME_RE.fullmatch(explicit.strip()):
        return explicit.strip()
    if os.environ.get("PLUGIN_ROOT"):
        return "codex"
    return "claude"


def manifest_path(runtime: str, session_id: str) -> Path:
    return index_root() / validate_runtime(runtime) / f"{safe_id(session_id)}.json"


def read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


@contextmanager
def manifest_lock(runtime: str, session_id: str):
    path = manifest_path(runtime, session_id)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.parent.chmod(0o700)
    with tracework_raw.json_lock(path):
        yield path


def session_scan_settings(cwd: Path) -> tuple[bool, int]:
    cfg, _ = tracework_raw.resolve_config(cwd)
    section = cfg.get("session_scan")
    if not isinstance(section, dict):
        return False, 30
    enabled = section.get("enabled") is True
    retention = section.get("retention_days", 30)
    if not isinstance(retention, int) or retention < 1:
        retention = 30
    return enabled, retention


def clean_expired(retention_days: int) -> None:
    threshold = dt.datetime.now().astimezone() - dt.timedelta(days=retention_days)
    root = index_root()
    if not root.exists():
        return
    for path in root.glob("*/*.json"):
        manifest = read_json(path, {})
        seen = parse_timestamp(manifest.get("last_seen_at")) if isinstance(manifest, dict) else None
        if seen is not None and seen < threshold:
            try:
                path.unlink()
            except OSError:
                pass


def observe() -> int:
    """Best-effort Stop hook. Never block the host session."""
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            return 0
        session_id = payload.get("session_id")
        transcript_path = payload.get("transcript_path")
        cwd_value = payload.get("cwd")
        if not all(isinstance(value, str) and value.strip() for value in (session_id, transcript_path, cwd_value)):
            return 0
        cwd = Path(cwd_value).expanduser().resolve()
        enabled, retention = session_scan_settings(cwd)
        if not enabled:
            return 0

        raw_runtime = payload.get("runtime")
        if isinstance(raw_runtime, str) and RUNTIME_RE.fullmatch(raw_runtime.strip()):
            runtime = raw_runtime.strip()
        else:
            runtime = runtime_name()
        stamp = now_iso()
        with manifest_lock(runtime, session_id) as path:
            manifest = read_json(path, {})
            if not isinstance(manifest, dict) or manifest.get("schema_version") != SCHEMA_VERSION:
                manifest = {
                    "schema_version": SCHEMA_VERSION,
                    "runtime": runtime,
                    "session_id": session_id,
                    "first_seen_at": stamp,
                    "cwd_history": [],
                    "scanned_through": {},
                }
            transcript = Path(transcript_path).expanduser()
            if not transcript.is_absolute():
                transcript = cwd / transcript
            manifest["transcript_path"] = str(transcript.resolve())
            manifest["last_seen_at"] = stamp

            history = manifest.setdefault("cwd_history", [])
            if not isinstance(history, list):
                history = []
                manifest["cwd_history"] = history
            existing = next(
                (item for item in history if isinstance(item, dict) and item.get("cwd") == str(cwd)),
                None,
            )
            if existing is None:
                history.append({"cwd": str(cwd), "first_seen_at": stamp, "last_seen_at": stamp})
            else:
                existing["last_seen_at"] = stamp

            tracework_raw.write_json_atomic(path, manifest)
        clean_expired(retention)
    except Exception:
        return 0
    return 0


def profile_for_cwd(cwd: Path, vault_override: Path | None = None) -> dict[str, Any]:
    return tracework_raw.resolve_cwd_project_identity(cwd, vault_override=vault_override)


def _merge_cwd_histories(
    primary: Any,
    secondary: Any,
) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for source in (primary, secondary):
        if not isinstance(source, list):
            continue
        for item in source:
            if not isinstance(item, dict):
                continue
            cwd_val = item.get("cwd")
            if not isinstance(cwd_val, str) or not cwd_val.strip():
                continue
            norm = cwd_val.strip()
            existing = merged.get(norm)
            if existing is None:
                merged[norm] = dict(item, cwd=norm)
                order.append(norm)
            else:
                f_new = item.get("first_seen_at")
                f_old = existing.get("first_seen_at")
                if isinstance(f_new, str) and (not isinstance(f_old, str) or timestamp_key(f_new) < timestamp_key(f_old)):
                    existing["first_seen_at"] = f_new
                l_new = item.get("last_seen_at")
                l_old = existing.get("last_seen_at")
                if isinstance(l_new, str) and (not isinstance(l_old, str) or timestamp_key(l_new) > timestamp_key(l_old)):
                    existing["last_seen_at"] = l_new
    return [merged[k] for k in order]


def classify_manifest(
    manifest: dict[str, Any],
    scope: str,
    vault_override: Path | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    history = manifest.get("cwd_history")
    if not isinstance(history, list) or not history:
        return None, "missing_cwd"
    profiles: dict[tuple[str, str, str], dict[str, Any]] = {}
    for item in history:
        if not isinstance(item, dict) or not isinstance(item.get("cwd"), str) or not item["cwd"].strip():
            continue
        profile = profile_for_cwd(Path(item["cwd"]).expanduser(), vault_override=vault_override)
        if profile.get("error"):
            return None, str(profile["error"])
        key = (
            str(profile.get("project_root", "")),
            str(profile.get("project_slug", "")),
            str(profile.get("reporting_group", "unassigned")),
        )
        profiles[key] = profile
    if len(profiles) != 1:
        return None, "ambiguous_project_or_group"
    profile = next(iter(profiles.values()))
    group = profile["reporting_group"]
    if group == "unassigned":
        return None, "unassigned"
    if scope != "all" and group != scope:
        return None, "out_of_scope"
    return profile, None


def content_text(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for block in content:
        if isinstance(block, str) and block.strip():
            parts.append(block.strip())
            continue
        if not isinstance(block, dict):
            continue
        block_type = block.get("type")
        if block_type not in {"text", "input_text", "output_text"}:
            continue
        text = block.get("text")
        if isinstance(text, str) and text.strip():
            parts.append(text.strip())
    return "\n\n".join(parts)


def record_message(record: dict[str, Any]) -> tuple[str, str, str] | None:
    timestamp = record.get("timestamp")
    if not isinstance(timestamp, str):
        return None

    if record.get("type") == "response_item":
        payload = record.get("payload")
        if not isinstance(payload, dict) or payload.get("type") != "message":
            return None
        role = payload.get("role")
        text = content_text(payload.get("content"))
    elif record.get("type") in {"user", "assistant"}:
        message = record.get("message")
        if not isinstance(message, dict):
            return None
        role = message.get("role", record.get("type"))
        text = content_text(message.get("content"))
    elif record.get("role") in {"user", "assistant"} and "content" in record:
        # Generic normalized JSONL shape for third-party hooks or adapters.
        role = record.get("role")
        text = content_text(record.get("content"))
    else:
        return None

    if role not in {"user", "assistant"} or not text:
        return None
    stripped = text.lstrip()
    if role == "user" and stripped.startswith(NOISE_PREFIXES):
        return None
    return timestamp, role, text


def normalized_messages(
    path: Path,
    target: dt.date,
    after: str | None,
) -> tuple[list[dict[str, str]], int, int]:
    messages: list[dict[str, str]] = []
    parsed_records = 0
    recognized_messages = 0
    after_key = timestamp_key(after)
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(record, dict):
                continue
            parsed_records += 1
            extracted = record_message(record)
            if extracted is None:
                continue
            recognized_messages += 1
            timestamp, role, text = extracted
            parsed = parse_timestamp(timestamp)
            if parsed is None or parsed.astimezone().date() != target:
                continue
            if parsed.timestamp() <= after_key:
                continue
            message = {"timestamp": parsed.astimezone().isoformat(), "role": role, "text": text}
            if role == "assistant" and messages and messages[-1]["role"] == "assistant":
                messages[-1] = message
            else:
                messages.append(message)
    return messages, recognized_messages, parsed_records


def split_text(text: str, byte_limit: int) -> list[str]:
    if len(text.encode("utf-8")) <= byte_limit:
        return [text]
    parts: list[str] = []
    remaining = text
    while remaining:
        low, high = 1, len(remaining)
        while low < high:
            middle = (low + high + 1) // 2
            if len(remaining[:middle].encode("utf-8")) <= byte_limit:
                low = middle
            else:
                high = middle - 1
        parts.append(remaining[:low])
        remaining = remaining[low:]
    return parts


def chunk_messages(messages: list[dict[str, str]]) -> list[list[dict[str, str]]]:
    expanded: list[dict[str, str]] = []
    for message in messages:
        for index, part in enumerate(split_text(message["text"], MAX_CHUNK_BYTES - 1024), start=1):
            item = dict(message)
            item["text"] = part
            if index > 1:
                item["part"] = str(index)
            expanded.append(item)

    chunks: list[list[dict[str, str]]] = []
    current: list[dict[str, str]] = []
    current_bytes = 2  # JSON list brackets
    for message in expanded:
        message_bytes = len(
            json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        )
        separator_bytes = 1 if current else 0
        if current and current_bytes + separator_bytes + message_bytes > MAX_CHUNK_BYTES:
            chunks.append(current)
            current = [message]
            current_bytes = 2 + message_bytes
        else:
            current.append(message)
            current_bytes += separator_bytes + message_bytes
    if current:
        chunks.append(current)
    return chunks


def source_ref(runtime: str, session_id: str) -> str:
    return f"session:{runtime}:{session_id}"


def raw_watermark(profile: dict[str, Any], runtime: str, session_id: str, target: dt.date) -> str | None:
    vault = profile.get("knowledge_vault")
    slug = profile.get("project_slug")
    if not isinstance(vault, str) or not isinstance(slug, str):
        return None
    path = Path(vault) / "raw" / "weeks" / tracework_raw.iso_week(target.isoformat()) / f"{slug}.json"
    entries = read_json(path, [])
    if not isinstance(entries, list):
        return None
    wanted = source_ref(runtime, session_id)
    timestamps: list[str] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        refs = entry.get("source_refs")
        if not isinstance(refs, list):
            continue
        for ref in refs:
            if not isinstance(ref, dict) or ref.get("type") != "conversation" or ref.get("ref") != wanted:
                continue
            timestamp = ref.get("timestamp")
            parsed = parse_timestamp(timestamp)
            if parsed is not None and parsed.astimezone().date() == target:
                timestamps.append(parsed.astimezone().isoformat())
    return max(timestamps, key=timestamp_key) if timestamps else None


def local_day_start_ts(day: dt.date) -> float:
    return dt.datetime(day.year, day.month, day.day).astimezone().timestamp()


# ---------------------------------------------------------------------------
# Host Session Adapters (strictly read-only, metadata-only discovery)
# ---------------------------------------------------------------------------

class SessionAdapter:
    runtime: str = ""

    def sessions_dir(self) -> Path:
        raise NotImplementedError

    def iter_candidate_files(
        self,
        start_date: dt.date,
        end_date: dt.date,
    ) -> list[Path]:
        raise NotImplementedError

    def scan_file_metadata(
        self,
        path: Path,
        start_date: dt.date,
        end_date: dt.date,
    ) -> dict[str, Any] | None:
        raise NotImplementedError

    def discover(
        self,
        start_date: dt.date,
        end_date: dt.date,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for path in self.iter_candidate_files(start_date, end_date):
            meta = self.scan_file_metadata(path, start_date, end_date)
            if meta is not None:
                results.append(meta)
        return results

    def find_by_id(self, session_id: str, target_date: dt.date | None = None) -> dict[str, Any] | None:
        raise NotImplementedError


def _record_date_stats(
    date_stats: dict[str, dict[str, Any]],
    parsed_dt: dt.datetime,
    role: str,
) -> None:
    d_str = parsed_dt.astimezone().date().isoformat()
    iso = parsed_dt.astimezone().isoformat()
    bucket = date_stats.get(d_str)
    if bucket is None:
        date_stats[d_str] = {
            "turn_count": 1,
            "first_ts": iso,
            "last_ts": iso,
            "_last_role": role,
        }
    else:
        # Collapse consecutive assistant messages just like normalized_messages.
        if not (role == "assistant" and bucket.get("_last_role") == "assistant"):
            bucket["turn_count"] += 1
        bucket["_last_role"] = role
        if timestamp_key(iso) < timestamp_key(bucket["first_ts"]):
            bucket["first_ts"] = iso
        if timestamp_key(iso) > timestamp_key(bucket["last_ts"]):
            bucket["last_ts"] = iso


def _finalize_date_stats(date_stats: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    cleaned: dict[str, dict[str, Any]] = {}
    for d_str, bucket in sorted(date_stats.items()):
        cleaned[d_str] = {
            "turn_count": bucket["turn_count"],
            "first_ts": bucket["first_ts"],
            "last_ts": bucket["last_ts"],
        }
    return cleaned


class ClaudeSessionAdapter(SessionAdapter):
    runtime = "claude"

    def sessions_dir(self) -> Path:
        override = os.environ.get("TRACEWORK_CLAUDE_SESSIONS_DIR")
        if override:
            return Path(override).expanduser().resolve()
        return Path.home() / ".claude" / "projects"

    def iter_candidate_files(
        self,
        start_date: dt.date,
        end_date: dt.date,
    ) -> list[Path]:
        root = self.sessions_dir()
        if not root.is_dir():
            return []
        resolved_root = root.resolve()
        cutoff = local_day_start_ts(start_date)
        candidates: list[Path] = []
        # Depth 2 only (*/*.jsonl): excludes nested subagents/ directories and symlink escapes.
        for path in sorted(root.glob("*/*.jsonl")):
            if not path.is_file():
                continue
            if path.name.startswith("agent-"):
                continue
            try:
                if not path.resolve().is_relative_to(resolved_root):
                    continue
                if path.stat().st_mtime < cutoff:
                    continue
            except OSError:
                continue
            candidates.append(path)
        return candidates

    def scan_file_metadata(
        self,
        path: Path,
        start_date: dt.date,
        end_date: dt.date,
    ) -> dict[str, Any] | None:
        session_id: str | None = None
        cwds: list[str] = []
        seen_cwds: set[str] = set()
        title: str | None = None
        first_seen: str | None = None
        last_seen: str | None = None
        date_stats: dict[str, dict[str, Any]] = {}
        parsed_records = 0
        known_format_records = 0
        checked_sidechain = False

        try:
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(record, dict):
                        continue
                    parsed_records += 1

                    rec_type = record.get("type")
                    if rec_type in {"user", "assistant", "custom-title", "file-history-snapshot", "system", "summary"}:
                        known_format_records += 1

                    if not checked_sidechain and rec_type in {"user", "assistant"}:
                        checked_sidechain = True
                        if record.get("isSidechain") is True:
                            return None

                    sid = record.get("sessionId")
                    if session_id is None and isinstance(sid, str) and sid.strip():
                        session_id = sid.strip()

                    cwd_val = record.get("cwd")
                    if isinstance(cwd_val, str) and cwd_val.strip():
                        norm_cwd = cwd_val.strip()
                        if norm_cwd not in seen_cwds:
                            seen_cwds.add(norm_cwd)
                            cwds.append(norm_cwd)

                    if rec_type == "custom-title":
                        raw_title = record.get("customTitle") or record.get("title") or record.get("summary")
                        if isinstance(raw_title, str) and raw_title.strip():
                            title = raw_title.strip()[:160]

                    ts_raw = record.get("timestamp")
                    parsed_ts = parse_timestamp(ts_raw)
                    if parsed_ts is not None:
                        iso_ts = parsed_ts.astimezone().isoformat()
                        if first_seen is None or timestamp_key(iso_ts) < timestamp_key(first_seen):
                            first_seen = iso_ts
                        if last_seen is None or timestamp_key(iso_ts) > timestamp_key(last_seen):
                            last_seen = iso_ts

                    extracted = record_message(record)
                    if extracted is not None:
                        known_format_records += 1
                        msg_ts, role, _ = extracted
                        msg_dt = parse_timestamp(msg_ts)
                        if msg_dt is not None:
                            msg_date = msg_dt.astimezone().date()
                            if start_date <= msg_date <= end_date:
                                _record_date_stats(date_stats, msg_dt, role)
        except OSError:
            return None

        resolved_id = session_id or path.stem
        if not date_stats:
            if parsed_records > 0 and known_format_records == 0:
                try:
                    mtime_date = dt.datetime.fromtimestamp(path.stat().st_mtime).astimezone().date()
                except OSError:
                    return None
                if start_date <= mtime_date <= end_date:
                    return {
                        "runtime": self.runtime,
                        "session_id": resolved_id,
                        "transcript_path": str(path.resolve()),
                        "cwd_history": [{"cwd": c} for c in cwds],
                        "first_seen_at": first_seen,
                        "last_seen_at": last_seen,
                        "dates": {},
                        "unsupported": True,
                    }
            return None

        return {
            "runtime": self.runtime,
            "session_id": resolved_id,
            "transcript_path": str(path.resolve()),
            "cwd_history": [
                {"cwd": c, "first_seen_at": first_seen, "last_seen_at": last_seen}
                for c in cwds
            ],
            "first_seen_at": first_seen,
            "last_seen_at": last_seen,
            "title": title,
            "dates": _finalize_date_stats(date_stats),
            "unsupported": False,
        }

    def find_by_id(self, session_id: str, target_date: dt.date | None = None) -> dict[str, Any] | None:
        session_id = validate_session_id(session_id)
        root = self.sessions_dir()
        if not root.is_dir():
            return None
        resolved_root = root.resolve()
        start = target_date or (dt.date.today() - dt.timedelta(days=365))
        end = target_date or dt.date.today()

        def is_safe_claude_file(candidate: Path) -> bool:
            if not candidate.is_file() or candidate.name.startswith("agent-"):
                return False
            try:
                resolved = candidate.resolve()
                return resolved.is_relative_to(resolved_root) and candidate.parent.parent.resolve() == resolved_root
            except OSError:
                return False

        # Fast path: filename matches <session_id>.jsonl (glob-escaped)
        patterns = [f"*/{glob.escape(safe_id(session_id))}.jsonl"]
        if session_id != safe_id(session_id):
            patterns.append(f"*/{glob.escape(session_id)}.jsonl")
        seen: set[Path] = set()
        for pat in patterns:
            for path in sorted(root.glob(pat)):
                if not is_safe_claude_file(path):
                    continue
                resolved = path.resolve()
                if resolved in seen:
                    continue
                seen.add(resolved)
                meta = self.scan_file_metadata(path, dt.date(1970, 1, 1), dt.date(2999, 12, 31))
                if meta is not None and meta["session_id"] == session_id:
                    return meta
        # Fallback: scan candidate files overlapping target_date
        for path in self.iter_candidate_files(start, end):
            resolved = path.resolve()
            if resolved in seen:
                continue
            meta = self.scan_file_metadata(path, dt.date(1970, 1, 1), dt.date(2999, 12, 31))
            if meta is not None and meta["session_id"] == session_id:
                return meta
        return None


class CodexSessionAdapter(SessionAdapter):
    runtime = "codex"

    def sessions_dir(self) -> Path:
        override = os.environ.get("TRACEWORK_CODEX_SESSIONS_DIR")
        if override:
            return Path(override).expanduser().resolve()
        return Path.home() / ".codex" / "sessions"

    def iter_candidate_files(
        self,
        start_date: dt.date,
        end_date: dt.date,
    ) -> list[Path]:
        root = self.sessions_dir()
        if not root.is_dir():
            return []
        resolved_root = root.resolve()
        cutoff = local_day_start_ts(start_date)
        seen: set[Path] = set()
        candidates: list[Path] = []

        def add_if_valid(path: Path, check_mtime: bool) -> None:
            if not path.is_file():
                return
            try:
                resolved = path.resolve()
                if not resolved.is_relative_to(resolved_root):
                    return
                if resolved in seen:
                    return
                if check_mtime and path.stat().st_mtime < cutoff:
                    return
            except OSError:
                return
            seen.add(resolved)
            candidates.append(path)

        # 1. Exact YYYY/MM/DD directories in [start_date, end_date]
        day = start_date
        while day <= end_date:
            day_dir = root / f"{day.year:04d}" / f"{day.month:02d}" / f"{day.day:02d}"
            if day_dir.is_dir():
                for path in sorted(day_dir.glob("*.jsonl")):
                    add_if_valid(path, check_mtime=False)
            day += dt.timedelta(days=1)

        # 2. Resumed sessions in earlier directories or flat test layouts
        for pattern in ("*/*/*/*.jsonl", "*.jsonl"):
            for path in sorted(root.glob(pattern)):
                add_if_valid(path, check_mtime=True)

        return sorted(candidates)

    def scan_file_metadata(
        self,
        path: Path,
        start_date: dt.date,
        end_date: dt.date,
    ) -> dict[str, Any] | None:
        session_id: str | None = None
        cwds: list[str] = []
        seen_cwds: set[str] = set()
        title: str | None = None
        first_seen: str | None = None
        last_seen: str | None = None
        date_stats: dict[str, dict[str, Any]] = {}
        parsed_records = 0
        known_format_records = 0

        def add_cwd(val: Any) -> None:
            if isinstance(val, str) and val.strip():
                norm = val.strip()
                if norm not in seen_cwds:
                    seen_cwds.add(norm)
                    cwds.append(norm)

        try:
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(record, dict):
                        continue
                    parsed_records += 1

                    rec_type = record.get("type")
                    payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}
                    if rec_type in {"session_meta", "turn_context", "response_item", "event_msg"}:
                        known_format_records += 1

                    if rec_type == "session_meta":
                        sid = (
                            record.get("session_id")
                            or record.get("id")
                            or payload.get("session_id")
                            or payload.get("id")
                        )
                        if session_id is None and isinstance(sid, str) and sid.strip():
                            session_id = sid.strip()
                        add_cwd(record.get("cwd"))
                        add_cwd(payload.get("cwd"))
                        raw_title = record.get("aiTitle") or payload.get("aiTitle") or record.get("title") or payload.get("title")
                        if isinstance(raw_title, str) and raw_title.strip():
                            title = raw_title.strip()[:160]
                    elif rec_type == "turn_context":
                        add_cwd(record.get("cwd"))
                        add_cwd(payload.get("cwd"))

                    ts_raw = record.get("timestamp") or payload.get("timestamp")
                    parsed_ts = parse_timestamp(ts_raw)
                    if parsed_ts is not None:
                        iso_ts = parsed_ts.astimezone().isoformat()
                        if first_seen is None or timestamp_key(iso_ts) < timestamp_key(first_seen):
                            first_seen = iso_ts
                        if last_seen is None or timestamp_key(iso_ts) > timestamp_key(last_seen):
                            last_seen = iso_ts

                    extracted = record_message(record)
                    if extracted is not None:
                        known_format_records += 1
                        msg_ts, role, _ = extracted
                        msg_dt = parse_timestamp(msg_ts)
                        if msg_dt is not None:
                            msg_date = msg_dt.astimezone().date()
                            if start_date <= msg_date <= end_date:
                                _record_date_stats(date_stats, msg_dt, role)
        except OSError:
            return None

        resolved_id = session_id or path.stem
        if not date_stats:
            if parsed_records > 0 and known_format_records == 0:
                try:
                    mtime_date = dt.datetime.fromtimestamp(path.stat().st_mtime).astimezone().date()
                except OSError:
                    return None
                if start_date <= mtime_date <= end_date:
                    return {
                        "runtime": self.runtime,
                        "session_id": resolved_id,
                        "transcript_path": str(path.resolve()),
                        "cwd_history": [{"cwd": c} for c in cwds],
                        "first_seen_at": first_seen,
                        "last_seen_at": last_seen,
                        "dates": {},
                        "unsupported": True,
                    }
            return None

        return {
            "runtime": self.runtime,
            "session_id": resolved_id,
            "transcript_path": str(path.resolve()),
            "cwd_history": [
                {"cwd": c, "first_seen_at": first_seen, "last_seen_at": last_seen}
                for c in cwds
            ],
            "first_seen_at": first_seen,
            "last_seen_at": last_seen,
            "title": title,
            "dates": _finalize_date_stats(date_stats),
            "unsupported": False,
        }

    def find_by_id(self, session_id: str, target_date: dt.date | None = None) -> dict[str, Any] | None:
        session_id = validate_session_id(session_id)
        root = self.sessions_dir()
        if not root.is_dir():
            return None
        resolved_root = root.resolve()
        seen: set[Path] = set()
        escaped = glob.escape(session_id)
        # Fast path: filename contains session_id (glob-escaped, bounded inside sessions_dir)
        for pattern in (f"*/*/*/*{escaped}*.jsonl", f"*{escaped}*.jsonl"):
            for path in sorted(root.glob(pattern)):
                if not path.is_file():
                    continue
                try:
                    resolved = path.resolve()
                    if not resolved.is_relative_to(resolved_root):
                        continue
                except OSError:
                    continue
                if resolved in seen:
                    continue
                seen.add(resolved)
                meta = self.scan_file_metadata(path, dt.date(1970, 1, 1), dt.date(2999, 12, 31))
                if meta is not None and meta["session_id"] == session_id:
                    return meta
        if target_date is not None:
            for path in self.iter_candidate_files(target_date, target_date):
                resolved = path.resolve()
                if resolved in seen:
                    continue
                meta = self.scan_file_metadata(path, dt.date(1970, 1, 1), dt.date(2999, 12, 31))
                if meta is not None and meta["session_id"] == session_id:
                    return meta
        return None


BUILT_IN_ADAPTERS: dict[str, SessionAdapter] = {
    "claude": ClaudeSessionAdapter(),
    "codex": CodexSessionAdapter(),
}


def _merge_live_cwd_history(manifest: dict[str, Any], runtime: str) -> None:
    """Merge live built-in transcript cwd_history into manifest in place."""
    adapter = BUILT_IN_ADAPTERS.get(runtime)
    tp = manifest.get("transcript_path")
    if adapter is None or not isinstance(tp, str) or not tp.strip():
        return
    try:
        tp_path = Path(tp).expanduser()
        if tp_path.is_file():
            live_meta = adapter.scan_file_metadata(tp_path, dt.date(1970, 1, 1), dt.date(2999, 12, 31))
            if isinstance(live_meta, dict) and live_meta.get("cwd_history"):
                manifest["cwd_history"] = _merge_cwd_histories(
                    manifest.get("cwd_history"),
                    live_meta.get("cwd_history"),
                )
    except OSError:
        pass


def resolve_session_manifest(
    runtime: str,
    session_id: str,
    target_date: dt.date | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """Return (manifest, origin) where origin is 'index' or 'host'. Strictly read-only.

    When an on-disk index manifest exists for a built-in runtime AND its
    transcript file exists on disk, re-scan live host cwd_history so a session
    resumed in another project/group without a Stop hook cannot bypass scope isolation.
    """
    runtime = validate_runtime(runtime)
    session_id = validate_session_id(session_id)
    path = manifest_path(runtime, session_id)
    manifest = read_json(path, {})
    adapter = BUILT_IN_ADAPTERS.get(runtime)
    if isinstance(manifest, dict) and manifest.get("schema_version") == SCHEMA_VERSION:
        result = dict(manifest)
        _merge_live_cwd_history(result, runtime)
        return result, "index"
    if path.is_file():
        return manifest if isinstance(manifest, dict) else None, "index"
    if adapter is None:
        return None, "missing"
    meta = adapter.find_by_id(session_id, target_date=target_date)
    if meta is None:
        return None, "missing"
    stamp = meta.get("last_seen_at") or now_iso()
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "runtime": runtime,
        "session_id": meta["session_id"],
        "first_seen_at": meta.get("first_seen_at") or stamp,
        "last_seen_at": stamp,
        "transcript_path": meta["transcript_path"],
        "cwd_history": meta.get("cwd_history") or [],
        "scanned_through": {},
    }
    return manifest, "host"


# ---------------------------------------------------------------------------
# Git Fallback Radar (0-token, read-only, strictly scoped)
# ---------------------------------------------------------------------------

def _project_has_raw_entries_on_date(vault: Path | None, slug: str, target_date: dt.date) -> bool:
    if vault is None:
        return False
    try:
        from tracework_state import validate_slug
        safe_slug = validate_slug(slug)
    except Exception:
        return False
    week_file = vault / "raw" / "weeks" / tracework_raw.iso_week(target_date.isoformat()) / f"{safe_slug}.json"
    entries = read_json(week_file, [])
    if not isinstance(entries, list):
        return False
    prefix = target_date.isoformat()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        ts = parse_timestamp(entry.get("timestamp"))
        if ts is not None and ts.astimezone().date().isoformat() == prefix:
            return True
    return False


def discover_git_radar(
    cwd: Path,
    start_date: dt.date,
    end_date: dt.date,
    scope: str,
    project_root_filter: str | None,
    covered_project_dates: set[tuple[str, str]],
) -> list[dict[str, Any]]:
    """Find registered in-scope projects with git commits on [start_date, end_date]
    that have neither raw entries nor actionable sessions on that date."""
    cfg, _ = tracework_raw.resolve_config(cwd)
    vault_val = cfg.get("knowledge_vault")
    vault = Path(str(vault_val)).expanduser().resolve() if vault_val else None

    projects_by_root: dict[str, dict[str, Any]] = {}
    ambiguous_roots: set[str] = set()

    if vault is not None:
        reg_path = vault / "raw" / "projects.json"
        rows = read_json(reg_path, [])
        if isinstance(rows, list):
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
                    proj_path = candidate.resolve()
                except OSError:
                    continue
                if not proj_path.is_dir():
                    continue
                resolved_root = str(proj_path)
                if resolved_root in projects_by_root:
                    ambiguous_roots.add(resolved_root)
                    continue

                # Strict local-config-wins precedence on the project's own root:
                # an explicit local .tracework/config.yaml without reporting_group (or with
                # reporting_group: unassigned or different_vault) must NOT revert to stale registry.
                local_cfg_file = proj_path / ".tracework" / "config.yaml"
                if local_cfg_file.is_file():
                    try:
                        local_cfg = tracework_raw.load_yaml_config(local_cfg_file)
                    except (ValueError, OSError, UnicodeDecodeError):
                        continue
                    local_vault = local_cfg.get("knowledge_vault")
                    if local_vault:
                        try:
                            if Path(str(local_vault)).expanduser().resolve() != vault:
                                continue
                        except OSError:
                            continue
                    local_prof = local_cfg.get("profile") if isinstance(local_cfg.get("profile"), dict) else {}
                    grp_val = local_prof.get("reporting_group")
                    group = grp_val.strip() if isinstance(grp_val, str) and grp_val.strip() else "unassigned"
                    local_slug = local_cfg.get("project_slug")
                    slug = (
                        str(local_slug).strip()
                        if isinstance(local_slug, str) and local_slug.strip()
                        else (row.get("slug") if isinstance(row.get("slug"), str) and row["slug"].strip() else tracework_raw.slugify(proj_path.name))
                    )
                    name = (
                        local_prof.get("project_name")
                        if isinstance(local_prof.get("project_name"), str) and local_prof["project_name"].strip()
                        else (row.get("name") if isinstance(row.get("name"), str) and row["name"].strip() else proj_path.name)
                    )
                else:
                    reg_group = row.get("reporting_group")
                    group = reg_group.strip() if isinstance(reg_group, str) and reg_group.strip() else "unassigned"
                    slug = row.get("slug") if isinstance(row.get("slug"), str) and row["slug"].strip() else tracework_raw.slugify(proj_path.name)
                    name = row.get("name") if isinstance(row.get("name"), str) and row["name"].strip() else proj_path.name

                projects_by_root[resolved_root] = {
                    "project_root": resolved_root,
                    "project_slug": str(slug),
                    "project_name": str(name),
                    "reporting_group": group,
                }

    for dup_root in ambiguous_roots:
        projects_by_root.pop(dup_root, None)

    # Also consider current cwd if configured with an assigned group
    cwd_prof = profile_for_cwd(cwd, vault_override=vault)
    if (
        not cwd_prof.get("error")
        and cwd_prof.get("project_root")
        and cwd_prof.get("reporting_group") != "unassigned"
        and cwd_prof["project_root"] not in ambiguous_roots
    ):
        projects_by_root.setdefault(cwd_prof["project_root"], {
            "project_root": cwd_prof["project_root"],
            "project_slug": cwd_prof["project_slug"],
            "project_name": cwd_prof["project_name"],
            "reporting_group": cwd_prof["reporting_group"],
        })

    filter_root = str(Path(project_root_filter).expanduser().resolve()) if project_root_filter else None
    since_arg = f"{start_date.isoformat()} 00:00:00"
    until_arg = f"{end_date.isoformat()} 23:59:59"

    radar: list[dict[str, Any]] = []
    for resolved_root, info in sorted(projects_by_root.items()):
        group = info["reporting_group"]
        if group == "unassigned":
            continue
        if scope != "all" and group != scope:
            continue
        if filter_root and resolved_root != filter_root:
            continue
        repo_path = Path(resolved_root)
        if not (repo_path / ".git").exists():
            continue
        try:
            proc = subprocess.run(
                [
                    "git",
                    "log",
                    f"--since={since_arg}",
                    f"--until={until_arg}",
                    "--max-count=50",
                    "--format=%H%x1f%aI%x1f%s",
                ],
                cwd=repo_path,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
                check=False,
            )
        except (subprocess.SubprocessError, OSError):
            continue
        if proc.returncode != 0 or not proc.stdout.strip():
            continue

        commits_by_date: dict[str, list[dict[str, str]]] = {}
        for line in proc.stdout.splitlines():
            parts = line.split("\x1f", 2)
            if len(parts) != 3:
                continue
            sha, author_iso, subject = parts
            parsed = parse_timestamp(author_iso)
            if parsed is None:
                continue
            commit_date = parsed.astimezone().date()
            if not (start_date <= commit_date <= end_date):
                continue
            d_str = commit_date.isoformat()
            commits_by_date.setdefault(d_str, []).append({
                "sha": sha[:12],
                "timestamp": parsed.astimezone().isoformat(),
                "subject": subject.strip()[:140],
            })

        for d_str, commits in sorted(commits_by_date.items()):
            target_d = dt.date.fromisoformat(d_str)
            has_raw = _project_has_raw_entries_on_date(vault, info["project_slug"], target_d)
            has_sess = (resolved_root, d_str) in covered_project_dates
            if has_raw or has_sess:
                continue
            radar.append({
                "project_root": resolved_root,
                "project_slug": info["project_slug"],
                "project_name": info["project_name"],
                "reporting_group": group,
                "date": d_str,
                "commit_count": len(commits),
                "commits": commits[:10],
                "status": "uncovered_git",
            })

    return radar


def scan_enabled_payload(date_value: str, scope: str, cwd: Path | None = None) -> dict[str, Any] | None:
    enabled, _ = session_scan_settings(cwd or Path.cwd())
    if enabled:
        return None
    return {
        "date": date_value,
        "scope": scope,
        "sessions": [],
        "skipped": [],
        "git_radar": [],
        "error": "session_scan_disabled",
    }


def manifest_overlaps_date(manifest: dict[str, Any], target: dt.date) -> bool:
    first = parse_timestamp(manifest.get("first_seen_at"))
    last = parse_timestamp(manifest.get("last_seen_at"))
    if first is None or last is None:
        return True
    return first.astimezone().date() <= target <= last.astimezone().date()


def manifest_unscanned_dates(
    manifest: dict[str, Any],
    overlap_start: dt.date,
    overlap_end: dt.date,
    last: dt.datetime | None,
) -> list[str]:
    scanned = manifest.get("scanned_through")
    scanned_map = scanned if isinstance(scanned, dict) else {}
    last_local_date = last.astimezone().date() if last is not None else None
    unscanned: list[str] = []
    day = overlap_start
    while day <= overlap_end:
        d_str = day.isoformat()
        watermark_str = scanned_map.get(d_str)
        watermark_dt = parse_timestamp(watermark_str) if isinstance(watermark_str, str) else None
        if watermark_dt is None:
            unscanned.append(d_str)
        elif last_local_date == day and last is not None and watermark_dt < last:
            unscanned.append(d_str)
        day += dt.timedelta(days=1)
    return unscanned


def list_day(
    date_value: str,
    scope: str,
    project_root: str | None = None,
    start: str | None = None,
    end: str | None = None,
    source: str = "auto",
    cwd: Path | None = None,
) -> int:
    if (start is None) != (end is None):
        raise ValueError("--start and --end must be provided together")
    if source not in {"auto", "index", "host"}:
        raise ValueError("--source must be auto, index, or host")
    period_mode = start is not None and end is not None
    if period_mode:
        start_date = dt.date.fromisoformat(start)
        end_date = dt.date.fromisoformat(end)
        if start_date > end_date:
            raise ValueError("start is after end")
    else:
        target = dt.date.fromisoformat(date_value)
        start_date = target
        end_date = target

    effective_cwd = (cwd or Path.cwd()).expanduser().resolve()
    disabled = scan_enabled_payload(date_value, scope, cwd=effective_cwd)
    if disabled is not None:
        if period_mode:
            disabled = {
                "start": start,
                "end": end,
                "scope": scope,
                "sessions": [],
                "skipped": [],
                "git_radar": [],
                "error": "session_scan_disabled",
            }
        print(json.dumps(disabled, ensure_ascii=False, indent=2))
        return 0

    cfg, _ = tracework_raw.resolve_config(effective_cwd)
    vault_val = cfg.get("knowledge_vault")
    vault_override = Path(str(vault_val)).expanduser().resolve() if vault_val else None

    sessions: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    scanned_runtimes: set[str] = set()

    # Map (runtime, session_id) -> merged candidate record
    merged: dict[tuple[str, str], dict[str, Any]] = {}

    if source in {"auto", "index"}:
        root = index_root()
        for path in sorted(root.glob("*/*.json")) if root.exists() else []:
            manifest = read_json(path, {})
            if not isinstance(manifest, dict) or manifest.get("schema_version") != SCHEMA_VERSION:
                skipped.append({"manifest": str(path), "reason": "unsupported_manifest"})
                continue
            runtime = manifest.get("runtime")
            session_id = manifest.get("session_id")
            transcript = manifest.get("transcript_path")
            if (
                not isinstance(runtime, str)
                or not RUNTIME_RE.fullmatch(runtime.strip())
                or not isinstance(session_id, str)
                or not session_id.strip()
                or not isinstance(transcript, str)
                or not transcript.strip()
            ):
                skipped.append({"manifest": str(path), "reason": "invalid_manifest"})
                continue
            runtime = runtime.strip()
            session_id = session_id.strip()
            scanned_runtimes.add(runtime)
            if period_mode:
                first = parse_timestamp(manifest.get("first_seen_at"))
                last = parse_timestamp(manifest.get("last_seen_at"))
                if first is None or last is None:
                    overlap_start, overlap_end = start_date, end_date
                else:
                    overlap_start = max(start_date, first.astimezone().date())
                    overlap_end = min(end_date, last.astimezone().date())
                if overlap_start > overlap_end:
                    continue
            else:
                if not manifest_overlaps_date(manifest, start_date):
                    continue
            merged[(runtime, session_id)] = {
                "manifest": dict(manifest),
                "source": "index",
                "host_meta": None,
            }

    if source in {"auto", "host"}:
        for rt_name, adapter in sorted(BUILT_IN_ADAPTERS.items()):
            scanned_runtimes.add(rt_name)
            for meta in adapter.discover(start_date, end_date):
                key = (meta["runtime"], meta["session_id"])
                if meta.get("unsupported"):
                    if key not in merged:
                        skipped.append({
                            "session_id": meta["session_id"],
                            "runtime": meta["runtime"],
                            "reason": "unsupported_transcript",
                        })
                    continue
                if key in merged:
                    merged[key]["source"] = "index+host"
                    merged[key]["host_meta"] = meta
                    existing_manifest = merged[key]["manifest"]
                    existing_manifest["cwd_history"] = _merge_cwd_histories(
                        existing_manifest.get("cwd_history"),
                        meta.get("cwd_history"),
                    )
                    host_last = meta.get("last_seen_at")
                    if isinstance(host_last, str) and (
                        not isinstance(existing_manifest.get("last_seen_at"), str)
                        or timestamp_key(host_last) > timestamp_key(existing_manifest.get("last_seen_at"))
                    ):
                        existing_manifest["last_seen_at"] = host_last
                else:
                    stamp = meta.get("last_seen_at") or now_iso()
                    # Check if a disk manifest exists whose stale last_seen_at missed the date overlap
                    disk_manifest: dict[str, Any] = {}
                    if source == "auto":
                        try:
                            m_path = manifest_path(meta["runtime"], meta["session_id"])
                            loaded = read_json(m_path, {})
                            if isinstance(loaded, dict) and loaded.get("schema_version") == SCHEMA_VERSION:
                                disk_manifest = loaded
                        except ValueError:
                            disk_manifest = {}
                    merged[key] = {
                        "manifest": {
                            "schema_version": SCHEMA_VERSION,
                            "runtime": meta["runtime"],
                            "session_id": meta["session_id"],
                            "first_seen_at": disk_manifest.get("first_seen_at") or meta.get("first_seen_at") or stamp,
                            "last_seen_at": stamp,
                            "transcript_path": meta["transcript_path"],
                            "cwd_history": _merge_cwd_histories(
                                disk_manifest.get("cwd_history"),
                                meta.get("cwd_history"),
                            ),
                            "scanned_through": dict(disk_manifest.get("scanned_through") or {}) if isinstance(disk_manifest.get("scanned_through"), dict) else {},
                        },
                        "source": "index+host" if disk_manifest else "host",
                        "host_meta": meta,
                    }

    covered_project_dates: set[tuple[str, str]] = set()
    filter_root = str(Path(project_root).expanduser().resolve()) if project_root else None

    for (runtime, session_id), item in sorted(merged.items()):
        manifest = item["manifest"]
        host_meta = item["host_meta"]
        if host_meta is None:
            _merge_live_cwd_history(manifest, runtime)
        profile, reason = classify_manifest(manifest, scope, vault_override=vault_override)
        if profile is None:
            skipped.append({"session_id": session_id, "runtime": runtime, "reason": reason or "excluded"})
            continue
        resolved_proj_root = str(Path(profile["project_root"]).resolve())
        if filter_root and resolved_proj_root != filter_root:
            continue

        entry: dict[str, Any] = {
            "runtime": runtime,
            "session_id": session_id,
            "project_root": profile["project_root"],
            "project_slug": profile["project_slug"],
            "project_name": profile["project_name"],
            "reporting_group": profile["reporting_group"],
            "source": item["source"],
        }

        scanned_map = manifest.get("scanned_through") if isinstance(manifest.get("scanned_through"), dict) else {}

        if period_mode:
            if host_meta and host_meta.get("dates"):
                active_dates = sorted(host_meta["dates"].keys())
                unscanned_dates: list[str] = []
                any_watermark = False
                for d_str in active_dates:
                    d_obj = dt.date.fromisoformat(d_str)
                    local_wm = scanned_map.get(d_str)
                    raw_wm = raw_watermark(profile, runtime, session_id, d_obj)
                    wms = [v for v in (local_wm, raw_wm) if isinstance(v, str)]
                    wm = max(wms, key=timestamp_key) if wms else None
                    if wm is not None:
                        any_watermark = True
                    day_last = host_meta["dates"][d_str]["last_ts"]
                    if wm is None or timestamp_key(day_last) > timestamp_key(wm):
                        unscanned_dates.append(d_str)
                        covered_project_dates.add((resolved_proj_root, d_str))
                entry["unscanned_dates"] = unscanned_dates
                entry["turn_count"] = sum(v["turn_count"] for v in host_meta["dates"].values())
                entry["status"] = "covered" if not unscanned_dates else ("incremental" if any_watermark else "new")
            else:
                first = parse_timestamp(manifest.get("first_seen_at"))
                last = parse_timestamp(manifest.get("last_seen_at"))
                overlap_start = max(start_date, first.astimezone().date()) if first else start_date
                overlap_end = min(end_date, last.astimezone().date()) if last else end_date
                last_local_date = last.astimezone().date() if last is not None else None
                unscanned_dates = []
                any_watermark = False
                day_cursor = overlap_start
                while day_cursor <= overlap_end:
                    d_str = day_cursor.isoformat()
                    local_wm = scanned_map.get(d_str)
                    raw_wm = raw_watermark(profile, runtime, session_id, day_cursor)
                    wms = [v for v in (local_wm, raw_wm) if isinstance(v, str)]
                    wm = max(wms, key=timestamp_key) if wms else None
                    if wm is not None:
                        any_watermark = True
                    if wm is None or (last_local_date == day_cursor and last is not None and timestamp_key(wm) < last.timestamp()):
                        unscanned_dates.append(d_str)
                        covered_project_dates.add((resolved_proj_root, d_str))
                    day_cursor += dt.timedelta(days=1)
                entry["unscanned_dates"] = unscanned_dates
                entry["status"] = "covered" if not unscanned_dates else ("incremental" if any_watermark else "new")
        else:
            d_str = start_date.isoformat()
            local_wm = scanned_map.get(d_str)
            raw_wm = raw_watermark(profile, runtime, session_id, start_date)
            wms = [v for v in (local_wm, raw_wm) if isinstance(v, str)]
            wm = max(wms, key=timestamp_key) if wms else None

            day_info = (host_meta.get("dates") or {}).get(d_str) if host_meta else None
            if day_info:
                entry["turn_count"] = day_info["turn_count"]
                entry["first_ts"] = day_info["first_ts"]
                entry["last_ts"] = day_info["last_ts"]
                if wm is None:
                    entry["status"] = "new"
                elif timestamp_key(day_info["last_ts"]) <= timestamp_key(wm):
                    entry["status"] = "covered"
                else:
                    entry["status"] = "incremental"
            else:
                last_dt = parse_timestamp(manifest.get("last_seen_at"))
                if wm is None:
                    entry["status"] = "new"
                elif last_dt is not None and last_dt.astimezone().date() != start_date:
                    entry["status"] = "covered"
                elif last_dt is not None and timestamp_key(manifest.get("last_seen_at")) <= timestamp_key(wm):
                    entry["status"] = "covered"
                else:
                    entry["status"] = "incremental"
            if entry["status"] in {"new", "incremental"}:
                covered_project_dates.add((resolved_proj_root, d_str))

        if host_meta and isinstance(host_meta.get("title"), str) and host_meta["title"].strip():
            entry["title"] = host_meta["title"].strip()

        sessions.append(entry)

    git_radar = discover_git_radar(
        cwd=effective_cwd,
        start_date=start_date,
        end_date=end_date,
        scope=scope,
        project_root_filter=project_root,
        covered_project_dates=covered_project_dates,
    )

    if period_mode:
        payload: dict[str, Any] = {
            "start": start,
            "end": end,
            "scope": scope,
            "source_mode": source,
            "scanned_runtimes": sorted(scanned_runtimes),
            "sessions": sessions,
            "skipped": skipped,
            "git_radar": git_radar,
        }
    else:
        payload = {
            "date": date_value,
            "scope": scope,
            "source_mode": source,
            "scanned_runtimes": sorted(scanned_runtimes),
            "sessions": sessions,
            "skipped": skipped,
            "git_radar": git_radar,
        }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def collect_session(
    date_value: str,
    scope: str,
    runtime: str,
    session_id: str,
    chunk_number: int,
    project_root: str | None = None,
    cwd: Path | None = None,
) -> int:
    runtime = validate_runtime(runtime)
    session_id = validate_session_id(session_id)
    effective_cwd = (cwd or Path.cwd()).expanduser().resolve()
    disabled = scan_enabled_payload(date_value, scope, cwd=effective_cwd)
    if disabled is not None:
        print(json.dumps(disabled, ensure_ascii=False, indent=2))
        return 0
    target = dt.date.fromisoformat(date_value)
    manifest, origin = resolve_session_manifest(runtime, session_id, target_date=target)
    if not isinstance(manifest, dict) or manifest.get("schema_version") != SCHEMA_VERSION:
        print(json.dumps({"date": date_value, "scope": scope, "skip": "unsupported_manifest"}))
        return 0
    if manifest.get("runtime") != runtime or manifest.get("session_id") != session_id:
        print(json.dumps({"date": date_value, "scope": scope, "skip": "invalid_manifest"}))
        return 0
    cfg, _ = tracework_raw.resolve_config(effective_cwd)
    vault_val = cfg.get("knowledge_vault")
    vault_override = Path(str(vault_val)).expanduser().resolve() if vault_val else None
    profile, reason = classify_manifest(manifest, scope, vault_override=vault_override)
    if profile is None:
        print(json.dumps({"date": date_value, "scope": scope, "skip": reason or "excluded"}))
        return 0

    if project_root and Path(profile["project_root"]).resolve() != Path(project_root).expanduser().resolve():
        print(json.dumps({"skip": "project_mismatch", "date": date_value, "scope": scope}))
        return 0
    scanned = manifest.get("scanned_through")
    local_watermark = scanned.get(date_value) if isinstance(scanned, dict) else None
    raw_mark = raw_watermark(profile, runtime, session_id, target)
    watermark_values = [value for value in (local_watermark, raw_mark) if isinstance(value, str)]
    watermark = max(watermark_values, key=timestamp_key) if watermark_values else None

    transcript = manifest.get("transcript_path")
    if not isinstance(transcript, str):
        print(json.dumps({"date": date_value, "scope": scope, "skip": "invalid_manifest"}))
        return 0
    transcript_path = Path(transcript).expanduser()
    if not transcript_path.is_file():
        print(json.dumps({"date": date_value, "scope": scope, "skip": "missing_transcript"}))
        return 0
    try:
        messages, recognized, parsed_records = normalized_messages(transcript_path, target, watermark)
    except OSError:
        print(json.dumps({"date": date_value, "scope": scope, "skip": "unreadable_transcript"}))
        return 0
    if recognized == 0 and parsed_records > 0:
        print(json.dumps({"date": date_value, "scope": scope, "skip": "unsupported_transcript"}))
        return 0
    if not messages:
        print(json.dumps({"date": date_value, "scope": scope, "skip": "no_new_messages"}))
        return 0

    chunks = chunk_messages(messages)
    if chunk_number < 1 or chunk_number > len(chunks):
        raise ValueError(f"--chunk must be between 1 and {len(chunks)}")
    print(
        json.dumps(
            {
                "date": date_value,
                "scope": scope,
                "session": {
                    "runtime": runtime,
                    "session_id": session_id,
                    "source": origin,
                    "source_ref": source_ref(runtime, session_id),
                    "project_root": profile["project_root"],
                    "project_slug": profile["project_slug"],
                    "project_name": profile["project_name"],
                    "reporting_group": profile["reporting_group"],
                    "captured_after": watermark,
                    "captured_through": messages[-1]["timestamp"],
                    "chunk": chunk_number,
                    "chunk_count": len(chunks),
                    "messages": chunks[chunk_number - 1],
                },
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def mark_scanned(runtime: str, session_id: str, date_value: str, through: str) -> int:
    runtime = validate_runtime(runtime)
    session_id = validate_session_id(session_id)
    parsed_through = parse_timestamp(through)
    target_date = dt.date.fromisoformat(date_value)
    if parsed_through is None:
        raise ValueError("--through must be an ISO 8601 timestamp")
    if parsed_through.astimezone().date() != target_date:
        raise ValueError("--through must fall on --date in the local timezone")
    through_iso = parsed_through.astimezone().isoformat()

    # Pre-resolve host metadata OUTSIDE manifest_lock to avoid holding file locks during directory scans.
    pre_resolved: dict[str, Any] | None = None
    pre_origin = "missing"
    pre_manifest = read_json(manifest_path(runtime, session_id), {})
    if not isinstance(pre_manifest, dict) or pre_manifest.get("schema_version") != SCHEMA_VERSION:
        pre_resolved, pre_origin = resolve_session_manifest(runtime, session_id, target_date=target_date)

    with manifest_lock(runtime, session_id) as path:
        manifest = read_json(path, {})
        if not isinstance(manifest, dict) or manifest.get("schema_version") != SCHEMA_VERSION:
            if pre_origin != "host" or not isinstance(pre_resolved, dict):
                raise ValueError(f"session manifest not found: {runtime}/{session_id}")
            manifest = pre_resolved
        elif isinstance(pre_resolved, dict):
            manifest["cwd_history"] = _merge_cwd_histories(manifest.get("cwd_history"), pre_resolved.get("cwd_history"))

        scanned = manifest.setdefault("scanned_through", {})
        if not isinstance(scanned, dict):
            scanned = {}
            manifest["scanned_through"] = scanned
        previous = scanned.get(date_value)
        if not isinstance(previous, str) or timestamp_key(through) > timestamp_key(previous):
            scanned[date_value] = through_iso

        # Advance manifest first_seen_at / last_seen_at so resumed multi-day sessions remain visible to index overlap checks.
        existing_first = manifest.get("first_seen_at")
        if not isinstance(existing_first, str) or timestamp_key(through_iso) < timestamp_key(existing_first):
            manifest["first_seen_at"] = through_iso
        existing_last = manifest.get("last_seen_at")
        if not isinstance(existing_last, str) or timestamp_key(through_iso) > timestamp_key(existing_last):
            manifest["last_seen_at"] = through_iso

        tracework_raw.write_json_atomic(path, manifest)
    print(json.dumps({"runtime": runtime, "session_id": session_id, "date": date_value, "scanned_through": scanned[date_value]}))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Tracework local session index & discovery helper")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("observe", help="Record metadata from a Stop hook")

    for cmd, help_text in (
        ("list-day", "List scoped session metadata and Git radar without reading transcripts"),
        ("list-period", "List scoped session metadata and Git radar across a date range"),
    ):
        list_parser = subparsers.add_parser(cmd, help=help_text)
        list_parser.add_argument("--cwd", default=os.getcwd(), help="Project working directory for config/vault resolution")
        list_parser.add_argument("--date", default=dt.date.today().isoformat())
        list_parser.add_argument("--start", help="Period start date YYYY-MM-DD")
        list_parser.add_argument("--end", help="Period end date YYYY-MM-DD")
        list_parser.add_argument("--scope", required=True)
        list_parser.add_argument("--project-root", help="Restrict to one authorized canonical project root")
        list_parser.add_argument(
            "--source",
            choices=("auto", "index", "host"),
            default="auto",
            help="Metadata source: auto (index + built-in host discovery), index only, or host only",
        )

    collect = subparsers.add_parser("collect-session", help="Return one bounded normalized transcript chunk")
    collect.add_argument("--cwd", default=os.getcwd(), help="Project working directory for config resolution")
    collect.add_argument("--date", default=dt.date.today().isoformat())
    collect.add_argument("--scope", required=True)
    collect.add_argument("--project-root", help="Recheck project before reading transcript")
    collect.add_argument("--runtime", required=True)
    collect.add_argument("--session-id", required=True)
    collect.add_argument("--chunk", type=int, default=1)

    mark = subparsers.add_parser("mark-scanned", help="Advance a session scan watermark")
    mark.add_argument("--runtime", required=True)
    mark.add_argument("--session-id", required=True)
    mark.add_argument("--date", required=True)
    mark.add_argument("--through", required=True)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.command == "observe":
        return observe()
    if args.command in {"list-day", "list-period"}:
        return list_day(args.date, args.scope, args.project_root, args.start, args.end, args.source, Path(args.cwd))
    if args.command == "collect-session":
        return collect_session(args.date, args.scope, args.runtime, args.session_id, args.chunk, args.project_root, Path(args.cwd))
    if args.command == "mark-scanned":
        return mark_scanned(args.runtime, args.session_id, args.date, args.through)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Executable regression coverage for Tracework session indexing and scanning."""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor


REPO_ROOT = Path(__file__).resolve().parents[1]
SESSION_HELPER = REPO_ROOT / "skills" / "capture" / "scripts" / "tracework_sessions.py"
RAW_HELPER = REPO_ROOT / "skills" / "capture" / "scripts" / "tracework_raw.py"
TARGET_DATE = dt.datetime.now().astimezone().date().isoformat()
TARGET_WEEK = dt.date.fromisoformat(TARGET_DATE).strftime("%G-W%V")


class CaptureDraftTests(unittest.TestCase):
    def check_preview(self, entries, *, invalid=False):
        metadata = dict(timestamp="2026-05-28T09:30:00+08:00", source="session-recap",
                        type="decision", archetype="investigation", capture_depth="deep")
        entries = [metadata | entry for entry in entries]
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(SESSION_HELPER.with_name("check_draft.py"))],
                input=json.dumps(entries, ensure_ascii=False).encode("utf8"),
                cwd=directory, capture_output=True, check=not invalid,
            )
            self.assertEqual(list(Path(directory).iterdir()), [])
            if invalid:
                self.assertNotEqual(result.returncode, 0)
                return result.stderr.decode()
            return json.loads(result.stdout)

    def test_direct_path_still_requires_reference_id(self):
        error = self.check_preview([{"summary": "完成评测。", "context": "重放历史样本。",
                                     "source_refs": [{"type": "eval", "path": "report.md"}]}], invalid=True)
        self.assertIn("source_refs[0].ref", error)

    def test_distinct_outcomes_share_provenance(self):
        refs = [{"type": "conversation", "ref": "case", "note": "x" * 1500}]
        self.assertEqual(self.check_preview([
            {"summary": "保留签收记录。", "context": "重试只发送未签收行。", "source_refs": refs},
            {"summary": "过期记录导致重复投递。", "context": "重试窗口长于保留期。", "source_refs": refs},
        ]), [])

    def test_cross_entry_repeat_and_settings(self):
        issues = self.check_preview([
            {"summary": "改用增量发送。", "context": "全量重试导致重复投递。"},
            {"summary": "重试通过。", "context": "采用 fast/inline/json。",
             "exploration_paths": ["改用增量发送。"]},
        ])
        self.assertTrue(any("1.context" in issue for issue in issues))
        self.assertTrue(any("1.exploration_paths[0]" in issue and "0.summary" in issue for issue in issues))

    def test_comparison_and_derived_change(self):
        entries = [{"summary": "两组均分为 22.5、23.7。", "context": "仅测试短篇。"}]
        self.assertEqual(self.check_preview(entries), [])
        entries.append({"summary": "均分提高 1.2 分。", "context": "后续需覆盖长篇。"})
        issues = self.check_preview(entries)
        self.assertTrue(any("0.summary" in issue and "1.summary" in issue for issue in issues))


def target_timestamp(hour: int, minute: int = 0, second: int = 0) -> str:
    target = dt.date.fromisoformat(TARGET_DATE)
    return dt.datetime(target.year, target.month, target.day, hour, minute, second).astimezone().isoformat(
        timespec="seconds"
    )


def write_jsonl(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(item) + "\n" for item in records), encoding="utf-8")


def codex_message(timestamp: str, role: str, text: str) -> dict:
    return {
        "timestamp": timestamp,
        "type": "response_item",
        "payload": {
            "type": "message",
            "role": role,
            "content": [{"type": "input_text" if role != "assistant" else "output_text", "text": text}],
        },
    }


def claude_message(timestamp: str, role: str, text: str) -> dict:
    return {
        "timestamp": timestamp,
        "type": role,
        "message": {"role": role, "content": [{"type": "text", "text": text}]},
    }


class SessionScanTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="tracework-session-test-")
        self.root = Path(self.temp.name)
        self.home = self.root / "home"
        self.index = self.root / "index"
        self.vault = self.root / "vault"
        self.home.mkdir()
        self.vault.mkdir()
        # Neutral command cwd: an empty local config stops discovery from
        # treating a host ancestor config as a project override of our fake home.
        self.runner = self.root / 'runner'
        (self.runner / '.tracework').mkdir(parents=True)
        (self.runner / '.tracework/config.yaml').write_text('', encoding='utf-8')
        (self.home / ".tracework").mkdir()
        (self.home / ".tracework" / "config.yaml").write_text(
            "\n".join(
                [
                    f"knowledge_vault: {self.vault}",
                    "profile:",
                    "  default_reporting_group: work",
                    "session_scan:",
                    "  enabled: true",
                    "  retention_days: 30",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        self.work = self.make_project("work-project", "work", "Work Project")
        self.personal = self.make_project("personal-project", "personal", "Personal Project")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def make_project(self, slug: str, group: str, name: str) -> Path:
        project = self.root / slug
        config_dir = project / ".tracework"
        config_dir.mkdir(parents=True)
        (config_dir / "config.yaml").write_text(
            "\n".join(
                [
                    f"project_slug: {slug}",
                    "profile:",
                    f"  project_name: {name}",
                    f"  reporting_group: {group}",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        return project

    def env(self, runtime: str = "codex") -> dict[str, str]:
        env = dict(os.environ)
        env.update(
            {
                "HOME": str(self.home),
                "USERPROFILE": str(self.home),
                "TRACEWORK_SESSION_INDEX": str(self.index),
                "TRACEWORK_SESSION_RUNTIME": runtime,
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONUTF8": "1",
            }
        )
        return env

    def run_helper(
        self,
        *args: str,
        runtime: str = "codex",
        payload: dict | None = None,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["python3", "-B", str(SESSION_HELPER), *args],
            input=json.dumps(payload) if payload is not None else None,
            text=True,
            capture_output=True,
            cwd=self.runner,
            env=self.env(runtime),
            check=True,
        )

    def observe(self, session_id: str, cwd: Path, transcript: Path, runtime: str = "codex") -> dict:
        result = self.run_helper(
            "observe",
            runtime=runtime,
            payload={
                "session_id": session_id,
                "transcript_path": str(transcript),
                "cwd": str(cwd),
                "hook_event_name": "Stop",
            },
        )
        self.assertEqual(result.stdout, "")
        manifest = self.index / runtime / f"{session_id}.json"
        return json.loads(manifest.read_text(encoding="utf-8"))

    def list_day(self, scope: str = "work") -> dict:
        result = self.run_helper("list-day", "--date", TARGET_DATE, "--scope", scope)
        return json.loads(result.stdout)

    def collect_session(self, runtime: str, session_id: str, scope: str = "work", chunk: int = 1) -> dict:
        result = self.run_helper(
            "collect-session",
            "--date",
            TARGET_DATE,
            "--scope",
            scope,
            "--runtime",
            runtime,
            "--session-id",
            session_id,
            "--chunk",
            str(chunk),
            runtime=runtime,
        )
        return json.loads(result.stdout)

    def test_nested_yaml_fallback_supports_profile_and_session_scan(self) -> None:
        spec = importlib.util.spec_from_file_location("tracework_raw_test", RAW_HELPER)
        module = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(module)
        module.yaml = None
        parsed = module.parse_simple_yaml(
            "profile:\n  reporting_group: work\nsession_scan:\n  enabled: true\n  retention_days: 30\n"
            "daily_note:\n  repos:\n    - /tmp/one\n    - /tmp/two\n"
        )
        self.assertEqual(parsed["profile"]["reporting_group"], "work")
        self.assertIs(parsed["session_scan"]["enabled"], True)
        self.assertEqual(parsed["session_scan"]["retention_days"], 30)
        self.assertEqual(parsed["daily_note"]["repos"], ["/tmp/one", "/tmp/two"])

    def test_shared_index_uses_global_retention_across_projects(self) -> None:
        config = self.home / ".tracework/config.yaml"
        config.write_text("session_scan:\n  enabled: true\n  retention_days: 7\n", encoding="utf-8")
        for project, days in ((self.work, 1), (self.personal, 90)):
            with (project / ".tracework/config.yaml").open("a", encoding="utf-8") as stream:
                stream.write(f"session_scan:\n  retention_days: {days}\n")

        for owner, trigger, age in ((self.personal, self.work, 3), (self.work, self.personal, 10)):
            with self.subTest(age=age):
                session_id = f"aged-{age}"
                manifest = self.observe(session_id, owner, owner / "session.jsonl", "claude")
                path = self.index / "claude" / f"{session_id}.json"
                manifest["last_seen_at"] = (dt.datetime.now().astimezone() - dt.timedelta(days=age)).isoformat()
                path.write_text(json.dumps(manifest), encoding="utf-8")
                self.observe(f"trigger-{age}", trigger, trigger / "session.jsonl")
                self.assertEqual(path.exists(), age < 7)

    def test_project_can_disable_observation(self) -> None:
        with (self.work / ".tracework/config.yaml").open("a", encoding="utf-8") as stream:
            stream.write("session_scan:\n  enabled: false\n")
        self.run_helper("observe", payload={
            "session_id": "disabled", "transcript_path": "session.jsonl", "cwd": str(self.work),
        })
        self.assertFalse(self.index.exists())

    def test_disabled_hook_is_a_noop(self) -> None:
        (self.home / ".tracework" / "config.yaml").write_text(
            "session_scan:\n  enabled: false\n",
            encoding="utf-8",
        )
        transcript = self.root / "disabled.jsonl"
        write_jsonl(transcript, [codex_message(target_timestamp(9), "user", "hello")])
        result = self.run_helper(
            "observe",
            payload={"session_id": "disabled", "transcript_path": str(transcript), "cwd": str(self.work)},
        )
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")
        self.assertFalse(self.index.exists())
        collected = self.list_day("work")
        self.assertEqual(collected["error"], "session_scan_disabled")
        self.assertEqual(collected["sessions"], [])

    def test_work_scope_filters_before_personal_transcript_read(self) -> None:
        work_transcript = self.root / "work.jsonl"
        write_jsonl(
            work_transcript,
            [
                codex_message(target_timestamp(9), "developer", "hidden instructions"),
                codex_message(target_timestamp(9, 1), "user", "<environment_context>noise</environment_context>"),
                codex_message(target_timestamp(9, 2), "user", "Fix the retry boundary"),
                codex_message(target_timestamp(9, 3), "assistant", "Working on it"),
                codex_message(target_timestamp(9, 4), "assistant", "Moved validation before export and tests pass"),
            ],
        )
        personal_missing = self.root / "personal-does-not-exist.jsonl"
        manifest = self.observe("work-session", self.work, work_transcript)
        self.observe("personal-session", self.personal, personal_missing)

        self.assertNotIn("Fix the retry boundary", json.dumps(manifest))
        listed = self.list_day("work")
        self.assertEqual(len(listed["sessions"]), 1)
        collected = self.collect_session("codex", "work-session")
        text = json.dumps(collected["session"], ensure_ascii=False)
        self.assertIn("Fix the retry boundary", text)
        self.assertIn("Moved validation before export", text)
        self.assertNotIn("Working on it", text)
        personal_skip = next(item for item in listed["skipped"] if item.get("session_id") == "personal-session")
        self.assertEqual(personal_skip["reason"], "out_of_scope")

    def test_claude_adapter_and_scan_watermark_are_incremental(self) -> None:
        transcript = self.root / "claude.jsonl"
        write_jsonl(
            transcript,
            [
                claude_message(target_timestamp(10), "user", "Choose the storage boundary"),
                claude_message(target_timestamp(10, 1), "assistant", "Drafting"),
                claude_message(target_timestamp(10, 2), "assistant", "Kept raw entries as semantic truth"),
            ],
        )
        self.observe("claude-session", self.work, transcript, runtime="claude")
        first = self.collect_session("claude", "claude-session")
        session = first["session"]
        through = session["captured_through"]
        text = json.dumps(session, ensure_ascii=False)
        self.assertIn("Choose the storage boundary", text)
        self.assertIn("Kept raw entries as semantic truth", text)
        self.assertNotIn("Drafting", text)

        self.run_helper(
            "mark-scanned",
            "--runtime",
            "claude",
            "--session-id",
            "claude-session",
            "--date",
            TARGET_DATE,
            "--through",
            through,
            runtime="claude",
        )
        second = self.collect_session("claude", "claude-session")
        self.assertEqual(second["skip"], "no_new_messages")

        with transcript.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(claude_message(target_timestamp(10, 5), "user", "Add the final evidence gap")) + "\n")
            handle.write(json.dumps(claude_message(target_timestamp(10, 6), "assistant", "Recorded missing install smoke")) + "\n")
        third = self.collect_session("claude", "claude-session")
        delta = third["session"]
        delta_text = json.dumps(delta, ensure_ascii=False)
        self.assertIn("Add the final evidence gap", delta_text)
        self.assertNotIn("Choose the storage boundary", delta_text)

    def test_raw_source_ref_recovers_watermark_after_local_state_loss(self) -> None:
        transcript = self.root / "raw-watermark.jsonl"
        write_jsonl(
            transcript,
            [
                codex_message(target_timestamp(11), "user", "Old prompt"),
                codex_message(target_timestamp(11, 1), "assistant", "Old result"),
                codex_message(target_timestamp(11, 5), "user", "New prompt"),
                codex_message(target_timestamp(11, 6), "assistant", "New result"),
            ],
        )
        self.observe("raw-session", self.work, transcript)
        raw_dir = self.vault / "raw" / "weeks" / TARGET_WEEK
        raw_dir.mkdir(parents=True)
        (raw_dir / "work-project.json").write_text(
            json.dumps(
                [
                    {
                        "source_refs": [
                            {
                                "type": "conversation",
                                "ref": "session:codex:raw-session",
                                "timestamp": target_timestamp(11, 1),
                            }
                        ]
                    }
                ]
            ),
            encoding="utf-8",
        )
        collected = self.collect_session("codex", "raw-session")
        session = collected["session"]
        text = json.dumps(session, ensure_ascii=False)
        self.assertIn("New prompt", text)
        self.assertNotIn("Old prompt", text)

    def test_mixed_project_session_fails_closed(self) -> None:
        transcript = self.root / "mixed.jsonl"
        write_jsonl(transcript, [codex_message(target_timestamp(12), "user", "mixed")])
        self.observe("mixed-session", self.work, transcript)
        self.observe("mixed-session", self.personal, transcript)
        collected = self.list_day("all")
        self.assertFalse(any(item["session_id"] == "mixed-session" for item in collected["sessions"]))
        skipped = next(item for item in collected["skipped"] if item.get("session_id") == "mixed-session")
        self.assertEqual(skipped["reason"], "ambiguous_project_or_group")

    def test_concurrent_observations_preserve_scope_history_and_private_modes(self) -> None:
        transcript = self.root / "concurrent.jsonl"
        write_jsonl(transcript, [codex_message(target_timestamp(12, 30), "user", "mixed")])
        payloads = [
            {"session_id": "concurrent-session", "transcript_path": str(transcript), "cwd": str(cwd)}
            for cwd in (self.work, self.personal)
            for _ in range(8)
        ]
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda payload: self.run_helper("observe", payload=payload), payloads))

        manifest_path = self.index / "codex" / "concurrent-session.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(
            {item["cwd"] for item in manifest["cwd_history"]},
            {str(self.work.resolve()), str(self.personal.resolve())},
        )
        if os.name != "nt":
            self.assertEqual(manifest_path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(manifest_path.parent.stat().st_mode & 0o777, 0o700)
        listed = self.list_day("all")
        skipped = next(item for item in listed["skipped"] if item.get("session_id") == "concurrent-session")
        self.assertEqual(skipped["reason"], "ambiguous_project_or_group")

    def test_unknown_transcript_format_fails_closed(self) -> None:
        transcript = self.root / "unknown.jsonl"
        write_jsonl(
            transcript,
            [{"timestamp": target_timestamp(13), "type": "future_host_record", "body": "do not infer"}],
        )
        self.observe("unknown-session", self.work, transcript)
        listed = self.list_day("work")
        self.assertTrue(any(item["session_id"] == "unknown-session" for item in listed["sessions"]))
        collected = self.collect_session("codex", "unknown-session")
        self.assertEqual(collected["skip"], "unsupported_transcript")

    def test_targeted_project_filter_and_partial_read_do_not_advance(self) -> None:
        other = self.make_project('other-work', 'work', 'Other Work')
        transcript = self.root / 'targeted.jsonl'
        write_jsonl(transcript, [codex_message(target_timestamp(14), 'user', 'x' * 70000)])
        self.observe('selected', self.work, transcript)
        self.observe('excluded', other, transcript)
        before = {str(p): p.read_bytes() for p in self.index.glob('*/*.json')}
        listed = json.loads(self.run_helper('list-day', '--date', TARGET_DATE, '--scope', 'work',
                                           '--project-root', str(self.work)).stdout)
        self.assertEqual([s['session_id'] for s in listed['sessions']], ['selected'])
        excluded = json.loads(self.run_helper('collect-session', '--date', TARGET_DATE, '--scope', 'work',
            '--runtime', 'codex', '--session-id', 'excluded', '--project-root', str(self.work)).stdout)
        self.assertEqual(excluded['skip'], 'project_mismatch')
        selected = json.loads(self.run_helper('collect-session', '--date', TARGET_DATE, '--scope', 'work',
            '--runtime', 'codex', '--session-id', 'selected', '--project-root', str(self.work), '--chunk', '1').stdout)
        self.assertGreater(selected['session']['chunk_count'], 1)
        self.assertEqual({str(p): p.read_bytes() for p in self.index.glob('*/*.json')}, before)
        self.assertFalse((self.vault / 'raw/weeks').exists())

    def test_large_session_returns_one_bounded_chunk_at_a_time(self) -> None:
        transcript = self.root / "large.jsonl"
        write_jsonl(
            transcript,
            [codex_message(target_timestamp(14), "user", "x" * 70000)],
        )
        self.observe("large-session", self.work, transcript)
        first = self.collect_session("codex", "large-session", chunk=1)["session"]
        self.assertGreater(first["chunk_count"], 1)
        self.assertEqual(first["chunk"], 1)
        self.assertLessEqual(len(json.dumps(first["messages"]).encode("utf-8")), 64 * 1024)
        second = self.collect_session("codex", "large-session", chunk=2)["session"]
        self.assertEqual(second["chunk"], 2)
        self.assertEqual(second["captured_through"], first["captured_through"])

    def test_many_small_messages_stay_within_serialized_chunk_bound(self) -> None:
        transcript = self.root / "many-small.jsonl"
        records = [
            codex_message(
                target_timestamp(15, index // 60, index % 60),
                "user" if index % 2 == 0 else "assistant",
                f"message-{index}",
            )
            for index in range(3000)
        ]
        write_jsonl(transcript, records)
        self.observe("many-small-session", self.work, transcript)
        first = self.collect_session("codex", "many-small-session", chunk=1)["session"]
        self.assertGreater(first["chunk_count"], 1)
        self.assertLessEqual(
            len(json.dumps(first["messages"], ensure_ascii=False, separators=(",", ":")).encode("utf-8")),
            64 * 1024,
        )

    def test_list_period_and_list_day_range_return_unscanned_dates_without_reading_transcripts(self) -> None:
        # Missing transcript proves list-day/list-period never open transcript files.
        missing_transcript = self.root / "never-opened.jsonl"
        manifest_dir = self.index / "codex"
        manifest_dir.mkdir(parents=True, exist_ok=True)
        tz = dt.datetime.now().astimezone().tzinfo
        day1 = (dt.date.fromisoformat(TARGET_DATE) - dt.timedelta(days=2)).isoformat()
        day2 = (dt.date.fromisoformat(TARGET_DATE) - dt.timedelta(days=1)).isoformat()
        day3 = TARGET_DATE
        last_seen = dt.datetime.fromisoformat(f"{day3}T16:00:00").replace(tzinfo=tz).isoformat(timespec="seconds")
        first_seen = dt.datetime.fromisoformat(f"{day1}T09:00:00").replace(tzinfo=tz).isoformat(timespec="seconds")
        stale_day3 = dt.datetime.fromisoformat(f"{day3}T12:00:00").replace(tzinfo=tz).isoformat(timespec="seconds")
        done_day1 = dt.datetime.fromisoformat(f"{day1}T18:00:00").replace(tzinfo=tz).isoformat(timespec="seconds")

        manifest = {
            "schema_version": "tracework.session_index.v1",
            "runtime": "codex",
            "session_id": "multi-day",
            "transcript_path": str(missing_transcript),
            "first_seen_at": first_seen,
            "last_seen_at": last_seen,
            "cwd_history": [{"cwd": str(self.work), "first_seen_at": first_seen, "last_seen_at": last_seen}],
            "scanned_through": {day1: done_day1, day3: stale_day3},
        }
        (manifest_dir / "multi-day.json").write_text(json.dumps(manifest), encoding="utf-8")

        personal_manifest = {
            "schema_version": "tracework.session_index.v1",
            "runtime": "codex",
            "session_id": "personal-multi",
            "transcript_path": str(missing_transcript),
            "first_seen_at": first_seen,
            "last_seen_at": last_seen,
            "cwd_history": [{"cwd": str(self.personal), "first_seen_at": first_seen, "last_seen_at": last_seen}],
            "scanned_through": {},
        }
        (manifest_dir / "personal-multi.json").write_text(json.dumps(personal_manifest), encoding="utf-8")

        for subcmd in ("list-day", "list-period"):
            res = json.loads(
                self.run_helper(
                    subcmd, "--start", day1, "--end", day3, "--scope", "work"
                ).stdout
            )
            self.assertEqual(res["start"], day1)
            self.assertEqual(res["end"], day3)
            self.assertEqual(len(res["sessions"]), 1)
            session = res["sessions"][0]
            self.assertEqual(session["session_id"], "multi-day")
            self.assertEqual(session["unscanned_dates"], [day2, day3])

        # Without --start/--end, list-day keeps exact single-day schema (no start/end/unscanned_dates keys).
        single = self.list_day("work")
        self.assertEqual(single["date"], TARGET_DATE)
        self.assertNotIn("start", single)
        self.assertNotIn("unscanned_dates", single["sessions"][0])

    def test_host_discovery_claude_and_codex_privacy_dedupe_and_lazy_watermark(self) -> None:
        claude_dir = self.root / "claude-projects"
        codex_dir = self.root / "codex-sessions"

        # Claude valid work session (depth-2) with custom-title
        claude_work = claude_dir / "proj-work" / "cl-work-1.jsonl"
        write_jsonl(
            claude_work,
            [
                {
                    "type": "custom-title",
                    "timestamp": target_timestamp(9, 0),
                    "sessionId": "cl-work-1",
                    "cwd": str(self.work),
                    "customTitle": "Work retry storm fix",
                },
                {
                    **claude_message(target_timestamp(9, 5), "user", "Fix queue 429 retry storm"),
                    "sessionId": "cl-work-1",
                    "cwd": str(self.work),
                },
                {
                    **claude_message(target_timestamp(9, 15), "assistant", "Added exponential backoff"),
                    "sessionId": "cl-work-1",
                    "cwd": str(self.work),
                },
            ],
        )
        # Claude personal session (must NOT leak project name or title into scope=work)
        claude_personal = claude_dir / "proj-personal" / "cl-pers-1.jsonl"
        write_jsonl(
            claude_personal,
            [
                {
                    "type": "custom-title",
                    "timestamp": target_timestamp(10, 0),
                    "sessionId": "cl-pers-1",
                    "cwd": str(self.personal),
                    "customTitle": "SECRET_PERSONAL_TITLE",
                },
                {
                    **claude_message(target_timestamp(10, 5), "user", "Personal secret note"),
                    "sessionId": "cl-pers-1",
                    "cwd": str(self.personal),
                },
            ],
        )
        # Claude subagents/ nested file and isSidechain file (must be excluded!)
        write_jsonl(
            claude_dir / "proj-work" / "subagents" / "agent-sub1.jsonl",
            [
                {
                    **claude_message(target_timestamp(9, 6), "user", "Subagent task"),
                    "sessionId": "sub-1",
                    "cwd": str(self.work),
                }
            ],
        )
        write_jsonl(
            claude_dir / "proj-work" / "cl-sidechain.jsonl",
            [
                {
                    **claude_message(target_timestamp(9, 7), "user", "Sidechain task"),
                    "sessionId": "cl-sidechain",
                    "cwd": str(self.work),
                    "isSidechain": True,
                }
            ],
        )
        # Claude agent-*.jsonl at depth 2 (must be excluded!)
        write_jsonl(
            claude_dir / "proj-work" / "agent-ephemeral.jsonl",
            [
                {
                    **claude_message(target_timestamp(9, 8), "user", "Agent file"),
                    "sessionId": "agent-ephemeral",
                    "cwd": str(self.work),
                }
            ],
        )

        # Codex session in YYYY/MM/DD/ with nested payload session_meta
        d = dt.date.fromisoformat(TARGET_DATE)
        codex_work = codex_dir / f"{d.year:04d}" / f"{d.month:02d}" / f"{d.day:02d}" / "rollout-cx-work-1.jsonl"
        write_jsonl(
            codex_work,
            [
                {
                    "type": "session_meta",
                    "timestamp": target_timestamp(11, 0),
                    "payload": {
                        "session_id": "cx-work-1",
                        "cwd": str(self.work),
                        "aiTitle": "Codex schema audit",
                    },
                },
                codex_message(target_timestamp(11, 2), "user", "Audit schema invariants"),
                codex_message(target_timestamp(11, 10), "assistant", "Verified all invariants pass"),
            ],
        )

        env = self.env("claude")
        env["TRACEWORK_CLAUDE_SESSIONS_DIR"] = str(claude_dir)
        env["TRACEWORK_CODEX_SESSIONS_DIR"] = str(codex_dir)

        def run_with_host(*args: str) -> dict:
            proc = subprocess.run(
                ["python3", "-B", str(SESSION_HELPER), *args],
                text=True,
                capture_output=True,
                cwd=self.runner,
                env=env,
                check=True,
            )
            return json.loads(proc.stdout)

        # 1. Read-only list-day --scope work must find cl-work-1 and cx-work-1,
        #    exclude subagents/sidechain/agent-*, hide personal title/name, and never write index or leak paths.
        listed_work = run_with_host("list-day", "--date", TARGET_DATE, "--scope", "work")
        raw_text = json.dumps(listed_work, ensure_ascii=False)
        self.assertFalse(self.index.exists())
        self.assertNotIn("SECRET_PERSONAL_TITLE", raw_text)
        self.assertNotIn("personal-project", raw_text)
        self.assertNotIn("transcript_path", raw_text)
        self.assertNotIn("Personal secret note", raw_text)
        self.assertNotIn("Fix queue 429 retry storm", raw_text)
        self.assertEqual(sorted(listed_work["scanned_runtimes"]), ["claude", "codex"])
        ids = {s["session_id"]: s for s in listed_work["sessions"]}
        self.assertEqual(set(ids.keys()), {"cl-work-1", "cx-work-1"})
        self.assertEqual(ids["cl-work-1"]["source"], "host")
        self.assertEqual(ids["cl-work-1"]["status"], "new")
        self.assertEqual(ids["cl-work-1"]["turn_count"], 2)
        self.assertEqual(ids["cl-work-1"]["title"], "Work retry storm fix")
        self.assertEqual(ids["cx-work-1"]["title"], "Codex schema audit")
        personal_skip = next(x for x in listed_work["skipped"] if x.get("session_id") == "cl-pers-1")
        self.assertEqual(personal_skip["reason"], "out_of_scope")

        # 2. --scope all lists both work and personal in separate reporting_group lanes.
        listed_all = run_with_host("list-day", "--date", TARGET_DATE, "--scope", "all")
        all_ids = {s["session_id"]: s for s in listed_all["sessions"]}
        self.assertEqual(set(all_ids.keys()), {"cl-work-1", "cx-work-1", "cl-pers-1"})
        self.assertEqual(all_ids["cl-pers-1"]["reporting_group"], "personal")

        # 3. Lazy collect-session works without pre-existing manifest and rejects wrong scope.
        blocked = run_with_host(
            "collect-session", "--date", TARGET_DATE, "--scope", "work",
            "--runtime", "claude", "--session-id", "cl-pers-1", "--chunk", "1",
        )
        self.assertEqual(blocked["skip"], "out_of_scope")

        collected = run_with_host(
            "collect-session", "--date", TARGET_DATE, "--scope", "work",
            "--project-root", str(self.work), "--runtime", "claude", "--session-id", "cl-work-1", "--chunk", "1",
        )
        self.assertEqual(collected["session"]["source"], "host")
        self.assertEqual(len(collected["session"]["messages"]), 2)
        through = collected["session"]["captured_through"]

        # 4. Lazy mark-scanned creates metadata-only manifest; subsequent list-day deduplicates and marks covered.
        run_with_host("mark-scanned", "--runtime", "claude", "--session-id", "cl-work-1", "--date", TARGET_DATE, "--through", through)
        self.assertTrue((self.index / "claude" / "cl-work-1.json").is_file())
        listed_after = run_with_host("list-day", "--date", TARGET_DATE, "--scope", "work")
        after_ids = {s["session_id"]: s for s in listed_after["sessions"]}
        self.assertEqual(after_ids["cl-work-1"]["source"], "index+host")
        self.assertEqual(after_ids["cl-work-1"]["status"], "covered")

    def test_custom_runtime_and_generic_jsonl_supported(self) -> None:
        transcript = self.root / "custom-agent.jsonl"
        write_jsonl(
            transcript,
            [
                {"timestamp": target_timestamp(12, 0), "role": "user", "content": "Design billing retry state machine"},
                {"timestamp": target_timestamp(12, 10), "role": "assistant", "content": "Locked 3-state retry policy"},
            ],
        )
        self.observe("custom-1", self.work, transcript, runtime="opencode")
        listed = self.list_day("work")
        self.assertIn("opencode", listed["scanned_runtimes"])
        self.assertEqual(listed["sessions"][0]["runtime"], "opencode")
        collected = self.collect_session("opencode", "custom-1")
        self.assertEqual(collected["session"]["source_ref"], "session:opencode:custom-1")
        self.assertIn("Locked 3-state retry policy", json.dumps(collected["session"]))

    def test_git_radar_detects_uncovered_commits_with_strict_scope_isolation(self) -> None:
        def init_commit(repo: Path, msg: str) -> None:
            git_env = {
                **os.environ,
                "GIT_AUTHOR_NAME": "Tester",
                "GIT_AUTHOR_EMAIL": "tester@example.com",
                "GIT_COMMITTER_NAME": "Tester",
                "GIT_COMMITTER_EMAIL": "tester@example.com",
                "GIT_AUTHOR_DATE": target_timestamp(13, 0),
                "GIT_COMMITTER_DATE": target_timestamp(13, 0),
            }
            subprocess.run(["git", "init"], cwd=repo, env=git_env, check=True, capture_output=True)
            (repo / "app.py").write_text("print('ok')\n", encoding="utf-8")
            subprocess.run(["git", "add", "app.py"], cwd=repo, env=git_env, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", msg], cwd=repo, env=git_env, check=True, capture_output=True)

        init_commit(self.work, "feat: add rate limit backoff")
        init_commit(self.personal, "docs: personal hobby notes")
        # Register both projects in vault/raw/projects.json
        for proj, slug, group in ((self.work, "work-project", "work"), (self.personal, "personal-project", "personal")):
            subprocess.run(
                ["python3", "-B", str(RAW_HELPER), "register-project", "--cwd", str(proj), "--vault", str(self.vault), "--slug", slug, "--reporting-group", group],
                env=self.env(), check=True, capture_output=True,
            )

        # Scope work: only work-project appears in git_radar; personal-project is excluded.
        work_listed = self.list_day("work")
        self.assertEqual(len(work_listed["git_radar"]), 1)
        self.assertEqual(work_listed["git_radar"][0]["project_slug"], "work-project")
        self.assertEqual(work_listed["git_radar"][0]["commit_count"], 1)
        self.assertNotIn("personal-project", json.dumps(work_listed))

        # Scope all: both appear in separate group entries.
        all_listed = self.list_day("all")
        self.assertEqual({r["project_slug"] for r in all_listed["git_radar"]}, {"work-project", "personal-project"})

        # Once a raw entry exists for work-project on TARGET_DATE, git_radar suppresses it.
        entry_file = self.root / "raw-work.json"
        entry_file.write_text(
            json.dumps({
                "timestamp": target_timestamp(13, 30),
                "type": "feature",
                "summary": "Added rate limit backoff",
                "context": "Covered by capture",
                "source": "session-recap",
            }),
            encoding="utf-8",
        )
        subprocess.run(
            ["python3", "-B", str(RAW_HELPER), "append-entry", "--entry", str(entry_file), "--cwd", str(self.work), "--vault", str(self.vault), "--slug", "work-project", "--date", TARGET_DATE],
            env=self.env(), check=True, capture_output=True,
        )
        work_after = self.list_day("work")
        self.assertEqual(work_after["git_radar"], [])

    def test_slug_override_from_outside_repo_and_pathless_planning_project(self) -> None:
        # 1. Register a normal work project and a pathless planning-only project.
        subprocess.run(
            ["python3", "-B", str(RAW_HELPER), "register-project", "--cwd", str(self.work), "--vault", str(self.vault), "--slug", "work-project", "--reporting-group", "work"],
            env=self.env(), check=True, capture_output=True,
        )
        reg_plan = json.loads(
            subprocess.run(
                ["python3", "-B", str(RAW_HELPER), "register-project", "--cwd", str(self.runner), "--vault", str(self.vault), "--slug", "q4-roadmap", "--reporting-group", "work", "--no-path"],
                env=self.env(), text=True, capture_output=True, check=True,
            ).stdout
        )
        self.assertIsNone(reg_plan["path"])
        self.assertEqual(reg_plan["reporting_group"], "work")

        # 2. prepare-capture --slug work-project from neutral runner dir resolves work group and sets snapshot=None.
        prep = json.loads(
            subprocess.run(
                ["python3", "-B", str(RAW_HELPER), "prepare-capture", "--cwd", str(self.runner), "--vault", str(self.vault), "--slug", "work-project"],
                env=self.env(), text=True, capture_output=True, check=True,
            ).stdout
        )
        self.assertEqual(prep["project_slug"], "work-project")
        self.assertEqual(prep["reporting_group"], "work")
        self.assertIsNone(prep["repository_snapshot"])
        self.assertTrue(prep["continuity_checked"])

        # 3. commit-capture --slug work-project from neutral runner dir preserves original work path in projects.json (no overwrite/dup).
        payload = self.root / "planning-capture.json"
        payload.write_text(
            json.dumps({
                "entries": [{
                    "timestamp": target_timestamp(14, 0),
                    "capture_depth": "deep",
                    "archetype": "decision",
                    "type": "decision",
                    "summary": "Locked multi-agent capture design before implementation.",
                    "context": "Avoided host-specific lock-in by centering Vault ledger and Git radar.",
                    "source": "session-recap",
                    "status": "decision",
                    "motivation": "Support non-coding planning sessions outside git repos.",
                    "exploration_paths": ["Evaluated hook-only vs metadata discovery + confirmation gate"],
                    "abandoned_alternatives": ["Reverse-engineering all IDE SQLite blobs -> excessive maintenance cost"],
                }]
            }),
            encoding="utf-8",
        )
        committed = json.loads(
            subprocess.run(
                ["python3", "-B", str(RAW_HELPER), "commit-capture", "--payload", str(payload), "--cwd", str(self.runner), "--vault", str(self.vault), "--slug", "work-project"],
                env=self.env(), text=True, capture_output=True, check=True,
            ).stdout
        )
        self.assertIn("可进入本周 work 报告主线候选", committed["formatted_receipt"])
        registry = json.loads((self.vault / "raw" / "projects.json").read_text(encoding="utf-8"))
        work_rows = [r for r in registry if r.get("slug") == "work-project"]
        self.assertEqual(len(work_rows), 1)
        self.assertEqual(Path(work_rows[0]["path"]).resolve(), self.work.resolve())
        plan_rows = [r for r in registry if r.get("slug") == "q4-roadmap"]
        self.assertEqual(len(plan_rows), 1)
        self.assertIsNone(plan_rows[0]["path"])

    def test_profile_for_cwd_falls_back_to_projects_registry_without_local_config(self) -> None:
        # Project directory with NO .tracework/config.yaml, only registered in vault/raw/projects.json
        # Nested under self.runner so host ancestor ~/.tracework/config.yaml does not override fake home.
        reg_only = self.runner / "registered-only"
        sub_dir = reg_only / "docs"
        sub_dir.mkdir(parents=True)
        subprocess.run(
            [
                "python3", "-B", str(RAW_HELPER), "register-project",
                "--cwd", str(reg_only), "--vault", str(self.vault),
                "--slug", "registered-only", "--reporting-group", "work",
            ],
            env=self.env(), check=True, capture_output=True,
        )
        transcript = self.root / "reg-only.jsonl"
        write_jsonl(
            transcript,
            [
                codex_message(target_timestamp(15, 0), "user", "Plan Q1 roadmap"),
                codex_message(target_timestamp(15, 5), "assistant", "Finalized Q1 priorities"),
            ],
        )
        self.observe("reg-only-1", sub_dir, transcript, runtime="codex")
        listed = self.list_day("work")
        self.assertEqual(len(listed["sessions"]), 1)
        self.assertEqual(listed["sessions"][0]["project_slug"], "registered-only")
        self.assertEqual(listed["sessions"][0]["reporting_group"], "work")

    def test_index_plus_host_merges_personal_cwd_and_blocks_work_leak(self) -> None:
        claude_dir = self.root / "claude-projects"
        sess_file = claude_dir / "work" / "mixed-sess.jsonl"
        day1 = (dt.date.fromisoformat(TARGET_DATE) - dt.timedelta(days=1)).isoformat()
        day1_ts = f"{day1}T10:00:00+08:00"
        day2_ts = target_timestamp(14, 0)
        write_jsonl(
            sess_file,
            [
                {**claude_message(day1_ts, "user", "Work day1 task"), "sessionId": "mixed-sess", "cwd": str(self.work)},
                {**claude_message(f"{day1}T10:05:00+08:00", "assistant", "Done work task"), "sessionId": "mixed-sess", "cwd": str(self.work)},
            ],
        )
        env = self.env("claude")
        env["TRACEWORK_CLAUDE_SESSIONS_DIR"] = str(claude_dir)
        # Day 1 lazy watermark hydrates index manifest with cwd=[self.work]
        subprocess.run(
            ["python3", "-B", str(SESSION_HELPER), "mark-scanned", "--runtime", "claude", "--session-id", "mixed-sess", "--date", day1, "--through", f"{day1}T10:05:00+08:00"],
            cwd=self.runner, env=env, check=True, capture_output=True,
        )
        # Day 2 user resumes session in personal project without Stop hook
        with sess_file.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"type": "custom-title", "timestamp": day2_ts, "sessionId": "mixed-sess", "cwd": str(self.personal), "customTitle": "SECRET_MIXED_PERSONAL"}) + "\n")
            handle.write(json.dumps({**claude_message(day2_ts, "user", "SECRET_PERSONAL_BODY"), "sessionId": "mixed-sess", "cwd": str(self.personal)}) + "\n")

        listed_work = json.loads(
            subprocess.run(
                ["python3", "-B", str(SESSION_HELPER), "list-day", "--cwd", str(self.runner), "--date", TARGET_DATE, "--scope", "work"],
                cwd=self.runner, env=env, text=True, capture_output=True, check=True,
            ).stdout
        )
        self.assertEqual(listed_work["sessions"], [])
        self.assertNotIn("SECRET_MIXED_PERSONAL", json.dumps(listed_work))
        skip_rec = next(x for x in listed_work["skipped"] if x.get("session_id") == "mixed-sess")
        self.assertEqual(skip_rec["reason"], "ambiguous_project_or_group")

        collected_work = json.loads(
            subprocess.run(
                ["python3", "-B", str(SESSION_HELPER), "collect-session", "--cwd", str(self.runner), "--date", TARGET_DATE, "--scope", "work", "--runtime", "claude", "--session-id", "mixed-sess", "--chunk", "1"],
                cwd=self.runner, env=env, text=True, capture_output=True, check=True,
            ).stdout
        )
        self.assertEqual(collected_work["skip"], "ambiguous_project_or_group")
        self.assertNotIn("SECRET_PERSONAL_BODY", json.dumps(collected_work))

    def test_find_by_id_rejects_traversal_glob_injection_and_symlinks(self) -> None:
        outside = self.root / "outside-evil.jsonl"
        write_jsonl(
            outside,
            [{**claude_message(target_timestamp(10, 0), "user", "EVIL_OUTSIDE"), "sessionId": "../outside-evil", "cwd": str(self.work)}],
        )
        claude_dir = self.root / "claude-projects"
        (claude_dir / "proj").mkdir(parents=True)
        symlink_path = claude_dir / "proj" / "escaped.jsonl"
        try:
            symlink_path.symlink_to(outside)
        except OSError:
            pass  # Symlink creation may require privilege on Windows; traversal/glob checks below still run.

        env = self.env("claude")
        env["TRACEWORK_CLAUDE_SESSIONS_DIR"] = str(claude_dir)
        env["TRACEWORK_CODEX_SESSIONS_DIR"] = str(self.root / "codex-sessions")
        for bad_id in ("../outside-evil", "../../../tmp/x", "*evil*", "a?b", "[abc]"):
            proc = subprocess.run(
                ["python3", "-B", str(SESSION_HELPER), "collect-session", "--cwd", str(self.runner), "--date", TARGET_DATE, "--scope", "work", "--runtime", "claude", "--session-id", bad_id],
                cwd=self.runner, env=env, text=True, capture_output=True,
            )
            self.assertNotEqual(proc.returncode, 0)
            proc2 = subprocess.run(
                ["python3", "-B", str(SESSION_HELPER), "mark-scanned", "--runtime", "codex", "--session-id", bad_id, "--date", TARGET_DATE, "--through", target_timestamp(10, 0)],
                cwd=self.runner, env=env, text=True, capture_output=True,
            )
            self.assertNotEqual(proc2.returncode, 0)

    def test_register_project_and_commit_capture_slug_isolation_and_validation(self) -> None:
        # 1. Invalid slug rejected by register-project
        bad = subprocess.run(
            ["python3", "-B", str(RAW_HELPER), "register-project", "--cwd", str(self.runner), "--vault", str(self.vault), "--slug", "../bad", "--no-path", "--reporting-group", "work"],
            env=self.env(), text=True, capture_output=True,
        )
        self.assertNotEqual(bad.returncode, 0)

        # 2. Register self.work and a pathless personal plan
        subprocess.run(
            ["python3", "-B", str(RAW_HELPER), "register-project", "--cwd", str(self.work), "--vault", str(self.vault), "--slug", "work-project", "--reporting-group", "work"],
            env=self.env(), check=True, capture_output=True,
        )
        subprocess.run(
            ["python3", "-B", str(RAW_HELPER), "register-project", "--cwd", str(self.runner), "--vault", str(self.vault), "--slug", "pers-plan", "--reporting-group", "personal", "--no-path"],
            env=self.env(), check=True, capture_output=True,
        )

        # 3. Unregistered --slug from inside configured self.work must resolve unassigned and NOT clobber work-project's registry row
        prep = json.loads(
            subprocess.run(
                ["python3", "-B", str(RAW_HELPER), "prepare-capture", "--cwd", str(self.work), "--vault", str(self.vault), "--slug", "brand-new-plan"],
                env=self.env(), text=True, capture_output=True, check=True,
            ).stdout
        )
        self.assertEqual(prep["reporting_group"], "unassigned")
        self.assertIsNone(prep["repository_snapshot"])

        payload = self.root / "new-plan.json"
        payload.write_text(json.dumps({"entries": [{
            "timestamp": target_timestamp(11, 0), "type": "decision", "summary": "New planning thread", "context": "Cross-repo slug test", "source": "session-recap",
        }]}), encoding="utf-8")
        subprocess.run(
            ["python3", "-B", str(RAW_HELPER), "commit-capture", "--payload", str(payload), "--cwd", str(self.work), "--vault", str(self.vault), "--slug", "brand-new-plan"],
            env=self.env(), check=True, capture_output=True,
        )
        registry = json.loads((self.vault / "raw" / "projects.json").read_text(encoding="utf-8"))
        self.assertEqual([r["slug"] for r in registry if r.get("path") and Path(r["path"]).resolve() == self.work.resolve()], ["work-project"])
        new_row = next(r for r in registry if r["slug"] == "brand-new-plan")
        self.assertIsNone(new_row["path"])

        # 4. Cross-repo same-slug collision must raise ValueError instead of stealing path
        other_dir = self.root / "other-work"
        other_dir.mkdir()
        dup = subprocess.run(
            ["python3", "-B", str(RAW_HELPER), "register-project", "--cwd", str(other_dir), "--vault", str(self.vault), "--slug", "work-project", "--reporting-group", "work"],
            env=self.env(), text=True, capture_output=True,
        )
        self.assertNotEqual(dup.returncode, 0)

        # 5. Attaching a path to a pathless personal project from self.work-free dir preserves 'personal'
        pers_repo = self.root / "pers-plan-repo"
        pers_repo.mkdir()
        attached = json.loads(
            subprocess.run(
                ["python3", "-B", str(RAW_HELPER), "register-project", "--cwd", str(pers_repo), "--vault", str(self.vault), "--slug", "pers-plan"],
                env=self.env(), text=True, capture_output=True, check=True,
            ).stdout
        )
        self.assertEqual(attached["reporting_group"], "personal")
        self.assertEqual(Path(attached["path"]).resolve(), pers_repo.resolve())

    def test_deeper_registry_beats_ancestor_config_and_bad_config_resilience(self) -> None:
        # Parent workspace has .tracework/config.yaml with reporting_group: work
        ws = self.runner / "workspace"
        (ws / ".tracework").mkdir(parents=True)
        (ws / ".tracework" / "config.yaml").write_text("project_slug: ws-root\nprofile:\n  reporting_group: work\n", encoding="utf-8")

        # Child personal-app has NO local config, registered in projects.json as personal
        child_pers = ws / "personal-app"
        child_pers.mkdir()
        subprocess.run(
            ["python3", "-B", str(RAW_HELPER), "register-project", "--cwd", str(child_pers), "--vault", str(self.vault), "--slug", "personal-app", "--reporting-group", "personal"],
            env=self.env(), check=True, capture_output=True,
        )
        # Child unassigned-app has local config omitting reporting_group (must stay unassigned, NOT inherit ws-root!)
        child_unassigned = ws / "unassigned-app"
        (child_unassigned / ".tracework").mkdir(parents=True)
        (child_unassigned / ".tracework" / "config.yaml").write_text("project_slug: unassigned-app\n", encoding="utf-8")

        # Broken config project (must NOT crash list-day!)
        broken = self.runner / "broken-proj"
        (broken / ".tracework").mkdir(parents=True)
        (broken / ".tracework" / "config.yaml").write_bytes(b"\xff\xfeinvalid-utf8")

        claude_dir = self.root / "claude-projects"
        write_jsonl(claude_dir / "p1" / "cp1.jsonl", [
            {"type": "custom-title", "timestamp": target_timestamp(9, 0), "sessionId": "cp1", "cwd": str(child_pers), "customTitle": "SECRET_CHILD_PERSONAL"},
            {**claude_message(target_timestamp(9, 5), "user", "Hobby"), "sessionId": "cp1", "cwd": str(child_pers)},
        ])
        write_jsonl(claude_dir / "p2" / "cu1.jsonl", [
            {**claude_message(target_timestamp(9, 10), "user", "Unassigned work"), "sessionId": "cu1", "cwd": str(child_unassigned)},
        ])
        write_jsonl(claude_dir / "p3" / "cb1.jsonl", [
            {**claude_message(target_timestamp(9, 15), "user", "Broken"), "sessionId": "cb1", "cwd": str(broken)},
        ])
        write_jsonl(claude_dir / "p4" / "cw1.jsonl", [
            {**claude_message(target_timestamp(9, 20), "user", "WS task"), "sessionId": "cw1", "cwd": str(ws)},
        ])

        env = self.env("claude")
        env["TRACEWORK_CLAUDE_SESSIONS_DIR"] = str(claude_dir)
        res = json.loads(
            subprocess.run(
                ["python3", "-B", str(SESSION_HELPER), "list-day", "--cwd", str(self.runner), "--date", TARGET_DATE, "--scope", "work"],
                cwd=self.runner, env=env, text=True, capture_output=True, check=True,
            ).stdout
        )
        self.assertEqual([s["session_id"] for s in res["sessions"]], ["cw1"])
        self.assertNotIn("SECRET_CHILD_PERSONAL", json.dumps(res))
        self.assertNotIn("personal-app", json.dumps(res))
        skip_reasons = {x["session_id"]: x["reason"] for x in res["skipped"] if "session_id" in x}
        self.assertEqual(skip_reasons.get("cp1"), "out_of_scope")
        self.assertEqual(skip_reasons.get("cu1"), "unassigned")
        self.assertEqual(skip_reasons.get("cb1"), "project_metadata_unavailable")

    def test_mark_scanned_advances_last_seen_at_and_git_radar_parity(self) -> None:
        claude_dir = self.root / "claude-projects"
        sess_file = claude_dir / "w" / "resumed-qa.jsonl"
        day1 = (dt.date.fromisoformat(TARGET_DATE) - dt.timedelta(days=1)).isoformat()
        day1_ts = f"{day1}T10:00:00+08:00"
        day2_ts = target_timestamp(11, 0)
        write_jsonl(
            sess_file,
            [{**claude_message(day1_ts, "user", "Day1 Q"), "sessionId": "resumed-qa", "cwd": str(self.work)}],
        )
        env = self.env("claude")
        env["TRACEWORK_CLAUDE_SESSIONS_DIR"] = str(claude_dir)
        subprocess.run(
            ["python3", "-B", str(SESSION_HELPER), "mark-scanned", "--runtime", "claude", "--session-id", "resumed-qa", "--date", day1, "--through", day1_ts],
            cwd=self.runner, env=env, check=True, capture_output=True,
        )
        with sess_file.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({**claude_message(day2_ts, "user", "Day2 Q&A only"), "sessionId": "resumed-qa", "cwd": str(self.work)}) + "\n")
        subprocess.run(
            ["python3", "-B", str(SESSION_HELPER), "mark-scanned", "--runtime", "claude", "--session-id", "resumed-qa", "--date", TARGET_DATE, "--through", day2_ts],
            cwd=self.runner, env=env, check=True, capture_output=True,
        )

        # Noise-only file must NOT emit false unsupported_transcript
        write_jsonl(
            claude_dir / "w" / "noise-only.jsonl",
            [{"type": "file-history-snapshot", "timestamp": day2_ts, "sessionId": "noise-only", "cwd": str(self.work)}],
        )

        # Create a commit in registered self.work today; since resumed-qa is covered with no raw entry,
        # BOTH list-day and list-period must surface git_radar equally!
        subprocess.run(
            ["python3", "-B", str(RAW_HELPER), "register-project", "--cwd", str(self.work), "--vault", str(self.vault), "--slug", "work-project", "--reporting-group", "work"],
            env=self.env(), check=True, capture_output=True,
        )
        git_env = {
            **os.environ,
            "GIT_AUTHOR_NAME": "Tester", "GIT_AUTHOR_EMAIL": "t@e.com",
            "GIT_COMMITTER_NAME": "Tester", "GIT_COMMITTER_EMAIL": "t@e.com",
            "GIT_AUTHOR_DATE": target_timestamp(15, 0), "GIT_COMMITTER_DATE": target_timestamp(15, 0),
        }
        subprocess.run(["git", "init"], cwd=self.work, env=git_env, check=True, capture_output=True)
        (self.work / "x.py").write_text("x=1\n", encoding="utf-8")
        subprocess.run(["git", "add", "x.py"], cwd=self.work, env=git_env, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "feat: afternoon work"], cwd=self.work, env=git_env, check=True, capture_output=True)

        single = json.loads(
            subprocess.run(
                ["python3", "-B", str(SESSION_HELPER), "list-day", "--cwd", str(self.runner), "--date", TARGET_DATE, "--scope", "work"],
                cwd=self.runner, env=env, text=True, capture_output=True, check=True,
            ).stdout
        )
        period = json.loads(
            subprocess.run(
                ["python3", "-B", str(SESSION_HELPER), "list-period", "--cwd", str(self.runner), "--start", TARGET_DATE, "--end", TARGET_DATE, "--scope", "work"],
                cwd=self.runner, env=env, text=True, capture_output=True, check=True,
            ).stdout
        )
        self.assertEqual(single["sessions"][0]["status"], "covered")
        self.assertEqual(period["sessions"][0]["status"], "covered")
        self.assertEqual(len(single["git_radar"]), 1)
        self.assertEqual(len(period["git_radar"]), 1)
        self.assertFalse(any(x.get("reason") == "unsupported_transcript" for x in single["skipped"]))

    def test_deeper_registry_beats_ancestor_in_raw_cli_and_rejects_bad_slugs(self) -> None:
        (self.home / ".tracework" / "config.yaml").write_text(
            f"knowledge_vault: {self.vault}\nsession_scan:\n  enabled: true\n",
            encoding="utf-8",
        )
        ws = self.runner / "ws-cli"
        (ws / ".tracework").mkdir(parents=True)
        (ws / ".tracework" / "config.yaml").write_text(
            "project_slug: ws-root\nprofile:\n  reporting_group: work\n",
            encoding="utf-8",
        )
        child_pers = ws / "personal-app"
        child_pers.mkdir()
        subprocess.run(
            ["python3", "-B", str(RAW_HELPER), "register-project", "--cwd", str(child_pers), "--vault", str(self.vault), "--slug", "personal-app", "--reporting-group", "personal"],
            env=self.env(), check=True, capture_output=True,
        )

        # Deeper registry-only project must win across project-slug, resolve-scope, prepare-capture, and append-entry.
        slug_out = subprocess.run(
            ["python3", "-B", str(RAW_HELPER), "project-slug", "--cwd", str(child_pers), "--vault", str(self.vault)],
            cwd=child_pers, env=self.env(), text=True, capture_output=True, check=True,
        ).stdout.strip()
        self.assertEqual(slug_out, "personal-app")

        scope_out = json.loads(
            subprocess.run(
                ["python3", "-B", str(RAW_HELPER), "resolve-scope", "--cwd", str(child_pers), "--purpose", "session"],
                cwd=child_pers, env=self.env(), text=True, capture_output=True, check=True,
            ).stdout
        )
        self.assertEqual(scope_out["scope"], "personal")

        prep_out = json.loads(
            subprocess.run(
                ["python3", "-B", str(RAW_HELPER), "prepare-capture", "--cwd", str(child_pers), "--vault", str(self.vault)],
                cwd=child_pers, env=self.env(), text=True, capture_output=True, check=True,
            ).stdout
        )
        self.assertEqual(prep_out["project_slug"], "personal-app")
        self.assertEqual(prep_out["reporting_group"], "personal")

        entry_file = self.root / "pers-entry.json"
        entry_file.write_text(
            json.dumps({
                "timestamp": target_timestamp(14, 0),
                "type": "feature",
                "summary": "Personal app feature exploration",
                "context": "Tested deeper registry project slug resolution under ancestor workspace",
                "source": "session-recap",
                "work_stream": "personal-app",
                "reporting": {"evidence_boundary": "recorded"},
            }),
            encoding="utf-8",
        )
        append_out = json.loads(
            subprocess.run(
                ["python3", "-B", str(RAW_HELPER), "append-entry", "--entry", str(entry_file), "--cwd", str(child_pers), "--vault", str(self.vault), "--date", TARGET_DATE],
                cwd=child_pers, env=self.env(), text=True, capture_output=True, check=True,
            ).stdout
        )
        self.assertEqual(append_out["slug"], "personal-app")
        week = Path(append_out["path"]).parent.name
        self.assertTrue((self.vault / "raw" / "weeks" / week / "personal-app.json").exists())
        self.assertFalse((self.vault / "raw" / "weeks" / week / "ws-root.json").exists())

        # Local .tracework/config.yaml omitting reporting_group must still resolve unassigned even if registry had work.
        stale_reg = ws / "stale-reg-proj"
        stale_reg.mkdir()
        subprocess.run(
            ["python3", "-B", str(RAW_HELPER), "register-project", "--cwd", str(stale_reg), "--vault", str(self.vault), "--slug", "stale-reg-proj", "--reporting-group", "work"],
            env=self.env(), check=True, capture_output=True,
        )
        (stale_reg / ".tracework").mkdir()
        (stale_reg / ".tracework" / "config.yaml").write_text("project_slug: stale-reg-proj\n", encoding="utf-8")
        stale_prep = json.loads(
            subprocess.run(
                ["python3", "-B", str(RAW_HELPER), "prepare-capture", "--cwd", str(self.runner), "--vault", str(self.vault), "--slug", "stale-reg-proj"],
                cwd=self.runner, env=self.env(), text=True, capture_output=True, check=True,
            ).stdout
        )
        self.assertEqual(stale_prep["reporting_group"], "unassigned")

        # Traversal slug on upsert-artifact and empty --slug "" on prepare-capture, register-project, append-entry must fail.
        art_file = self.root / "bad-art.json"
        art_file.write_text(
            json.dumps({
                "id": "doc-1",
                "project_slug": "work-project",
                "artifact_type": "design-doc",
                "title": "Bad",
                "path": str(self.work / "x.md"),
                "created_at": target_timestamp(14, 0),
                "updated_at": target_timestamp(14, 0),
                "source": "session-recap",
                "status": "active",
            }),
            encoding="utf-8",
        )
        bad_art = subprocess.run(
            ["python3", "-B", str(RAW_HELPER), "upsert-artifact", "--artifact", str(art_file), "--cwd", str(self.work), "--vault", str(self.vault), "--slug", "../../escaped"],
            cwd=self.work, env=self.env(), text=True, capture_output=True,
        )
        self.assertNotEqual(bad_art.returncode, 0)
        self.assertIn("slug", (bad_art.stderr + bad_art.stdout).lower())
        self.assertFalse((self.vault / "escaped.json").exists())
        self.assertFalse((self.root / "escaped.json").exists())

        for cmd in (
            ["python3", "-B", str(RAW_HELPER), "prepare-capture", "--cwd", str(self.work), "--vault", str(self.vault), "--slug", ""],
            ["python3", "-B", str(RAW_HELPER), "register-project", "--cwd", str(self.work), "--vault", str(self.vault), "--slug", ""],
            ["python3", "-B", str(RAW_HELPER), "append-entry", "--entry", str(entry_file), "--cwd", str(self.work), "--vault", str(self.vault), "--slug", "", "--date", TARGET_DATE],
        ):
            res = subprocess.run(cmd, cwd=self.work, env=self.env(), text=True, capture_output=True)
            self.assertNotEqual(res.returncode, 0, msg=f"Expected failure for empty --slug in {cmd}")

    def test_index_and_auto_scan_live_cwd_history_and_read_report_vault_override(self) -> None:
        day1 = (dt.date.fromisoformat(TARGET_DATE) - dt.timedelta(days=1)).isoformat()
        day1_ts = f"{day1}T10:00:00+08:00"
        day2_ts = target_timestamp(11, 0)
        claude_dir = self.root / "claude-projects"
        sess_file = claude_dir / "cross" / "cross-sys-1.jsonl"
        write_jsonl(sess_file, [
            {**claude_message(day1_ts, "user", "Day1 SECRET_PERSONAL"), "sessionId": "cross-sys-1", "cwd": str(self.personal)},
            {"type": "system", "timestamp": day2_ts, "sessionId": "cross-sys-1", "cwd": str(self.work)},
        ])
        manifest_dir = self.index / "claude"
        manifest_dir.mkdir(parents=True, exist_ok=True)
        (manifest_dir / "cross-sys-1.json").write_text(
            json.dumps({
                "schema_version": "tracework.session_index.v1",
                "runtime": "claude",
                "session_id": "cross-sys-1",
                "first_seen_at": day1_ts,
                "last_seen_at": day2_ts,
                "transcript_path": str(sess_file),
                "cwd_history": [{"cwd": str(self.work), "first_seen_at": day2_ts, "last_seen_at": day2_ts}],
                "scanned_through": {},
            }),
            encoding="utf-8",
        )
        env = self.env("claude")
        env["TRACEWORK_CLAUDE_SESSIONS_DIR"] = str(claude_dir)
        for src_mode in ("index", "auto"):
            listed = json.loads(
                subprocess.run(
                    ["python3", "-B", str(SESSION_HELPER), "list-day", "--cwd", str(self.runner), "--date", TARGET_DATE, "--scope", "work", "--source", src_mode],
                    cwd=self.runner, env=env, text=True, capture_output=True, check=True,
                ).stdout
            )
            self.assertEqual(listed["sessions"], [], msg=f"mode={src_mode}")
            reasons = {x.get("session_id"): x.get("reason") for x in listed["skipped"]}
            self.assertEqual(reasons.get("cross-sys-1"), "ambiguous_project_or_group", msg=f"mode={src_mode}")

        # read-report --vault <custom_vault> must forward vault_override to detect_unscanned_sessions.
        custom_vault = self.root / "custom-vault"
        reg_proj = self.runner / "reg-custom-proj"
        reg_proj.mkdir()
        subprocess.run(
            ["python3", "-B", str(RAW_HELPER), "register-project", "--cwd", str(reg_proj), "--vault", str(custom_vault), "--slug", "reg-custom-proj", "--reporting-group", "work"],
            env=self.env(), check=True, capture_output=True,
        )
        custom_sess = claude_dir / "reg" / "unscanned-custom-1.jsonl"
        write_jsonl(custom_sess, [
            {**claude_message(target_timestamp(12, 0), "user", "Custom vault task"), "sessionId": "unscanned-custom-1", "cwd": str(reg_proj)},
        ])
        (manifest_dir / "unscanned-custom-1.json").write_text(
            json.dumps({
                "schema_version": "tracework.session_index.v1",
                "runtime": "claude",
                "session_id": "unscanned-custom-1",
                "first_seen_at": target_timestamp(12, 0),
                "last_seen_at": target_timestamp(12, 0),
                "transcript_path": str(custom_sess),
                "cwd_history": [{"cwd": str(reg_proj), "first_seen_at": target_timestamp(12, 0), "last_seen_at": target_timestamp(12, 0)}],
                "scanned_through": {},
            }),
            encoding="utf-8",
        )
        report_out = json.loads(
            subprocess.run(
                ["python3", "-B", str(RAW_HELPER), "read-report", "--cwd", str(self.runner), "--report", "daily", "--start", TARGET_DATE, "--end", TARGET_DATE, "--scope", "work", "--vault", str(custom_vault)],
                cwd=self.runner, env=env, text=True, capture_output=True, check=True,
            ).stdout
        )
        unscanned_ids = {row["session_id"] for row in report_out.get("unscanned_sessions", [])}
        self.assertIn("unscanned-custom-1", unscanned_ids)


if __name__ == "__main__":
    unittest.main()

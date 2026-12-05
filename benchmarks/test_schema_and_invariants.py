#!/usr/bin/env python3
"""Tests for executable schema inspection, lifecycle/ID guards, and receipt formatting."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "references"))
sys.path.insert(0, str(ROOT / "scripts"))

import tracework_raw as raw  # noqa: E402


class SchemaAndInvariantsTests(unittest.TestCase):
    def test_schema_subcommand_exposes_live_enums(self):
        proc = subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts/tracework_raw.py"), "schema"],
            capture_output=True,
            text=True,
            check=True,
        )
        schema = json.loads(proc.stdout)
        self.assertEqual(schema["schema_version"], "tracework.schema.v1")
        self.assertEqual(set(schema["entry"]["types"]), raw.VALID_TYPES)
        self.assertEqual(set(schema["entry"]["archetypes"]), raw.VALID_ARCHETYPES)
        self.assertEqual(set(schema["entry"]["capture_depths"]), raw.VALID_CAPTURE_DEPTHS)
        self.assertEqual(
            {k: set(v) for k, v in schema["entry"]["lifecycle_states"].items()},
            raw.VALID_LIFECYCLE_STATES,
        )
        self.assertEqual(set(schema["artifact"]["types"]), raw.VALID_ARTIFACT_TYPES)
        self.assertIn("work_stream", schema["entry"]["optional_fields"])
        self.assertIn("outcome_candidate", schema["entry"]["nested_shapes"]["reporting"])
        self.assertIn("artifact_summary", schema["artifact"]["nested_shapes"])
        self.assertIn("closure_criterion", schema["commitment"]["optional_fields"])

    def test_lifecycle_transition_enum_enforcement(self):
        base = {
            "timestamp": "2026-09-10T10:00:00+08:00",
            "type": "fix",
            "summary": "Closed risk",
            "context": "Verified mitigation",
            "source": "session-recap",
        }
        valid = {
            **base,
            "lifecycle_transition": {
                "subject": "risk:raw:demo:2026-W37:0",
                "from": "open",
                "to": "mitigated",
            },
        }
        raw.validate_entry(valid)

        invalid = {
            **base,
            "lifecycle_transition": {
                "subject": "risk:raw:demo:2026-W37:0",
                "from": "open",
                "to": "invented_state",
            },
        }
        with self.assertRaises(ValueError):
            raw.validate_entry(invalid)

        legacy = {
            **base,
            "lifecycle_transition": {
                "subject": "free-text-question",
                "from": "open",
                "to": "resolved",
            },
        }
        raw.validate_entry(legacy)

    def test_reporting_rejects_report_local_ids_while_preserving_legacy(self):
        base = {
            "timestamp": "2026-09-10T10:00:00+08:00",
            "type": "feature",
            "summary": "Shipped validation",
            "context": "Validated schema",
            "source": "session-recap",
        }
        for bad_reporting in (
            {"o_id": "O1"},
            {"outcome_candidate": {"id": "O1", "kind": "outcome", "statement": "Done"}},
            {"outcome_candidate": {"w_id": "W2", "kind": "outcome", "statement": "Done"}},
        ):
            with self.assertRaises(ValueError):
                raw.validate_entry({**base, "reporting": bad_reporting})

        legacy = {
            **base,
            "reporting": {
                "module_scope": ["parser"],
                "carry_forward": ["verify prod"],
                "hard_signals": [{"kind": "risk", "statement": "unverified"}],
            },
        }
        raw.validate_entry(legacy)

    def test_commit_capture_formatted_receipt_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vault = root / "vault"
            proj = root / "proj"
            (proj / ".tracework").mkdir(parents=True)
            (proj / ".tracework/config.yaml").write_text(
                f"knowledge_vault: {vault}\nproject_slug: proj\nprofile:\n  project_name: Proj\n  reporting_group: work\n",
                encoding="utf-8",
            )
            payload = root / "bundle.json"
            payload.write_text(
                json.dumps(
                    {
                        "entries": [
                            {
                                "timestamp": "2026-09-10T09:00:00+08:00",
                                "type": "feature",
                                "archetype": "build",
                                "capture_depth": "lite",
                                "summary": "Build entry",
                                "context": "Built helper",
                                "source": "session-recap",
                            },
                            {
                                "timestamp": "2026-09-10T10:00:00+08:00",
                                "type": "decision",
                                "archetype": "decision",
                                "capture_depth": "deep",
                                "summary": "Decision entry wins top summary",
                                "context": "Chose lock strategy",
                                "source": "session-recap",
                                "open_questions": ["Confirm timeout?"],
                            },
                        ],
                        "artifacts": [
                            {
                                "id": "art-1",
                                "project_slug": "proj",
                                "artifact_type": "design-doc",
                                "title": "Core Design",
                                "path": str(proj / "MISSING.md"),
                                "created_at": "2026-09-10T10:00:00+08:00",
                                "updated_at": "2026-09-10T10:00:00+08:00",
                                "source": "session-recap",
                                "status": "active",
                                "deletion_behavior": "source_required",
                                "source_availability": "missing",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            res = raw.commit_capture(payload, proj)
            fmt = res["formatted_receipt"]
            self.assertIn("已记录 2 条进展 -> proj", fmt)
            self.assertIn("depth=deep", fmt)
            self.assertIn("Decision entry wins top summary", fmt)
            self.assertIn("❓ 1 个开放问题", fmt)
            self.assertNotIn("0 个", fmt)
            self.assertIn("Core Design 缺少 durable locator", fmt)
            self.assertIn("可进入本周 work 报告主线候选", fmt)

            # Unassigned project with zero signal counts omits count line and uses local lane.
            unassigned = root / "unassigned"
            (unassigned / ".tracework").mkdir(parents=True)
            (unassigned / ".tracework/config.yaml").write_text(
                f"knowledge_vault: {vault}\nproject_slug: unassigned-proj\n",
                encoding="utf-8",
            )
            p2 = root / "bundle2.json"
            p2.write_text(
                json.dumps(
                    {
                        "entries": [
                            {
                                "timestamp": "2026-09-10T11:00:00+08:00",
                                "type": "fix",
                                "archetype": "maintenance",
                                "capture_depth": "lite",
                                "summary": "Quiet cleanup",
                                "context": "Removed dead flag",
                                "source": "session-recap",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            res2 = raw.commit_capture(p2, unassigned, mode="checkpoint")
            fmt2 = res2["formatted_receipt"]
            self.assertNotIn("⚠️", fmt2)
            self.assertNotIn("❓", fmt2)
            self.assertNotIn("🔄", fmt2)
            self.assertIn("已记入本周证据", fmt2)

            p3 = root / "bundle3.json"
            p3.write_text(
                json.dumps(
                    {
                        "mode": "checkpoint",
                        "entries": [
                            {
                                "timestamp": "2026-09-10T12:00:00+08:00",
                                "type": "refactor",
                                "archetype": "maintenance",
                                "capture_depth": "lite",
                                "summary": "Maintenance with question",
                                "context": "Cleaned flags",
                                "source": "session-recap",
                                "open_questions": ["Drop legacy flag?"],
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            res3 = raw.commit_capture(p3, unassigned)
            fmt3 = res3["formatted_receipt"]
            self.assertIn("1 个开放问题", fmt3)
            self.assertNotIn("❓", fmt3)
            self.assertIn("→ 已记入本周证据", fmt3)

    def test_retract_history_retains_target_summary(self):
        import tracework_state as state
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / "vault"
            week_dir = vault / "raw" / "weeks" / "2026-W35"
            week_dir.mkdir(parents=True)
            orig = {
                "timestamp": "2026-08-24T10:00:00+08:00",
                "type": "feature",
                "summary": "Overstated latency gain",
                "context": "Warm cache benchmark",
                "source": "session-recap",
            }
            retract = {
                "timestamp": "2026-08-24T10:00:00+08:00",
                "captured_at": "2026-08-25T10:00:00+08:00",
                "type": "risk",
                "summary": "Retract latency claim",
                "context": "Warm vs cold cache",
                "source": "session-recap",
                "correction": {
                    "operation": "retract",
                    "target_ref": {"week": "2026-W35", "entry_index": 0, "timestamp": "2026-08-24T10:00:00+08:00"},
                    "target_hash": state.entry_hash(orig),
                    "reason": "Warm cache artifact",
                },
            }
            (week_dir / "demo.json").write_text(json.dumps([orig, retract]), encoding="utf-8")
            view = state.read_view(vault, "demo")
            self.assertEqual(view["entries"], [])
            self.assertEqual(view["correction_history"][0]["target_summary"], "Overstated latency gain")


if __name__ == "__main__":
    unittest.main()

"""Read a capture preview from stdin and flag passages for whole-session review."""

import json
import re
import sys

from tracework_raw import validate_entry


def passages(entry):
    for field in ("summary", "context", "motivation", "root_cause", "impact"):
        if entry.get(field):
            yield field, entry[field]
    for field in ("exploration_paths", "abandoned_alternatives", "open_questions"):
        for index, value in enumerate(entry.get(field, [])):
            yield f"{field}[{index}]", value
    report = entry.get("reporting", {})
    yield "reporting.statement", report.get("outcome_candidate", {}).get("statement", "")
    yield "reporting.gap", report.get("evidence_gap", "")
    yield "lifecycle.reason", entry.get("lifecycle_transition", {}).get("reason", "")


def review(entries):
    seen = {}
    total = 0
    comparisons = []
    deltas = []
    for index, entry in enumerate(entries):
        for field, value in passages(entry):
            if not value:
                continue
            key = f"{index}.{field}"
            units = len(re.findall(r"[\u3400-\u9fff]|[\w.-]+", value, re.ASCII))
            total += units
            if re.search(r"\d+\.\d+(?:\s*[、,，/]\s*\d+\.\d+)+", value):
                comparisons.append(key)
            if re.search(r"(?:[+-]|提高|提升|下降|高|低|增减|减少|增加)\s*\d+\.\d+\s*(?:分|%|个百分点)", value):
                deltas.append(key)
            if units > 115:
                yield f"{key}: {units} units. Keep the decisive fact and its qualifier."
            if re.search(r"(?:[a-zA-Z][\w=.-]*[、/,， ]+){2,}[a-zA-Z][\w=.-]+", value, re.ASCII) and re.search(r"[\u3400-\u9fff]", value):
                yield f"{key}: check for a settings list. Describe the selected approach in execution order."
            for sentence in re.split(r"。|[！？!?]|[.](?=\s|$)", value):
                claim = sentence.strip()
                if claim in seen:
                    yield f"{key}: repeats {seen[claim]}."
                if claim:
                    seen[claim] = key
        if entry.get("reporting") and entry.get("exploration_paths"):
            yield f"{index}.reporting: identify the unique consequence or omit this optional field."
        for ref in entry.get("source_refs", []):
            if ref.get("type") == "conversation" and "#steps=" in ref.get("ref", ""):
                yield f"{index}.source_refs: keep the conversation ID intact. Put step ranges in note."
    if comparisons and deltas:
        yield f"{deltas}: check derived differences against {comparisons}. Keep the original measures once and distinct exceptions."
    if total > 600 * len(entries):
        yield f"Session: {total} prose units. Remove repeated conclusions, run details and secondary metrics."


def main():
    entries = json.load(sys.stdin)
    if not isinstance(entries, list) or not entries or not all(isinstance(e, dict) and e.get("summary") and e.get("context") for e in entries):
        sys.exit("Expected a nonempty JSON array of entries with summary and context.")
    errors = []
    for index, entry in enumerate(entries):
        try:
            validate_entry(entry)
        except ValueError as error:
            errors.append(f"{index}: {error}")
    if errors:
        sys.exit("\n".join(errors))
    print(json.dumps(list(review(entries)), ensure_ascii=False))


if __name__ == "__main__":
    main()

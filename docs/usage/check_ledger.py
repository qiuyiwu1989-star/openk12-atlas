"""Validate the project ledger and report totals by source and phase."""
import json
from collections import Counter, defaultdict
from pathlib import Path


def summarize(path):
    groups = defaultdict(Counter)
    seen = set()
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        row = json.loads(line)
        key = (row["actor"], row["batch"], row["phase"])
        if key in seen:
            raise ValueError(f"line {number}: duplicate {key}")
        seen.add(key)
        source = row["source"]
        if source not in {"log", "billing", "estimate"}:
            raise ValueError(f"line {number}: unknown source {source}")
        total = row["total_tokens"]
        split = [row[k] for k in ("input_tokens", "cached_input_tokens", "output_tokens")]
        if not isinstance(total, int) or total < 0:
            raise ValueError(f"line {number}: invalid total")
        if any(v is not None for v in split):
            if not all(isinstance(v, int) and v >= 0 for v in split):
                raise ValueError(f"line {number}: incomplete token breakdown")
            inputs, cached, outputs = split
            if inputs < cached or inputs + outputs != total:
                raise ValueError(f"line {number}: inconsistent token counts")
        attempted, valid, passed = [row[k] for k in ("items_attempted", "items_valid", "items_passed")]
        counts = [v for v in (attempted, valid, passed) if v is not None]
        if any(not isinstance(v, int) or v < 0 for v in counts) or counts != sorted(counts, reverse=True):
            raise ValueError(f"line {number}: inconsistent item counts")
        scope = row.get("round", "R1" if row["line"] == "R1" else "R2")
        group = groups[scope, row["actor"], source, row["phase"]]
        group["total_tokens"] += total
        group["rows"] += 1
        if split[1] is not None:
            group["cached_input_tokens"] += split[1]
    return groups


if __name__ == "__main__":
    groups = summarize(Path(__file__).with_name("token-ledger.jsonl"))
    totals = defaultdict(Counter)
    for (scope, actor, source, phase), counts in sorted(groups.items()):
        print(scope, actor, source, phase, dict(counts))
        totals[scope, actor, source].update(counts)
    for key, counts in sorted(totals.items()):
        print(*key, "TOTAL", dict(counts))

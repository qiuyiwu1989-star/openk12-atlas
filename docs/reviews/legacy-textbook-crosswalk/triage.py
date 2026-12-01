"""Inventory old curriculum patches and find exact-text candidates in Atlas."""
import argparse
import collections
import json
import re
import subprocess
import unicodedata
from pathlib import Path


def atlas_text(repo, ref, path):
    return subprocess.check_output(
        ["git", "-C", str(repo), "show", f"{ref}:{path}"], encoding="utf-8"
    )


def normalize(value):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", value or ""))


def keys(subject, doc, source, statement):
    return (
        (subject, normalize(doc), normalize(source), normalize(statement)),
        (subject, normalize(doc), normalize(source)),
        (subject, normalize(statement)),
    )


def triage(repo, ref, patches):
    groups = [collections.defaultdict(list) for _ in range(3)]
    ids = set()
    manifest = json.loads(atlas_text(repo, ref, "atlas/manifest.json"))
    files = manifest["files"]["capabilities"]
    for relative in sorted(files.values()):
        for line in atlas_text(repo, ref, "atlas/" + relative).splitlines():
            if not line.strip():
                continue
            cap = json.loads(line)
            if cap["status"]["deprecated"]:
                continue
            ids.add(cap["id"])
            standard = cap["standard"]
            for group, key in zip(groups, keys(
                cap["subject"], standard.get("doc"), standard.get("text"), cap["statement"]
            )):
                if all(key):
                    group[key].append(cap["id"])

    for path in sorted(patches.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            source = row.get("provenance")
            if not source or not row.get("statement") or row.get("changes"):
                continue
            old_id = row["id"]
            subject = row["discipline"]
            matches = [("same_id", [old_id])] if old_id in ids else []
            for group, key, tier in zip(
                groups,
                keys(subject, source.get("srcDocument") or source.get("srcDoc"),
                     source.get("srcText"), row["statement"]),
                ("same_source_and_statement", "same_source", "same_statement"),
            ):
                if key in group:
                    matches.append((tier, sorted(group[key])))
            yield {
                "old_id": old_id,
                "patch_file": path.name,
                "subject": subject,
                "status": "needs_review",
                "text_match": matches[0][0] if matches else "no_exact_match",
                "candidates": dict(matches),
            }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("atlas", type=Path)
    parser.add_argument("legacy_patches", type=Path)
    parser.add_argument("--ref", required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    rows = list(triage(args.atlas, args.ref, args.legacy_patches))
    if args.output:
        with args.output.open("w", encoding="utf-8") as out:
            for row in rows:
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(json.dumps(dict(collections.Counter(row["text_match"] for row in rows)), ensure_ascii=False))
    print(f"Total review candidates: {len(rows)}")


if __name__ == "__main__":
    main()

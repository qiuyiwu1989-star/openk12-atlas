"""Validate the two-chapter review fixture against the Atlas checkout."""
import argparse
import json
import subprocess
from pathlib import Path


def read_atlas(repo, ref, path):
    output = subprocess.check_output(
        ["git", "-C", str(repo), "show", f"{ref}:{path}"], encoding="utf-8"
    )
    return [json.loads(line) for line in output.splitlines() if line.strip()]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_public_api(api, fixture, lessons):
    for section in fixture["sections"]:
        for lesson in section["lessons"]:
            lesson_id = lesson["id"]
            book_id = lessons[lesson_id]["ebook_id"]
            volume = json.loads((api / "v1" / "lessons" / f"{book_id}.json").read_text(encoding="utf-8"))
            matches = [
                row for unit in volume["units"] for row in unit["lessons"] if row["id"] == lesson_id
            ]
            require(len(matches) == 1, f"{lesson_id}: missing or duplicate public lesson")
            mapped = {row["id"]: row["fit"] for row in matches[0]["caps"]}
            expected = {row["id"]: row["fit"] for row in lesson["capabilities"]}
            require(mapped == expected, f"{lesson_id}: public mapping differs")
            for cap in lesson["capabilities"]:
                published = json.loads(
                    (api / "v1" / "capabilities" / f"{cap['id']}.json").read_text(encoding="utf-8")
                )
                require(published["standard"] == cap["standard"], f"{cap['id']}: public source differs")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("atlas", type=Path)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("--ref", help="Atlas revision to check. Defaults to the fixture revision.")
    parser.add_argument("--api", type=Path, help="Optional Atlas API build directory.")
    args = parser.parse_args()
    fixture = json.loads(args.fixture.read_text(encoding="utf-8"))
    ref = args.ref or fixture["atlas_commit"]
    lessons = {row["id"]: row for row in read_atlas(args.atlas, ref, "atlas/textbooks/lessons.jsonl")}
    mappings = {
        row["lesson"]: row for row in read_atlas(args.atlas, ref, "atlas/mappings/lesson-capabilities.jsonl")
    }
    capabilities = {
        row["id"]: row
        for subject in ("math", "physics")
        for row in read_atlas(args.atlas, ref, f"atlas/capabilities/{subject}.jsonl")
    }

    count = 0
    for section in fixture["sections"]:
        section_lessons = {lesson["id"] for lesson in section["lessons"]}
        patch_ids = {patch["id"] for patch in section["legacy_patches"]}
        for lesson in section["lessons"]:
            lesson_id = lesson["id"]
            current = lessons[lesson_id]
            for field in ("title", "unit", "volume", "grade"):
                require(lesson[field] == current[field], f"{lesson_id}: changed {field}")
            mapped = {row["id"]: row["fit"] for row in mappings[lesson_id]["caps"]}
            expected = {row["id"]: row["fit"] for row in lesson["capabilities"]}
            require(mapped == expected, f"{lesson_id}: mapping changed")
            for cap in lesson["capabilities"]:
                current_cap = capabilities[cap["id"]]
                require(not current_cap["status"]["deprecated"], f"{cap['id']}: deprecated")
                for field in ("statement", "standard"):
                    require(cap[field] == current_cap[field], f"{cap['id']}: changed {field}")
            count += 1
        for check in section["checks"]:
            require(set(check["lesson_ids"]) <= section_lessons, f"{check['id']}: invalid lesson")
            present = {cap["id"] for lid in check["lesson_ids"] for cap in mappings[lid]["caps"]}
            require(set(check["capability_ids"]) <= present, f"{check['id']}: invalid capability")
            require(set(check["legacy_patch_ids"]) <= patch_ids, f"{check['id']}: invalid old anchor")
    print(f"Verified {count} Atlas lesson mappings at {ref}.")
    if args.api:
        check_public_api(args.api, fixture, lessons)
        print(f"Verified {count} public lesson mappings and their curriculum sources.")


if __name__ == "__main__":
    main()

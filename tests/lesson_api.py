"""Check published lesson mappings against the reviewed source and the downloadable ZIP."""
import collections
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
READY = {"AI 共创版·已交叉审定", "AI 共创版·已按审定修订"}


def rows(path):
    with (ROOT / path).open(encoding="utf-8") as source:
        return [json.loads(line) for line in source if line.strip()]


def check(build):
    directory = build / "v1" / "lessons"
    index = json.loads((directory / "index.json").read_text(encoding="utf-8"))
    approved = {row["lesson"]: row for row in rows("atlas/mappings/lesson-capabilities.jsonl")
                if row.get("status") in READY}
    books = collections.defaultdict(set)
    for row in rows("atlas/textbooks/lessons.jsonl"):
        books[row["ebook_id"]].add(row["id"])
    all_books = [book for stage in index["stages"] for subject in stage["subjects"]
                 for publisher in subject["publishers"] for book in publisher["volumes"]]
    assert books and len(all_books) == len(books) and {b["id"] for b in all_books} == set(books), "册目录不符"
    files = {"index.json"}
    for book in all_books:
        filename = book["id"] + ".json"
        assert book["url"] == "/api/v1/lessons/" + filename, book["id"]
        files.add(filename)
        volume = json.loads((directory / filename).read_text(encoding="utf-8"))
        lessons = [lesson for unit in volume["units"] for lesson in unit["lessons"]]
        expected = books[book["id"]]
        assert len(lessons) == len(expected) and {l["id"] for l in lessons} == expected, filename
        indexed = [l["id"] for unit in book["units"] for l in unit["lessons"]]
        assert len(indexed) == len(set(indexed)) and set(indexed) == expected.intersection(approved), filename
        for lesson in lessons:
            mapping = approved.get(lesson["id"], {})
            assert (lesson["kind"], lesson["caps"]) == (mapping.get("kind"), mapping.get("caps", [])), lesson["id"]
    with zipfile.ZipFile(build / "v1/download/lessons.zip") as archive:
        paths = {"api/v1/lessons/" + name for name in files}
        assert len(archive.namelist()) == len(paths) and set(archive.namelist()) == paths, "ZIP 文件清单不符"
        for name in files:
            assert archive.read("api/v1/lessons/" + name) == (directory / name).read_bytes(), name
    print(f"{len(books)} 册，{sum(map(len, books.values()))} 课，ZIP 中 {len(files)} 份公开 JSON 逐一一致")


if __name__ == "__main__":
    check(Path(sys.argv[1]))

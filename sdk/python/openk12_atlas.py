"""OpenK12 Atlas 只读客户端，Python 3.9+ 标准库。"""
import json
import re
from urllib.parse import urlsplit
from urllib.request import urlopen

DEFAULT_URL = "https://k12.chaoneng.net/api/v1/"


def _segment(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", value):
        raise ValueError("请输入有效的编号或学科代号。")
    return value


class Atlas:
    def __init__(self, base_url=DEFAULT_URL, timeout=30):
        parsed = urlsplit(base_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc or parsed.query or parsed.fragment:
            raise ValueError("接口地址应是一个 HTTP 或 HTTPS 目录。")
        self._base = base_url.rstrip("/") + "/"
        self._timeout = timeout
        self._search_index = None

    def _read(self, path, binary=False):
        with urlopen(self._base + path, timeout=self._timeout) as response:
            return response.read() if binary else json.load(response)

    def index(self):
        return self._read("index.json")

    def capability(self, id):
        return self._read("capabilities/" + _segment(id) + ".json")

    def subject(self, slug):
        return self._read("subjects/" + _segment(slug) + ".json")

    def grade(self, year):
        if type(year) is not int or not 1 <= year <= 12:
            raise ValueError("年级范围是 1 至 12。")
        return self._read("grades/%s.json" % year)

    def path(self, id):
        return self._read("paths/" + _segment(id) + ".json")

    def monitoring(self):
        return self._read("monitoring.json")

    def lessons(self):
        return self._read("lessons/index.json")

    def volume(self, book_id):
        return self._read("lessons/" + _segment(book_id) + ".json")

    def tables(self):
        return self._read("download/tables/index.json")

    def table(self, slug, format):
        if format not in ("csv", "xlsx"):
            raise ValueError("表格格式可选 csv 或 xlsx。")
        return self._read("download/tables/" + _segment(slug) + "." + format, binary=True)

    def manifest(self):
        return self._read("download/manifest.json")

    def download(self, filename):
        if not isinstance(filename, str) or not re.fullmatch(r"(?:capabilities/)?[A-Za-z0-9_-]+\.(?:jsonl?|zip)", filename):
            raise ValueError("请输入下载目录中的文件名。")
        return self._read("download/" + filename, binary=True)

    def search(self, query, limit=20):
        if not isinstance(query, str) or type(limit) is not int or limit < 1:
            raise ValueError("搜索词应为文字，条数应为正整数。")
        needle = query.strip().lower()
        if not needle:
            return []
        if self._search_index is None:
            self._search_index = self._read("search.json")
        hits = []
        for row in self._search_index["rows"]:
            hit = dict(zip(self._search_index["fields"], row))
            if hit.get("deprecated"):
                continue
            if any(needle in str(hit.get(key) or "").lower() for key in ("id", "subject", "statement", "terms")):
                hits.append(hit)
                if len(hits) == limit:
                    break
        return hits

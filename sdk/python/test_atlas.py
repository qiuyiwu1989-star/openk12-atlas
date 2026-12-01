import io
import json
import unittest
from urllib.error import HTTPError
from unittest.mock import patch

from openk12_atlas import Atlas


class AtlasTest(unittest.TestCase):
    def setUp(self):
        self.base = "https://example.test/base/v1"
        self.atlas = Atlas(self.base, timeout=7)

    @patch("openk12_atlas.urlopen")
    def test_endpoints(self, opener):
        def respond(url, timeout):
            self.assertEqual(timeout, 7)
            return io.BytesIO(json.dumps({"url": url}).encode())
        opener.side_effect = respond
        for get, path in [
            (self.atlas.index, "index"), (lambda: self.atlas.capability("ca_one"), "capabilities/ca_one"),
            (lambda: self.atlas.subject("info-tech"), "subjects/info-tech"), (lambda: self.atlas.grade(12), "grades/12"),
            (self.atlas.lessons, "lessons/index"), (lambda: self.atlas.volume("book-1"), "lessons/book-1"),
            (self.atlas.tables, "download/tables/index"), (lambda: self.atlas.path("ca_now"), "paths/ca_now"), (self.atlas.monitoring, "monitoring"), (self.atlas.manifest, "download/manifest")
        ]:
            self.assertEqual(get()["url"], self.base + "/" + path + ".json")
        opener.side_effect = None
        opener.return_value = io.BytesIO(bytes([0, 255]))
        self.assertEqual(self.atlas.download("lessons.zip"), bytes([0, 255]))
        opener.assert_called_with(self.base + "/download/lessons.zip", timeout=7)
        opener.return_value = io.BytesIO(b"sheet")
        self.assertEqual(self.atlas.table("math", "xlsx"), b"sheet")
        opener.assert_called_with(self.base + "/download/tables/math.xlsx", timeout=7)
        with self.assertRaises(ValueError):
            self.atlas.table("math", "html")

    @patch("openk12_atlas.urlopen")
    def test_search_retry_cache_and_terms(self, opener):
        ix = {"fields": ["id", "statement", "subject", "deprecated", "terms"],
              "rows": [["ca_old", "加法", "数学", True, "合起来"], ["ca_now", "加法", "数学", False, "合起来"]]}
        opener.side_effect = [HTTPError(self.base, 503, "retry", {}, None), io.BytesIO(json.dumps(ix).encode())]
        self.assertEqual(self.atlas.search("   "), [])
        with self.assertRaises(HTTPError) as error:
            self.atlas.search("合起来")
        self.assertEqual(error.exception.code, 503)
        self.assertEqual([x["id"] for x in self.atlas.search("合起来")], ["ca_now"])
        self.assertEqual(self.atlas.search("ca_NOW")[0]["subject"], "数学")
        self.assertEqual(opener.call_count, 2)

    @patch("openk12_atlas.urlopen")
    def test_invalid_input_and_response(self, opener):
        for call in (lambda: self.atlas.grade(False), lambda: self.atlas.grade(13),
                     lambda: self.atlas.volume("other/book"), lambda: self.atlas.capability(""),
                     lambda: self.atlas.download("/another-file.txt"), lambda: self.atlas.search("分数", 0)):
            with self.assertRaises(ValueError):
                call()
        opener.assert_not_called()
        opener.return_value = io.BytesIO(b"not json")
        with self.assertRaises(json.JSONDecodeError):
            self.atlas.index()
        opener.side_effect = HTTPError(self.base, 404, "Not Found", {}, None)
        with self.assertRaises(HTTPError) as error:
            self.atlas.volume("unknown")
        self.assertEqual(error.exception.code, 404)


if __name__ == "__main__":
    unittest.main()

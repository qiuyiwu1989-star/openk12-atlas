"""Check same-site href/src paths in all rendered HTML against a mounted site root."""
import json
import sys
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit
from urllib.request import urlopen
from urllib.error import URLError

DEPLOYED_MOUNTS = {"/2d/", "/3d/", "/atlas/status/", "/design/"}


class Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = set()
        self.forms = set()

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag == "form" and attr.get("action") and attr.get("method", "get").lower() != "get":
            self.forms.add((attr["method"].upper(), attr["action"]))
        for key, value in attrs:
            if key == "action" and attr.get("method", "get").lower() != "get":
                continue
            if key in ("href", "src", "action") and value and not value.startswith("#"):
                self.links.add(value)


def inspect(root, origin, deployed_mounts):
    origin = urlsplit(origin)
    internal_hosts = {origin.netloc, "k12.chaoneng.net"}
    # Path.rglob doesn't traverse a site's symlink mounts on all supported Python versions.
    import os
    paths = {}
    unresolved = defaultdict(list)
    forms = set()
    files = 0
    for dirname, _, names in os.walk(root, followlinks=True):
        for name in names:
            if not name.endswith(".html"):
                continue
            source = Path(dirname, name)
            route = "/" + source.relative_to(root).as_posix()
            page = Links()
            page.feed(source.read_text(encoding="utf-8"))
            forms.update(page.forms)
            files += 1
            for href in page.links:
                parsed = urlsplit(urljoin(f"{origin.scheme}://{origin.netloc}{route}", href))
                if parsed.scheme not in ("http", "https") or parsed.netloc not in internal_hosts:
                    continue
                url_path = unquote(parsed.path)
                if url_path not in paths:
                    target = root / url_path.lstrip("/")
                    paths[url_path] = target.is_file() or (target / "index.html").is_file()
                if not paths[url_path] and len(unresolved[url_path]) < 3:
                    unresolved[url_path].append(route)
    if not files:
        raise ValueError("指定目录没有构建后的 HTML")
    deployed = []
    if deployed_mounts:
        for mount in sorted(DEPLOYED_MOUNTS.intersection(unresolved)):
            try:
                with urlopen("https://k12.chaoneng.net" + mount, timeout=20) as response:
                    response.read(1)
                    deployed.append(dict(path=mount, status=response.status))
                    if response.status == 200:
                        del unresolved[mount]
            except (OSError, URLError) as error:
                deployed.append(dict(path=mount,error=str(error)))
    return dict(htmlFiles=files, uniquePaths=len(paths), deployedMounts=deployed,
                forms=[dict(method=m,action=a) for m,a in sorted(forms)],
                missing=[dict(path=p, examples=v) for p,v in sorted(unresolved.items())])


if __name__ == "__main__":
    result = inspect(Path(sys.argv[1]).resolve(), sys.argv[2], "--deployed-mounts" in sys.argv[4:])
    Path(sys.argv[3]).write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(f'{result["htmlFiles"]} 个 HTML，{result["uniquePaths"]} 个站内路径，{len(result["missing"])} 个无法验证')
    sys.exit(bool(result["missing"]))

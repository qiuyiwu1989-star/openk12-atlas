import sys
from openk12_atlas import Atlas

atlas = Atlas(*sys.argv[1:2])
info = atlas.index()
print(info["name"], info["version"])
hits = atlas.search("带余除法", 1)
if not hits:
    raise ValueError("没有找到示例能力点。")
cap = atlas.capability(hits[0]["id"])
print(cap["id"], cap["statement"])
print("第一套诊断题数", len((cap.get("diagnostics") or {}).get("items", [])))
if info["endpoints"].get("lessons"):
    catalog = atlas.lessons()
    book = catalog["stages"][0]["subjects"][0]["publishers"][0]["volumes"][0]
    volume = atlas.volume(book["id"])
    print(volume["name"], volume["units"][0]["lessons"][0]["title"])
else:
    print("当前服务的接口总览尚未列出教材目录。")

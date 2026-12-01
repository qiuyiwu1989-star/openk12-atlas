"""Verify the XLSX download against its public CSV and data dictionary before upload."""
import csv
import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from subject_tables import COLUMNS, SPREADSHEET, csv_cell

NS = {"s": SPREADSHEET}


def worksheet_rows(archive, part, width):
    sheet = ET.fromstring(archive.read(part))
    for row in sheet.findall("s:sheetData/s:row", NS):
        values = [""] * width
        for cell in row.findall("s:c", NS):
            ref = cell.attrib["r"]
            column = ref.removesuffix(row.attrib["r"])
            if len(column) != 1 or not "A" <= column <= chr(64 + width):
                raise ValueError(f"{archive.filename}: {part} {ref} 超出字段范围")
            if cell.find("s:f", NS) is not None:
                raise ValueError(f"{archive.filename}: {part} {ref} 包含公式")
            if cell.get("t") == "inlineStr":
                value = "".join(cell.find("s:is", NS).itertext())
            elif cell.get("t") in (None, "n"):
                value = cell.findtext("s:v", default="", namespaces=NS)
            else:
                raise ValueError(f"{archive.filename}: {part} {ref} 数据类型无法核对")
            values[ord(column) - 65] = value
        yield values


def check(directory):
    index = json.loads((directory / "index.json").read_text(encoding="utf-8"))
    expected = [dict(key=k, label=l, description=d) for k, l, d, _ in COLUMNS]
    if index["columns"] != expected or not index["subjects"]:
        raise ValueError("下载目录的字段或学科清单不完整")
    headers = [col["label"] for col in expected]
    dictionary = [["列名", "字段", "含义"]] + [[c["label"], c["key"], c["description"]] for c in expected]
    slugs = [s["slug"] for s in index["subjects"]]
    for suffix in ("csv", "xlsx"):
        if len(set(slugs)) != len(slugs) or {p.stem for p in directory.glob("*." + suffix)} != set(slugs):
            raise ValueError(f"{suffix} 文件清单与学科目录不一致")
    for subject in index["subjects"]:
        slug = subject["slug"]
        with (directory / (slug + ".csv")).open(encoding="utf-8-sig", newline="") as f:
            exported = list(csv.reader(f))
        with ZipFile(directory / (slug + ".xlsx")) as archive:
            sheets = sorted(n for n in archive.namelist() if n.startswith("xl/worksheets/"))
            if sheets != ["xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml"]:
                raise ValueError(f"{slug}: 工作簿包含未声明的工作表")
            if list(worksheet_rows(archive, sheets[1], 3)) != dictionary:
                raise ValueError(f"{slug}: 工作簿字段字典不一致")
            actual = [[csv_cell(v) for v in row] for row in worksheet_rows(archive, sheets[0], len(headers))]
        if not exported or exported[0] != headers or len(exported) != subject["count"] + 1 or actual != exported:
            raise ValueError(f"{slug}: CSV 与工作簿的字段、行数或单元格文本不一致")
    print(f"已核对 {len(slugs)} 个学科的 CSV、XLSX 及 {len(headers)} 列数据字典")


if __name__ == "__main__":
    check(Path(sys.argv[1]))

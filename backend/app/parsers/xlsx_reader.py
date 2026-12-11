"""엑셀(.xlsx/.xls) 시트를 단순한 2차원 리스트로 읽는다.

grid[r][c] 는 0부터 시작하는 행/열 인덱스의 값(문자열/숫자/None).
교육청 시스템에서 내려받은 파일은 스타일 정보가 비표준이라 openpyxl 이 열지 못하는 경우가
있어, xlsx 내부 XML 을 직접 읽는 방식을 기본으로 쓰고 실패하면 openpyxl 로 다시 시도한다.
병합 셀은 왼쪽 위 칸에만 값이 있으므로 그대로 둔다(파서가 헤더 위치로 처리).
"""
from __future__ import annotations

import re
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

_NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}
_T = "{%s}t" % _NS["m"]
_REF = re.compile(r"([A-Z]+)(\d+)")


@dataclass
class Sheet:
    name: str
    grid: list[list[object]]
    merged: list[tuple[int, int, int, int]] = field(default_factory=list)  # (r1,c1,r2,c2) 0-based

    @property
    def nrows(self) -> int:
        return len(self.grid)

    def cell(self, r: int, c: int):
        if 0 <= r < len(self.grid) and 0 <= c < len(self.grid[r]):
            return self.grid[r][c]
        return None

    def row_text(self, r: int) -> list[str]:
        return [("" if v is None else str(v)).strip() for v in (self.grid[r] if r < len(self.grid) else [])]


def _col_idx(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def _num(s: str):
    try:
        f = float(s)
    except ValueError:
        return s
    return int(f) if f.is_integer() and "e" not in s.lower() and "." not in s else f


def _read_xlsx_raw(path: Path) -> list[Sheet]:
    z = zipfile.ZipFile(path)
    names = set(z.namelist())
    shared: list[str] = []
    if "xl/sharedStrings.xml" in names:
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", _NS):
            shared.append("".join(t.text or "" for t in si.iter(_T)))
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    rmap = {r.get("Id"): r.get("Target") for r in rels}
    sheets: list[Sheet] = []
    for s in wb.find("m:sheets", _NS):
        target = rmap[s.get("{%s}id" % _NS["r"])].lstrip("/")
        if not target.startswith("xl/"):
            target = "xl/" + target
        root = ET.fromstring(z.read(target))
        rows: dict[int, dict[int, object]] = {}
        for row in root.iterfind(".//m:sheetData/m:row", _NS):
            rn = int(row.get("r")) - 1
            cells: dict[int, object] = {}
            for c in row.findall("m:c", _NS):
                ref = _REF.match(c.get("r") or "")
                if not ref:
                    continue
                t = c.get("t")
                v = c.find("m:v", _NS)
                if t == "inlineStr":
                    is_ = c.find("m:is", _NS)
                    val = "".join(x.text or "" for x in is_.iter(_T)) if is_ is not None else None
                elif v is None or v.text is None:
                    val = None
                elif t == "s":
                    val = shared[int(v.text)]
                elif t in ("str", "e"):
                    val = v.text
                elif t == "b":
                    val = v.text == "1"
                else:
                    val = _num(v.text)
                if val == "":
                    val = None
                cells[_col_idx(ref.group(1))] = val
            rows[rn] = cells
        nrow = max(rows) + 1 if rows else 0
        grid: list[list[object]] = []
        for r in range(nrow):
            cells = rows.get(r, {})
            width = max(cells) + 1 if cells else 0
            grid.append([cells.get(i) for i in range(width)])
        merged = []
        for m in root.iterfind(".//m:mergeCell", _NS):
            a, _, b = (m.get("ref") or "").partition(":")
            ra, rb = _REF.match(a), _REF.match(b or a)
            if ra and rb:
                merged.append((int(ra.group(2)) - 1, _col_idx(ra.group(1)), int(rb.group(2)) - 1, _col_idx(rb.group(1))))
        sheets.append(Sheet(s.get("name"), grid, merged))
    return sheets


def _read_xlsx_openpyxl(path: Path) -> list[Sheet]:
    import openpyxl

    wb = openpyxl.load_workbook(path, data_only=True)
    sheets = []
    for ws in wb.worksheets:
        grid = [list(row) for row in ws.iter_rows(values_only=True)]
        merged = [(m.min_row - 1, m.min_col - 1, m.max_row - 1, m.max_col - 1) for m in ws.merged_cells.ranges]
        sheets.append(Sheet(ws.title, grid, merged))
    wb.close()
    return sheets


def _read_xls(path: Path) -> list[Sheet]:
    import xlrd

    book = xlrd.open_workbook(str(path))
    sheets = []
    for sh in book.sheets():
        grid = [[(sh.cell_value(r, c) if sh.cell_value(r, c) != "" else None) for c in range(sh.ncols)] for r in range(sh.nrows)]
        sheets.append(Sheet(sh.name, grid, []))
    return sheets


def read_workbook(path: str | Path) -> list[Sheet]:
    path = Path(path)
    if path.suffix.lower() == ".xls":
        return _read_xls(path)
    try:
        return _read_xlsx_raw(path)
    except Exception:
        return _read_xlsx_openpyxl(path)

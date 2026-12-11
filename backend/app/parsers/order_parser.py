"""발주서 엑셀 파서.

지원 양식
- A: 교육청 표준 발주서  (헤더: NO | 식품명/상세식품명 | 규격/단위 | … | 속성정보 | MM.DD … | 총량)
- B: 학교 자체 양식(화천중고) (헤더: NO | 식품명 | 속성설명 | 단위 | 1 … 31 | 총 량, [발송] : 학교명)
- H: 현품설명서 (헤더에 식품공통코드, 단가)
- 블록형: 공급처별 결과물처럼 '거래처명 : 학교' 블록이 여러 개인 파일(과거 이력 학습용)

열 위치는 고정하지 않고 헤더 글자로 찾는다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .normalize import clean_text, parse_mmdd, parse_period, to_int_or_none, to_qty
from .xlsx_reader import Sheet, read_workbook


@dataclass
class ParsedLine:
    row: int                      # 엑셀 행 번호(1부터)
    line_no: int | None           # 원본 NO
    name: str
    spec: str = ""
    eco_cert: str = ""
    origin: str = ""
    attributes: str = ""
    total_qty: float = 0.0
    qty_by_date: dict[date, float] = field(default_factory=dict)
    food_code: str = ""
    unit_price: float | None = None
    extra: list[str] = field(default_factory=list)   # 총량 오른쪽 메모/구분 칸
    school: str = ""              # 블록형 파일에서 블록의 학교명
    block_title: str = ""


@dataclass
class ParsedFile:
    filename: str
    kind: str = "unknown"         # order / hyunpum / unknown
    fmt: str = ""                 # A / B / H
    title: str = ""
    order_type: str = ""          # 부식업체(농공산), 공산품, 육류 …
    meal: str = ""                # 중식 / 조석식 …
    school: str = ""
    period_start: date | None = None
    period_end: date | None = None
    lines: list[ParsedLine] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    category_list: list[dict] = field(default_factory=list)   # '품목구분_목록' 시트(있으면)
    blocks: list[str] = field(default_factory=list)            # 블록 학교명 순서

    @property
    def dates(self) -> list[date]:
        ds = sorted({d for ln in self.lines for d in ln.qty_by_date})
        return ds


_TITLE = re.compile(r"【(.*?)】")
_PAREN = re.compile(r"\((.*)\)")


def _norm_header(s: str) -> str:
    # 공백과 앞번호(①②③)를 지운다: '②입찰단가' → '입찰단가', '식품 공통코드' → '식품공통코드'
    return re.sub(r"[\s\u2460-\u2473]+", "", s or "")


def _is_header_row(cells: list[str]) -> bool:
    hs = [_norm_header(c) for c in cells]
    has_name = any(h in ("식품명/상세식품명", "식품명", "품목명", "식품공통코드명") for h in hs)
    has_other = any(h in ("NO", "규격/단위", "속성정보", "속성설명") for h in hs)
    return has_name and has_other


@dataclass
class _ColMap:
    no: int | None = None
    name: int | None = None
    spec: int | None = None
    eco: int | None = None
    origin: int | None = None
    attrs: int | None = None
    total: int | None = None
    price: int | None = None
    code: int | None = None
    category: int | None = None
    dates: list[tuple[int, object]] = field(default_factory=list)   # (col, header raw)
    day_numbers: list[tuple[int, int]] = field(default_factory=list)  # B양식 (col, day)
    last_col: int = 0


def _map_columns(cells: list[object]) -> _ColMap:
    cm = _ColMap()
    for i, raw in enumerate(cells):
        h = _norm_header(clean_text(raw))
        if not h:
            continue
        cm.last_col = i
        if h == "NO" or h == "원본NO" or h == "발주서NO":
            cm.no = i
        elif h in ("식품명/상세식품명", "식품명", "품목명", "식품공통코드명"):
            if cm.name is None:
                cm.name = i
        elif h == "규격/단위" or h == "단위":
            if cm.spec is None:
                cm.spec = i
        elif h.startswith("친환경"):
            cm.eco = i
        elif h == "원산지":
            cm.origin = i
        elif h in ("속성정보", "속성설명"):
            cm.attrs = i
        elif h in ("총량", "입찰수량"):
            if cm.total is None:
                cm.total = i
        elif h == "단가" or h.endswith("단가"):
            if cm.price is None:
                cm.price = i
        elif h == "식품공통코드":
            if cm.code is None:
                cm.code = i
        elif h in ("품목구분", "최종분류"):
            cm.category = i
        elif parse_mmdd(raw) is not None and (isinstance(raw, float) or "." in str(raw)):
            cm.dates.append((i, raw))
        else:
            n = to_int_or_none(raw)
            if n is not None and 1 <= n <= 31:
                cm.day_numbers.append((i, n))
    return cm


def _resolve_dates(cm: _ColMap, period: tuple[date, date] | None, warnings: list[str]) -> dict[int, date]:
    """헤더의 MM.DD / 일자 숫자를 실제 날짜로 바꾼다. 연도는 기간에서 가져온다."""
    out: dict[int, date] = {}
    base_year = period[0].year if period else date.today().year
    base_month = period[0].month if period else None
    prev: date | None = None
    for col, raw in cm.dates:
        md = parse_mmdd(raw)
        if md is None:
            continue
        m, d = md
        y = base_year + (1 if base_month and m < base_month else 0)
        try:
            dt = date(y, m, d)
        except ValueError:
            warnings.append(f"날짜 헤더 해석 불가: {raw}")
            continue
        if prev and dt <= prev:
            warnings.append(f"날짜 순서 이상: {raw}")
        prev = dt
        out[col] = dt
    if not cm.dates and cm.day_numbers:
        if not period:
            warnings.append("기간을 찾지 못해 일자 열(1~31)을 날짜로 바꿀 수 없음")
            return out
        y, m = period[0].year, period[0].month
        for col, day in cm.day_numbers:
            try:
                out[col] = date(y, m, day)
            except ValueError:
                pass
    return out


def _meta_from_rows(sheet: Sheet, upto: int, pf: ParsedFile) -> None:
    for r in range(min(upto, sheet.nrows)):
        for c, v in enumerate(sheet.row_text(r)):
            if not v:
                continue
            t = _TITLE.search(v)
            if t and not pf.title:
                pf.title = t.group(1).strip()
                p = _PAREN.search(pf.title)
                if p:
                    pf.order_type = p.group(1).strip()
            if v.startswith("기간"):
                per = parse_period(v)
                if per:
                    pf.period_start, pf.period_end = per
                tail = v.split("~", 1)[-1]
                p = _PAREN.search(tail)
                if p:
                    pf.meal = p.group(1).strip()
            if v == "계약건명" and not pf.school:
                nxt = next((x for x in sheet.row_text(r)[c + 1:] if x), "")
                pf.school = nxt  # '동송초등학교 11월 급식 식재료 …' → 학교 찾기에서 이름만 골라냄
            if v.startswith("거래처명") and ":" in v and not pf.school:
                pf.school = v.split(":", 1)[1].strip()
            if v.startswith("[발송]") and ":" in v:
                pf.school = v.split(":", 1)[1].strip()
                pf.fmt = "B"
            if "납품업체군" in v and ":" in v:
                pf.order_type = v.split(":", 1)[1].strip()
            if r <= 2 and not pf.title and ("발주서" in v) and c == 0:
                pf.title = v


def parse_sheet_blocks(sheet: Sheet, pf: ParsedFile) -> None:
    """시트를 위에서 아래로 훑으며 (거래처명 블록 →) 헤더 → 품목행을 읽는다."""
    cm: _ColMap | None = None
    col_dates: dict[int, date] = {}
    cur_school = pf.school
    cur_block = ""
    period = (pf.period_start, pf.period_end) if pf.period_start else None

    for r in range(sheet.nrows):
        texts = sheet.row_text(r)
        first = next((t for t in texts if t), "")
        if not first:
            continue
        if first.startswith("거래처명") and ":" in first:
            cur_block = first.split(":", 1)[1].strip()
            cur_school = cur_block
            if cur_school not in pf.blocks:
                pf.blocks.append(cur_school)
            continue
        if first.startswith("기간") and parse_period(first):
            per = parse_period(first)
            period = per
            if not pf.period_start:
                pf.period_start, pf.period_end = per
            continue
        if _is_header_row(texts):
            cm = _map_columns(sheet.grid[r])
            col_dates = _resolve_dates(cm, period, pf.warnings)
            continue
        if cm is None or cm.name is None:
            continue
        name = clean_text(sheet.cell(r, cm.name))
        if not name or name in ("합계", "소계", "계"):
            continue
        ln = ParsedLine(
            row=r + 1,
            line_no=to_int_or_none(sheet.cell(r, cm.no)) if cm.no is not None else None,
            name=name,
            spec=clean_text(sheet.cell(r, cm.spec)) if cm.spec is not None else "",
            eco_cert=clean_text(sheet.cell(r, cm.eco)) if cm.eco is not None else "",
            origin=clean_text(sheet.cell(r, cm.origin)) if cm.origin is not None else "",
            attributes=clean_text(sheet.cell(r, cm.attrs)) if cm.attrs is not None else "",
            school=cur_school,
            block_title=cur_block,
        )
        for col, dt in col_dates.items():
            q = to_qty(sheet.cell(r, col))
            if q:
                ln.qty_by_date[dt] = q
        summed = round(sum(ln.qty_by_date.values()), 3)
        if cm.total is not None:
            ln.total_qty = to_qty(sheet.cell(r, cm.total))
            if col_dates and abs(ln.total_qty - summed) > 0.001 and pf.kind == "order":
                pf.warnings.append(f"{r + 1}행 '{name}': 날짜별 합계 {summed} ≠ 총량 {ln.total_qty}")
        else:
            ln.total_qty = summed
        if cm.price is not None:
            p = to_qty(sheet.cell(r, cm.price))
            ln.unit_price = p or None
        if cm.code is not None:
            ln.food_code = clean_text(sheet.cell(r, cm.code))
        # 총량(또는 마지막 헤더) 오른쪽 칸 = 담당자 메모/구분
        start = (cm.total if cm.total is not None else cm.last_col) + 1
        row = sheet.grid[r]
        ln.extra = [clean_text(v) for v in row[start:] if clean_text(v)]
        if cm.category is not None:
            cat = clean_text(sheet.cell(r, cm.category))
            if cat:
                ln.extra = [cat] + [e for e in ln.extra if e != cat]
        pf.lines.append(ln)


def _read_category_list(sheet: Sheet) -> list[dict]:
    """'품목구분_목록' 시트: 식품명/규격/속성정보 → 품목구분."""
    hdr_r = next((r for r in range(min(5, sheet.nrows)) if any("품목구분" in t or "최종 분류" in t for t in sheet.row_text(r))), None)
    if hdr_r is None:
        return []
    hdr = [_norm_header(t) for t in sheet.row_text(hdr_r)]

    def col(*names):
        for n in names:
            if n in hdr:
                return hdr.index(n)
        return None

    c_name, c_spec, c_attr = col("식품명", "품목명"), col("규격/단위"), col("속성정보")
    c_cat = col("품목구분", "최종분류")
    out = []
    for r in range(hdr_r + 1, sheet.nrows):
        name = clean_text(sheet.cell(r, c_name)) if c_name is not None else ""
        cat = clean_text(sheet.cell(r, c_cat)) if c_cat is not None else ""
        if name and cat:
            out.append({
                "name": name,
                "spec": clean_text(sheet.cell(r, c_spec)) if c_spec is not None else "",
                "attributes": clean_text(sheet.cell(r, c_attr)) if c_attr is not None else "",
                "category": cat,
            })
    return out


def parse_file(path: str | Path) -> ParsedFile:
    path = Path(path)
    pf = ParsedFile(filename=path.name)
    try:
        sheets = read_workbook(path)
    except Exception as e:  # 손상/암호 파일 등
        pf.warnings.append(f"파일을 열 수 없음: {e}")
        return pf
    if not sheets:
        pf.warnings.append("시트가 없음")
        return pf
    main = sheets[0]
    head_text = " ".join(t for r in range(min(10, main.nrows)) for t in main.row_text(r) if t)
    if "검수서" in head_text or "거래처코드" in head_text or "거래명세서" in head_text:
        pf.kind = "other"
        pf.warnings.append("발주서가 아님(검수서/거래명세서) — 업로드 대상에서 제외")
        return pf
    # 헤더 행 찾기
    hdr_r = next((r for r in range(min(15, main.nrows)) if _is_header_row(main.row_text(r))), None)
    if hdr_r is None:
        pf.warnings.append("헤더 행(NO/식품명/규격…)을 찾지 못함 — 열 직접 지정 필요")
        return pf
    hdr = [_norm_header(t) for t in main.row_text(hdr_r)]
    _meta_from_rows(main, hdr_r, pf)
    if "식품공통코드" in hdr:
        pf.kind, pf.fmt = "hyunpum", "H"
    else:
        pf.kind = "order"
        if not pf.fmt:
            pf.fmt = "B" if "속성설명" in hdr else "A"
    parse_sheet_blocks(main, pf)
    if not pf.school and pf.blocks:
        pf.school = pf.blocks[0]
    for sh in sheets[1:]:
        if "구분" in sh.name or "분류" in sh.name:
            if "목록" in sh.name:
                pf.category_list.extend(_read_category_list(sh))
    if pf.kind == "order" and not pf.lines:
        pf.warnings.append("품목 행이 없음")
    if not pf.school:
        pf.warnings.append("거래처명(학교)을 찾지 못함")
    return pf

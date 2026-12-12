"""공급처별 발주서 엑셀 생성 (설계안 8장, 샘플 '업체별' 양식 기준).

구성: 제목 → 기간 → [학교 블록: 거래처명 / 요일 / 헤더 / 품목들 / 빈 줄] 반복
같은 품목이라도 학교(발주처)마다 블록을 나눠 구분을 유지한다.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import Session

from ..config import settings
from ..models import OrderLine, OrderMonth, SourceFile, Supplier, SupplierOrder
from .weeks import weeks_of_month

WEEKDAY = "월화수목금토일"
_thin = Side(style="thin", color="808080")
BORDER = Border(top=_thin, bottom=_thin, left=_thin, right=_thin)
HEAD_FILL = PatternFill("solid", fgColor="E8EFEA")
BLOCK_FILL = PatternFill("solid", fgColor="F6F1E3")


@dataclass
class BlockLine:
    line_no: int | None
    name: str
    spec: str
    attributes: str
    qty: dict[date, float]
    unit_price: float | None
    category: str
    note: str

    @property
    def total(self) -> float:
        return round(sum(self.qty.values()), 3)


@dataclass
class Block:
    school: str
    region: str
    label: str                       # 발주유형·끼니 (블록이 여럿일 때 구분)
    lines: list[BlockLine] = field(default_factory=list)


@dataclass
class SupplierSheetData:
    supplier: Supplier
    title: str
    period: tuple[date, date]
    dates: list[date]
    blocks: list[Block]

    @property
    def line_count(self) -> int:
        return sum(len(b.lines) for b in self.blocks)


def _block_label(sf: SourceFile) -> str:
    parts = [p for p in (sf.order_type, sf.meal) if p]
    return " · ".join(parts)


def collect(db: Session, month: OrderMonth, supplier: Supplier, week_no: int) -> SupplierSheetData:
    """week_no=0 이면 월 전체."""
    weeks = weeks_of_month(month.ym)
    if week_no:
        w = next(x for x in weeks if x.no == week_no)
        start, end = w.start, w.end
        title = f"{settings.company_name} {int(month.ym[5:])}월 {week_no}주차 발주서"
    else:
        start, end = weeks[0].start, weeks[-1].end
        title = f"{settings.company_name} {int(month.ym[5:])}월 발주서"
    if supplier.type == "internal":
        title = title.replace("발주서", "재고 사용 목록" if supplier.name == "재고" else "내부 구매 목록")

    lines = (
        db.query(OrderLine).filter(OrderLine.month_id == month.id, OrderLine.supplier_id == supplier.id)
        .order_by(OrderLine.source_file_id, OrderLine.row).all()
    )
    blocks: dict[tuple, Block] = {}
    used_dates: set[date] = set()
    for ln in lines:
        q = {x.date: x.qty for x in ln.qtys if start <= x.date <= end and x.qty}
        if not q:
            continue
        used_dates |= set(q)
        sf = ln.source_file
        school = ln.school.name if ln.school else (sf.school_text or "(학교 미지정)")
        key = (school, _block_label(sf))
        b = blocks.get(key)
        if b is None:
            b = blocks[key] = Block(school, ln.school.region if ln.school else "", _block_label(sf))
        b.lines.append(BlockLine(ln.line_no, ln.name, ln.spec, ln.attributes, q, ln.unit_price, ln.category, ln.note))

    # 주간: 월~금은 항상 표시 + 수량 있는 주말. 월간: 수량 있는 날짜만.
    if week_no:
        dates = sorted({start + timedelta(days=i) for i in range((end - start).days + 1)
                        if (start + timedelta(days=i)).weekday() < 5} | used_dates)
    else:
        dates = sorted(used_dates)
    # 같은 학교 블록이 하나면 라벨은 표시하지 않는다
    per_school = defaultdict(int)
    for s, _ in blocks:
        per_school[s] += 1
    ordered = sorted(blocks.values(), key=lambda b: (b.region != "철원", b.school, b.label))
    for b in ordered:
        if per_school[b.school] == 1:
            b.label = ""
    return SupplierSheetData(supplier, title, (start, end), dates, ordered)


def write_workbook(data: SupplierSheetData, path: Path) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "발주서"
    internal = data.supplier.type == "internal"
    fixed = (["식품명/상세식품명", "규격/단위", "속성정보"] if internal else ["NO", "식품명/상세식품명", "규격/단위", "속성정보"])
    tail = ["총량", "단가"] + (["품목구분", "비고"] if internal else [])
    ncol = len(fixed) + len(data.dates) + len(tail)
    d0 = len(fixed) + 1  # 첫 날짜 열 번호(1부터)

    ws.cell(1, 1, data.title).font = Font(bold=True, size=14)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max(ncol, 4))
    ws.cell(2, 1, f"공급처 : {data.supplier.name}    기간 : {data.period[0]:%Y-%m-%d} ~ {data.period[1]:%Y-%m-%d}")
    r = 4
    for b in data.blocks:
        label = f"거래처명 : {b.school}" + (f"  ({b.label})" if b.label else "")
        c = ws.cell(r, 1, label)
        c.font = Font(bold=True)
        for col in range(1, ncol + 1):
            ws.cell(r, col).fill = BLOCK_FILL
        r += 1
        # 머리글 2줄: 위 줄은 날짜 칸에 요일, 아래 줄은 날짜. 고정 칸·총량·단가는 두 줄을 합친다.
        days = {len(fixed) + 1 + i: WEEKDAY[d.weekday()] for i, d in enumerate(data.dates)}
        headers = fixed + [f"{d.month}.{d.day:02d}" for d in data.dates] + tail
        for i, h in enumerate(headers, start=1):
            top, bottom = ws.cell(r, i), ws.cell(r + 1, i)
            for c in (top, bottom):
                c.font = Font(bold=True)
                c.fill = HEAD_FILL
                c.border = BORDER
                c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            if i in days:
                top.value, bottom.value = days[i], h
                if days[i] in ("토", "일"):
                    top.font = Font(bold=True, color="C00000")
            else:
                top.value = h
                ws.merge_cells(start_row=r, start_column=i, end_row=r + 1, end_column=i)
        r += 2
        for ln in b.lines:
            vals = ([] if internal else [ln.line_no]) + [ln.name, ln.spec, ln.attributes]
            vals += [ln.qty.get(d) for d in data.dates]
            vals += [ln.total, ln.unit_price]
            if internal:
                vals += [ln.category, ln.note]
            for i, v in enumerate(vals, start=1):
                c = ws.cell(r, i, v)
                c.border = BORDER
                if i >= d0:
                    c.alignment = Alignment(horizontal="center")
            ws.cell(r, d0 + len(data.dates) + 1).number_format = "#,##0"
            r += 1
        r += 1  # 빈 줄
    widths = ([] if internal else [6]) + [30, 12, 55] + [7] * len(data.dates) + [8, 10] + ([8, 20] if internal else [])
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.sheet_view.zoomScale = 90
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToHeight = 0
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


def _safe(s: str) -> str:
    return "".join("·" if ch in '/\\:*?"<>|' else ch for ch in s)


def generate(db: Session, month: OrderMonth, week_no: int, supplier_ids: list[int] | None = None) -> list[SupplierOrder]:
    """주차(week_no≥1)는 주 단위 공급처, week_no=0 은 월 단위 공급처의 발주서를 만든다."""
    # 삭제(사용 안 함)한 공급처라도 이 달에 이미 배정된 품목이 있으면 빠뜨리지 않고 만든다
    used = {x for (x,) in db.query(OrderLine.supplier_id).filter_by(month_id=month.id).distinct()}
    sups = [s for s in db.query(Supplier).all() if (s.active or s.id in used) and (supplier_ids is None or s.id in supplier_ids)]
    sups = [s for s in sups if (s.order_unit == "monthly") == (week_no == 0)]
    made = []
    for s in sups:
        data = collect(db, month, s, week_no)
        if not data.blocks:
            continue
        prev = (db.query(SupplierOrder).filter_by(month_id=month.id, week_no=week_no, supplier_id=s.id)
                .order_by(SupplierOrder.version.desc()).first())
        ver = (prev.version + 1) if prev else 1
        wk = f"{week_no}주차" if week_no else "월간"
        fname = f"{month.ym}_{wk}_{_safe(s.name)}_{('재고목록' if s.name == '재고' else '내부구매') if s.type == 'internal' else '발주서'}_v{ver}.xlsx"
        path = write_workbook(data, settings.output_dir / month.ym / fname)
        so = SupplierOrder(month_id=month.id, week_no=week_no, supplier_id=s.id, file_path=str(path), version=ver,
                           line_count=data.line_count, school_count=len({b.school for b in data.blocks}))
        db.add(so)
        made.append(so)
    db.commit()
    return made

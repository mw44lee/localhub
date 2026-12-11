"""매핑 테이블 엑셀 내려받기·올리기.

엑셀에서 '공급처'(와 '품목구분') 칸을 채워 다시 올리면 테이블에 반영된다.
행은 맨 앞 'ID'로 찾으므로 ID 칸은 고치지 않는다.
"""
from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy.orm import Session

from ..models import ItemHistory, School, Supplier

COLUMNS = ["ID", "상태", "지역", "학교", "품목명", "속성정보", "품목구분", "공급처", "출처", "횟수"]
WIDTHS = [8, 8, 7, 18, 30, 60, 9, 16, 9, 6]
CATEGORIES = ["농산", "청과", "수산", "공산", "축산", "잡곡"]
SOURCE_LABEL = {"learned": "10·11월", "manual": "담당자", "unresolved": "미확정", "inferred": "확인 필요"}


def table_rows(db: Session, only_unresolved: bool = False) -> list[ItemHistory]:
    q = db.query(ItemHistory)
    if only_unresolved:
        q = q.filter(ItemHistory.supplier_id.is_(None))
    rows = q.all()
    rows.sort(key=lambda h: (h.supplier_id is not None, h.source != "inferred", h.region, h.school.name if h.school else "", h.name))
    return rows


def write_table_workbook(db: Session, path: Path, only_unresolved: bool = False) -> Path:
    from .learn import MONTHLY_DECISION
    sup_names = [s.name for s in db.query(Supplier).filter_by(active=True).order_by(Supplier.id) if s.name not in MONTHLY_DECISION]
    wb = Workbook()
    ws = wb.active
    ws.title = "매핑테이블"
    ws.append(COLUMNS)
    head = PatternFill("solid", fgColor="2F5D50")
    for c in ws[1]:
        c.font, c.fill, c.alignment = Font(bold=True, color="FFFFFF"), head, Alignment(horizontal="center")
    todo = PatternFill("solid", fgColor="FBEFD9")
    thin = Side(style="thin", color="BBBBBB")
    for h in table_rows(db, only_unresolved):
        ws.append([h.id, "미확정" if h.supplier_id is None else ("확인 필요" if h.source == "inferred" else "확정"), h.region, h.school.name if h.school else "",
                   h.name, h.attributes, h.category, h.supplier.name if h.supplier else "",
                   SOURCE_LABEL.get(h.source, h.source), h.count])
        if h.supplier_id is None or h.source == "inferred":
            for c in ws[ws.max_row]:
                c.fill = todo
    for row in ws.iter_rows(min_row=1, max_row=ws.max_row, max_col=len(COLUMNS)):
        for c in row:
            c.border = Border(top=thin, bottom=thin, left=thin, right=thin)
    for i, w in enumerate(WIDTHS):
        ws.column_dimensions[chr(65 + i)].width = w
    ws.freeze_panes = "E2"
    ws.auto_filter.ref = f"A1:J{ws.max_row}"
    # 선택 목록: 공급처는 별도 시트에 두고 참조 (이름이 많아도 안전)
    lists = wb.create_sheet("목록")
    for i, n in enumerate(sup_names, 1):
        lists.cell(i, 1, n)
    for i, n in enumerate(CATEGORIES, 1):
        lists.cell(i, 2, n)
    lists.sheet_state = "hidden"
    n = max(ws.max_row, 2)
    dv = DataValidation(type="list", formula1=f"=목록!$A$1:$A${len(sup_names)}", allow_blank=True)
    dv.add(f"H2:H{n + 500}")
    ws.add_data_validation(dv)
    dv2 = DataValidation(type="list", formula1=f"=목록!$B$1:$B${len(CATEGORIES)}", allow_blank=True)
    dv2.add(f"G2:G{n + 500}")
    ws.add_data_validation(dv2)
    guide = wb.create_sheet("작성방법")
    for line in [
        "• 노란 줄 중 '미확정'은 10·11월 결과물·메모에서 공급처를 찾지 못한 품목입니다. '공급처' 칸을 골라 채워 주세요.",
        "• 노란 줄 중 '확인 필요'는 품목구분이 빠져 앞뒤 줄을 보고 추정한 품목입니다. 맞으면 그대로, 틀리면 공급처를 고쳐 올려 주세요.",
        "• 이미 확정된 줄도 공급처를 바꿔 올리면 바뀐 대로 반영됩니다(담당자 지정으로 기록).",
        "• 'ID' 칸은 고치지 마세요. 줄을 지워도 테이블에서 지워지지 않습니다.",
        "• 다 채운 뒤 화면의 [매핑 테이블] → [엑셀 올리기]로 올리면, 바뀌는 내용을 먼저 보여주고 반영합니다.",
    ]:
        guide.append([line])
    guide.column_dimensions["A"].width = 110
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


def apply_table_workbook(db: Session, path: Path, apply: bool) -> list[dict]:
    """엑셀의 공급처·품목구분 변경분을 찾아(apply=True면 반영) 목록으로 돌려준다."""
    sups = {s.name: s.id for s in db.query(Supplier).all()}
    wb = load_workbook(path, read_only=True, data_only=True)
    try:   # 읽기 전용 파일은 닫아야 윈도우에서 임시 파일을 지울 수 있다
        all_rows = list(wb.worksheets[0].iter_rows(values_only=True))
    finally:
        wb.close()
    if not all_rows:
        raise ValueError("빈 엑셀입니다")
    rows = iter(all_rows)
    head = [str(x or "").strip() for x in next(rows)]
    try:
        ci, cc, cs = head.index("ID"), head.index("품목구분"), head.index("공급처")
    except ValueError as e:
        raise ValueError("매핑 테이블 양식이 아닙니다 (ID·품목구분·공급처 칸이 필요합니다)") from e
    changes: list[dict] = []
    for r in rows:
        if not r or r[ci] in (None, ""):
            continue
        h = db.get(ItemHistory, int(r[ci]))
        if not h:
            continue
        sup = str(r[cs] or "").strip()
        cat = str(r[cc] or "").strip()
        if sup and sup not in sups:
            changes.append({"id": h.id, "name": h.name, "school": h.school.name if h.school else "",
                            "error": f"없는 공급처: {sup}"})
            continue
        new_sid = sups.get(sup) if sup else None
        state = str(r[head.index("상태")] or "").strip() if "상태" in head else ""
        confirm = h.source == "inferred" and state == "확정"
        if new_sid == h.supplier_id and (cat or h.category) == h.category and not confirm:
            continue
        changes.append({"id": h.id, "name": h.name, "school": h.school.name if h.school else "",
                        "before": h.supplier.name if h.supplier else "", "after": sup,
                        "category": [h.category, cat or h.category]})
        if apply:
            set_table_row(db, h, new_sid, cat or h.category)
    if apply:
        db.commit()
    return changes


def set_table_row(db: Session, h: ItemHistory, supplier_id: int | None, category: str) -> ItemHistory:
    """테이블 한 줄의 공급처·품목구분을 바꾼다. 같은 (품목, 학교, 공급처) 줄이 이미 있으면 합친다."""
    h.category = category
    if supplier_id != h.supplier_id:
        dup = None
        if supplier_id is not None:
            dup = db.query(ItemHistory).filter_by(item_key=h.item_key, school_id=h.school_id,
                                                  supplier_id=supplier_id).first()
        if dup and dup.id != h.id:
            dup.count += h.count
            dup.source, dup.category = "manual", category or dup.category
            db.delete(h)
            db.flush()
            return dup
        h.supplier_id = supplier_id
    h.source = "manual" if supplier_id else "unresolved"
    db.flush()
    return h


def remember(db: Session, item_key: str, name_key: str, school: School | None, name: str, attributes: str,
             category: str, supplier_id: int) -> None:
    """담당자가 품목에 공급처를 지정하면 매핑 테이블에 기록(미확정 줄은 확정으로 바꾼다).
    '재고'처럼 매달 정하는 공급처는 기록하지 않는다(다음 달에 다시 고른다)."""
    from .learn import MONTHLY_DECISION
    sup = db.get(Supplier, supplier_id)
    if sup and sup.name in MONTHLY_DECISION:
        return
    sid = school.id if school else None
    h = db.query(ItemHistory).filter_by(item_key=item_key, school_id=sid, supplier_id=supplier_id).first()
    if h:
        h.count += 1
        h.source, h.category = "manual", category or h.category
    else:
        db.add(ItemHistory(item_key=item_key, name_key=name_key, school_id=sid, region=school.region if school else "",
                           name=name, attributes=attributes, category=category, supplier_id=supplier_id, source="manual"))
    db.query(ItemHistory).filter_by(item_key=item_key, school_id=sid, supplier_id=None).delete()
    db.flush()

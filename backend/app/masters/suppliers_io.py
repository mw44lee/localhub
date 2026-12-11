"""공급처 목록 엑셀: 양식 만들기 / 읽기 / DB 반영.

대표님이 나중에 이 양식으로 공급처 목록을 올리면 상호 기준으로 덮어쓴다.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy.orm import Session

from ..models import Supplier
from ..parsers.normalize import clean_text
from ..parsers.xlsx_reader import read_workbook

COLUMNS = ["상호", "품목구분", "지역", "담당자", "이메일", "참조메일", "발주단위", "유형", "비고"]
WIDTHS = [16, 14, 8, 10, 30, 30, 9, 8, 40]

# 대표님 제공(2026-12-11) + 샘플 파일에서 찾은 공급처. 이메일 빈칸은 확인 후 채움.
INITIAL_ROWS = [
    ["선진청과", "청과", "전체", "", "baby3papa@naver.com", "", "주", "외부", "청과는 현재 선진청과 한 곳"],
    ["수산", "수산", "전체", "", "sskk7782@naver.com", "", "주", "외부", "[확인 필요] 정식 상호"],
    ["풀무원 철원", "공산(풀무원)", "철원", "", "sskk778206@gmail.com", "", "주", "외부", "철원 학교 풀무원 제품"],
    ["풀무원 춘천", "공산(풀무원)", "화천", "", "sskk778206@gmail.com", "", "주", "외부", "화천 학교 풀무원 제품"],
    ["농산", "농산", "전체", "", "", "", "주", "외부", "[확인 필요] 정식 상호·이메일"],
    ["그린아이팜", "농산", "전체", "", "", "", "주", "외부", "[확인 필요] 이메일"],
    ["원앤원 철원", "공산", "철원", "", "", "", "주", "외부", "[확인 필요] 이메일"],
    ["원앤원 춘천", "공산", "화천", "", "", "", "주", "외부", "[확인 필요] 이메일"],
    ["미광유통", "공산", "전체", "", "", "", "주", "외부", "두부·멸치 등. [확인 필요] 이메일"],
    ["서울푸드", "공산", "전체", "", "", "", "주", "외부", "청정원·오뚜기. [확인 필요] 이메일"],
    ["철원콩나물", "공산", "철원", "", "", "", "주", "외부", "[확인 필요] 이메일"],
    ["축산", "축산", "전체", "", "", "", "월", "외부", "학교별 월 단위 발주. [확인 필요] 상호·이메일"],
    ["잡곡", "잡곡", "전체", "", "", "", "주", "외부", "[확인 필요] 정식 상호·이메일"],
    ["CJ", "공산", "전체", "", "", "", "주", "외부", "발주서 메모 'cj'. [확인 필요] 정식 상호·이메일"],
    ["삼성", "공산", "전체", "", "", "", "주", "외부", "발주서 메모 '삼성'. [확인 필요] 정식 상호·이메일"],
    ["대주양계", "공산", "전체", "", "", "", "주", "외부", "달걀. [확인 필요] 이메일"],
    ["재고", "공산", "전체", "", "", "", "주", "내부", "재고로 쓰는 품목 모음(메일 발송 안 함)"],
    ["쿠팡/택배", "공산", "전체", "", "", "", "주", "내부", "내부 구매 목록(메일 발송 안 함)"],
]


def write_supplier_workbook(path: Path, rows: list[list[str]] | None = None) -> Path:
    rows = INITIAL_ROWS if rows is None else rows
    wb = Workbook()
    ws = wb.active
    ws.title = "공급처목록"
    thin = Side(style="thin", color="999999")
    ws.append(COLUMNS)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="2F5D50")
        c.alignment = Alignment(horizontal="center")
    for r in rows:
        ws.append(r)
    for row in ws.iter_rows(min_row=1, max_row=ws.max_row, max_col=len(COLUMNS)):
        for c in row:
            c.border = Border(top=thin, bottom=thin, left=thin, right=thin)
    for i, w in enumerate(WIDTHS):
        ws.column_dimensions[chr(65 + i)].width = w
    ws.freeze_panes = "A2"
    for col, opts in (("C", "전체,철원,화천"), ("G", "주,월"), ("H", "외부,내부")):
        dv = DataValidation(type="list", formula1=f'"{opts}"', allow_blank=True)
        dv.add(f"{col}2:{col}500")
        ws.add_data_validation(dv)
    guide = wb.create_sheet("작성방법")
    for line in [
        "• 상호: 같은 상호로 다시 올리면 내용을 덮어씁니다. 행을 지워도 기존 공급처는 지워지지 않습니다(비활성으로 바꾸려면 비고에 '사용안함').",
        "• 지역: 전체 / 철원 / 화천 — 같은 회사라도 지역별 지점이 다르면 행을 나눕니다(예: 풀무원 철원, 풀무원 춘천).",
        "• 이메일·참조메일: 여러 개는 쉼표(,)로 구분합니다. 이메일이 비어 있으면 발주서는 만들지만 발송은 막힙니다.",
        "• 발주단위: 주(주차별 발주) / 월(축산처럼 학교별 한 달치 발주)",
        "• 유형: 외부(메일 발송) / 내부(쿠팡·네이버 등 내부 구매 목록 — 엑셀만 생성)",
    ]:
        guide.append([line])
    guide.column_dimensions["A"].width = 120
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


@dataclass
class SupplierRow:
    name: str
    category: str
    region: str
    contact: str
    emails: str
    cc: str
    order_unit: str
    type: str
    note: str

    @property
    def active(self) -> bool:
        return "사용안함" not in self.note


def read_supplier_workbook(path: Path) -> list[SupplierRow]:
    sheet = read_workbook(path)[0]
    hdr_r = next((r for r in range(min(5, sheet.nrows)) if "상호" in sheet.row_text(r)), None)
    if hdr_r is None:
        raise ValueError("'상호' 열이 있는 헤더를 찾지 못했습니다. 공급처 목록 양식을 사용해 주세요.")
    hdr = sheet.row_text(hdr_r)
    idx = {h: hdr.index(h) for h in COLUMNS if h in hdr}

    def g(r, k):
        return clean_text(sheet.cell(r, idx[k])) if k in idx else ""

    out = []
    for r in range(hdr_r + 1, sheet.nrows):
        name = g(r, "상호")
        if not name:
            continue
        out.append(SupplierRow(
            name=name,
            category=g(r, "품목구분"),
            region=g(r, "지역") or "전체",
            contact=g(r, "담당자"),
            emails=g(r, "이메일").replace(";", ","),
            cc=g(r, "참조메일").replace(";", ","),
            order_unit="monthly" if g(r, "발주단위") == "월" else "weekly",
            type="internal" if g(r, "유형") == "내부" else "external",
            note=g(r, "비고"),
        ))
    return out


def diff_and_apply(db: Session, rows: list[SupplierRow], apply: bool) -> list[dict]:
    """업로드한 목록과 DB 를 비교한다. apply=True 면 반영."""
    changes = []
    fields = ["category", "region", "contact", "emails", "cc", "order_unit", "type", "note", "active"]
    for row in rows:
        s = db.query(Supplier).filter_by(name=row.name).first()
        if s is None:
            changes.append({"name": row.name, "action": "추가", "fields": {}})
            if apply:
                s = Supplier(name=row.name)
                db.add(s)
        else:
            diff = {f: [getattr(s, f), getattr(row, f)] for f in fields if getattr(s, f) != getattr(row, f)}
            if diff:
                changes.append({"name": row.name, "action": "변경", "fields": diff})
        if apply and s is not None:
            for f in fields:
                setattr(s, f, getattr(row, f))
            s.template = "courier" if row.type == "internal" else "standard"
    if apply:
        db.commit()
    return changes

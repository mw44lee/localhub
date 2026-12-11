"""업로드 → 파싱 → DB 저장 → 단가 결합 → 자동 매핑 흐름."""
from __future__ import annotations

import hashlib
import re
import shutil
from datetime import date
from pathlib import Path

from sqlalchemy.orm import Session

from .config import settings
from .mapping.engine import apply_mapping
from .masters.schools import resolve_school
from .models import AuditLog, OrderLine, OrderLineQty, OrderMonth, PriceInfo, School, SourceFile
from .parsers.normalize import item_key, name_key
from .parsers.cancel import apply_cancellations
from .parsers.order_parser import ParsedFile, parse_file

_YM = re.compile(r"^\d{4}-\d{2}$")


def audit(db: Session, action: str, detail: str = "", actor: str = "담당자") -> None:
    db.add(AuditLog(action=action, detail=detail, actor=actor))


def get_or_create_month(db: Session, ym: str) -> OrderMonth:
    if not _YM.match(ym):
        raise ValueError("월은 YYYY-MM 형식이어야 합니다 (예: 2026-11)")
    m = db.query(OrderMonth).filter_by(ym=ym).first()
    if not m:
        m = OrderMonth(ym=ym)
        db.add(m)
        db.commit()
    return m


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _school_from_filename(db: Session, filename: str) -> School | None:
    return resolve_school(db, Path(filename).stem)


def ingest_file(db: Session, month: OrderMonth, src_path: Path, original_name: str, do_mapping: bool = True) -> SourceFile:
    """파일 한 개를 월에 등록한다. 같은 파일(내용 해시)을 두 번 올리면 기존 것을 돌려준다."""
    digest = _sha256(src_path)
    dup = db.query(SourceFile).filter_by(month_id=month.id, file_hash=digest).first()
    if dup:
        return dup
    dest_dir = settings.upload_dir / month.ym
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{digest[:8]}_{original_name}"
    if src_path.resolve() != dest.resolve():
        shutil.copyfile(src_path, dest)

    pf = parse_file(dest)
    pf.filename = original_name
    school = resolve_school(db, pf.school) or _school_from_filename(db, original_name)
    warnings = list(pf.warnings)
    if pf.kind == "order":   # 메모 칸의 '취소' 품목·날짜는 발주에서 뺀다
        warnings += apply_cancellations(pf)
    if pf.kind in ("order", "hyunpum") and not school:
        warnings.append(f"학교를 알 수 없음: '{pf.school or original_name}' — 기준정보에 학교/별칭을 추가하세요")
    y, mo = map(int, month.ym.split("-"))
    if pf.period_start and (pf.period_start.year, pf.period_start.month) != (y, mo):
        warnings.append(f"파일 기간({pf.period_start}~{pf.period_end})이 작업 월({month.ym})과 다름")

    sf = SourceFile(
        month_id=month.id, school_id=school.id if school else None, filename=original_name,
        stored_path=str(dest), file_hash=digest, kind=pf.kind, fmt=pf.fmt, order_type=pf.order_type,
        meal=pf.meal, school_text=pf.school, period_start=pf.period_start, period_end=pf.period_end,
        line_count=len(pf.lines), warnings=warnings,
    )
    db.add(sf)
    db.flush()
    if pf.kind == "order":
        _store_order_lines(db, month, sf, pf, (y, mo))
    elif pf.kind == "hyunpum":
        for ln in pf.lines:
            db.add(PriceInfo(month_id=month.id, school_id=sf.school_id, source_file_id=sf.id, line_no=ln.line_no,
                             name=ln.name, attributes=ln.attributes, food_code=ln.food_code, unit_price=ln.unit_price))
    db.flush()
    if sf.school_id:
        enrich_prices(db, month.id, sf.school_id)
    audit(db, "upload", f"{month.ym} {original_name} ({pf.kind}/{pf.fmt}, {len(pf.lines)}행, 경고 {len(warnings)})")
    db.commit()
    detect_duplicates(db, sf)
    if do_mapping and pf.kind == "order":
        apply_mapping(db, list(sf.lines))
    elif do_mapping and pf.kind == "hyunpum" and sf.school_id:
        # 코드가 새로 붙었으니 아직 확정 안 된 품목은 다시 매핑
        pending = db.query(OrderLine).filter(OrderLine.month_id == month.id, OrderLine.school_id == sf.school_id,
                                             OrderLine.map_status != "confirmed").all()
        apply_mapping(db, pending)
    return sf


def _store_order_lines(db: Session, month: OrderMonth, sf: SourceFile, pf: ParsedFile, ym: tuple[int, int]) -> None:
    out_of_month = 0
    for ln in pf.lines:
        ol = OrderLine(
            source_file_id=sf.id, month_id=month.id, school_id=sf.school_id, row=ln.row, line_no=ln.line_no,
            name=ln.name, spec=ln.spec, eco_cert=ln.eco_cert, origin=ln.origin, attributes=ln.attributes,
            total_qty=ln.total_qty, item_key=item_key(ln.name, ln.spec, ln.attributes),
        )
        for d, q in ln.qty_by_date.items():
            if (d.year, d.month) != ym:
                out_of_month += 1
            ol.qtys.append(OrderLineQty(date=d, qty=q))
        db.add(ol)
    if out_of_month:
        sf.warnings = list(sf.warnings) + [f"작업 월 밖의 날짜 수량 {out_of_month}건"]


def enrich_prices(db: Session, month_id: int, school_id: int) -> int:
    """같은 학교·월의 현품설명서/계약단가에서 식품공통코드·단가를 붙인다 (NO+품목명, 없으면 품목명+속성)."""
    infos = db.query(PriceInfo).filter_by(month_id=month_id, school_id=school_id).all()
    if not infos:
        return 0
    # 현품설명서(코드만)와 계약단가(코드+단가)가 겹치면 값이 있는 쪽을 쓴다
    code_no, code_nm, price_no, price_nm = {}, {}, {}, {}
    # 학교 자체 양식은 속성 표기가 달라 이름만으로도 찾는다(그 학교에서 이름이 하나뿐일 때만)
    name_cnt: dict[str, set] = {}
    for p in infos:
        name_cnt.setdefault(name_key(p.name), set()).add(name_key(p.attributes))
    code_only, price_only = {}, {}
    for p in infos:
        if len(name_cnt[name_key(p.name)]) == 1:
            if p.food_code:
                code_only[name_key(p.name)] = p.food_code
            if p.unit_price:
                price_only[name_key(p.name)] = p.unit_price
    for p in infos:
        kn, ka = (p.line_no, name_key(p.name)), (name_key(p.name), name_key(p.attributes))
        if p.food_code:
            if p.line_no is not None:
                code_no[kn] = p.food_code
            code_nm[ka] = p.food_code
        if p.unit_price:
            if p.line_no is not None:
                price_no[kn] = p.unit_price
            price_nm[ka] = p.unit_price
    n = 0
    for ol in db.query(OrderLine).filter_by(month_id=month_id, school_id=school_id).all():
        kn, ka = (ol.line_no, name_key(ol.name)), (name_key(ol.name), name_key(ol.attributes))
        code = code_no.get(kn) or code_nm.get(ka) or code_only.get(ka[0])
        price = price_no.get(kn) or price_nm.get(ka) or price_only.get(ka[0])
        if code and not ol.food_code:
            ol.food_code = code
        if price and not ol.unit_price:
            ol.unit_price = price
        n += bool(code or price)
    return n


def detect_duplicates(db: Session, sf: SourceFile) -> int:
    """같은 학교의 다른 파일에 (품목, 날짜, 수량)이 똑같은 행이 많으면 중복 업로드로 의심한다.

    예) 원본 발주서와, 거기서 잘라낸 '축산 발주서'를 함께 올린 경우.
    """
    if sf.kind != "order" or not sf.school_id:
        return 0
    mine = {(ln.item_key, q.date, q.qty) for ln in sf.lines for q in ln.qtys}
    if not mine:
        return 0
    others = db.query(SourceFile).filter(SourceFile.month_id == sf.month_id, SourceFile.school_id == sf.school_id,
                                         SourceFile.id != sf.id, SourceFile.kind == "order").all()
    hits = 0
    for o in others:
        theirs = {(ln.item_key, q.date, q.qty) for ln in o.lines for q in ln.qtys}
        common = mine & theirs
        if len(common) >= max(3, len(mine) // 2) or (len(common) == len(mine)):
            msg = f"중복 의심: '{o.filename}'과 같은 품목·날짜·수량 {len(common)}건 — 한쪽을 삭제하세요"
            if msg not in sf.warnings:
                sf.warnings = list(sf.warnings) + [msg]
            hits += len(common)
    db.commit()
    return hits


def delete_source_file(db: Session, sf: SourceFile) -> None:
    audit(db, "delete_file", f"{sf.filename}")
    db.delete(sf)
    db.commit()


def month_dates(ym: str) -> tuple[date, date]:
    y, m = map(int, ym.split("-"))
    start = date(y, m, 1)
    end = date(y + (m == 12), (m % 12) + 1, 1)
    return start, end

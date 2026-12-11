"""REST API. 화면(React)은 이 API 만 사용한다."""
from __future__ import annotations

import io
import tempfile
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..export.supplier_workbook import collect, generate
from ..export.weeks import weeks_of_month
from ..mail.sender import MailNotConfigured, mail_status, send_order
from ..mapping.engine import apply_mapping
from ..mapping.table_io import SOURCE_LABEL, apply_table_workbook, remember, set_table_row, write_table_workbook
from ..masters.suppliers_io import diff_and_apply, read_supplier_workbook, write_supplier_workbook
from ..models import (AuditLog, EmailLog, ItemHistory, MappingRule, OrderLine, OrderMonth, School, SourceFile,
                      Supplier, SupplierOrder, WorkflowSetting)
from ..parsers.normalize import name_key
from ..services import audit, detect_duplicates, enrich_prices, get_or_create_month, ingest_file
from ..workflow.approvals import STAGES, gate, is_approved, parse_issues, require, set_approval, unmapped_count

router = APIRouter(prefix="/api")


def _month(db: Session, ym: str) -> OrderMonth:
    m = db.query(OrderMonth).filter_by(ym=ym).first()
    if not m:
        raise HTTPException(404, f"{ym} 작업 월이 없습니다")
    return m


def fix_filename(name: str) -> str:
    """깨진 한글 파일명 복구: 업로드 라이브러리가 바이트를 Latin-1 로 읽은 경우
    원래 인코딩(브라우저=UTF-8, 윈도우 프로그램=CP949)으로 다시 해석한다."""
    try:
        raw = name.encode("latin-1")
    except UnicodeEncodeError:
        return name  # 이미 정상 문자열
    for enc in ("utf-8", "cp949"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return name


def _guard(fn, *a, **k):
    try:
        return fn(*a, **k)
    except PermissionError as e:
        raise HTTPException(409, str(e))
    except (ValueError, MailNotConfigured) as e:
        raise HTTPException(400, str(e))


# ---------------------------------------------------------------- 월 / 대시보드
class MonthIn(BaseModel):
    ym: str


@router.get("/months")
def list_months(db: Session = Depends(get_db)):
    return [{"ym": m.ym, "status": m.status} for m in db.query(OrderMonth).order_by(OrderMonth.ym.desc()).all()]


@router.post("/months")
def create_month(body: MonthIn, db: Session = Depends(get_db)):
    m = _guard(get_or_create_month, db, body.ym)
    return {"ym": m.ym}


def _file_dict(f: SourceFile) -> dict:
    return {
        "id": f.id, "filename": f.filename, "kind": f.kind, "fmt": f.fmt, "school_id": f.school_id,
        "school": f.school_text, "order_type": f.order_type, "meal": f.meal,
        "period": [str(f.period_start) if f.period_start else None, str(f.period_end) if f.period_end else None],
        "line_count": f.line_count, "warnings": f.warnings, "uploaded_at": f.uploaded_at.isoformat(timespec="minutes"),
    }


@router.get("/months/{ym}/dashboard")
def dashboard(ym: str, db: Session = Depends(get_db)):
    m = _month(db, ym)
    files = db.query(SourceFile).filter_by(month_id=m.id).all()
    lines = db.query(OrderLine).filter_by(month_id=m.id).all()
    schools = db.query(School).order_by(School.region, School.name).all()
    sups = db.query(Supplier).filter_by(active=True).all()
    weeks = weeks_of_month(ym)

    by_school = defaultdict(lambda: {"files": 0, "lines": 0, "warnings": 0, "unmapped": 0})
    for f in files:
        if f.school_id:
            by_school[f.school_id]["files"] += 1
            by_school[f.school_id]["warnings"] += len(f.warnings)
    for ln in lines:
        if ln.school_id:
            by_school[ln.school_id]["lines"] += 1
            by_school[ln.school_id]["unmapped"] += ln.supplier_id is None

    # 주차 × 공급처: 품목 행 수 / 생성·발송 상태
    matrix = []
    orders = db.query(SupplierOrder).filter_by(month_id=m.id).all()
    latest = {}
    for o in sorted(orders, key=lambda o: o.version):
        latest[(o.week_no, o.supplier_id)] = o
    sent = {l.supplier_order_id for l in db.query(EmailLog).filter_by(status="sent").all()}
    for s in sups:
        row = {"supplier_id": s.id, "supplier": s.name, "type": s.type, "order_unit": s.order_unit,
               "has_email": bool(s.emails), "cells": []}
        periods = [(0, weeks[0].start, weeks[-1].end)] if s.order_unit == "monthly" else [(w.no, w.start, w.end) for w in weeks]
        for wk, a, b in periods:
            n = sum(1 for ln in lines if ln.supplier_id == s.id and any(a <= x.date <= b and x.qty for x in ln.qtys))
            o = latest.get((wk, s.id))
            row["cells"].append({"week_no": wk, "lines": n, "order_id": o.id if o else None,
                                 "version": o.version if o else None,
                                 "status": ("sent" if o and o.id in sent else (o.status if o else ("empty" if n == 0 else "pending")))})
        matrix.append(row)

    return {
        "ym": ym,
        "weeks": [{"no": w.no, "start": str(w.start), "end": str(w.end), "label": w.label} for w in weeks],
        "totals": {
            "files": sum(1 for f in files if f.kind == "order"),
            "price_files": sum(1 for f in files if f.kind == "hyunpum"),
            "lines": len(lines),
            "unmapped": sum(1 for ln in lines if ln.supplier_id is None),
            "auto": sum(1 for ln in lines if ln.map_status == "auto"),
            "confirmed": sum(1 for ln in lines if ln.map_status == "confirmed"),
            "warnings": sum(len(f.warnings) for f in files),
            "schools_uploaded": len({f.school_id for f in files if f.kind == "order" and f.school_id}),
            "schools_total": len(schools),
            "orders_generated": len(latest),
            "orders_sent": sum(1 for o in latest.values() if o.id in sent),
        },
        "schools": [{"id": s.id, "name": s.name, "region": s.region, **by_school.get(s.id, {"files": 0, "lines": 0, "warnings": 0, "unmapped": 0})} for s in schools],
        "stages": {st: {"label": lb, **gate(db, m, st).__dict__} for st, lb in STAGES.items() if st != "send"},
        "send_stages": [{"week_no": w.no, **gate(db, m, "send", w.no).__dict__} for w in weeks] + [{"week_no": 0, **gate(db, m, "send", 0).__dict__}],
        "matrix": matrix,
        "mail": mail_status(),
    }


# ---------------------------------------------------------------- 업로드 / 파일
@router.post("/months/{ym}/files")
async def upload_files(ym: str, files: list[UploadFile] = File(...), db: Session = Depends(get_db)):
    m = _guard(get_or_create_month, db, ym)
    if is_approved(db, m, "parse"):
        raise HTTPException(409, "파싱 검토가 이미 승인되었습니다. 파일을 추가하려면 먼저 승인을 취소하세요.")
    out = []
    with tempfile.TemporaryDirectory() as td:
        for uf in files:
            name = fix_filename(Path(uf.filename or "upload.xlsx").name)
            if not name.lower().endswith((".xlsx", ".xls")):
                out.append({"filename": name, "error": "엑셀 파일(.xlsx/.xls)만 올릴 수 있습니다"})
                continue
            tmp = Path(td) / name
            tmp.write_bytes(await uf.read())
            try:
                sf = ingest_file(db, m, tmp, name)
                out.append(_file_dict(sf))
            except Exception as e:  # 한 파일 실패가 전체를 막지 않게
                db.rollback()
                out.append({"filename": name, "error": f"처리 실패: {e}"})
    return out


@router.get("/months/{ym}/files")
def list_files(ym: str, db: Session = Depends(get_db)):
    m = _month(db, ym)
    return [_file_dict(f) for f in db.query(SourceFile).filter_by(month_id=m.id).order_by(SourceFile.id).all()]


class FilePatch(BaseModel):
    school_id: int


@router.patch("/files/{fid}")
def patch_file(fid: int, body: FilePatch, db: Session = Depends(get_db)):
    f = db.get(SourceFile, fid)
    if not f:
        raise HTTPException(404, "파일이 없습니다")
    m = db.get(OrderMonth, f.month_id)
    if is_approved(db, m, "parse"):
        raise HTTPException(409, "파싱 검토가 승인되어 수정할 수 없습니다")
    f.school_id = body.school_id
    f.warnings = [w for w in f.warnings if not w.startswith("학교를 알 수 없음")]
    for ln in f.lines:
        ln.school_id = body.school_id
    audit(db, "set_school", f"{f.filename} → school {body.school_id}")
    db.commit()
    enrich_prices(db, f.month_id, body.school_id)
    db.commit()
    apply_mapping(db, list(f.lines))
    detect_duplicates(db, f)
    return _file_dict(f)


@router.delete("/files/{fid}")
def delete_file(fid: int, db: Session = Depends(get_db)):
    f = db.get(SourceFile, fid)
    if not f:
        raise HTTPException(404)
    m = db.get(OrderMonth, f.month_id)
    if is_approved(db, m, "parse"):
        raise HTTPException(409, "파싱 검토가 승인되어 삭제할 수 없습니다")
    audit(db, "delete_file", f.filename)
    db.delete(f)
    db.commit()
    # 남은 파일들의 중복 경고 다시 계산
    for o in db.query(SourceFile).filter_by(month_id=m.id).all():
        o.warnings = [w for w in o.warnings if not w.startswith("중복 의심")]
        detect_duplicates(db, o)
    return {"ok": True}


@router.get("/files/{fid}/lines")
def file_lines(fid: int, db: Session = Depends(get_db)):
    f = db.get(SourceFile, fid)
    if not f:
        raise HTTPException(404)
    return [_line_dict(ln) for ln in sorted(f.lines, key=lambda x: x.row)]


# ---------------------------------------------------------------- 품목 / 매핑
def _line_dict(ln: OrderLine) -> dict:
    return {
        "id": ln.id, "file_id": ln.source_file_id, "row": ln.row, "line_no": ln.line_no,
        "school_id": ln.school_id, "school": ln.school.name if ln.school else "",
        "name": ln.name, "spec": ln.spec, "attributes": ln.attributes, "origin": ln.origin,
        "total_qty": ln.total_qty, "unit_price": ln.unit_price, "food_code": ln.food_code,
        "category": ln.category, "supplier_id": ln.supplier_id, "supplier": ln.supplier.name if ln.supplier else "",
        "map_source": ln.map_source, "map_status": ln.map_status, "note": ln.note,
        "suggest_id": ln.suggest_supplier_id,
        "qty": {str(q.date): q.qty for q in sorted(ln.qtys, key=lambda q: q.date)},
    }


@router.get("/months/{ym}/lines")
def list_lines(ym: str, status: str = "", school_id: int = 0, supplier_id: int = 0, q: str = "",
               week_no: int = 0, db: Session = Depends(get_db)):
    m = _month(db, ym)
    query = db.query(OrderLine).filter(OrderLine.month_id == m.id)
    if status == "unmapped":
        query = query.filter(OrderLine.supplier_id.is_(None))
    elif status:
        query = query.filter(OrderLine.map_status == status)
    if school_id:
        query = query.filter(OrderLine.school_id == school_id)
    if supplier_id:
        query = query.filter(OrderLine.supplier_id == supplier_id)
    if q:
        query = query.filter((OrderLine.name.contains(q)) | (OrderLine.attributes.contains(q)))
    lines = query.order_by(OrderLine.school_id, OrderLine.source_file_id, OrderLine.row).all()
    if week_no:
        w = next(x for x in weeks_of_month(ym) if x.no == week_no)
        lines = [ln for ln in lines if any(w.start <= x.date <= w.end and x.qty for x in ln.qtys)]
    return [_line_dict(ln) for ln in lines]


class LinesPatch(BaseModel):
    ids: list[int]
    supplier_id: int | None = None
    category: str | None = None
    note: str | None = None
    remember: bool = True          # 이력에 저장해 다음 달 자동 매핑
    apply_same: bool = True        # 같은 달의 같은 품목(학교 무관, 같은 지역)도 함께 변경


@router.patch("/lines")
def patch_lines(body: LinesPatch, db: Session = Depends(get_db)):
    lines = db.query(OrderLine).filter(OrderLine.id.in_(body.ids)).all()
    if not lines:
        raise HTTPException(404, "품목을 찾을 수 없습니다")
    m = db.get(OrderMonth, lines[0].month_id)
    if is_approved(db, m, "mapping"):
        raise HTTPException(409, "매핑 검토가 승인되어 수정할 수 없습니다. 먼저 승인을 취소하세요.")
    targets = list(lines)
    if body.apply_same and body.supplier_id is not None:
        keys = {(ln.item_key, ln.school.region if ln.school else "") for ln in lines}
        more = db.query(OrderLine).filter(OrderLine.month_id == m.id, OrderLine.map_status != "confirmed",
                                          OrderLine.item_key.in_([k for k, _ in keys])).all()
        targets += [x for x in more if (x.item_key, x.school.region if x.school else "") in keys and x not in targets]
    for ln in targets:
        if body.supplier_id is not None:
            ln.supplier_id = body.supplier_id or None
            ln.map_source, ln.map_status = "manual", ("confirmed" if body.supplier_id else "unmapped")
        if body.category is not None:
            ln.category = body.category
        if body.note is not None and ln in lines:
            ln.note = body.note
        if body.remember and body.supplier_id:
            remember(db, ln.item_key, name_key(ln.name), ln.school, ln.name, ln.attributes, ln.category, body.supplier_id)
    audit(db, "map_lines", f"{len(targets)}행 → supplier {body.supplier_id} / category {body.category}")
    db.commit()
    return {"updated": len(targets), "lines": [_line_dict(x) for x in targets]}


@router.post("/months/{ym}/remap")
def remap(ym: str, db: Session = Depends(get_db)):
    m = _month(db, ym)
    if is_approved(db, m, "mapping"):
        raise HTTPException(409, "매핑 검토가 승인되어 다시 매핑할 수 없습니다")
    lines = db.query(OrderLine).filter(OrderLine.month_id == m.id, OrderLine.map_status != "confirmed").all()
    return dict(apply_mapping(db, lines))


# ---------------------------------------------------------------- 승인 / 워크플로우
class ApprovalIn(BaseModel):
    stage: str
    week_no: int = 0
    approve: bool = True
    comment: str = ""


@router.post("/months/{ym}/approvals")
def approve(ym: str, body: ApprovalIn, db: Session = Depends(get_db)):
    m = _month(db, ym)
    if body.stage not in STAGES:
        raise HTTPException(400, "알 수 없는 단계")
    if body.approve:
        if body.stage == "parse":
            issues = [i for i in parse_issues(db, m) if "업로드된 발주서가 없습니다" in i or "학교 미지정" in i]
            if issues:
                raise HTTPException(409, "; ".join(issues))
        if body.stage == "mapping":
            _guard(require, db, m, "parse")
            n = unmapped_count(db, m)
            if n:
                raise HTTPException(409, f"미매핑 품목 {n}건을 먼저 지정해 주세요")
        if body.stage == "send":
            _guard(require, db, m, "parse", "mapping")
    week = body.week_no if body.stage == "send" else 0
    set_approval(db, m, body.stage, week, body.approve, body.comment)
    audit(db, "approve" if body.approve else "revoke", f"{ym} {STAGES[body.stage]} {week or ''}")
    db.commit()
    return gate(db, m, body.stage, week).__dict__


@router.get("/settings/workflow")
def get_workflow(db: Session = Depends(get_db)):
    return {s.stage: s.mode for s in db.query(WorkflowSetting).all()}


@router.put("/settings/workflow")
def put_workflow(body: dict[str, str], db: Session = Depends(get_db)):
    for stage, mode in body.items():
        if stage in STAGES and mode in ("auto", "approve"):
            s = db.get(WorkflowSetting, stage) or WorkflowSetting(stage=stage)
            s.mode = mode
            db.add(s)
    audit(db, "workflow", str(body))
    db.commit()
    return get_workflow(db)


# ---------------------------------------------------------------- 발주서 생성 / 다운로드
@router.get("/months/{ym}/preview")
def preview(ym: str, supplier_id: int, week_no: int = 0, db: Session = Depends(get_db)):
    m = _month(db, ym)
    s = db.get(Supplier, supplier_id)
    if not s:
        raise HTTPException(404, "공급처가 없습니다")
    d = collect(db, m, s, week_no)
    return {
        "title": d.title, "supplier": s.name, "period": [str(d.period[0]), str(d.period[1])],
        "dates": [str(x) for x in d.dates],
        "blocks": [{"school": b.school, "label": b.label, "lines": [
            {"line_no": ln.line_no, "name": ln.name, "spec": ln.spec, "attributes": ln.attributes,
             "qty": {str(k): v for k, v in ln.qty.items()}, "total": ln.total, "unit_price": ln.unit_price}
            for ln in b.lines]} for b in d.blocks],
    }


class GenerateIn(BaseModel):
    week_no: int = 0
    supplier_ids: list[int] | None = None


@router.post("/months/{ym}/generate")
def generate_orders(ym: str, body: GenerateIn, db: Session = Depends(get_db)):
    m = _month(db, ym)
    _guard(require, db, m, "parse", "mapping")
    n = unmapped_count(db, m, body.week_no)
    if n:
        raise HTTPException(409, f"이 기간에 미매핑 품목 {n}건이 있습니다")
    made = generate(db, m, body.week_no, body.supplier_ids)
    audit(db, "generate", f"{ym} {body.week_no}주차 {len(made)}건")
    db.commit()
    return [_order_dict(o) for o in made]


def _order_dict(o: SupplierOrder) -> dict:
    return {"id": o.id, "week_no": o.week_no, "supplier_id": o.supplier_id, "supplier": o.supplier.name,
            "supplier_type": o.supplier.type, "emails": o.supplier.emails, "file": Path(o.file_path).name,
            "version": o.version, "line_count": o.line_count, "school_count": o.school_count, "status": o.status,
            "generated_at": o.generated_at.isoformat(timespec="minutes")}


@router.get("/months/{ym}/orders")
def list_orders(ym: str, week_no: int | None = None, db: Session = Depends(get_db)):
    m = _month(db, ym)
    q = db.query(SupplierOrder).filter_by(month_id=m.id)
    if week_no is not None:
        q = q.filter_by(week_no=week_no)
    latest = {}
    for o in q.order_by(SupplierOrder.version).all():
        latest[(o.week_no, o.supplier_id)] = o
    return [_order_dict(o) for o in sorted(latest.values(), key=lambda o: (o.week_no, o.supplier.name))]


@router.get("/orders/{oid}/download")
def download_order(oid: int, db: Session = Depends(get_db)):
    o = db.get(SupplierOrder, oid)
    if not o or not Path(o.file_path).exists():
        raise HTTPException(404, "파일이 없습니다")
    return FileResponse(o.file_path, filename=Path(o.file_path).name,
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.get("/months/{ym}/orders.zip")
def download_zip(ym: str, week_no: int = 0, db: Session = Depends(get_db)):
    orders = list_orders(ym, week_no, db)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for od in orders:
            o = db.get(SupplierOrder, od["id"])
            if Path(o.file_path).exists():
                z.write(o.file_path, Path(o.file_path).name)
    buf.seek(0)
    name = f"{ym}_{week_no}주차_발주서.zip" if week_no else f"{ym}_월간_발주서.zip"
    from urllib.parse import quote
    return StreamingResponse(buf, media_type="application/zip",
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


# ---------------------------------------------------------------- 메일
class SendIn(BaseModel):
    order_ids: list[int]


@router.post("/months/{ym}/send")
def send(ym: str, body: SendIn, db: Session = Depends(get_db)):
    m = _month(db, ym)
    results = []
    for oid in body.order_ids:
        o = db.get(SupplierOrder, oid)
        if not o or o.month_id != m.id:
            results.append({"order_id": oid, "status": "failed", "error": "발주서를 찾을 수 없음"})
            continue
        try:
            require(db, m, "send", week_no=o.week_no)
            log = send_order(db, m, o)
            results.append({"order_id": oid, "supplier": o.supplier.name, "status": log.status, "error": log.error,
                            "to": log.to_addr, "test_mode": log.test_mode})
        except (PermissionError, ValueError, MailNotConfigured) as e:
            results.append({"order_id": oid, "supplier": o.supplier.name, "status": "blocked", "error": str(e)})
    audit(db, "send", f"{ym} {[r['status'] for r in results]}")
    db.commit()
    return results


@router.get("/months/{ym}/email-logs")
def email_logs(ym: str, db: Session = Depends(get_db)):
    m = _month(db, ym)
    rows = (db.query(EmailLog, SupplierOrder).join(SupplierOrder, EmailLog.supplier_order_id == SupplierOrder.id)
            .filter(SupplierOrder.month_id == m.id).order_by(EmailLog.id.desc()).all())
    return [{"id": l.id, "supplier": o.supplier.name, "week_no": o.week_no, "file": Path(o.file_path).name,
             "to": l.to_addr, "cc": l.cc, "subject": l.subject, "status": l.status, "error": l.error,
             "test_mode": l.test_mode, "sent_at": l.sent_at.isoformat(timespec="minutes")} for l, o in rows]


@router.get("/mail/status")
def get_mail_status():
    return mail_status()


# ---------------------------------------------------------------- 기준정보
@router.get("/schools")
def list_schools(db: Session = Depends(get_db)):
    return [{"id": s.id, "name": s.name, "region": s.region, "aliases": s.aliases} for s in db.query(School).order_by(School.region, School.name).all()]


class SchoolIn(BaseModel):
    name: str
    region: str
    aliases: list[str] = []


@router.post("/schools")
def add_school(body: SchoolIn, db: Session = Depends(get_db)):
    s = db.query(School).filter_by(name=body.name).first() or School(name=body.name)
    s.region, s.aliases = body.region, body.aliases
    db.add(s)
    db.commit()
    return {"id": s.id}


def _sup_dict(s: Supplier) -> dict:
    return {k: getattr(s, k) for k in ("id", "name", "category", "region", "contact", "emails", "cc", "order_unit", "type", "note", "active")}


@router.get("/suppliers")
def list_suppliers(db: Session = Depends(get_db)):
    return [_sup_dict(s) for s in db.query(Supplier).order_by(Supplier.active.desc(), Supplier.id).all()]


@router.get("/suppliers/template")
def supplier_template(db: Session = Depends(get_db)):
    rows = [[s.name, s.category, s.region, s.contact, s.emails, s.cc, "월" if s.order_unit == "monthly" else "주",
             "내부" if s.type == "internal" else "외부", s.note] for s in db.query(Supplier).order_by(Supplier.id).all()]
    path = settings.data_dir / "공급처목록_현재.xlsx"
    write_supplier_workbook(path, rows)
    return FileResponse(path, filename="공급처목록.xlsx")


@router.post("/suppliers/import")
async def import_suppliers(apply: bool = False, file: UploadFile = File(...), db: Session = Depends(get_db)):
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / fix_filename(Path(file.filename or "list.xlsx").name)
        p.write_bytes(await file.read())
        rows = _guard(read_supplier_workbook, p)
    changes = diff_and_apply(db, rows, apply)
    if apply:
        audit(db, "import_suppliers", f"{len(changes)}건 변경")
        db.commit()
    return {"applied": apply, "rows": len(rows), "changes": changes}


@router.get("/rules")
def list_rules(db: Session = Depends(get_db)):
    return [{"id": r.id, "priority": r.priority, "rule_type": r.rule_type, "keyword": r.keyword, "category": r.category,
             "region": r.region, "supplier_id": r.supplier_id, "supplier": r.supplier.name, "active": r.active, "note": r.note}
            for r in db.query(MappingRule).order_by(MappingRule.priority, MappingRule.id).all()]


class RuleIn(BaseModel):
    rule_type: str
    keyword: str = ""
    category: str = ""
    region: str = ""
    supplier_id: int
    priority: int = 50
    note: str = ""


@router.post("/rules")
def add_rule(body: RuleIn, db: Session = Depends(get_db)):
    if body.rule_type not in ("keyword", "category"):
        raise HTTPException(400, "규칙 종류는 keyword/category")
    r = MappingRule(**body.model_dump())
    db.add(r)
    audit(db, "add_rule", str(body.model_dump()))
    db.commit()
    return {"id": r.id}


@router.delete("/rules/{rid}")
def delete_rule(rid: int, db: Session = Depends(get_db)):
    r = db.get(MappingRule, rid)
    if r:
        audit(db, "delete_rule", f"{r.keyword or r.category} → {r.supplier.name}")
        db.delete(r)
        db.commit()
    return {"ok": True}


@router.get("/audit")
def audit_log(limit: int = 100, db: Session = Depends(get_db)):
    return [{"at": a.at.isoformat(timespec="minutes"), "actor": a.actor, "action": a.action, "detail": a.detail}
            for a in db.query(AuditLog).order_by(AuditLog.id.desc()).limit(limit).all()]


# ---------------------------------------------------------------- 매핑 테이블
def _remap_open_months(db: Session) -> int:
    """매핑 테이블이 바뀌면, 매핑 승인 전인 달의 (담당자 확정이 아닌) 품목을 다시 매핑한다."""
    n = 0
    for m in db.query(OrderMonth).all():
        if is_approved(db, m, "mapping"):
            continue
        lines = db.query(OrderLine).filter(OrderLine.month_id == m.id, OrderLine.map_status != "confirmed").all()
        n += sum(apply_mapping(db, lines).values())
    return n


def _table_dict(h: ItemHistory) -> dict:
    return {"id": h.id, "region": h.region, "school_id": h.school_id, "school": h.school.name if h.school else "",
            "name": h.name, "attributes": h.attributes, "category": h.category,
            "supplier_id": h.supplier_id, "supplier": h.supplier.name if h.supplier else "",
            "source": h.source, "source_label": SOURCE_LABEL.get(h.source, h.source), "count": h.count}


@router.get("/mapping-table")
def mapping_table(status: str = "", school_id: int = 0, supplier_id: int = 0, q: str = "", limit: int = 300,
                  db: Session = Depends(get_db)):
    base = db.query(ItemHistory)
    summary = {"total": base.count(), "unresolved": base.filter(ItemHistory.supplier_id.is_(None)).count(),
               "check": base.filter(ItemHistory.source == "inferred").count()}
    query = db.query(ItemHistory)
    if status == "unresolved":
        query = query.filter(ItemHistory.supplier_id.is_(None))
    elif status == "check":
        query = query.filter(ItemHistory.source == "inferred")
    elif status == "resolved":
        query = query.filter(ItemHistory.supplier_id.is_not(None))
    if school_id:
        query = query.filter(ItemHistory.school_id == school_id)
    if supplier_id:
        query = query.filter(ItemHistory.supplier_id == supplier_id)
    if q:
        query = query.filter((ItemHistory.name.contains(q)) | (ItemHistory.attributes.contains(q)))
    matched = query.count()
    rows = query.order_by(ItemHistory.region, ItemHistory.school_id, ItemHistory.name).limit(limit).all()
    return {**summary, "matched": matched, "rows": [_table_dict(h) for h in rows]}


class TablePatch(BaseModel):
    supplier_id: int | None = None
    category: str | None = None


@router.patch("/mapping-table/{hid}")
def patch_table_row(hid: int, body: TablePatch, db: Session = Depends(get_db)):
    h = db.get(ItemHistory, hid)
    if not h:
        raise HTTPException(404, "매핑 테이블 줄을 찾을 수 없습니다")
    before = h.supplier.name if h.supplier else "(미확정)"
    sid = h.supplier_id if body.supplier_id is None else (body.supplier_id or None)
    h = set_table_row(db, h, sid, h.category if body.category is None else body.category)
    audit(db, "edit_table", f"{h.name} @{h.school.name if h.school else ''}: {before} → {h.supplier.name if h.supplier else '(미확정)'}")
    db.commit()
    out = _table_dict(h)
    _remap_open_months(db)
    return out


@router.delete("/mapping-table/{hid}")
def delete_table_row(hid: int, db: Session = Depends(get_db)):
    h = db.get(ItemHistory, hid)
    if h:
        audit(db, "delete_table", f"{h.name} @{h.school.name if h.school else ''}")
        db.delete(h)
        db.commit()
    return {"ok": True}


@router.get("/mapping-table/export")
def export_table(only_unresolved: bool = False, db: Session = Depends(get_db)):
    path = settings.data_dir / "매핑테이블_현재.xlsx"
    write_table_workbook(db, path, only_unresolved)
    return FileResponse(path, filename="매핑테이블_미확정.xlsx" if only_unresolved else "매핑테이블.xlsx")


@router.post("/mapping-table/import")
async def import_table(apply: bool = False, file: UploadFile = File(...), db: Session = Depends(get_db)):
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "table.xlsx"
        p.write_bytes(await file.read())
        changes = _guard(apply_table_workbook, db, p, apply)
    remapped = 0
    if apply:
        audit(db, "import_table", f"{len(changes)}건 변경")
        db.commit()
        remapped = _remap_open_months(db)
    return {"applied": apply, "changes": changes, "remapped": remapped}


@router.get("/stats/history")
def history_stats(db: Session = Depends(get_db)):
    c = Counter(h.source for h in db.query(ItemHistory).all())
    return dict(c)

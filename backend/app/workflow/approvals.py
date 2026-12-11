"""승인 워크플로우 (설계안 7장).

단계: parse(파싱 검토, 월 단위) → mapping(매핑 검토, 월 단위) → send(발송 승인, 주차 단위)
- 모드 approve: 담당자가 승인해야 다음 단계로 진행
- 모드 auto: 문제가 없으면 자동 통과. 파싱 경고·미매핑이 있으면 자동으로 멈춤
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from ..models import Approval, OrderLine, OrderMonth, SourceFile, WorkflowSetting
from ..export.weeks import weeks_of_month

STAGES = {"parse": "파싱 검토", "mapping": "매핑 검토", "send": "발송 승인"}


@dataclass
class Gate:
    ok: bool
    reason: str = ""
    approved: bool = False
    mode: str = "approve"


def mode_of(db: Session, stage: str) -> str:
    s = db.get(WorkflowSetting, stage)
    return s.mode if s else "approve"


def is_approved(db: Session, month: OrderMonth, stage: str, week_no: int = 0) -> bool:
    last = (db.query(Approval).filter_by(month_id=month.id, stage=stage, week_no=week_no)
            .order_by(Approval.id.desc()).first())
    return bool(last and last.status == "approved")


def set_approval(db: Session, month: OrderMonth, stage: str, week_no: int, approve: bool, comment: str = "") -> Approval:
    a = Approval(month_id=month.id, stage=stage, week_no=week_no, status="approved" if approve else "revoked", comment=comment)
    db.add(a)
    db.commit()
    return a


def parse_issues(db: Session, month: OrderMonth) -> list[str]:
    files = db.query(SourceFile).filter_by(month_id=month.id).all()
    out = []
    if not any(f.kind == "order" for f in files):
        out.append("업로드된 발주서가 없습니다")
    out += [f"{f.filename}: {len(f.warnings)}건 경고" for f in files if f.warnings and f.kind in ("order", "hyunpum")]
    out += [f"{f.filename}: 학교 미지정" for f in files if f.kind == "order" and not f.school_id]
    return out


def unmapped_count(db: Session, month: OrderMonth, week_no: int = 0) -> int:
    q = db.query(OrderLine).filter(OrderLine.month_id == month.id, OrderLine.supplier_id.is_(None))
    lines = q.all()
    if not week_no:
        return len(lines)
    w = next(x for x in weeks_of_month(month.ym) if x.no == week_no)
    return sum(1 for ln in lines if any(w.start <= x.date <= w.end and x.qty for x in ln.qtys))


def gate(db: Session, month: OrderMonth, stage: str, week_no: int = 0) -> Gate:
    """해당 단계가 '통과'되었는지. 다음 단계 작업 전에 확인한다."""
    mode = mode_of(db, stage)
    wk = week_no if stage == "send" else 0
    if is_approved(db, month, stage, wk):
        return Gate(True, "", True, mode)
    if mode == "approve":
        return Gate(False, f"'{STAGES[stage]}' 승인이 필요합니다", False, mode)
    # 자동 모드: 문제가 없을 때만 통과
    if stage == "parse":
        issues = parse_issues(db, month)
        return Gate(not issues, "; ".join(issues[:3]) if issues else "", False, mode)
    if stage == "mapping":
        n = unmapped_count(db, month)
        return Gate(n == 0, f"미매핑 {n}건" if n else "", False, mode)
    return Gate(True, "", False, mode)


def require(db: Session, month: OrderMonth, *stages: str, week_no: int = 0) -> None:
    for st in stages:
        g = gate(db, month, st, week_no)
        if not g.ok:
            raise PermissionError(g.reason or f"'{STAGES[st]}' 단계가 완료되지 않았습니다")

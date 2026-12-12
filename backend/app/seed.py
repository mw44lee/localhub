"""DB 초기화: 테이블 생성, 학교·공급처·규칙·워크플로우 기본값, (선택) 과거 이력 학습.

사용:  python -m app.seed [--learn]
"""
from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy.orm import Session

from .config import PROJECT_DIR
from .db import Base, SessionLocal, engine
from .mapping.engine import default_rules
from .mapping.learn import build_mapping_table
from .masters.schools import seed_schools
from .masters.suppliers_io import INITIAL_ROWS, diff_and_apply, read_supplier_workbook, write_supplier_workbook
from .models import MappingRule, Supplier, WorkflowSetting

SUPPLIER_LIST = PROJECT_DIR / "기준정보" / "2026-12-11_공급처목록_Claude.xlsx"
SAMPLE_ROOTS = [PROJECT_DIR / "10월 발주서", PROJECT_DIR / "11월 발주서"]


def init_db() -> None:
    from . import models  # noqa: F401  (테이블 등록)

    Base.metadata.create_all(engine)
    _add_missing_columns()


def _add_missing_columns() -> None:
    """예전 DB에 새로 생긴 칸을 추가한다 (데이터는 그대로 둔다)."""
    from sqlalchemy import inspect, text

    insp = inspect(engine)
    for table in Base.metadata.sorted_tables:
        have = {c["name"] for c in insp.get_columns(table.name)}
        for col in table.columns:
            if col.name not in have:
                with engine.begin() as conn:
                    conn.execute(text(f'ALTER TABLE {table.name} ADD COLUMN {col.name} {col.type.compile(engine.dialect)}'))


def seed_suppliers(db: Session, path: Path = SUPPLIER_LIST) -> None:
    """처음 만들 때만 엑셀 목록을 넣는다. 그 뒤에는 화면에서 고친 내용이 기준이다(켤 때마다 덮어쓰지 않는다)."""
    if db.query(Supplier).count():
        return
    if not path.exists():
        write_supplier_workbook(path, INITIAL_ROWS)
    diff_and_apply(db, read_supplier_workbook(path), apply=True)


def seed_rules(db: Session) -> None:
    if db.query(MappingRule).count():
        return
    sup = {s.name: s.id for s in db.query(Supplier).all()}
    for r in default_rules():
        name = r.pop("supplier")
        if name in sup:
            db.add(MappingRule(supplier_id=sup[name], **r))
    db.commit()


def seed_workflow(db: Session) -> None:
    for stage, mode in (("parse", "approve"), ("mapping", "approve"), ("send", "approve")):
        if not db.get(WorkflowSetting, stage):
            db.add(WorkflowSetting(stage=stage, mode=mode))
    db.commit()


def seed_all(learn: bool = False, roots: list[Path] | None = None) -> dict:
    init_db()
    db = SessionLocal()
    try:
        seed_schools(db)
        seed_suppliers(db)
        seed_rules(db)
        seed_workflow(db)
        result = {}
        if learn:
            result = build_mapping_table(db, [r for r in (roots or SAMPLE_ROOTS) if r.exists()])
        return result
    finally:
        db.close()


if __name__ == "__main__":
    print(seed_all(learn="--learn" in sys.argv))

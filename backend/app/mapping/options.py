"""품목구분별로 고를 수 있는 공급처.

공급처의 '품목구분'(예: '농산', '공산(풀무원)', '농산,청과')을 읽어, 품목구분에 맞는 공급처만 고르게 한다.
한 곳뿐이면 바로 그 공급처로 정한다. '재고'는 품목에 '재고 사용'이 켜져 있을 때만 따로 고른다.
"""
from __future__ import annotations

import re

from sqlalchemy.orm import Session

from ..models import Supplier

CATEGORIES = ["농산", "청과", "수산", "공산", "축산", "잡곡"]
STOCK = "재고"


def split_categories(text: str) -> list[str]:
    """'공산(풀무원), 농산' → ['공산', '농산']"""
    plain = re.sub(r"\([^)]*\)", "", text or "")
    return [x.strip() for x in re.split(r"[,/·]", plain) if x.strip()]


def suppliers_for(db: Session, category: str) -> list[Supplier]:
    return [s for s in db.query(Supplier).filter_by(active=True).order_by(Supplier.id)
            if s.name != STOCK and category in split_categories(s.category)]


def resolve_supplier(db: Session, category: str, current_id: int | None) -> int | None:
    """품목구분을 바꿨을 때의 공급처: 한 곳뿐이면 그곳, 지금 공급처가 맞으면 유지, 아니면 비운다."""
    if not category:
        return current_id
    ids = [s.id for s in suppliers_for(db, category)]
    if len(ids) == 1:
        return ids[0]
    return current_id if current_id in ids else None

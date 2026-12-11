"""학교 기준정보: 초기값과 이름(별칭) → 학교 찾기."""
from __future__ import annotations

import re

from sqlalchemy.orm import Session

from ..models import School

DEFAULT_SCHOOLS = [
    ("동송초등학교", "철원", ["동송초"]),
    ("신철원고등학교", "철원", ["신철원고"]),
    ("철원고등학교", "철원", ["철원고"]),
    ("사내초등학교", "화천", ["사내초"]),
    ("사내고등학교", "화천", ["사내고"]),
    ("실내초등학교", "화천", ["실내초"]),
    ("실내유치원", "화천", ["실내유"]),
    ("다목초등학교", "화천", ["다목초"]),
    ("광덕초등학교", "화천", ["광덕초"]),
    ("화천고등학교", "화천", ["화천고", "화천중고", "화천중고등학교"]),
    ("화천정보산업고등학교", "화천", ["정보산업고", "화천정보산업고"]),
]


def seed_schools(db: Session) -> None:
    for name, region, aliases in DEFAULT_SCHOOLS:
        if not db.query(School).filter_by(name=name).first():
            db.add(School(name=name, region=region, aliases=aliases))
    db.commit()


def _n(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def resolve_school(db: Session, text: str) -> School | None:
    """'거래처명 : 동송초등학교', '사내고등학교 지역산과일로 부탁드립니다' 처럼 덧붙은 글자가 있어도 찾는다."""
    t = _n(text)
    if not t:
        return None
    schools = db.query(School).all()
    # 1) 정확히 일치  2) 정식 이름이 포함  3) 별칭이 포함(긴 별칭 우선: '신철원고'가 '철원고'보다 먼저)
    for s in schools:
        if _n(s.name) == t:
            return s
    for s in sorted(schools, key=lambda s: -len(s.name)):
        if _n(s.name) in t:
            return s
    cands = [(len(a), s) for s in schools for a in (s.aliases or []) if _n(a) and _n(a) in t]
    if cands:
        return max(cands, key=lambda x: x[0])[1]
    return None

"""과거 결과물(공급처별 발주서·담당자 구분 표시)에서 매핑 이력을 학습한다.

- 'n주차 업체별' 폴더의 공급처 발주서: 파일명 → 공급처, 블록 → 학교, 행 → 품목
- 학교 발주서 오른쪽 메모 칸(청과/공산/풀무원…)과 '품목구분_목록' 시트 → 품목구분
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

from ..models import ItemHistory, School, Supplier
from ..parsers.normalize import item_key, name_key
from ..parsers.order_parser import ParsedFile, parse_file
from ..masters.schools import resolve_school

CATEGORIES = ["농산", "청과", "수산", "공산", "축산", "잡곡"]

# 메모 칸에 적힌 글자 → 공급처 이름(지역은 학교로 결정)
_SUPPLIER_TOKENS = [
    ("철원콩나물", "철원콩나물"),
    ("그린아이팜", "그린아이팜"),
    ("풀무원", "풀무원"),
    ("원앤원", "원앤원"),
    ("미광", "미광유통"),
    ("서울푸드", "서울푸드"),
    ("쿠팡", "쿠팡/택배"),
    ("택배", "쿠팡/택배"),
    ("네이버", "쿠팡/택배"),
]


def regional(base: str, region: str) -> str:
    """'풀무원' + 화천 → '풀무원 춘천'. 지역 지점이 없는 공급처는 그대로."""
    if base in ("풀무원", "원앤원"):
        return f"{base} 철원" if region == "철원" else f"{base} 춘천"
    return base


def supplier_from_filename(filename: str) -> tuple[str, str | None]:
    """공급처 발주서 파일명 → (공급처 기본 이름, 파일명에 적힌 지역 또는 None)."""
    f = filename
    region = "철원" if "철원" in f else ("화천" if ("춘천" in f or "화천" in f) else None)
    if "택배" in f or "쿠팡" in f:
        return "쿠팡/택배", None
    if "그린아이팜" in f:
        return "그린아이팜", None
    if "풀무원" in f:
        return "풀무원", region
    if "원앤원" in f:
        return "원앤원", region
    if "미광" in f:
        return "미광유통", None
    if "서울푸드" in f:
        return "서울푸드", None
    if "청과" in f:
        return "선진청과", None
    if "수산" in f:
        return "수산", None
    if "축산" in f or "육류" in f:
        return "축산", None
    if "농산" in f:
        return "농산", None
    return "", None


def tokens_from_extra(extra: list[str]) -> tuple[str, str]:
    """학교 발주서 메모 칸 → (품목구분, 공급처 기본 이름)."""
    cat, sup = "", ""
    for e in extra:
        e2 = e.replace(" ", "")
        if not cat:
            for c in CATEGORIES:
                if e2 == c or e2.startswith(c + "(") or e2 == c + "품":
                    cat = c
                    break
        if not sup:
            for tok, name in _SUPPLIER_TOKENS:
                if tok in e2:
                    sup = name
                    break
    if not sup and cat == "청과":
        sup = "선진청과"
    return cat, sup


@dataclass
class Observation:
    school: str
    region: str
    name: str
    spec: str
    attributes: str
    supplier: str        # 지역 반영된 최종 공급처 이름 ('' 이면 공급처 정보 없음)
    category: str
    source: str


def collect_observations(db: Session, roots: list[Path]) -> list[Observation]:
    obs: list[Observation] = []
    for root in roots:
        for path in sorted(root.rglob("*.xls*")):
            if "zNex" in path.name or path.name.startswith("~$"):
                continue
            is_supplier_file = "업체별" in str(path.parent) or "축산 발주서 주문완" in str(path.parent)
            pf = parse_file(path)
            if pf.kind != "order":
                continue
            if is_supplier_file:
                obs.extend(_from_supplier_file(db, path, pf))
            else:
                obs.extend(_from_school_file(db, pf))
    return obs


def _school_region(db: Session, text: str) -> tuple[str, str]:
    s = resolve_school(db, text)
    return (s.name, s.region) if s else ("", "")


def _from_supplier_file(db: Session, path: Path, pf: ParsedFile) -> list[Observation]:
    base, file_region = supplier_from_filename(path.stem)
    if not base:
        return []
    out = []
    for ln in pf.lines:
        school, region = _school_region(db, ln.school or pf.school)
        if not school:
            continue
        cat = tokens_from_extra(ln.extra)[0]
        sup = regional(base, file_region or region)
        out.append(Observation(school, region, ln.name, ln.spec, ln.attributes, sup, cat, f"supplier_file:{path.name}"))
    return out


def _from_school_file(db: Session, pf: ParsedFile) -> list[Observation]:
    school, region = _school_region(db, pf.school)
    if not school:
        return []
    out = []
    cat_list = {(name_key(c["name"]), name_key(c["attributes"])): c["category"] for c in pf.category_list}
    for ln in pf.lines:
        cat, sup = tokens_from_extra(ln.extra)
        if not cat:
            cat = cat_list.get((name_key(ln.name), name_key(ln.attributes)), "")
        if not (cat or sup):
            continue
        out.append(Observation(school, region, ln.name, ln.spec, ln.attributes,
                               regional(sup, region) if sup else "", cat, f"school_file:{pf.filename}"))
    return out


def save_history(db: Session, obs: list[Observation], source: str = "learned") -> dict:
    """관찰 결과를 item_history 에 누적. 같은 (품목, 학교, 공급처)는 count 증가."""
    suppliers = {s.name: s.id for s in db.query(Supplier).all()}
    schools = {s.name: s for s in db.query(School).all()}
    agg: dict[tuple, dict] = {}
    cat_votes: dict[str, Counter] = defaultdict(Counter)
    for o in obs:
        k = item_key(o.name, o.spec, o.attributes)
        if o.category:
            cat_votes[k][o.category] += 1
        if not o.supplier or o.supplier not in suppliers:
            continue
        sid = schools[o.school].id if o.school in schools else None
        key = (k, sid, suppliers[o.supplier])
        a = agg.setdefault(key, {"o": o, "n": 0})
        a["n"] += 1
    added = 0
    for (k, sid, sup_id), a in agg.items():
        o = a["o"]
        v = cat_votes.get(k)
        cat = v.most_common(1)[0][0] if v else ""
        h = db.query(ItemHistory).filter_by(item_key=k, school_id=sid, supplier_id=sup_id).first()
        if h:
            h.count += a["n"]
            h.category = h.category or cat
        else:
            db.add(ItemHistory(item_key=k, name_key=name_key(o.name), school_id=sid, region=o.region,
                               name=o.name, attributes=o.attributes, category=cat, supplier_id=sup_id,
                               source=source, count=a["n"]))
            added += 1
    # 공급처 정보 없이 품목구분만 아는 품목도 저장(공급처 None)
    for k, votes in cat_votes.items():
        if votes and not db.query(ItemHistory).filter_by(item_key=k).first():
            o = next(x for x in obs if item_key(x.name, x.spec, x.attributes) == k)
            db.add(ItemHistory(item_key=k, name_key=name_key(o.name), school_id=None, region=o.region,
                               name=o.name, attributes=o.attributes, category=votes.most_common(1)[0][0],
                               supplier_id=None, source=source + ":category", count=sum(votes.values())))
            added += 1
    db.commit()
    return {"observations": len(obs), "history_rows_added": added}


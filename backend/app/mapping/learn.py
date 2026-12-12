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
from .options import split_categories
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
    ("청정원", "서울푸드"),
    ("오뚜기", "서울푸드"),
    ("씨제이", "CJ"),
    ("cj", "CJ"),
    ("삼성", "삼성"),
    ("대주양계", "대주양계"),
    ("쿠팡", "쿠팡/택배"),
    ("택배", "쿠팡/택배"),
    ("네이버", "쿠팡/택배"),
    ("재고", "재고"),            # 다른 공급처가 적혀 있으면 그쪽이 우선
]

# 매달 담당자가 정하는 공급처: 학습·자동 매핑·기억하지 않는다 (재고 사용 여부는 그때그때 결정)
MONTHLY_DECISION = {"재고"}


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
                if tok in e2.lower():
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



# ---------------------------------------------------------------- 매핑 테이블 만들기
# 공급처가 적혀 있지 않은 품목은 품목구분 이름의 공급처로 보낸다 (공산은 보통 공급처가 적혀 있다)
CATEGORY_SUPPLIER = {"농산": "농산", "청과": "선진청과", "수산": "수산", "잡곡": "잡곡", "축산": "축산"}


def _neighbor_categories(cats: list[str]) -> list[str]:
    """품목구분이 빠진 줄은 바로 앞뒤 줄의 품목구분으로 채운다(같은 구분끼리 모여 있으므로).
    앞뒤가 다르면 앞줄을 따른다. 구분이 하나도 적히지 않은 파일은 채우지 않는다."""
    if not any(cats):
        return ["" for _ in cats]
    out = []
    for i, c in enumerate(cats):
        if c:
            out.append("")
            continue
        prev = next((cats[j] for j in range(i - 1, -1, -1) if cats[j]), "")
        nxt = next((cats[j] for j in range(i + 1, len(cats)) if cats[j]), "")
        out.append(prev or nxt)
    return out


def has_stock_memo(extra: list) -> bool:
    """메모 칸에 '재고'가 적힌 적이 있으면 '재고 사용 가능' 품목으로 본다(공급처를 재고로 정하지는 않는다)."""
    return any("재고" in str(e) for e in extra)


def mark_stock_from_files(db: Session, roots: list[Path]) -> int:
    """이미 있는 매핑 테이블에 '재고 사용 가능' 표시만 채운다. 공급처·품목구분은 건드리지 않는다."""
    schools = {s.name: s.id for s in db.query(School).all()}
    keys: set[tuple] = set()
    for root in roots:
        for path in sorted(root.rglob("*.xls*")):
            if "zNex" in path.name or path.name.startswith("~$") or "업체별" in str(path.parent) or "축산 발주서 주문완" in str(path.parent):
                continue
            pf = parse_file(path)
            school = _school_region(db, pf.school)[0] if pf.kind == "order" else ""
            if school:
                keys |= {(item_key(ln.name, ln.spec, ln.attributes), schools[school]) for ln in pf.lines if has_stock_memo(ln.extra)}
    n = 0
    for h in db.query(ItemHistory).all():
        if (h.item_key, h.school_id) in keys and not h.stock_ok:
            h.stock_ok = True
            n += 1
    db.commit()
    return n


def build_mapping_table(db: Session, roots: list[Path]) -> dict:
    """과거 학교 발주서와 그 결과물(공급처별 발주서)을 줄 단위로 맞춰 매핑 테이블(item_history)을 만든다.

    공급처를 정하는 순서
     1. 같은 학교·같은 품목명의 공급처 결과물 (없으면 같은 지역)
     2. 학교 발주서 메모 칸에 적힌 공급처 (공산은 보통 여기에 적혀 있다)
     3. 공급처가 적혀 있지 않으면 품목구분 이름의 공급처 (농산·청과→선진청과·수산·잡곡·축산)
        - 농산이라도 '그린아이팜'이 적힌 줄은 2번에서 그린아이팜으로 간다
        - 품목구분도 빠진 줄은 앞뒤 줄의 구분으로 채우고 '확인 필요'(source=inferred)로 표시한다
     4. 그래도 없으면 '미확정'(공급처 비움) — 담당자가 채운다
    담당자가 직접 지정한 행(source=manual)은 지우지 않는다.
    """
    schools = {s.name: s for s in db.query(School).all()}
    suppliers = {s.name: s.id for s in db.query(Supplier).all()}
    out_school: dict[tuple, Counter] = defaultdict(Counter)   # (학교, 품목명) → 공급처
    out_region: dict[tuple, Counter] = defaultdict(Counter)   # (지역, 품목명) → 공급처
    out_rows: list[Observation] = []
    school_rows: list[tuple[Observation, str]] = []           # (관찰, 앞뒤 줄로 추정한 품목구분)
    stock: set[tuple] = {(h.item_key, h.school_id) for h in db.query(ItemHistory).filter_by(stock_ok=True)}  # 담당자가 켠 것 유지
    cat_votes: dict[str, Counter] = defaultdict(Counter)      # 품목명 → 품목구분

    for root in roots:
        for path in sorted(root.rglob("*.xls*")):
            if "zNex" in path.name or path.name.startswith("~$"):
                continue
            pf = parse_file(path)
            if pf.kind != "order":
                continue
            if "업체별" in str(path.parent) or "축산 발주서 주문완" in str(path.parent):
                for o in _from_supplier_file(db, path, pf):
                    if o.supplier not in suppliers or o.supplier in MONTHLY_DECISION:
                        continue
                    out_school[(o.school, name_key(o.name))][o.supplier] += 1
                    out_region[(o.region, name_key(o.name))][o.supplier] += 1
                    out_rows.append(o)
                    if o.category:
                        cat_votes[name_key(o.name)][o.category] += 1
            else:
                school, region = _school_region(db, pf.school)
                if not school:
                    continue
                cat_list = {(name_key(c["name"]), name_key(c["attributes"])): c["category"] for c in pf.category_list}
                parsed = []
                for ln in pf.lines:
                    cat, memo_sup = tokens_from_extra(ln.extra)
                    cat = cat or cat_list.get((name_key(ln.name), name_key(ln.attributes)), "")
                    if cat:
                        cat_votes[name_key(ln.name)][cat] += 1
                    parsed.append((ln, cat, memo_sup))
                    if has_stock_memo(ln.extra):
                        stock.add((item_key(ln.name, ln.spec, ln.attributes), schools[school].id))
                guessed = _neighbor_categories([c for _, c, _ in parsed])
                for (ln, cat, memo_sup), g in zip(parsed, guessed):
                    school_rows.append((Observation(school, region, ln.name, ln.spec, ln.attributes,
                                                    regional(memo_sup, region) if memo_sup else "", cat,
                                                    f"school_file:{pf.filename}"), g))

    # 학교 발주서 품목 → 공급처 정하기
    stats: Counter = Counter()
    resolved: list[tuple[Observation, str]] = []   # (관찰, 출처 learned/inferred/unresolved)
    from .engine import category_from_name
    sup_cat = {s.name: (split_categories(s.category) or [""])[0] for s in db.query(Supplier).all()}
    for o, guess in school_rows:
        nk = name_key(o.name)
        c = out_school.get((o.school, nk)) or out_region.get((o.region, nk))
        if c:   # 결과물에 '재고'가 섞여 있으면 재고가 아닌 공급처만 본다
            c = Counter({k: v for k, v in c.items() if k not in MONTHLY_DECISION}) or None
        memo = o.supplier if o.supplier in suppliers and o.supplier not in MONTHLY_DECISION else ""
        found = c.most_common(1)[0][0] if c else memo
        # 품목구분: 적힌 것 → 같은 품목명의 다른 줄 → 공급처의 구분 → 품목명 규칙 → (마지막) 앞뒤 줄 추정
        cat, guessed = o.category, False
        if not cat:
            v = cat_votes.get(nk)
            cat = (v.most_common(1)[0][0] if v else "") or sup_cat.get(found, "") or category_from_name(o.name)
        if not cat and guess:
            cat, guessed = guess, True
        if found:
            sup, how = found, ("matched" if c else "memo")
        elif CATEGORY_SUPPLIER.get(cat) in suppliers:
            sup, how = CATEGORY_SUPPLIER[cat], "category"
        else:
            sup, how = "", "unresolved"
        if guessed:
            how += "_guessed_category"
        stats[how] += 1
        # 앞뒤 줄로 품목구분을 추정한 줄은 반드시 확인하도록 표시
        src = "unresolved" if not sup else ("inferred" if guessed else "learned")
        resolved.append((Observation(o.school, o.region, o.name, o.spec, o.attributes, sup, cat, o.source), src))

    # 기존 학습분을 지우고 새로 쓴다 (담당자 지정분은 유지)
    db.query(ItemHistory).filter(ItemHistory.source != "manual").delete(synchronize_session=False)
    db.flush()
    manual = {(h.item_key, h.school_id) for h in db.query(ItemHistory).filter_by(source="manual")}

    agg: dict[tuple, dict] = {}
    for o, src in resolved + [(x, "learned") for x in out_rows]:
        sch = schools.get(o.school)
        if not sch:
            continue
        k = item_key(o.name, o.spec, o.attributes)
        if (k, sch.id) in manual:
            continue
        sid = suppliers.get(o.supplier) if o.supplier else None
        a = agg.setdefault((k, sch.id, sid), {"o": o, "n": 0, "region": sch.region, "src": src})
        a["n"] += 1
        if src == "learned" and a["src"] != "unresolved":   # 한 번이라도 근거가 있으면 '확인 필요'를 해제
            a["src"] = "learned"
        if o.category and not a["o"].category:
            a["o"] = o
    # 같은 (품목, 학교)에 공급처를 찾은 행이 있으면 '미확정' 행은 버린다
    has_sup = {(k, s) for (k, s, sid) in agg if sid}
    added = 0
    for (k, school_id, sid), a in agg.items():
        if sid is None and (k, school_id) in has_sup:
            continue
        o = a["o"]
        nk = name_key(o.name)
        v = cat_votes.get(nk)
        cat = o.category or (v.most_common(1)[0][0] if v else "")
        db.add(ItemHistory(item_key=k, name_key=nk, school_id=school_id, region=a["region"], name=o.name,
                           attributes=o.attributes, category=cat, supplier_id=sid, source=a["src"], count=a["n"],
                           stock_ok=(k, school_id) in stock))
        added += 1
    db.commit()
    rows = Counter(a["src"] for (k, s, sid), a in agg.items() if not (sid is None and (k, s) in has_sup))
    return {"school_lines": len(school_rows), **{f"lines_{k}": v for k, v in stats.items()},
            "table_rows": added, "rows_by_source": dict(rows)}

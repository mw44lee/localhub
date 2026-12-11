"""공급처 자동 매핑 엔진 (설계안 6장).

우선순위
 1. 이력: 같은 품목(item_key)을 같은 학교에서 확정한 공급처
 2. 이력: 같은 품목을 같은 지역의 다른 학교에서 확정한 공급처
 3. 키워드 규칙: 속성정보·품목명에 브랜드 등 글자 포함 + 지역
 4. 이력: 품목명만 같은 경우(같은 지역)
 5. 분류 규칙: 품목구분(이력/식품공통코드) + 지역
 6. 없으면 미매핑
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass

from sqlalchemy.orm import Session

from ..models import ItemHistory, MappingRule, OrderLine, School, Supplier
from ..parsers.normalize import name_key

# 식품공통코드 앞자리 → 품목구분 (현품설명서 코드 기준, 학습 결과로 보완)
# (11월 샘플로 확인: 103 과일=청과, 104·107·108·110~112 채소=농산, 20x 수산, 303·304·309 축산, 4xx 가공=공산)
CODE_PREFIX_CATEGORY = [
    ("102", ""),       # 곡류: 잡곡/공산이 섞여 있어 판단하지 않음
    ("106", ""),       # 산채·건나물: 농산/공산 섞임
    ("103", "청과"),
    ("10", "농산"),
    ("11", "농산"),
    ("20", "수산"),
    ("30", "축산"),
    ("4", "공산"),
]

# 코드가 없을 때 품목명으로 추정 (앞쪽이 우선)
NAME_CATEGORY = [
    (("한우", "육우", "돼지고기", "닭고기", "오리고기", "쇠고기", "소고기", "삼겹살", "목살", "닭다리", "닭가슴"), "축산"),
]


def category_from_code(code: str) -> str:
    for p, c in CODE_PREFIX_CATEGORY:
        if code.startswith(p):
            return c
    return ""


def category_from_name(name: str) -> str:
    for words, cat in NAME_CATEGORY:
        if any(name.startswith(w) for w in words):
            return cat
    return ""


@dataclass
class MapResult:
    supplier_id: int | None
    category: str
    source: str          # history / history_region / keyword / history_name / category / ''


class MappingContext:
    def __init__(self, db: Session):
        self.suppliers = {s.id: s for s in db.query(Supplier).filter_by(active=True).all()}
        self.schools = {s.id: s for s in db.query(School).all()}
        self.by_school: dict[tuple, Counter] = defaultdict(Counter)
        self.by_region: dict[tuple, Counter] = defaultdict(Counter)
        self.by_name_region: dict[tuple, Counter] = defaultdict(Counter)
        self.category: dict[str, Counter] = defaultdict(Counter)
        self.category_by_name: dict[str, Counter] = defaultdict(Counter)
        for h in db.query(ItemHistory).all():
            w = h.count + (1000 if h.source == "manual" else 0)   # 담당자가 직접 지정한 것이 우선
            if h.category:
                self.category[h.item_key][h.category] += h.count
                self.category_by_name[h.name_key][h.category] += h.count
            if h.supplier_id is None or h.supplier_id not in self.suppliers:
                continue
            if h.school_id:
                self.by_school[(h.item_key, h.school_id)][h.supplier_id] += w
            self.by_region[(h.item_key, h.region)][h.supplier_id] += w
            self.by_name_region[(h.name_key, h.region)][h.supplier_id] += w
        self.rules = sorted(
            [r for r in db.query(MappingRule).filter_by(active=True).all() if r.supplier_id in self.suppliers],
            key=lambda r: r.priority,
        )

    def _rule_ok(self, r: MappingRule, region: str, school_id: int | None) -> bool:
        if r.region and r.region not in ("전체", region):
            return False
        if r.school_id and r.school_id != school_id:
            return False
        return True

    def infer_category(self, line: OrderLine) -> str:
        if line.category:
            return line.category
        c = self.category.get(line.item_key)
        if c:
            return c.most_common(1)[0][0]
        c = self.category_by_name.get(name_key(line.name))
        if c:
            return c.most_common(1)[0][0]
        if line.food_code:
            c = category_from_code(line.food_code)
            if c:
                return c
        return category_from_name(line.name)

    def map(self, line: OrderLine) -> MapResult:
        school = self.schools.get(line.school_id) if line.school_id else None
        region = school.region if school else ""
        cat = self.infer_category(line)
        c = self.by_school.get((line.item_key, line.school_id))
        if c:
            return MapResult(c.most_common(1)[0][0], cat, "history")
        c = self.by_region.get((line.item_key, region))
        if c:
            return MapResult(c.most_common(1)[0][0], cat, "history_region")
        text = f"{line.name} {line.attributes}"
        for r in self.rules:
            if r.rule_type == "keyword" and r.keyword and r.keyword in text and self._rule_ok(r, region, line.school_id):
                return MapResult(r.supplier_id, r.set_category or cat, "keyword")
        c = self.by_name_region.get((name_key(line.name), region))
        if c:
            return MapResult(c.most_common(1)[0][0], cat, "history_name")
        for r in self.rules:
            if r.rule_type == "category" and r.category and r.category == cat and self._rule_ok(r, region, line.school_id):
                return MapResult(r.supplier_id, cat, "category")
        return MapResult(None, cat, "")


def apply_mapping(db: Session, lines: list[OrderLine], overwrite_confirmed: bool = False) -> Counter:
    ctx = MappingContext(db)
    stats: Counter = Counter()
    for ln in lines:
        if ln.map_status == "confirmed" and not overwrite_confirmed:
            stats["confirmed"] += 1
            continue
        r = ctx.map(ln)
        ln.category = r.category
        ln.supplier_id = r.supplier_id
        ln.map_source = r.source
        ln.map_status = "auto" if r.supplier_id else "unmapped"
        stats[r.source or "unmapped"] += 1
    db.commit()
    return stats


def default_rules() -> list[dict]:
    """초기 규칙. 공급처 이름으로 적고 seed 때 id 로 바꾼다."""
    return [
        {"rule_type": "keyword", "keyword": "풀무원", "region": "철원", "supplier": "풀무원 철원", "priority": 10, "set_category": "공산"},
        {"rule_type": "keyword", "keyword": "풀무원", "region": "화천", "supplier": "풀무원 춘천", "priority": 10, "set_category": "공산"},
        {"rule_type": "keyword", "keyword": "철원콩나물", "region": "철원", "supplier": "철원콩나물", "priority": 20},
        {"rule_type": "category", "category": "청과", "supplier": "선진청과", "priority": 100},
        {"rule_type": "category", "category": "수산", "supplier": "수산", "priority": 100},
        {"rule_type": "category", "category": "축산", "supplier": "축산", "priority": 100},
        {"rule_type": "category", "category": "농산", "supplier": "농산", "priority": 100},
    ]

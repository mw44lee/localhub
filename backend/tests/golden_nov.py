"""골든 테스트: 10월 이력만 학습 → 11월 원본 업로드 → 1~4주차 공급처 발주서 생성 → 샘플 '업체별' 파일과 비교.

실행: (backend 폴더에서)  .venv\\Scripts\\python -m tests.golden_nov
임시 DB(data_test) 를 쓰므로 운영 DB 에는 영향 없음.
"""
from __future__ import annotations

import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
TEST_DATA = BACKEND.parent / "data_test"
os.environ.setdefault("DATA_DIR", str(TEST_DATA))
sys.path.insert(0, str(BACKEND))

from app.config import PROJECT_DIR  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.export.supplier_workbook import collect, generate  # noqa: E402
from app.mapping.learn import collect_observations, regional, save_history, supplier_from_filename  # noqa: E402
from app.masters.schools import resolve_school  # noqa: E402
from app.models import OrderLine, Supplier  # noqa: E402
from app.parsers.normalize import name_key  # noqa: E402
from app.parsers.order_parser import parse_file  # noqa: E402
from app.seed import seed_all  # noqa: E402
from app.services import get_or_create_month, ingest_file  # noqa: E402

NOV = PROJECT_DIR / "11월 발주서"
# 11월 학교별 월간 원본(교육청 양식). 같은 주문이 B양식으로도 있는 화천고는 A양식(이거로 구분)을 쓴다.
NOV_INPUTS = [
    "철원/동송초/동송초등학교_발주서_20261021164833.xlsx",
    "철원/동송초/동송초 11월 두부 발주서 0.xlsx",
    "철원/철원고/철원고등학교_발주서_20261022100031.xlsx",
    "철원/신철원고/신철원고 11월 발주서 이걸로 구분.xlsx",
    "화천/다목초/다목초등학교_발주서_20261022102544.xlsx",
    "화천/광덕초/광덕초등학교_발주서_20261028102824.xlsx",
    "화천/사내고/사내고_11월_농수산_이거로 구분.xlsx",
    "화천/실내초/실내초_11월_이거로 구분.xlsx",
    "화천/화천고/11월 공산 화천고 이거로 구분.xlsx",
    "화천/화천고/11월 부식 화천고 이거로 구분.xlsx",
    "축산 발주서 주문완/광덕초 11월 축산 발주서.xlsx",
    "축산 발주서 주문완/사내고_11월_축산 발주서.xlsx",
    "축산 발주서 주문완/정보산업고 11월 축산 발주서.xlsx",
    "축산 발주서 주문완/화천고 11월 축산 발주서.xlsx",
    # 현품설명서(식품공통코드·단가)
    "철원/동송초/동송초등학교_현품설명서_20261021164831.xlsx",
    "철원/철원고/철원고등학교_현품설명서_20261022100032.xlsx",
    "철원/신철원고/신철원고등학교_현품설명서_20261022100058.xlsx",
    "화천/다목초/다목초등학교_현품설명서_20261022102543.xlsx",
    "화천/광덕초 축산/광덕초등학교_현품설명서_20261022102555.xlsx",
    "화천/화천고/화천고등학교_현품설명서_20261026095815.xlsx",
]


def expected_week(db, week_dir: Path) -> dict[str, Counter]:
    """샘플 업체별 파일 → {공급처: Counter((학교, 품목명키, 날짜) → 수량)}"""
    out: dict[str, Counter] = defaultdict(Counter)
    for p in sorted(week_dir.glob("*.xlsx")):
        if "zNex" in p.name or "수정됨" in p.name:
            continue
        base, freg = supplier_from_filename(p.stem)
        if not base:
            continue
        pf = parse_file(p)
        for ln in pf.lines:
            s = resolve_school(db, ln.school or pf.school)
            if not s:
                continue
            sup = regional(base, freg or s.region)
            for d, q in ln.qty_by_date.items():
                out[sup][(s.name, name_key(ln.name), d)] += q
    return out


def actual_week(db, month, week_no: int) -> dict[str, Counter]:
    out: dict[str, Counter] = defaultdict(Counter)
    for s in db.query(Supplier).all():
        data = collect(db, month, s, week_no)
        for b in data.blocks:
            for ln in b.lines:
                for d, q in ln.qty.items():
                    out[s.name][(b.school, name_key(ln.name), d)] += q
    return out


def main() -> None:
    print("1) 기준정보 + 10월 이력 학습")
    from app.db import Base, engine
    from app import models  # noqa: F401
    Base.metadata.drop_all(engine)
    seed_all(learn=False)
    db = SessionLocal()
    obs = collect_observations(db, [PROJECT_DIR / "10월 발주서"])
    print("   ", save_history(db, obs))

    print("2) 11월 원본 업로드")
    month = get_or_create_month(db, "2026-11")
    for rel in NOV_INPUTS:
        sf = ingest_file(db, month, NOV / rel, Path(rel).name)
        w = f" 경고 {len(sf.warnings)}" if sf.warnings else ""
        print(f"    {sf.kind:8} {sf.fmt} {(sf.school_text or '-')[:10]:10} {sf.line_count:4}행{w}  {Path(rel).name}")

    lines = db.query(OrderLine).filter_by(month_id=month.id).all()
    src = Counter(ln.map_source or "unmapped" for ln in lines)
    print(f"3) 매핑 결과: 전체 {len(lines)}행  {dict(src)}  자동매핑률 {100 * (len(lines) - src['unmapped']) / len(lines):.1f}%")

    print("4) 주차별 비교 (샘플 업체별 파일 vs 시스템 생성)")
    weekdirs = {1: NOV / "1주차 업체별", 2: NOV / "2주차 업체별", 3: NOV / "3주차 업체별", 4: NOV / "4주차 업체별"}
    tot_match = tot_exp = tot_act = 0
    for wk, d in weekdirs.items():
        exp = expected_week(db, d)
        act = actual_week(db, month, wk)
        # 공급처 무관 비교: 학교·품목·날짜 단위로 수량이 맞는지 / 공급처까지 맞는지
        exp_all = {k: v for c in exp.values() for k, v in c.items()}
        act_sup = {k: s for s, c in act.items() for k in c}
        exp_sup = {k: s for s, c in exp.items() for k in c}
        found = sum(1 for k in exp_all if k in act_sup)
        same_sup = sum(1 for k in exp_all if act_sup.get(k) == exp_sup[k])
        tot_exp += len(exp_all)
        tot_match += same_sup
        tot_act += found
        print(f"   {wk}주차: 샘플 {len(exp_all)}건 중 시스템에 있음 {found}건, 공급처까지 일치 {same_sup}건")
        conf = Counter((exp_sup[k], act_sup[k]) for k in exp_all if k in act_sup and act_sup[k] != exp_sup[k])
        for (e, a), n in conf.most_common(6):
            print(f"        샘플 {e:8} → 시스템 {a:8}: {n}건")
    print(f"   합계: 샘플 {tot_exp}건 / 수량 존재 {tot_act} ({100 * tot_act / tot_exp:.1f}%) / 공급처 일치 {tot_match} ({100 * tot_match / tot_exp:.1f}%)")

    print("5) 엑셀 생성 (3주차 + 월간)")
    made = generate(db, month, 3) + generate(db, month, 0)
    for so in made:
        print(f"    {Path(so.file_path).name}  학교 {so.school_count}  품목 {so.line_count}")
    db.close()


if __name__ == "__main__":
    main()

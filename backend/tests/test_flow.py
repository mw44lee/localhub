"""파서 단위 테스트 + API 전체 흐름 테스트 (임시 DB 사용).

실행: .venv\\Scripts\\python -m pytest -q tests/test_flow.py
"""
import os
import tempfile
from datetime import date
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="localhub_test_")
os.environ["DATA_DIR"] = _TMP
os.environ["SMTP_USER"] = ""
os.environ["SMTP_PASSWORD"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from app.config import PROJECT_DIR  # noqa: E402
from app.export.weeks import weeks_of_month  # noqa: E402
from app.main import app  # noqa: E402
from app.parsers.normalize import parse_mmdd, to_qty  # noqa: E402
from app.parsers.order_parser import parse_file  # noqa: E402

NOV = PROJECT_DIR / "11월 발주서"
DONGSONG = NOV / "철원/동송초/동송초등학교_발주서_20261021164833.xlsx"
DONGSONG_H = NOV / "철원/동송초/동송초등학교_현품설명서_20261021164831.xlsx"
HWACHEON_B = NOV / "화천/화천고/발주서/화천중고 11월 발주서(공산품).xlsx"


def test_normalize():
    assert parse_mmdd("11.199999999999999") == (11, 20)
    assert parse_mmdd(11.02) == (11, 2)
    assert parse_mmdd(10.1) == (10, 10)
    assert parse_mmdd("10.10") == (10, 10)
    assert to_qty(0.29999999999999999) == 0.3
    assert to_qty("") == 0


def test_weeks():
    w = weeks_of_month("2026-10")
    assert (w[0].start, w[0].end) == (date(2026, 10, 1), date(2026, 10, 3))
    assert w[1].start == date(2026, 10, 4) and len(w) == 5
    n = weeks_of_month("2026-11")
    assert (n[0].start, n[0].end) == (date(2026, 11, 1), date(2026, 11, 7))


def test_parse_standard_and_custom():
    pf = parse_file(DONGSONG)
    assert pf.kind == "order" and pf.fmt == "A" and pf.school == "동송초등학교"
    assert pf.period_start == date(2026, 11, 2) and len(pf.lines) > 150
    assert not pf.warnings  # 원본은 날짜별 합계 = 총량
    b = parse_file(HWACHEON_B)
    assert b.fmt == "B" and b.school == "화천고등학교" and b.meal == "중식"
    assert all(d.month == 11 for d in b.dates)
    h = parse_file(DONGSONG_H)
    assert h.kind == "hyunpum" and h.lines[0].food_code.isdigit()


def test_api_flow():
    with TestClient(app) as c:
        assert c.post("/api/months", json={"ym": "2026-11"}).status_code == 200
        files = [("files", (p.name, p.read_bytes(), "application/octet-stream")) for p in (DONGSONG, DONGSONG_H)]
        r = c.post("/api/months/2026-11/files", files=files)
        assert r.status_code == 200, r.text
        res = r.json()
        assert res[0]["kind"] == "order" and res[1]["kind"] == "hyunpum"
        # 같은 파일 다시 올리면 중복 없이 기존 것
        r2 = c.post("/api/months/2026-11/files", files=[("files", (DONGSONG.name, DONGSONG.read_bytes(), "x"))])
        assert r2.json()[0]["id"] == res[0]["id"]

        d = c.get("/api/months/2026-11/dashboard").json()
        assert d["totals"]["files"] == 1 and d["totals"]["lines"] > 150

        # 승인 전에는 생성 불가
        assert c.post("/api/months/2026-11/generate", json={"week_no": 3}).status_code == 409
        assert c.post("/api/months/2026-11/approvals", json={"stage": "parse"}).status_code == 200
        # 미매핑이 있으면 매핑 승인 불가 → 모두 지정
        un = c.get("/api/months/2026-11/lines", params={"status": "unmapped"}).json()
        sups = {s["name"]: s["id"] for s in c.get("/api/suppliers").json()}
        if un:
            assert c.post("/api/months/2026-11/approvals", json={"stage": "mapping"}).status_code == 409
            # 매핑 테이블이 비어 있으면 모두 미매핑 → 추천 공급처(규칙)대로 지정, 추천이 없으면 쿠팡/택배
            by_sug: dict = {}
            for x in un:
                by_sug.setdefault(x["suggest_id"] or sups["쿠팡/택배"], []).append(x["id"])
            assert any(k != sups["쿠팡/택배"] for k in by_sug), "규칙 추천이 하나도 없음"
            for sid, ids in by_sug.items():
                r = c.patch("/api/lines", json={"ids": ids, "supplier_id": sid, "apply_same": False})
                assert r.status_code == 200
            # 지정한 내용은 매핑 테이블에 담당자 지정으로 남는다
            t = c.get("/api/mapping-table", params={"q": un[0]["name"]}).json()
            assert any(row["source"] == "manual" for row in t["rows"])
            # 매핑 테이블 엑셀 내려받기
            xl = c.get("/api/mapping-table/export").content
            assert xl[:2] == b"PK"
            # 그대로 다시 올리면 바뀌는 것이 없어야 한다
            r = c.post("/api/mapping-table/import", params={"apply": "false"}, files={"file": ("t.xlsx", xl)})
            assert r.status_code == 200 and r.json()["changes"] == []
        assert c.post("/api/months/2026-11/approvals", json={"stage": "mapping"}).status_code == 200
        # 승인 후 수정 불가
        any_line = c.get("/api/months/2026-11/lines").json()[0]
        assert c.patch("/api/lines", json={"ids": [any_line["id"]], "supplier_id": sups["농산"]}).status_code == 409

        made = c.post("/api/months/2026-11/generate", json={"week_no": 3}).json()
        assert made and all(m["school_count"] == 1 for m in made)
        dl = c.get(f"/api/orders/{made[0]['id']}/download")
        assert dl.status_code == 200 and dl.content[:2] == b"PK"
        assert c.get("/api/months/2026-11/orders.zip", params={"week_no": 3}).status_code == 200

        # 발송: 승인 전 차단 → 승인 후에도 메일 설정이 없으면 차단(실제 발송 없음)
        ext = [m for m in made if m["supplier_type"] == "external"]
        r = c.post("/api/months/2026-11/send", json={"order_ids": [ext[0]["id"]]}).json()
        assert r[0]["status"] == "blocked" and "승인" in r[0]["error"]
        assert c.post("/api/months/2026-11/approvals", json={"stage": "send", "week_no": 3}).status_code == 200
        r = c.post("/api/months/2026-11/send", json={"order_ids": [ext[0]["id"]]}).json()
        assert r[0]["status"] == "blocked" and "SMTP" in r[0]["error"]
        internal = [m for m in made if m["supplier_type"] == "internal"]
        if internal:
            r = c.post("/api/months/2026-11/send", json={"order_ids": [internal[0]["id"]]}).json()
            assert r[0]["status"] == "blocked"


def test_supplier_import_preview(tmp_path: Path):
    from app.masters.suppliers_io import INITIAL_ROWS, write_supplier_workbook

    rows = [list(r) for r in INITIAL_ROWS]
    rows[4][4] = "nongsan@example.com"
    p = write_supplier_workbook(tmp_path / "s.xlsx", rows)
    with TestClient(app) as c:
        r = c.post("/api/suppliers/import", files={"file": ("s.xlsx", p.read_bytes(), "x")}).json()
        assert r["applied"] is False
        assert any(ch["name"] == "농산" and "emails" in ch["fields"] for ch in r["changes"])


def test_cancellations():
    from datetime import date
    from app.parsers.cancel import apply_cancellations
    from app.parsers.order_parser import ParsedFile, ParsedLine
    d1, d2 = date(2026, 11, 23), date(2026, 11, 26)
    pf = ParsedFile(filename="t.xlsx", kind="order")
    pf.lines = [
        ParsedLine(row=6, line_no=1, name="양파", total_qty=4, qty_by_date={d1: 2, d2: 2}, extra=["농산", "취소"]),
        ParsedLine(row=7, line_no=2, name="두부", total_qty=4, qty_by_date={d1: 2, d2: 2}, extra=["공산", "11.26 취소"]),
        ParsedLine(row=8, line_no=3, name="우유", total_qty=4, qty_by_date={d1: 2, d2: 2}, extra=["공산", "23일 취소"]),
        ParsedLine(row=9, line_no=4, name="요구르트", total_qty=4, qty_by_date={d1: 2, d2: 2}, extra=["전량취소 서울푸드 수령"]),
        ParsedLine(row=10, line_no=5, name="빵", total_qty=4, qty_by_date={d1: 2, d2: 2}, extra=["조식취소"]),
        ParsedLine(row=11, line_no=6, name="감자", total_qty=4, qty_by_date={d1: 2, d2: 2}, extra=["농산"]),
    ]
    w = apply_cancellations(pf)
    names = {ln.name: ln for ln in pf.lines}
    assert set(names) == {"두부", "우유", "빵", "감자"}
    assert list(names["두부"].qty_by_date) == [d1] and names["두부"].total_qty == 2
    assert list(names["우유"].qty_by_date) == [d2]
    assert sum("확인 필요" in x for x in w) == 1 and sum("취소 제외" in x for x in w) == 4


def _new_supplier(**k):
    return {"name": "테스트", "categories": ["청과"], "region": "전체", "contact": "", "emails": "", "cc": "",
            "order_unit": "weekly", "type": "external", "note": "", **k}


def test_category_stock_and_supplier_crud():
    """품목구분 → 공급처 자동 지정, 재고 사용, 공급처 추가·삭제·되살리기"""
    with TestClient(app) as c:
        files = [("files", (DONGSONG.name, DONGSONG.read_bytes(), "x"))]
        assert c.post("/api/months/2026-12/files", files=files).status_code == 200
        sups = {s["name"]: s["id"] for s in c.get("/api/suppliers").json()}
        lines = lambda: {x["id"]: x for x in c.get("/api/months/2026-12/lines").json()}  # noqa: E731
        patch = lambda i, **k: c.patch("/api/lines", json={"ids": [i], "apply_same": False, **k})  # noqa: E731
        lid = next(iter(lines()))

        # 공급처가 한 곳인 구분은 바로 지정, 여러 곳이면 비움, 구분에 맞는 공급처는 유지
        for cat, name in (("청과", "선진청과"), ("축산", "축산"), ("잡곡", "잡곡"), ("수산", "수산")):
            assert patch(lid, category=cat).status_code == 200
            assert lines()[lid]["supplier"] == name
        patch(lid, category="농산")
        assert lines()[lid]["supplier_id"] is None and lines()[lid]["map_status"] == "unmapped"
        patch(lid, supplier_id=sups["그린아이팜"])
        patch(lid, category="농산")
        assert lines()[lid]["supplier"] == "그린아이팜"

        # 마음을 바꾸면 마지막 선택만 남는다 (중간에 골랐던 청과·축산·잡곡·수산은 매핑 테이블에 남지 않음)
        x = lines()[lid]
        manual = [r["supplier"] for r in c.get("/api/mapping-table", params={"q": x["name"], "limit": 999}).json()["rows"]
                  if r["attributes"] == x["attributes"] and r["school"] == x["school"] and r["source"] == "manual"]
        assert manual == ["그린아이팜"]

        # 재고: 켠 품목만 고를 수 있고, 테이블의 공급처는 그대로. 끄면 재고 지정이 풀린다
        assert patch(lid, supplier_id=sups["재고"]).status_code == 400
        patch(lid, stock_ok=True)
        assert patch(lid, supplier_id=sups["재고"]).status_code == 200
        ln = lines()[lid]
        assert ln["supplier"] == "재고"
        row = next(r for r in c.get("/api/mapping-table", params={"q": ln["name"], "limit": 999}).json()["rows"]
                   if r["attributes"] == ln["attributes"] and r["supplier"] == "그린아이팜")
        assert row["stock_ok"] is True
        assert c.patch(f"/api/mapping-table/{row['id']}", json={"supplier_id": sups["재고"]}).status_code == 400
        # 엑셀로 내려받아 그대로 올리면 바뀌는 것이 없다 (재고사용 칸 포함)
        xl = c.get("/api/mapping-table/export").content
        assert c.post("/api/mapping-table/import", files={"file": ("t.xlsx", xl)}).json()["changes"] == []
        patch(lid, stock_ok=False)
        assert lines()[lid]["supplier"] == "그린아이팜"   # 매핑 테이블의 공급처로 돌아온다

        # 매핑 테이블 화면에서도 같은 규칙
        r = c.patch(f"/api/mapping-table/{row['id']}", json={"category": "청과"}).json()
        assert r["supplier"] == "선진청과" and r["category"] == "청과"

        # 공급처 추가: 입력 검사
        assert c.post("/api/suppliers", json=_new_supplier(name=" ")).status_code == 400
        assert c.post("/api/suppliers", json=_new_supplier(categories=[])).status_code == 400
        assert c.post("/api/suppliers", json=_new_supplier(emails="abc")).status_code == 400
        assert c.post("/api/suppliers", json=_new_supplier(name="농산")).status_code == 409
        new = c.post("/api/suppliers", json=_new_supplier(name="새청과")).json()
        # 이제 청과가 두 곳이므로 자동 지정하지 않는다
        patch(lid, category="청과")
        assert lines()[lid]["supplier"] == "선진청과"     # 이미 맞는 공급처면 그대로 둔다
        patch(lid, category="농산")
        patch(lid, category="청과")
        assert lines()[lid]["supplier_id"] is None
        # 쓴 적 없는 공급처는 완전히 삭제
        assert c.delete(f"/api/suppliers/{new['id']}").json()["deleted"] is True
        # 쓴 공급처는 목록에서만 빠지고, 진행 중인 달의 품목은 다시 고르게 된다. 되살리기 가능
        new = c.post("/api/suppliers", json=_new_supplier(name="새청과")).json()
        patch(lid, supplier_id=new["id"])
        assert c.delete(f"/api/suppliers/{new['id']}").json()["deleted"] is False
        assert lines()[lid]["supplier_id"] != new["id"]
        assert patch(lid, supplier_id=new["id"]).status_code == 400
        assert c.post("/api/suppliers", json=_new_supplier(name="새청과")).status_code == 409
        assert c.post(f"/api/suppliers/{new['id']}/restore").json()["active"] is True
        c.delete(f"/api/suppliers/{new['id']}")
        assert c.delete(f"/api/suppliers/{sups['재고']}").status_code == 400
        # 수정: 이메일만 바꿔도 '공산(풀무원)' 표기는 유지
        pm = next(s for s in c.get("/api/suppliers").json() if s["name"] == "풀무원 철원")
        body = _new_supplier(name="풀무원 철원", categories=["공산"], region="철원", emails="a@example.com")
        assert c.put(f"/api/suppliers/{pm['id']}", json=body).json()["category"] == pm["category"]
    # 프로그램을 다시 켜도 화면에서 고친 내용이 유지된다
    with TestClient(app) as c:
        now = {s["name"]: s for s in c.get("/api/suppliers").json()}
        assert now["풀무원 철원"]["emails"] == "a@example.com" and now["새청과"]["active"] is False

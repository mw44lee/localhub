import { useEffect, useMemo, useState } from "react";
import { api, type Line, type School, type Supplier } from "../api";
import { useMonth } from "../App";
import { CategoryPick, STOCK, SupplierPick, suppliersFor } from "../components/SupplierPick";
import { Badge, Button, Card, Empty, Input, Select, Table, fmtQty, useToast } from "../components/ui";
import { StageBar } from "./Upload";

const SOURCE: Record<string, string> = {
  table: "테이블(같은 학교)",
  table_region: "테이블(같은 지역)",
  table_name: "테이블(품목명·학교)",
  table_name_region: "테이블(품목명·지역)",
  table_check: "테이블 · 확인 필요",
  manual: "담당자 지정",
  "": "입력 필요",
  unmapped: "입력 필요",
};

export default function MappingPage() {
  const { ym, tick, refresh } = useMonth();
  const toast = useToast();
  const [lines, setLines] = useState<Line[]>([]);
  const [sups, setSups] = useState<Supplier[]>([]);
  const [schools, setSchools] = useState<School[]>([]);
  const [f, setF] = useState({ status: "unmapped", school_id: 0, supplier_id: 0, q: "" });
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [target, setTarget] = useState<number>(0);
  const [loading, setLoading] = useState(false);

  const load = async () => {
    setLoading(true);
    const p: Record<string, string | number> = {};
    if (f.status) p.status = f.status;
    if (f.school_id) p.school_id = f.school_id;
    if (f.supplier_id) p.supplier_id = f.supplier_id;
    if (f.q) p.q = f.q;
    setLines(await api.lines(ym, p));
    setSel(new Set());
    setLoading(false);
  };
  useEffect(() => {
    api.suppliers().then(setSups);
    api.schools().then(setSchools);
  }, []);
  useEffect(() => {
    load();
  }, [ym, tick, f.status, f.school_id, f.supplier_id]);

  const assign = async (ids: number[], supplier_id: number) => {
    if (!ids.length || !supplier_id) return;
    try {
      const r = await api.patchLines({ ids, supplier_id, remember: true, apply_same: true });
      const once = sups.find((s) => s.id === supplier_id)?.name === STOCK;
      toast(once ? `${r.updated}행을 재고로 지정했습니다 (이번 달만 적용, 다음 달에 다시 정합니다)`
                 : `${r.updated}행을 지정했습니다 (같은 지역의 같은 품목 포함, 다음 달부터 자동 적용)`, "ok");
      refresh();
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };
  // 품목구분을 고르면 서버가 공급처를 정한다: 한 곳뿐이면 바로 지정, 구분과 안 맞으면 비움
  const setCategory = async (l: Line, category: string) => {
    try {
      const r = await api.patchLines({ ids: [l.id], category, apply_same: true, remember: true });
      const n = r.lines.find((x) => x.id === l.id);
      toast(n?.supplier_id ? `${l.name}: ${category || "구분 없음"} → ${n.supplier}` : `${l.name}: ${category || "구분 없음"} — 이제 공급처를 골라 주세요`, "ok");
      refresh();
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };
  const setStock = async (l: Line, stock_ok: boolean) => {
    try {
      await api.patchLines({ ids: [l.id], stock_ok, apply_same: false });
      toast(stock_ok ? `${l.name}: 이제 공급처 칸에서 '재고'도 고를 수 있습니다` : `${l.name}: 재고 사용을 껐습니다`, "ok");
      refresh();
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };
  const remap = async () => {
    try {
      const r = await api.remap(ym);
      toast(`다시 매핑: ${Object.entries(r).map(([k, v]) => `${SOURCE[k] ?? k} ${v}`).join(", ")}`, "ok");
      refresh();
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };
  // 추천(규칙·비슷한 품목)이 있는 미매핑 행을 추천대로 한꺼번에 지정
  const applySuggestions = async () => {
    const pick = lines.filter((l) => !l.supplier_id && l.suggest_id && (sel.size === 0 || sel.has(l.id)));
    const groups = new Map<number, number[]>();
    pick.forEach((l) => groups.set(l.suggest_id!, [...(groups.get(l.suggest_id!) ?? []), l.id]));
    try {
      for (const [sid, ids] of groups) await api.patchLines({ ids, supplier_id: sid, remember: true, apply_same: false });
      toast(`${pick.length}행을 추천대로 지정했습니다 (매핑 테이블에 저장)`, "ok");
      refresh();
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };
  // 여러 줄을 한꺼번에 지정할 때: 고른 줄 모두에 맞는 공급처만 (모두 '재고 사용'이면 재고도)
  const bulk = useMemo(() => {
    const picked = lines.filter((l) => sel.has(l.id));
    const ok = sups.filter((s) => picked.every((l) => suppliersFor([s], l.category).length));
    const stock = sups.find((s) => s.name === STOCK);
    return picked.length && stock && picked.every((l) => l.stock_ok) ? [...ok, stock] : ok.filter((s) => s.active && s.name !== STOCK);
  }, [lines, sel, sups]);
  const supName = (id: number | null) => sups.find((s) => s.id === id)?.name ?? "";
  const nSuggest = lines.filter((l) => !l.supplier_id && l.suggest_id && (sel.size === 0 || sel.has(l.id))).length;
  const allSel = lines.length > 0 && sel.size === lines.length;
  const totals = useMemo(() => ({ n: lines.length, un: lines.filter((l) => !l.supplier_id).length }), [lines]);

  return (
    <div className="flex flex-col gap-4">
      <StageBar stage="mapping" label="② 매핑 검토" />
      <Card
        title="공급처 매핑"
        actions={<Button onClick={remap}>매핑 테이블로 다시 매핑</Button>}
      >
        <div className="mb-3 rounded-md bg-surface-2 px-3 py-2 text-[12.5px] text-ink-2">
          공급처는 <a className="underline" href="#/table">매핑 테이블</a>(10·11월 발주서와 결과물로 만든 품목·학교별 공급처 표)에 있는 품목만 자동으로 정해집니다.
          테이블에 없는 품목은 <b>입력 필요</b>로 남으니 공급처를 골라 주세요. 고른 내용은 매핑 테이블에 저장되어 다음 달부터 자동으로 들어갑니다.
          <b> 품목구분</b>을 고르면 그 구분의 공급처만 나오고, 한 곳뿐이면 바로 정해집니다. <b>재고 사용</b>을 체크한 품목은 이번 달에 재고로도 정할 수 있습니다.
        </div>
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <Select value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
            <option value="unmapped">미매핑만</option>
            <option value="auto">자동 매핑</option>
            <option value="confirmed">담당자 확정</option>
            <option value="">전체</option>
          </Select>
          <Select value={f.school_id} onChange={(e) => setF({ ...f, school_id: Number(e.target.value) })}>
            <option value={0}>전체 학교</option>
            {schools.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </Select>
          <Select value={f.supplier_id} onChange={(e) => setF({ ...f, supplier_id: Number(e.target.value) })}>
            <option value={0}>전체 공급처</option>
            {sups.filter((s) => s.active).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </Select>
          <Input placeholder="품목명·속성 검색" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} onKeyDown={(e) => e.key === "Enter" && load()} />
          <Button onClick={load}>검색</Button>
          <span className="ml-auto text-[12px] text-ink-2">{loading ? "불러오는 중…" : `${totals.n}행 · 미매핑 ${totals.un}`}</span>
        </div>

        <div className="mb-3 flex items-center gap-2 rounded-md bg-surface-2 px-3 py-2">
          <span className="text-[13px]">선택한 <b>{sel.size}</b>행을</span>
          <Select value={bulk.some((s) => s.id === target) ? target : 0} onChange={(e) => setTarget(Number(e.target.value))}>
            <option value={0}>{sel.size && !bulk.length ? "구분이 다른 품목이 섞여 있습니다" : "— 공급처 선택 —"}</option>
            {bulk.map((s) => <option key={s.id} value={s.id}>{s.name}{s.type === "internal" ? " (내부)" : ""}</option>)}
          </Select>
          <Button kind="primary" disabled={!sel.size || !bulk.some((s) => s.id === target)} onClick={() => assign([...sel], target)}>으로 지정</Button>
          <Button className="ml-auto" disabled={!nSuggest} onClick={applySuggestions}>
            {sel.size ? "선택한 행 " : ""}추천대로 지정 ({nSuggest})
          </Button>
        </div>

        {!lines.length ? (
          <Empty>{f.status === "unmapped" ? "미매핑 품목이 없습니다. 위의 '검토 완료 · 승인'으로 다음 단계로 넘어가세요." : "조건에 맞는 품목이 없습니다."}</Empty>
        ) : (
          <div className="max-h-[64vh] overflow-auto">
            <Table head={[<input type="checkbox" checked={allSel} onChange={() => setSel(allSel ? new Set() : new Set(lines.map((l) => l.id)))} />, "학교", "식품명", "규격", "속성정보", "총량", "품목구분", "공급처", "근거 / 추천"]}>
              {lines.map((l) => (
                <tr key={l.id} className={sel.has(l.id) ? "bg-brand-soft" : ""}>
                  <td><input type="checkbox" checked={sel.has(l.id)} onChange={() => { const s = new Set(sel); s.has(l.id) ? s.delete(l.id) : s.add(l.id); setSel(s); }} /></td>
                  <td className="whitespace-nowrap">{l.school.replace("등학교", "")}</td>
                  <td className="whitespace-nowrap font-medium">{l.name}</td>
                  <td className="whitespace-nowrap">{l.spec}</td>
                  <td className="min-w-56 text-[12px] text-ink-2">{l.attributes}</td>
                  <td className="num">{fmtQty(l.total_qty)}</td>
                  <td>
                    <CategoryPick category={l.category} stockOk={l.stock_ok} onCategory={(c) => setCategory(l, c)} onStock={(on) => setStock(l, on)} />
                  </td>
                  <td>
                    <SupplierPick mode="line" sups={sups} category={l.category} value={l.supplier_id} valueName={l.supplier} stockOk={l.stock_ok} onPick={(id) => assign([l.id], id)} />
                  </td>
                  <td>
                    <Badge tone={l.map_status === "confirmed" ? "ok" : l.map_source === "table_check" ? "warn" : l.supplier_id ? "info" : "bad"}>{l.supplier_id ? SOURCE[l.map_source] ?? l.map_source : "입력 필요"}</Badge>
                    {!l.supplier_id && l.suggest_id ? (
                      <button className="ml-1 whitespace-nowrap text-[12px] text-brand underline" onClick={() => assign([l.id], l.suggest_id!)}>
                        추천: {supName(l.suggest_id)}
                      </button>
                    ) : null}
                  </td>
                </tr>
              ))}
            </Table>
          </div>
        )}
      </Card>
    </div>
  );
}

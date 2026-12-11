import { useEffect, useMemo, useState } from "react";
import { api, type Line, type School, type Supplier } from "../api";
import { useMonth } from "../App";
import { Badge, Button, Card, Empty, Input, Select, Table, fmtQty, useToast } from "../components/ui";
import { StageBar } from "./Upload";

const SOURCE: Record<string, string> = {
  history: "이력(같은 학교)",
  history_region: "이력(같은 지역)",
  history_name: "이력(품목명)",
  keyword: "키워드 규칙",
  category: "분류 규칙",
  manual: "담당자 지정",
  "": "미매핑",
};
const CATS = ["농산", "청과", "수산", "공산", "축산", "잡곡"];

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
    api.suppliers().then((s) => setSups(s.filter((x) => x.active)));
    api.schools().then(setSchools);
  }, []);
  useEffect(() => {
    load();
  }, [ym, tick, f.status, f.school_id, f.supplier_id]);

  const assign = async (ids: number[], supplier_id: number) => {
    if (!ids.length || !supplier_id) return;
    try {
      const r = await api.patchLines({ ids, supplier_id, remember: true, apply_same: true });
      toast(`${r.updated}행을 지정했습니다 (같은 지역의 같은 품목 포함, 다음 달부터 자동 적용)`, "ok");
      refresh();
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };
  const setCategory = async (id: number, category: string) => {
    try {
      await api.patchLines({ ids: [id], category, apply_same: false, remember: false });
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
  const allSel = lines.length > 0 && sel.size === lines.length;
  const totals = useMemo(() => ({ n: lines.length, un: lines.filter((l) => !l.supplier_id).length }), [lines]);

  return (
    <div className="flex flex-col gap-4">
      <StageBar stage="mapping" label="② 매핑 검토" />
      <Card
        title="공급처 매핑"
        actions={<Button onClick={remap}>규칙·이력으로 다시 매핑</Button>}
      >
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
            {sups.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </Select>
          <Input placeholder="품목명·속성 검색" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} onKeyDown={(e) => e.key === "Enter" && load()} />
          <Button onClick={load}>검색</Button>
          <span className="ml-auto text-[12px] text-ink-2">{loading ? "불러오는 중…" : `${totals.n}행 · 미매핑 ${totals.un}`}</span>
        </div>

        <div className="mb-3 flex items-center gap-2 rounded-md bg-surface-2 px-3 py-2">
          <span className="text-[13px]">선택한 <b>{sel.size}</b>행을</span>
          <Select value={target} onChange={(e) => setTarget(Number(e.target.value))}>
            <option value={0}>— 공급처 선택 —</option>
            {sups.map((s) => <option key={s.id} value={s.id}>{s.name}{s.type === "internal" ? " (내부 구매)" : ""}</option>)}
          </Select>
          <Button kind="primary" disabled={!sel.size || !target} onClick={() => assign([...sel], target)}>으로 지정</Button>
        </div>

        {!lines.length ? (
          <Empty>{f.status === "unmapped" ? "미매핑 품목이 없습니다. 위의 '검토 완료 · 승인'으로 다음 단계로 넘어가세요." : "조건에 맞는 품목이 없습니다."}</Empty>
        ) : (
          <div className="max-h-[64vh] overflow-auto">
            <Table head={[<input type="checkbox" checked={allSel} onChange={() => setSel(allSel ? new Set() : new Set(lines.map((l) => l.id)))} />, "학교", "식품명", "규격", "속성정보", "총량", "품목구분", "공급처", "근거"]}>
              {lines.map((l) => (
                <tr key={l.id} className={sel.has(l.id) ? "bg-brand-soft" : ""}>
                  <td><input type="checkbox" checked={sel.has(l.id)} onChange={() => { const s = new Set(sel); s.has(l.id) ? s.delete(l.id) : s.add(l.id); setSel(s); }} /></td>
                  <td className="whitespace-nowrap">{l.school.replace("등학교", "")}</td>
                  <td className="whitespace-nowrap font-medium">{l.name}</td>
                  <td className="whitespace-nowrap">{l.spec}</td>
                  <td className="min-w-72 text-[12px] text-ink-2">{l.attributes}</td>
                  <td className="num">{fmtQty(l.total_qty)}</td>
                  <td>
                    <Select value={l.category} onChange={(e) => setCategory(l.id, e.target.value)} className="w-20">
                      <option value="">-</option>
                      {CATS.map((c) => <option key={c}>{c}</option>)}
                    </Select>
                  </td>
                  <td>
                    <Select value={l.supplier_id ?? 0} onChange={(e) => assign([l.id], Number(e.target.value))} className={l.supplier_id ? "w-36" : "w-36 border-bad"}>
                      <option value={0}>— 미지정 —</option>
                      {sups.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                    </Select>
                  </td>
                  <td>
                    <Badge tone={l.map_status === "confirmed" ? "ok" : l.supplier_id ? "info" : "bad"}>{SOURCE[l.map_source] ?? l.map_source}</Badge>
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

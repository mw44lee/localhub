import { useEffect, useRef, useState } from "react";
import { api, download, type School, type Supplier, type TableChange, type TableRow } from "../api";
import { Badge, Button, Card, Empty, Input, Select, Table, useToast } from "../components/ui";

const CATS = ["농산", "청과", "수산", "공산", "축산", "잡곡"];

// 매핑 테이블: 품목·학교·지역 → 공급처. 여기에 있는 품목만 자동 매핑된다.
export default function MappingTablePage() {
  const toast = useToast();
  const [rows, setRows] = useState<TableRow[]>([]);
  const [sum, setSum] = useState({ total: 0, unresolved: 0, check: 0, matched: 0 });
  const [sups, setSups] = useState<Supplier[]>([]);
  const [schools, setSchools] = useState<School[]>([]);
  const [f, setF] = useState({ status: "unresolved", school_id: 0, supplier_id: 0, q: "" });
  const [pending, setPending] = useState<{ file: File; changes: TableChange[] } | null>(null);
  const fileIn = useRef<HTMLInputElement>(null);

  const load = async () => {
    const p: Record<string, string | number> = { limit: 500 };
    if (f.status) p.status = f.status;
    if (f.school_id) p.school_id = f.school_id;
    if (f.supplier_id) p.supplier_id = f.supplier_id;
    if (f.q) p.q = f.q;
    const r = await api.table(p);
    setRows(r.rows);
    setSum({ total: r.total, unresolved: r.unresolved, check: r.check, matched: r.matched });
  };
  useEffect(() => {
    // '재고'는 매달 담당자가 정하므로 매핑 테이블에는 넣지 않는다
    api.suppliers().then((s) => setSups(s.filter((x) => x.active && x.name !== "재고")));
    api.schools().then(setSchools);
  }, []);
  useEffect(() => {
    load();
  }, [f.status, f.school_id, f.supplier_id]);

  const patch = async (r: TableRow, body: { supplier_id?: number; category?: string }) => {
    try {
      await api.patchTable(r.id, body);
      toast(`${r.name} (${r.school.replace("등학교", "")}) 저장 — 진행 중인 달에도 바로 반영됩니다`, "ok");
      load();
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };
  const remove = async (r: TableRow) => {
    if (!confirm(`'${r.name}' (${r.school}) 줄을 매핑 테이블에서 지울까요?`)) return;
    await api.deleteTable(r.id);
    load();
  };
  const pick = async (file?: File) => {
    if (!file) return;
    try {
      const r = await api.importTable(file, false);
      setPending({ file, changes: r.changes });
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };
  const applyImport = async () => {
    if (!pending) return;
    try {
      const r = await api.importTable(pending.file, true);
      toast(`${r.changes.filter((c) => !c.error).length}건 반영, 진행 중인 달 ${r.remapped ?? 0}행 다시 매핑`, "ok");
      setPending(null);
      load();
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <Card
        title="매핑 테이블"
        actions={
          <>
            <Button onClick={() => download("/api/mapping-table/export?only_unresolved=true")}>미확정만 엑셀 받기</Button>
            <Button onClick={() => download("/api/mapping-table/export")}>전체 엑셀 받기</Button>
            <Button kind="primary" onClick={() => fileIn.current?.click()}>엑셀 올리기</Button>
            <input ref={fileIn} type="file" accept=".xlsx" hidden onChange={(e) => { pick(e.target.files?.[0]); e.target.value = ""; }} />
          </>
        }
      >
        <div className="mb-3 text-[13px] text-ink-2">
          10·11월 학교 발주서와 그 결과물(업체별 발주서)을 줄 단위로 맞춰 만든 <b>품목·학교·지역 → 공급처</b> 표입니다.
          발주서를 올리면 이 표에 있는 품목만 자동으로 공급처가 정해지고, 없는 품목은 입력을 요청합니다.
          <br />
          전체 <b>{sum.total.toLocaleString()}</b>줄 · 확정 <b>{(sum.total - sum.unresolved).toLocaleString()}</b> ·{" "}
          <span className="text-warn">미확정 <b>{sum.unresolved.toLocaleString()}</b></span> ·{" "}
          <span className="text-warn">확인 필요 <b>{sum.check.toLocaleString()}</b></span>
          <br />
          <b>미확정</b>: 결과물·메모에서 공급처를 찾지 못한 품목 — 공급처를 골라 주세요.{" "}
          <b>확인 필요</b>: 품목구분이 빠져 앞뒤 줄을 보고 추정한 품목 — 맞으면 [맞음], 틀리면 공급처를 고쳐 주세요.
          엑셀로 받아 한꺼번에 채워 올려도 됩니다.
        </div>

        {pending && (
          <div className="mb-3 rounded-md border border-line bg-surface-2 p-3">
            <div className="mb-2 text-[13px]">
              <b>{pending.file.name}</b> — 바뀌는 줄 {pending.changes.filter((c) => !c.error).length}건
              {pending.changes.some((c) => c.error) && <span className="text-bad"> · 오류 {pending.changes.filter((c) => c.error).length}건</span>}
            </div>
            <div className="max-h-60 overflow-auto">
              <Table head={["품목", "학교", "공급처", "품목구분"]}>
                {pending.changes.slice(0, 300).map((c) => (
                  <tr key={c.id}>
                    <td>{c.name}</td>
                    <td>{c.school}</td>
                    <td>{c.error ? <span className="text-bad">{c.error}</span> : <>{c.before || "(미확정)"} → <b>{c.after || "(미확정)"}</b></>}</td>
                    <td>{c.category && c.category[0] !== c.category[1] ? `${c.category[0] || "-"} → ${c.category[1]}` : ""}</td>
                  </tr>
                ))}
              </Table>
            </div>
            <div className="mt-2 flex gap-2">
              <Button kind="primary" disabled={!pending.changes.some((c) => !c.error)} onClick={applyImport}>반영</Button>
              <Button onClick={() => setPending(null)}>취소</Button>
            </div>
          </div>
        )}

        <div className="mb-3 flex flex-wrap items-center gap-2">
          <Select value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
            <option value="unresolved">미확정만</option>
            <option value="check">확인 필요만</option>
            <option value="resolved">확정만</option>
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
          <span className="ml-auto text-[12px] text-ink-2">{sum.matched.toLocaleString()}줄{sum.matched > rows.length ? ` 중 ${rows.length}줄 표시` : ""}</span>
        </div>

        {!rows.length ? (
          <Empty>{f.status === "unresolved" ? "미확정 품목이 없습니다." : f.status === "check" ? "확인할 품목이 없습니다." : "조건에 맞는 줄이 없습니다."}</Empty>
        ) : (
          <div className="max-h-[64vh] overflow-auto">
            <Table head={["지역", "학교", "품목명", "속성정보", "품목구분", "공급처", "출처", "횟수", ""]}>
              {rows.map((r) => (
                <tr key={r.id} className={r.supplier_id && r.source !== "inferred" ? "" : "bg-warn-soft"}>
                  <td>{r.region}</td>
                  <td className="whitespace-nowrap">{r.school.replace("등학교", "")}</td>
                  <td className="whitespace-nowrap font-medium">{r.name}</td>
                  <td className="min-w-72 text-[12px] text-ink-2">{r.attributes}</td>
                  <td>
                    <Select value={r.category} onChange={(e) => patch(r, { category: e.target.value })} className="w-20">
                      <option value="">-</option>
                      {CATS.map((c) => <option key={c}>{c}</option>)}
                    </Select>
                  </td>
                  <td>
                    <Select value={r.supplier_id ?? 0} onChange={(e) => patch(r, { supplier_id: Number(e.target.value) })} className={r.supplier_id ? "w-36" : "w-36 border-bad"}>
                      <option value={0}>— 미확정 —</option>
                      {sups.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                    </Select>
                  </td>
                  <td className="whitespace-nowrap">
                    <Badge tone={r.source === "manual" ? "ok" : r.source === "inferred" || !r.supplier_id ? "warn" : "info"}>{r.source_label}</Badge>
                    {r.source === "inferred" && r.supplier_id ? (
                      <Button kind="ghost" onClick={() => patch(r, { supplier_id: r.supplier_id! })}>맞음</Button>
                    ) : null}
                  </td>
                  <td className="num">{r.count}</td>
                  <td><Button kind="ghost" onClick={() => remove(r)}>삭제</Button></td>
                </tr>
              ))}
            </Table>
          </div>
        )}
      </Card>
    </div>
  );
}

import { useEffect, useRef, useState } from "react";
import { api, download, type Rule, type School, type Supplier } from "../api";
import { useMonth } from "../App";
import { Badge, Button, Card, Input, Select, Table, useToast } from "../components/ui";

type Changes = Awaited<ReturnType<typeof api.importSuppliers>>;
const FIELD: Record<string, string> = { category: "품목구분", region: "지역", contact: "담당자", emails: "이메일", cc: "참조", order_unit: "발주단위", type: "유형", note: "비고", active: "사용" };

export default function MastersPage() {
  const { refresh, tick } = useMonth();
  const toast = useToast();
  const [sups, setSups] = useState<Supplier[]>([]);
  const [schools, setSchools] = useState<School[]>([]);
  const [rules, setRules] = useState<Rule[]>([]);
  const [pending, setPending] = useState<{ file: File; res: Changes } | null>(null);
  const [nr, setNr] = useState({ rule_type: "keyword", keyword: "", category: "", region: "", supplier_id: 0 });
  const [ns, setNs] = useState({ name: "", region: "화천", aliases: "" });
  const fileIn = useRef<HTMLInputElement>(null);

  const load = () => {
    api.suppliers().then(setSups);
    api.schools().then(setSchools);
    api.rules().then(setRules);
  };
  useEffect(load, [tick]);

  const pick = async (file?: File) => {
    if (!file) return;
    try {
      setPending({ file, res: await api.importSuppliers(file, false) });
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };
  const applyImport = async () => {
    if (!pending) return;
    await api.importSuppliers(pending.file, true);
    toast("공급처 목록을 반영했습니다", "ok");
    setPending(null);
    refresh();
  };
  const addRule = async () => {
    try {
      await api.addRule({ ...nr, priority: nr.rule_type === "keyword" ? 30 : 100 });
      setNr({ ...nr, keyword: "", category: "" });
      refresh();
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };
  const addSchool = async () => {
    if (!ns.name) return;
    await api.saveSchool({ name: ns.name, region: ns.region, aliases: ns.aliases.split(",").map((s) => s.trim()).filter(Boolean) });
    setNs({ name: "", region: "화천", aliases: "" });
    refresh();
  };

  return (
    <div className="flex flex-col gap-4">
      <Card
        title="공급처"
        actions={
          <>
            <Button onClick={() => download("/api/suppliers/template")}>현재 목록 엑셀 받기</Button>
            <Button kind="primary" onClick={() => fileIn.current?.click()}>공급처 목록 엑셀 올리기</Button>
            <input ref={fileIn} type="file" accept=".xlsx" hidden onChange={(e) => { pick(e.target.files?.[0]); e.target.value = ""; }} />
          </>
        }
      >
        {pending && (
          <div className="mb-4 rounded-md border border-info bg-info-soft p-3">
            <div className="mb-2 font-semibold text-info">'{pending.file.name}' 반영 전 확인 — {pending.res.changes.length}건 변경</div>
            {pending.res.changes.length === 0 ? <div className="text-[13px]">바뀐 내용이 없습니다.</div> : (
              <ul className="mb-2 list-disc pl-5 text-[13px]">
                {pending.res.changes.map((c) => (
                  <li key={c.name}><b>{c.name}</b> {c.action}{" "}
                    {Object.entries(c.fields).map(([k, [a, b]]) => <span key={k} className="mr-2 text-ink-2">{FIELD[k] ?? k}: {String(a) || "(빈칸)"} → <b className="text-ink">{String(b) || "(빈칸)"}</b></span>)}
                  </li>
                ))}
              </ul>
            )}
            <div className="flex gap-2"><Button kind="primary" onClick={applyImport} disabled={!pending.res.changes.length}>반영</Button><Button onClick={() => setPending(null)}>취소</Button></div>
          </div>
        )}
        <Table head={["상호", "품목구분", "지역", "이메일", "참조", "발주단위", "유형", "비고"]}>
          {sups.map((s) => (
            <tr key={s.id} className={s.active ? "" : "text-ink-3 line-through"}>
              <td className="font-medium">{s.name}</td>
              <td>{s.category}</td>
              <td>{s.region}</td>
              <td className="text-[12px]">{s.emails || (s.type === "external" ? <Badge tone="warn">미등록</Badge> : "-")}</td>
              <td className="text-[12px]">{s.cc}</td>
              <td>{s.order_unit === "monthly" ? "월" : "주"}</td>
              <td>{s.type === "internal" ? <Badge tone="brand">내부</Badge> : <Badge>외부</Badge>}</td>
              <td className="text-[12px] text-ink-2">{s.note}</td>
            </tr>
          ))}
        </Table>
        <p className="mt-2 text-[12px] text-ink-3">이메일·지역 등은 엑셀 목록으로 관리합니다. '현재 목록 엑셀 받기'로 받은 파일을 고쳐서 다시 올리면 바뀐 내용을 보여준 뒤 반영합니다.</p>
      </Card>

      <Card title="자동 매핑 규칙">
        <p className="mb-2 text-[12px] text-ink-2">
          순서: ① 이력(담당자가 지정했던 품목) → ② 키워드 규칙(속성정보·품목명에 글자 포함) → ③ 품목명 이력 → ④ 분류 규칙(품목구분). 숫자가 작을수록 먼저 적용합니다.
        </p>
        <Table head={["순서", "종류", "조건", "지역", "공급처", ""]}>
          {rules.map((r) => (
            <tr key={r.id}>
              <td className="num">{r.priority}</td>
              <td>{r.rule_type === "keyword" ? "키워드" : "품목구분"}</td>
              <td className="font-medium">{r.rule_type === "keyword" ? `'${r.keyword}' 포함` : r.category}</td>
              <td>{r.region || "전체"}</td>
              <td>{r.supplier}</td>
              <td><Button kind="danger" onClick={async () => { await api.deleteRule(r.id); refresh(); }}>삭제</Button></td>
            </tr>
          ))}
        </Table>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Select value={nr.rule_type} onChange={(e) => setNr({ ...nr, rule_type: e.target.value })}>
            <option value="keyword">키워드 규칙</option>
            <option value="category">품목구분 규칙</option>
          </Select>
          {nr.rule_type === "keyword"
            ? <Input placeholder="예: 청정원" value={nr.keyword} onChange={(e) => setNr({ ...nr, keyword: e.target.value })} />
            : <Select value={nr.category} onChange={(e) => setNr({ ...nr, category: e.target.value })}><option value="">품목구분</option>{["농산", "청과", "수산", "공산", "축산", "잡곡"].map((c) => <option key={c}>{c}</option>)}</Select>}
          <Select value={nr.region} onChange={(e) => setNr({ ...nr, region: e.target.value })}><option value="">전체 지역</option><option>철원</option><option>화천</option></Select>
          <Select value={nr.supplier_id} onChange={(e) => setNr({ ...nr, supplier_id: Number(e.target.value) })}><option value={0}>공급처</option>{sups.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</Select>
          <Button kind="primary" disabled={!nr.supplier_id || !(nr.keyword || nr.category)} onClick={addRule}>규칙 추가</Button>
        </div>
      </Card>

      <Card title="학교 (발주처)">
        <Table head={["지역", "학교", "파일에 나오는 다른 이름(별칭)"]}>
          {schools.map((s) => (
            <tr key={s.id}><td>{s.region}</td><td className="font-medium">{s.name}</td><td className="text-[12px] text-ink-2">{s.aliases.join(", ")}</td></tr>
          ))}
        </Table>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Input placeholder="학교 정식 이름" value={ns.name} onChange={(e) => setNs({ ...ns, name: e.target.value })} />
          <Select value={ns.region} onChange={(e) => setNs({ ...ns, region: e.target.value })}><option>화천</option><option>철원</option></Select>
          <Input placeholder="별칭(쉼표로 구분)" value={ns.aliases} onChange={(e) => setNs({ ...ns, aliases: e.target.value })} className="w-64" />
          <Button kind="primary" onClick={addSchool}>추가·수정</Button>
        </div>
      </Card>
    </div>
  );
}

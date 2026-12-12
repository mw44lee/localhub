// 기준정보의 공급처 표: 화면에서 바로 추가·수정·삭제·되살리기
import { useState } from "react";
import { api, type Supplier, type SupplierInput } from "../api";
import { CATS, STOCK, splitCats } from "./SupplierPick";
import { Badge, Button, Input, Select, Table, useToast } from "./ui";

const BLANK: SupplierInput = { name: "", categories: [], region: "전체", contact: "", emails: "", cc: "", order_unit: "weekly", type: "external", note: "" };

export function SupplierManager({ sups, onChanged }: { sups: Supplier[]; onChanged: () => void }) {
  const toast = useToast();
  const [form, setForm] = useState<{ id: number; v: SupplierInput } | null>(null);   // id 0 = 새 공급처
  const run = async (fn: () => Promise<string>) => {
    try {
      toast(await fn(), "ok");
      onChanged();
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };
  const save = () => run(async () => {
    const { id, v } = form!;
    await api.saveSupplier(id, v);
    setForm(null);
    return id ? `'${v.name}' 공급처를 고쳤습니다` : `'${v.name}' 공급처를 추가했습니다`;
  });
  const remove = async (s: Supplier) => {
    try {
      const u = await api.supplierUsage(s.id);
      const used = u.table + u.lines + u.orders > 0;
      const msg = [
        `'${s.name}' 공급처를 삭제할까요?`,
        u.table ? `• 매핑 테이블 ${u.table}줄은 공급처를 다시 골라야 합니다.` : "",
        u.open_lines ? `• 진행 중인 달의 품목 ${u.open_lines}줄도 공급처를 다시 골라야 합니다.` : "",
        used ? "• 지난 발주 기록은 그대로 남고, 아래 '삭제한 공급처'에서 되살릴 수 있습니다." : "• 쓴 적이 없어 완전히 지워집니다.",
      ].filter(Boolean).join("\n");
      if (!confirm(msg)) return;
    } catch (e) {
      toast((e as Error).message, "bad");
      return;
    }
    run(async () => {
      await api.deleteSupplier(s.id);
      return `'${s.name}' 공급처를 삭제했습니다`;
    });
  };
  const edit = (s: Supplier) => setForm({ id: s.id, v: {
    name: s.name, categories: splitCats(s.category), region: s.region, contact: s.contact, emails: s.emails, cc: s.cc,
    order_unit: s.order_unit, type: s.type, note: s.note,
  } });
  const set = (p: Partial<SupplierInput>) => setForm((f) => f && { ...f, v: { ...f.v, ...p } });
  const active = sups.filter((s) => s.active);
  const gone = sups.filter((s) => !s.active);

  return (
    <>
      {!form ? (
        <Button kind="primary" className="mb-3" onClick={() => setForm({ id: 0, v: BLANK })}>+ 공급처 추가</Button>
      ) : (
        <form className="mb-4 flex flex-col gap-3 rounded-md border border-line bg-surface-2 p-3" onSubmit={(e) => { e.preventDefault(); save(); }}>
          <div className="font-semibold">{form.id ? "공급처 고치기" : "새 공급처"}</div>
          <div className="flex flex-wrap items-center gap-3 text-[13px]">
            <Input autoFocus placeholder="상호 (꼭 입력)" value={form.v.name} disabled={form.v.name === STOCK && form.id > 0} onChange={(e) => set({ name: e.target.value })} />
            <span>품목구분</span>
            {CATS.map((c) => (
              <label key={c} className="flex items-center gap-1">
                <input type="checkbox" checked={form.v.categories.includes(c)}
                  onChange={(e) => set({ categories: e.target.checked ? [...form.v.categories, c] : form.v.categories.filter((x) => x !== c) })} />
                {c}
              </label>
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Input placeholder="이메일 (여러 개는 쉼표)" value={form.v.emails} onChange={(e) => set({ emails: e.target.value })} className="w-64" />
            <Input placeholder="참조 이메일" value={form.v.cc} onChange={(e) => set({ cc: e.target.value })} className="w-52" />
            <Input placeholder="담당자" value={form.v.contact} onChange={(e) => set({ contact: e.target.value })} className="w-28" />
            <Select aria-label="지역" value={form.v.region} onChange={(e) => set({ region: e.target.value })}>
              <option value="전체">전체 지역</option><option>철원</option><option>화천</option>
            </Select>
            <Select aria-label="발주단위" value={form.v.order_unit} onChange={(e) => set({ order_unit: e.target.value })}>
              <option value="weekly">주마다 발주</option><option value="monthly">한 달에 한 번</option>
            </Select>
            <Select aria-label="유형" value={form.v.type} onChange={(e) => set({ type: e.target.value })}>
              <option value="external">외부 (메일 발송)</option><option value="internal">내부 (엑셀만)</option>
            </Select>
            <Input placeholder="비고" value={form.v.note} onChange={(e) => set({ note: e.target.value })} className="w-64" />
          </div>
          <div className="flex gap-2">
            <Button kind="primary" type="submit" disabled={!form.v.name.trim() || !form.v.categories.length}>{form.id ? "저장" : "추가"}</Button>
            <Button type="button" onClick={() => setForm(null)}>취소</Button>
          </div>
        </form>
      )}

      <Table head={["상호", "품목구분", "지역", "이메일", "참조", "발주단위", "유형", "비고", ""]}>
        {active.map((s) => (
          <tr key={s.id}>
            <td className="whitespace-nowrap font-medium">{s.name}</td>
            <td>{s.category}</td>
            <td>{s.region}</td>
            <td className="text-[12px]">{s.emails || (s.type === "external" ? <Badge tone="warn">미등록</Badge> : "-")}</td>
            <td className="text-[12px]">{s.cc}</td>
            <td>{s.order_unit === "monthly" ? "월" : "주"}</td>
            <td>{s.type === "internal" ? <Badge tone="brand">내부</Badge> : <Badge>외부</Badge>}</td>
            <td className="text-[12px] text-ink-2">{s.note}</td>
            <td className="whitespace-nowrap">
              <Button kind="ghost" onClick={() => edit(s)}>수정</Button>
              {s.name !== STOCK && <Button kind="danger" onClick={() => remove(s)}>삭제</Button>}
            </td>
          </tr>
        ))}
      </Table>
      {gone.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-2 text-[13px] text-ink-2">
          <span>삭제한 공급처:</span>
          {gone.map((s) => (
            <span key={s.id} className="inline-flex items-center gap-1 rounded-md border border-line pl-2">
              {s.name}
              <Button kind="ghost" onClick={() => run(async () => { await api.restoreSupplier(s.id); return `'${s.name}' 공급처를 되살렸습니다`; })}>되살리기</Button>
            </span>
          ))}
        </div>
      )}
    </>
  );
}

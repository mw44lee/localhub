import { useEffect, useRef, useState } from "react";
import { api, type Gate, type Line, type School, type SourceFile } from "../api";
import { useMonth } from "../App";
import { Badge, Button, Card, Empty, Select, Table, fmtQty, fmtWon, useToast } from "../components/ui";

const KIND: Record<string, [string, "info" | "brand" | "muted" | "bad"]> = {
  order: ["발주서", "info"],
  hyunpum: ["현품설명서·단가", "brand"],
  other: ["발주서 아님", "muted"],
  unknown: ["알 수 없음", "bad"],
};

export function StageBar({ stage, label, onChange }: { stage: string; label: string; onChange?: () => void }) {
  const { ym, tick, refresh } = useMonth();
  const toast = useToast();
  const [g, setG] = useState<Gate | null>(null);
  useEffect(() => {
    api.dashboard(ym).then((d) => setG(d.stages[stage]));
  }, [ym, tick, stage]);
  if (!g) return null;
  const act = async (approve: boolean) => {
    try {
      await api.approve(ym, stage, approve);
      toast(approve ? `${label} 승인 완료` : `${label} 승인을 취소했습니다`, "ok");
      refresh();
      onChange?.();
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };
  return (
    <div className={`flex flex-wrap items-center gap-3 rounded-md border px-4 py-2.5 ${g.approved ? "border-ok bg-ok-soft" : "border-line bg-surface"}`}>
      <b>{label}</b>
      {g.approved ? <Badge tone="ok">승인됨 · 수정 잠김</Badge> : g.ok ? <Badge tone="info">자동 통과 조건 충족</Badge> : <Badge tone="warn">승인 대기</Badge>}
      <span className="text-[12px] text-ink-2">{g.mode === "auto" ? "자동 진행 모드" : "승인 후 진행 모드"}{g.reason && ` · ${g.reason}`}</span>
      <div className="ml-auto">
        {g.approved ? <Button kind="danger" onClick={() => act(false)}>승인 취소</Button> : <Button kind="primary" onClick={() => act(true)}>검토 완료 · 승인</Button>}
      </div>
    </div>
  );
}

export default function UploadPage() {
  const { ym, tick, refresh } = useMonth();
  const toast = useToast();
  const [files, setFiles] = useState<SourceFile[]>([]);
  const [schools, setSchools] = useState<School[]>([]);
  const [busy, setBusy] = useState(false);
  const [drag, setDrag] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  const [lines, setLines] = useState<Line[]>([]);
  const input = useRef<HTMLInputElement>(null);

  const load = () => api.files(ym).then(setFiles);
  useEffect(() => {
    load();
    api.schools().then(setSchools);
  }, [ym, tick]);

  const upload = async (list: File[]) => {
    if (!list.length) return;
    setBusy(true);
    try {
      const res = await api.upload(ym, list);
      const errs = res.filter((r) => r.error);
      toast(`${res.length - errs.length}개 처리 완료${errs.length ? `, ${errs.length}개 실패` : ""}`, errs.length ? "bad" : "ok");
      errs.forEach((e) => toast(`${e.filename}: ${e.error}`, "bad"));
      refresh();
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };
  const toggle = async (f: SourceFile) => {
    if (open === f.id) return setOpen(null);
    setOpen(f.id);
    setLines(await api.fileLines(f.id));
  };
  const setSchool = async (f: SourceFile, id: number) => {
    try {
      await api.setFileSchool(f.id, id);
      refresh();
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };
  const del = async (f: SourceFile) => {
    if (!confirm(`'${f.filename}' 파일과 품목을 이 월에서 삭제할까요?`)) return;
    try {
      await api.deleteFile(f.id);
      refresh();
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };
  const dates = Array.from(new Set(lines.flatMap((l) => Object.keys(l.qty)))).sort();

  return (
    <div className="flex flex-col gap-4">
      <StageBar stage="parse" label="① 파싱 검토" />
      <Card title={`${ym} 발주서 업로드`}>
        <div
          onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
          onDragLeave={() => setDrag(false)}
          onDrop={(e) => { e.preventDefault(); setDrag(false); upload(Array.from(e.dataTransfer.files)); }}
          onClick={() => input.current?.click()}
          className={`cursor-pointer rounded-md border-2 border-dashed px-6 py-8 text-center ${drag ? "border-brand bg-brand-soft" : "border-line"}`}
        >
          <div className="text-[15px] font-semibold">{busy ? "처리 중…" : "학교별 발주서·현품설명서 엑셀을 여기에 끌어다 놓거나 클릭해서 선택"}</div>
          <div className="mt-1 text-[12px] text-ink-2">
            교육청 표준 발주서와 학교 자체 양식(화천중고 등)을 자동으로 구분합니다. 현품설명서·계약단가를 같이 올리면 식품코드와 단가가 붙습니다.
          </div>
          <input ref={input} type="file" multiple accept=".xlsx,.xls" hidden onChange={(e) => upload(Array.from(e.target.files ?? []))} />
        </div>
      </Card>

      <Card title={`업로드된 파일 (${files.length})`}>
        {!files.length ? (
          <Empty>아직 업로드된 파일이 없습니다.</Empty>
        ) : (
          <Table head={["종류", "파일", "학교", "유형·끼니", "기간", "품목", "확인 사항", ""]}>
            {files.map((f) => (
              <FileRow key={f.id} f={f} schools={schools} open={open === f.id} onToggle={() => toggle(f)} onSchool={(id) => setSchool(f, id)} onDelete={() => del(f)} />
            ))}
          </Table>
        )}
      </Card>

      {open !== null && (
        <Card title={`파싱 결과 — ${files.find((f) => f.id === open)?.filename}`} actions={<Button kind="ghost" onClick={() => setOpen(null)}>닫기</Button>}>
          <div className="max-h-[60vh] overflow-auto">
            <Table head={["행", "NO", "식품명", "규격", "속성정보", ...dates.map((d) => d.slice(5).replace("-", ".")), "총량", "단가", "식품코드"]}>
              {lines.map((l) => (
                <tr key={l.id}>
                  <td className="num text-ink-3">{l.row}</td>
                  <td className="num">{l.line_no}</td>
                  <td className="whitespace-nowrap font-medium">{l.name}</td>
                  <td className="whitespace-nowrap">{l.spec}</td>
                  <td className="min-w-72 text-[12px] text-ink-2">{l.attributes}</td>
                  {dates.map((d) => <td key={d} className="num text-center">{fmtQty(l.qty[d])}</td>)}
                  <td className="num font-medium">{fmtQty(l.total_qty)}</td>
                  <td className="num">{fmtWon(l.unit_price)}</td>
                  <td className="num text-ink-3">{l.food_code}</td>
                </tr>
              ))}
            </Table>
          </div>
        </Card>
      )}
    </div>
  );
}

function FileRow({ f, schools, open, onToggle, onSchool, onDelete }: { f: SourceFile; schools: School[]; open: boolean; onToggle: () => void; onSchool: (id: number) => void; onDelete: () => void }) {
  const [label, tone] = KIND[f.kind] ?? KIND.unknown;
  return (
    <tr className={open ? "bg-brand-soft" : ""}>
      <td><Badge tone={tone}>{label}{f.fmt === "B" ? " (학교양식)" : ""}</Badge></td>
      <td className="max-w-80 truncate" title={f.filename}>{f.filename}</td>
      <td>
        {f.kind === "other" ? "" : (
          <Select value={f.school_id ?? ""} onChange={(e) => onSchool(Number(e.target.value))} className={f.school_id ? "" : "border-bad"}>
            <option value="">— 학교 선택 —</option>
            {schools.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </Select>
        )}
      </td>
      <td className="text-[12px]">{[f.order_type, f.meal].filter(Boolean).join(" · ")}</td>
      <td className="whitespace-nowrap text-[12px]">{f.period[0] ? `${f.period[0].slice(5)} ~ ${f.period[1]?.slice(5)}` : ""}</td>
      <td className="num">{f.line_count}</td>
      <td className="max-w-96 text-[12px]">
        {f.warnings.length ? (
          <details>
            <summary className="cursor-pointer text-warn">경고 {f.warnings.length}건</summary>
            <ul className="mt-1 list-disc pl-4 text-ink-2">{f.warnings.slice(0, 30).map((w, i) => <li key={i}>{w}</li>)}</ul>
          </details>
        ) : <span className="text-ok">문제 없음</span>}
      </td>
      <td className="whitespace-nowrap">
        {f.kind !== "other" && <Button kind="ghost" onClick={onToggle}>{open ? "닫기" : "보기"}</Button>}
        <Button kind="danger" onClick={onDelete}>삭제</Button>
      </td>
    </tr>
  );
}

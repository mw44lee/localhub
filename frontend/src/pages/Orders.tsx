import { useEffect, useState } from "react";
import { api, download, type Dashboard, type Order, type Preview } from "../api";
import { useMonth } from "../App";
import { Badge, Button, Card, Empty, Select, Table, fmtQty, fmtWon, useToast } from "../components/ui";

export function WeekSelect({ d, value, onChange }: { d: Dashboard | null; value: number; onChange: (v: number) => void }) {
  return (
    <Select value={value} onChange={(e) => onChange(Number(e.target.value))} className="font-semibold">
      {d?.weeks.map((w) => <option key={w.no} value={w.no}>{w.label}</option>)}
      <option value={0}>월간 (축산 등 월 단위 공급처)</option>
    </Select>
  );
}

export default function OrdersPage() {
  const { ym, tick, refresh } = useMonth();
  const toast = useToast();
  const [d, setD] = useState<Dashboard | null>(null);
  const [week, setWeek] = useState(1);
  const [orders, setOrders] = useState<Order[]>([]);
  const [pv, setPv] = useState<Preview | null>(null);
  const [pvSup, setPvSup] = useState(0);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.dashboard(ym).then(setD);
    api.orders(ym, week).then(setOrders);
  }, [ym, tick, week]);
  useEffect(() => {
    setPv(null);
    if (pvSup) api.preview(ym, pvSup, week).then(setPv);
  }, [ym, week, pvSup, tick]);

  const rows = (d?.matrix ?? [])
    .filter((r) => (week === 0 ? r.order_unit === "monthly" : r.order_unit !== "monthly"))
    .map((r) => ({ ...r, cell: r.cells.find((c) => c.week_no === week) }))
    .filter((r) => r.cell && r.cell.lines > 0);

  const gen = async (ids?: number[]) => {
    setBusy(true);
    try {
      const made = await api.generate(ym, week, ids);
      toast(`발주서 ${made.length}개를 만들었습니다`, "ok");
      refresh();
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };
  const ord = (sid: number) => orders.find((o) => o.supplier_id === sid);
  const gates = d ? [d.stages.parse, d.stages.mapping] : [];
  const blocked = gates.find((g) => !g.ok);

  return (
    <div className="flex flex-col gap-4">
      <Card
        title="공급처별 발주서 생성"
        actions={
          <>
            <WeekSelect d={d} value={week} onChange={(v) => { setWeek(v); setPvSup(0); }} />
            <Button kind="primary" disabled={busy || !!blocked || !rows.length} onClick={() => gen()}>
              {busy ? "생성 중…" : "전체 생성"}
            </Button>
            <Button disabled={!orders.length} onClick={() => download(`/api/months/${ym}/orders.zip?week_no=${week}`)}>ZIP 다운로드</Button>
          </>
        }
      >
        {blocked && (
          <div className="mb-3 rounded-md bg-warn-soft px-3 py-2 text-[13px] text-warn">
            생성 전에 완료할 단계가 있습니다: {blocked.reason}. (<a className="underline" href="#/upload">① 파싱 검토</a> · <a className="underline" href="#/mapping">② 매핑 검토</a>)
          </div>
        )}
        {!rows.length ? (
          <Empty>이 기간에 발주할 품목이 없습니다.</Empty>
        ) : (
          <Table head={["공급처", "구분", "품목 행", "생성 파일", "상태", ""]}>
            {rows.map((r) => {
              const o = ord(r.supplier_id);
              return (
                <tr key={r.supplier_id} className={pvSup === r.supplier_id ? "bg-brand-soft" : ""}>
                  <td className="font-medium">{r.supplier}</td>
                  <td>{r.type === "internal" ? <Badge tone="brand">내부 구매</Badge> : <Badge>외부 발주</Badge>}</td>
                  <td className="num">{r.cell!.lines}</td>
                  <td className="text-[12px]">{o ? `${o.file} · 학교 ${o.school_count}` : <span className="text-ink-3">아직 없음</span>}</td>
                  <td>{o ? <Badge tone={o.status === "sent" ? "ok" : o.status === "failed" ? "bad" : "info"}>{o.status === "sent" ? "발송됨" : o.status === "failed" ? "발송 실패" : `생성 v${o.version}`}</Badge> : ""}</td>
                  <td className="whitespace-nowrap">
                    <Button kind="ghost" onClick={() => setPvSup(pvSup === r.supplier_id ? 0 : r.supplier_id)}>미리보기</Button>
                    <Button kind="ghost" disabled={busy || !!blocked} onClick={() => gen([r.supplier_id])}>{o ? "다시 생성" : "생성"}</Button>
                    {o && <Button onClick={() => download(`/api/orders/${o.id}/download`)}>다운로드</Button>}
                  </td>
                </tr>
              );
            })}
          </Table>
        )}
      </Card>

      {pv && (
        <Card title={`미리보기 — ${pv.title} · ${pv.supplier}`} actions={<Button kind="ghost" onClick={() => setPvSup(0)}>닫기</Button>}>
          <div className="flex flex-col gap-4">
            {pv.blocks.map((b, i) => (
              <div key={i}>
                <div className="mb-1 font-semibold">거래처명 : {b.school} {b.label && <span className="text-ink-2">({b.label})</span>}</div>
                <Table sticky={false} head={["NO", "식품명/상세식품명", "규격/단위", "속성정보", ...pv.dates.map((x) => (
                  <span key={x} className="flex flex-col items-center leading-tight">
                    <span className={[0, 6].includes(new Date(x).getDay()) ? "text-red-600" : "text-ink-2"}>{"일월화수목금토"[new Date(x).getDay()]}</span>
                    <span>{`${+x.slice(5, 7)}.${x.slice(8)}`}</span>
                  </span>
                )), "총량", "단가"]}>
                  {b.lines.map((l, j) => (
                    <tr key={j}>
                      <td className="num">{l.line_no}</td>
                      <td className="whitespace-nowrap font-medium">{l.name}</td>
                      <td className="whitespace-nowrap">{l.spec}</td>
                      <td className="min-w-72 text-[12px] text-ink-2">{l.attributes}</td>
                      {pv.dates.map((x) => <td key={x} className="num text-center">{fmtQty(l.qty[x])}</td>)}
                      <td className="num font-medium">{fmtQty(l.total)}</td>
                      <td className="num">{fmtWon(l.unit_price)}</td>
                    </tr>
                  ))}
                </Table>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}

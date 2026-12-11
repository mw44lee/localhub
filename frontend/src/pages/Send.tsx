import { useEffect, useState } from "react";
import { api, download, type Dashboard, type EmailLog, type Order } from "../api";
import { useMonth } from "../App";
import { Badge, Button, Card, Empty, Table, useToast } from "../components/ui";
import { WeekSelect } from "./Orders";

export default function SendPage() {
  const { ym, tick, refresh } = useMonth();
  const toast = useToast();
  const [d, setD] = useState<Dashboard | null>(null);
  const [week, setWeek] = useState(1);
  const [orders, setOrders] = useState<Order[]>([]);
  const [logs, setLogs] = useState<EmailLog[]>([]);
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.dashboard(ym).then(setD);
    api.orders(ym, week).then((o) => { setOrders(o); setSel(new Set()); });
    api.emailLogs(ym).then(setLogs);
  }, [ym, tick, week]);

  const gate = d?.send_stages.find((s) => s.week_no === week);
  const external = orders.filter((o) => o.supplier_type === "external");
  const internal = orders.filter((o) => o.supplier_type === "internal");
  const sendable = external.filter((o) => o.emails || d?.mail.test_mode);

  const approve = async (ok: boolean) => {
    try {
      await api.approve(ym, "send", ok, week);
      toast(ok ? "발송을 승인했습니다" : "발송 승인을 취소했습니다", "ok");
      refresh();
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };
  const send = async () => {
    const ids = [...sel];
    if (!ids.length) return;
    const names = orders.filter((o) => sel.has(o.id)).map((o) => o.supplier).join(", ");
    const where = d?.mail.test_mode ? `테스트 주소(${d.mail.test_recipient || "미설정"})로` : "실제 공급처 담당자에게";
    if (!confirm(`${names}\n\n위 ${ids.length}곳의 발주서를 ${where} 보낼까요?`)) return;
    setBusy(true);
    try {
      const res = await api.send(ym, ids);
      res.forEach((r) => toast(`${r.supplier}: ${r.status === "sent" ? `발송 완료 → ${r.to}` : r.error}`, r.status === "sent" ? "ok" : "bad"));
      refresh();
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <div className={`flex flex-wrap items-center gap-3 rounded-md border px-4 py-2.5 ${gate?.approved ? "border-ok bg-ok-soft" : "border-line bg-surface"}`}>
        <WeekSelect d={d} value={week} onChange={setWeek} />
        <b>④ 발송 승인</b>
        {gate?.approved ? <Badge tone="ok">승인됨</Badge> : <Badge tone="warn">승인 대기</Badge>}
        <span className="text-[12px] text-ink-2">{gate?.mode === "auto" ? "자동 진행 모드" : "승인 후 발송"}</span>
        {d && (d.mail.test_mode ? <Badge tone="warn">테스트 모드: 모든 메일이 {d.mail.test_recipient || "(미설정)"}로 갑니다</Badge> : <Badge tone="bad">실제 발송 모드</Badge>)}
        <div className="ml-auto">
          {gate?.approved ? <Button kind="danger" onClick={() => approve(false)}>승인 취소</Button> : <Button kind="primary" disabled={!external.length} onClick={() => approve(true)}>발주서 확인 완료 · 발송 승인</Button>}
        </div>
      </div>
      {d && !d.mail.configured && (
        <div className="rounded-md bg-warn-soft px-3 py-2 text-[13px] text-warn">
          Gmail 계정이 아직 연결되지 않아 발송할 수 없습니다. <a className="underline" href="#/settings">설정</a>의 안내를 따라 주세요.
        </div>
      )}

      <Card
        title="공급처 메일 발송"
        actions={<Button kind="primary" disabled={busy || !sel.size || !gate?.ok || !d?.mail.configured} onClick={send}>{busy ? "발송 중…" : `선택한 ${sel.size}곳 발송`}</Button>}
      >
        {!external.length ? (
          <Empty>이 기간에 생성된 외부 공급처 발주서가 없습니다. <a className="underline" href="#/orders">③ 발주서 생성</a>에서 먼저 만드세요.</Empty>
        ) : (
          <Table head={[<input type="checkbox" checked={sel.size === sendable.length && sel.size > 0} onChange={() => setSel(sel.size ? new Set() : new Set(sendable.map((o) => o.id)))} />, "공급처", "받는 사람", "첨부 파일", "학교", "상태"]}>
            {external.map((o) => (
              <tr key={o.id}>
                <td><input type="checkbox" disabled={!sendable.includes(o)} checked={sel.has(o.id)} onChange={() => { const s = new Set(sel); s.has(o.id) ? s.delete(o.id) : s.add(o.id); setSel(s); }} /></td>
                <td className="font-medium">{o.supplier}</td>
                <td className="text-[12px]">{o.emails || <Badge tone="warn">이메일 미등록 — 기준정보에서 등록</Badge>}</td>
                <td className="text-[12px]"><button className="underline" onClick={() => download(`/api/orders/${o.id}/download`)}>{o.file}</button></td>
                <td className="num">{o.school_count}</td>
                <td><Badge tone={o.status === "sent" ? "ok" : o.status === "failed" ? "bad" : "muted"}>{o.status === "sent" ? "발송됨" : o.status === "failed" ? "실패" : "미발송"}</Badge></td>
              </tr>
            ))}
          </Table>
        )}
        {internal.length > 0 && (
          <div className="mt-3 text-[12px] text-ink-2">
            내부 구매 목록(메일 발송 안 함): {internal.map((o) => <button key={o.id} className="mr-2 underline" onClick={() => download(`/api/orders/${o.id}/download`)}>{o.supplier}</button>)}
          </div>
        )}
      </Card>

      <Card title="발송 이력">
        {!logs.length ? <Empty>발송 이력이 없습니다.</Empty> : (
          <Table head={["일시", "공급처", "주차", "받는 사람", "제목", "결과"]}>
            {logs.map((l) => (
              <tr key={l.id}>
                <td className="whitespace-nowrap num">{l.sent_at.replace("T", " ")}</td>
                <td>{l.supplier}</td>
                <td>{l.week_no ? `${l.week_no}주차` : "월간"}</td>
                <td className="text-[12px]">{l.to}{l.test_mode && <Badge tone="warn">테스트</Badge>}</td>
                <td className="text-[12px]">{l.subject}</td>
                <td>{l.status === "sent" ? <Badge tone="ok">성공</Badge> : <span title={l.error}><Badge tone="bad">실패</Badge> <span className="text-[12px] text-bad">{l.error.slice(0, 80)}</span></span>}</td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </div>
  );
}

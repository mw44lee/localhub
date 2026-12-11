import { useEffect, useState } from "react";
import { api, type Dashboard } from "../api";
import { useMonth } from "../App";
import { Badge, Card, Stat, Table } from "../components/ui";

const CELL: Record<string, { tone: "ok" | "warn" | "bad" | "info" | "muted" | "brand"; text: string }> = {
  sent: { tone: "ok", text: "발송" },
  generated: { tone: "info", text: "생성" },
  failed: { tone: "bad", text: "실패" },
  pending: { tone: "warn", text: "대기" },
  empty: { tone: "muted", text: "-" },
};

export default function DashboardPage() {
  const { ym, tick } = useMonth();
  const [d, setD] = useState<Dashboard | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    setD(null);
    api.dashboard(ym).then(setD).catch((e) => setErr(e.message));
  }, [ym, tick]);
  if (err) return <div className="text-bad">{err}</div>;
  if (!d) return <div className="text-ink-2">불러오는 중…</div>;
  const t = d.totals;
  const mapRate = t.lines ? Math.round((100 * (t.lines - t.unmapped)) / t.lines) : 0;

  const steps = [
    { key: "parse", label: "① 파싱 검토", gate: d.stages.parse, href: "#/upload" },
    { key: "mapping", label: "② 매핑 검토", gate: d.stages.mapping, href: "#/mapping" },
  ];

  return (
    <div className="flex flex-col gap-5">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Stat label="업로드 학교" value={`${t.schools_uploaded} / ${t.schools_total}`} sub={`발주서 ${t.files}개 · 현품설명서 ${t.price_files}개`} />
        <Stat label="품목 행" value={t.lines.toLocaleString()} sub={`확정 ${t.confirmed} · 자동 ${t.auto}`} />
        <Stat label="자동 매핑률" value={`${mapRate}%`} tone={mapRate >= 95 ? "ok" : "warn"} />
        <Stat label="미매핑" value={t.unmapped} tone={t.unmapped ? "bad" : "ok"} sub={t.unmapped ? "② 매핑 화면에서 지정" : "모두 지정됨"} />
        <Stat label="파일 경고" value={t.warnings} tone={t.warnings ? "warn" : "ok"} />
        <Stat label="발주서 생성 / 발송" value={`${t.orders_generated} / ${t.orders_sent}`} />
      </div>

      <Card title="진행 단계">
        <div className="flex flex-wrap items-stretch gap-3">
          {steps.map((s) => (
            <a key={s.key} href={s.href} className="min-w-56 flex-1 rounded-md border border-line px-4 py-3 hover:bg-surface-2">
              <div className="flex items-center justify-between">
                <span className="font-semibold">{s.label}</span>
                {s.gate.approved ? <Badge tone="ok">승인됨</Badge> : s.gate.ok ? <Badge tone="info">자동 통과</Badge> : <Badge tone="warn">대기</Badge>}
              </div>
              <div className="mt-1 text-[12px] text-ink-2">
                {s.gate.mode === "auto" ? "자동 진행" : "담당자 승인 후 진행"}
                {s.gate.reason && ` · ${s.gate.reason}`}
              </div>
            </a>
          ))}
          <a href="#/send" className="min-w-56 flex-1 rounded-md border border-line px-4 py-3 hover:bg-surface-2">
            <div className="flex items-center justify-between">
              <span className="font-semibold">③·④ 생성 및 발송 승인</span>
              <Badge tone="muted">주차별</Badge>
            </div>
            <div className="mt-1 flex flex-wrap gap-1">
              {d.send_stages.filter((s) => s.week_no).map((s) => (
                <Badge key={s.week_no} tone={s.approved ? "ok" : "muted"}>{s.week_no}주차 {s.approved ? "승인" : "대기"}</Badge>
              ))}
            </div>
          </a>
        </div>
        {!d.mail.configured && (
          <div className="mt-3 rounded-md bg-warn-soft px-3 py-2 text-[13px] text-warn">
            메일 계정이 설정되지 않았습니다. <a className="underline" href="#/settings">설정</a>에서 Gmail 연결 방법을 확인하세요.
          </div>
        )}
      </Card>

      <Card title="주차 × 공급처 현황" actions={<span className="text-[12px] text-ink-3">숫자 = 해당 기간 품목 행 수</span>}>
        <Table head={["공급처", ...d.weeks.map((w) => w.label), "월간"]}>
          {d.matrix.map((r) => (
            <tr key={r.supplier_id}>
              <td className="whitespace-nowrap">
                <span className="font-medium">{r.supplier}</span>{" "}
                {r.type === "internal" && <Badge tone="brand">내부 구매</Badge>}
                {r.type === "external" && !r.has_email && <Badge tone="warn">이메일 미등록</Badge>}
              </td>
              {r.order_unit === "monthly"
                ? [...d.weeks.map((w) => <td key={w.no} className="text-ink-3">—</td>), <Cell key="m" c={r.cells[0]} />]
                : [...r.cells.map((c) => <Cell key={c.week_no} c={c} />), <td key="m" className="text-ink-3">—</td>]}
            </tr>
          ))}
        </Table>
      </Card>

      <Card title="학교별 업로드 현황">
        <Table head={["지역", "학교", "파일", "품목", "미매핑", "경고"]}>
          {d.schools.map((s) => (
            <tr key={s.id} className={s.files ? "" : "text-ink-3"}>
              <td>{s.region}</td>
              <td className="font-medium">{s.name}</td>
              <td className="num">{s.files || "미업로드"}</td>
              <td className="num">{s.lines || ""}</td>
              <td>{s.unmapped ? <Badge tone="bad">{s.unmapped}</Badge> : s.files ? <Badge tone="ok">0</Badge> : ""}</td>
              <td>{s.warnings ? <Badge tone="warn">{s.warnings}</Badge> : ""}</td>
            </tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}

function Cell({ c }: { c: { lines: number; status: string; version: number | null } }) {
  const s = CELL[c.status] ?? CELL.pending;
  if (!c.lines) return <td className="text-ink-3">·</td>;
  return (
    <td className="whitespace-nowrap">
      <span className="num mr-1.5">{c.lines}</span>
      <Badge tone={s.tone}>{s.text}{c.version && c.version > 1 ? ` v${c.version}` : ""}</Badge>
    </td>
  );
}

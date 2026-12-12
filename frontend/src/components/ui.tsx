// 공통 화면 부품. 색은 theme/tokens.css 의 토큰만 사용한다.
import { createContext, useCallback, useContext, useState, type ReactNode } from "react";

export function Card({ title, actions, children, className = "" }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`rounded-card border border-line bg-surface shadow-[var(--shadow)] ${className}`}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-3 border-b border-line px-4 py-3">
          <h2 className="text-[15px] font-semibold">{title}</h2>
          <div className="flex flex-wrap items-center gap-2">{actions}</div>
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

type BtnKind = "primary" | "default" | "danger" | "ghost";
export function Button({ kind = "default", className = "", ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { kind?: BtnKind }) {
  const k = {
    primary: "bg-brand text-brand-ink hover:opacity-90 border-brand",
    default: "bg-surface text-ink hover:bg-surface-2 border-line",
    danger: "bg-surface text-bad hover:bg-bad-soft border-line",
    ghost: "bg-transparent text-ink-2 hover:bg-surface-2 border-transparent",
  }[kind];
  return (
    <button
      {...p}
      className={`whitespace-nowrap inline-flex h-8 items-center gap-1.5 rounded-md border px-3 text-[13px] font-medium transition disabled:cursor-not-allowed disabled:opacity-40 ${k} ${className}`}
    />
  );
}

type Tone = "ok" | "warn" | "bad" | "info" | "muted" | "brand";
export function Badge({ tone = "muted", children }: { tone?: Tone; children: ReactNode }) {
  const t = {
    ok: "bg-ok-soft text-ok",
    warn: "bg-warn-soft text-warn",
    bad: "bg-bad-soft text-bad",
    info: "bg-info-soft text-info",
    muted: "bg-surface-2 text-ink-2",
    brand: "bg-brand-soft text-brand",
  }[tone];
  return <span className={`inline-flex items-center whitespace-nowrap rounded px-1.5 py-0.5 text-[12px] font-medium ${t}`}>{children}</span>;
}

export function Stat({ label, value, sub, tone }: { label: string; value: ReactNode; sub?: ReactNode; tone?: Tone }) {
  const color = tone === "bad" ? "text-bad" : tone === "warn" ? "text-warn" : tone === "ok" ? "text-ok" : "text-ink";
  return (
    <div className="rounded-card border border-line bg-surface px-4 py-3 shadow-[var(--shadow)]">
      <div className="text-[12px] text-ink-2">{label}</div>
      <div className={`num mt-1 text-[22px] font-semibold ${color}`}>{value}</div>
      {sub && <div className="mt-0.5 text-[12px] text-ink-3">{sub}</div>}
    </div>
  );
}

export function Table({ head, children, sticky = true }: { head: ReactNode[]; children: ReactNode; sticky?: boolean }) {
  return (
    <div className="overflow-auto rounded-md border border-line">
      <table className="w-full text-[13px]">
        <thead className={sticky ? "sticky top-0 z-10" : ""}>
          <tr className="bg-surface-2 text-left text-ink-2">
            {head.map((h, i) => (
              <th key={i} className="whitespace-nowrap border-b border-line px-2.5 py-2 font-medium">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody className="[&>tr]:border-b [&>tr]:border-line [&>tr:last-child]:border-0 [&_td]:px-2.5 [&_td]:py-1.5 [&_td]:align-top">
          {children}
        </tbody>
      </table>
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-md border border-dashed border-line px-4 py-8 text-center text-ink-2">{children}</div>;
}

export function Select({ className = "", ...p }: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...p} className={`h-8 rounded-md border border-line bg-surface px-2 text-[13px] ${className}`} />;
}

export function Input({ className = "", ...p }: React.InputHTMLAttributes<HTMLInputElement>) {
  return <input {...p} className={`h-8 rounded-md border border-line bg-surface px-2 text-[13px] ${className}`} />;
}

export const fmtQty = (v: number | null | undefined) =>
  v === null || v === undefined || v === 0 ? "" : Number.isInteger(v) ? String(v) : String(+v.toFixed(3));
export const fmtWon = (v: number | null | undefined) => (v ? v.toLocaleString("ko-KR") : "");

// ---- 알림(토스트)
type Toast = { id: number; tone: Tone; text: string };
const ToastCtx = createContext<(text: string, tone?: Tone) => void>(() => {});
export const useToast = () => useContext(ToastCtx);
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((text: string, tone: Tone = "info") => {
    const id = Date.now() + Math.random();
    setItems((x) => [...x, { id, tone, text }]);
    setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), tone === "bad" ? 8000 : 4000);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="fixed right-4 bottom-4 z-50 flex w-96 flex-col gap-2">
        {items.map((t) => (
          <div key={t.id} className={`rounded-md border border-line px-3 py-2 text-[13px] shadow-lg ${t.tone === "bad" ? "bg-bad-soft text-bad" : t.tone === "ok" ? "bg-ok-soft text-ok" : "bg-surface text-ink"}`}>
            {t.text}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

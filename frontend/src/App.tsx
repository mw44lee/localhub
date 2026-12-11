import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "./api";
import { IS_DEMO, onDemoStatus, resetDemo, type DemoStatus } from "./demo";
import { Button, Input, Select, useToast } from "./components/ui";
import DashboardPage from "./pages/Dashboard";
import UploadPage from "./pages/Upload";
import MappingPage from "./pages/Mapping";
import OrdersPage from "./pages/Orders";
import SendPage from "./pages/Send";
import MastersPage from "./pages/Masters";
import MappingTablePage from "./pages/MappingTable";
import SettingsPage from "./pages/Settings";

// ---- 작업 월 (YYYY-MM) 공유
type MonthCtx = { ym: string; setYm: (v: string) => void; months: string[]; reload: () => void; tick: number; refresh: () => void };
const Ctx = createContext<MonthCtx>(null!);
export const useMonth = () => useContext(Ctx);

const NAV = [
  { path: "dashboard", label: "대시보드", el: <DashboardPage /> },
  { path: "upload", label: "① 업로드·파싱 검토", el: <UploadPage /> },
  { path: "mapping", label: "② 공급처 매핑", el: <MappingPage /> },
  { path: "orders", label: "③ 발주서 생성", el: <OrdersPage /> },
  { path: "send", label: "④ 메일 발송", el: <SendPage /> },
  { path: "table", label: "매핑 테이블", el: <MappingTablePage /> },
  { path: "masters", label: "기준정보", el: <MastersPage /> },
  { path: "settings", label: "설정", el: <SettingsPage /> },
];

function useHash() {
  const [h, setH] = useState(() => location.hash.replace(/^#\/?/, "") || "dashboard");
  useEffect(() => {
    const f = () => setH(location.hash.replace(/^#\/?/, "") || "dashboard");
    addEventListener("hashchange", f);
    return () => removeEventListener("hashchange", f);
  }, []);
  return h.split("?")[0];
}

const nextYm = () => {
  const d = new Date();
  d.setMonth(d.getMonth() + 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
};

export default function App() {
  const route = useHash();
  const toast = useToast();
  const [months, setMonths] = useState<string[]>([]);
  const [ym, setYmState] = useState(() => localStorage.getItem("ym") || "");
  const [tick, setTick] = useState(0);
  const [newYm, setNewYm] = useState(nextYm());

  const reload = () =>
    api.months().then((ms) => {
      const list = ms.map((m) => m.ym);
      setMonths(list);
      if (!ym && list.length) setYm(list[0]);
    });
  useEffect(() => {
    reload();
  }, []);
  const setYm = (v: string) => {
    localStorage.setItem("ym", v);
    setYmState(v);
  };
  // '+ 월 추가'를 누르면 달력(월 선택)이 열린다. 기본값은 가장 최근 작업 월의 다음 달.
  const [picking, setPicking] = useState(false);
  const openPicker = () => {
    const last = [...months].sort().pop();
    let next = new Date().toISOString().slice(0, 7);
    if (last) {
      const [y, m] = last.split("-").map(Number);
      next = m === 12 ? `${y + 1}-01` : `${y}-${String(m + 1).padStart(2, "0")}`;
    }
    setNewYm(next);
    setPicking(true);
  };
  const addMonth = async () => {
    if (!/^\d{4}-\d{2}$/.test(newYm)) {
      toast("달력에서 월을 골라 주세요", "bad");
      return;
    }
    try {
      if (months.includes(newYm)) {
        toast(`${newYm}은(는) 이미 있는 작업 월입니다. 그 월로 바꿨습니다`, "ok");
      } else {
        await api.createMonth(newYm);
        await reload();
        toast(`${newYm} 작업 월을 만들었습니다`, "ok");
      }
      setYm(newYm);
      setPicking(false);
    } catch (e) {
      toast(String((e as Error).message), "bad");
    }
  };
  const page = NAV.find((n) => n.path === route) ?? NAV[0];

  return (
    <Ctx.Provider value={{ ym, setYm, months, reload, tick, refresh: () => setTick((t) => t + 1) }}>
      <div className="flex h-full">
        <aside className="flex w-[var(--sidebar-w)] shrink-0 flex-col border-r border-line bg-surface">
          <div className="border-b border-line px-4 py-4">
            <div className="text-[12px] text-ink-3">(주)로컬허브</div>
            <div className="text-[16px] font-bold text-brand">수발주관리</div>
          </div>
          <nav className="flex-1 p-2">
            {NAV.map((n) => (
              <a
                key={n.path}
                href={`#/${n.path}`}
                className={`mb-0.5 block rounded-md px-3 py-2 text-[13.5px] ${n.path === page.path ? "bg-brand-soft font-semibold text-brand" : "text-ink-2 hover:bg-surface-2"}`}
              >
                {n.label}
              </a>
            ))}
          </nav>
          <a href="guide.html" target="_blank" rel="noopener"
             className="mx-2 mb-2 block rounded-md border border-line px-3 py-2 text-[13.5px] font-semibold text-brand hover:bg-brand-soft">
            📘 사용 안내
          </a>
          <div className="border-t border-line p-3 text-[12px] text-ink-3">교육청 발주서 → 공급처 발주서</div>
        </aside>
        <main className="flex min-w-0 flex-1 flex-col">
          {IS_DEMO && <DemoBar />}
          <header className="flex items-center gap-3 border-b border-line bg-surface px-6 py-3">
            <h1 className="text-[17px] font-semibold">{page.label.replace(/^[①-④]\s*/, "")}</h1>
            <div className="ml-auto flex items-center gap-2">
              <span className="text-[13px] text-ink-2">작업 월</span>
              <Select value={ym} onChange={(e) => setYm(e.target.value)} className="w-32 font-semibold">
                {!months.length && <option value="">(없음)</option>}
                {months.map((m) => (
                  <option key={m} value={m}>{m}</option>
                ))}
              </Select>
              {picking ? (
                <>
                  <input type="month" value={newYm} onChange={(e) => setNewYm(e.target.value)} autoFocus
                    className="rounded-md border border-line bg-surface px-2 py-1 text-[13px]" aria-label="추가할 월" />
                  <Button onClick={addMonth}>추가</Button>
                  <Button kind="ghost" onClick={() => setPicking(false)}>취소</Button>
                </>
              ) : (
                <Button onClick={openPicker}>+ 월 추가</Button>
              )}
            </div>
          </header>
          <div className="min-h-0 flex-1 overflow-auto p-6">
            {ym || ["table", "masters", "settings"].includes(page.path) ? page.el : <NoMonth />}
          </div>
        </main>
      </div>
    </Ctx.Provider>
  );
}

function NoMonth(): ReactNode {
  return (
    <div className="mx-auto mt-20 max-w-md text-center text-ink-2">
      오른쪽 위의 <b>+ 월 추가</b>를 누르고, 달력에서 월을 고른 뒤 <b>추가</b>를 눌러 시작하세요.
    </div>
  );
}

// 체험판(GitHub Pages)에서만 보이는 안내 띠
function DemoBar(): ReactNode {
  const [st, setSt] = useState<DemoStatus>({ text: "", fatal: false });
  useEffect(() => onDemoStatus(setSt), []);
  const reset = () => {
    if (confirm("이 브라우저에 저장된 체험판 데이터(올린 파일·작업 내용)를 모두 지우고 처음 상태로 돌릴까요?")) resetDemo();
  };
  return (
    <div className={`flex items-center gap-3 px-6 py-2 text-[13px] ${st.fatal ? "bg-bad-soft text-bad" : st.text ? "bg-warn-soft text-warn" : "bg-brand-soft text-brand"}`}>
      {st.text ? (
        <span className="font-medium">{st.text}</span>
      ) : (
        <span>
          <b>체험판</b> · 사무실 PC 버전과 같은 프로그램을 브라우저 안에서 실행합니다. 올린 파일과 작업 내용은 <b>이 브라우저에만</b> 저장되고, 메일 발송은 되지 않습니다.
        </span>
      )}
      {!st.text && <button className="ml-auto whitespace-nowrap underline" onClick={reset}>체험판 초기화</button>}
    </div>
  );
}

// 브라우저 체험판(GitHub Pages) 전용: API 요청을 서버 대신 파이썬 워커(pyworker.js)로 보낸다.
// 사무실 PC 버전(npm run build)에서는 IS_DEMO 가 false 라 이 파일은 쓰이지 않는다.

export const IS_DEMO = import.meta.env.MODE === "demo";
declare const __BUILD_ID__: string;

type Pending = { resolve: (r: Response) => void; reject: (e: Error) => void };
let worker: Worker | null = null;
let seq = 0;
const pending = new Map<number, Pending>();
const listeners = new Set<(s: DemoStatus) => void>();
export type DemoStatus = { text: string; fatal: boolean };
let current: DemoStatus = { text: "체험판 준비 중…", fatal: false };

function setStatus(s: DemoStatus) {
  current = s;
  listeners.forEach((l) => l(s));
}

export function onDemoStatus(l: (s: DemoStatus) => void): () => void {
  listeners.add(l);
  l(current);
  return () => listeners.delete(l);
}

function getWorker(): Worker {
  if (worker) return worker;
  const base = new URL(".", document.baseURI).href;
  worker = new Worker(new URL(`pyworker.js?v=${__BUILD_ID__}`, base).href, { type: "module" });
  worker.onmessage = (e) => {
    const m = e.data;
    if (m.type === "status") setStatus({ text: m.text, fatal: false });
    else if (m.type === "reset") localStorage.clear();   // 새 기본 자료로 바뀌면 고른 작업 월 등도 비운다
    else if (m.type === "fatal") setStatus({ text: "체험판을 시작하지 못했습니다: " + m.text, fatal: true });
    else if (m.type === "response") {
      const p = pending.get(m.id);
      if (!p) return;
      pending.delete(m.id);
      p.resolve(new Response(m.status === 204 ? null : m.body, { status: m.status, headers: m.headers }));
    }
  };
  worker.postMessage({ type: "init", base, version: __BUILD_ID__ });
  return worker;
}

export async function demoFetch(path: string, init?: RequestInit): Promise<Response> {
  const w = getWorker();
  const req = new Request(new URL(path, location.origin), init);
  const url = new URL(req.url);
  const body = req.method === "GET" || req.method === "HEAD" ? null : await req.arrayBuffer();
  const headers: [string, string][] = [];
  req.headers.forEach((v, k) => headers.push([k, v]));
  const id = ++seq;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    w.postMessage(
      { type: "request", id, method: req.method, path: url.pathname, query: url.search.slice(1), headers, body },
      body ? [body] : [],
    );
  });
}

export function startDemo() {
  if (IS_DEMO) getWorker();
}

/** 체험판 데이터(이 브라우저에 저장된 업로드·작업 내용)를 모두 지우고 처음 상태로 돌린다. */
export async function resetDemo() {
  worker?.terminate();
  worker = null;
  localStorage.clear();
  await new Promise<void>((res) => {
    const r = indexedDB.deleteDatabase("/data");
    r.onsuccess = r.onerror = r.onblocked = () => res();
  });
  location.reload();
}

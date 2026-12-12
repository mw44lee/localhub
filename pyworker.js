// 브라우저 체험판 실행기: 파이썬(Pyodide)으로 사무실 PC와 같은 백엔드 코드를 돌린다.
// 화면(api.ts)이 보낸 API 요청을 받아 FastAPI 앱에 넘기고 응답을 돌려준다.
const PYODIDE_VERSION = "314.0.8";
const INDEX_URL = `https://cdn.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/`;
const DATA_DIR = "/data";
const APP_DIR = "/home/pyodide/lh";

let pyodide = null;
let handle = null;
let ready = null;
let persistent = false;

const status = (text) => postMessage({ type: "status", text });

function syncfs(populate) {
  if (!persistent) return Promise.resolve();
  return new Promise((res) => pyodide.FS.syncfs(populate, (err) => { if (err) console.warn("syncfs", err); res(); }));
}

async function init(base, version) {
  status("파이썬 엔진 내려받는 중… (처음 한 번은 20초 정도 걸립니다)");
  const { loadPyodide } = await import(INDEX_URL + "pyodide.mjs");
  pyodide = await loadPyodide({ indexURL: INDEX_URL });

  status("필요한 프로그램 설치 중…");
  await pyodide.loadPackage(["fastapi", "sqlalchemy", "pydantic", "xlrd", "micropip"]);
  const micropip = pyodide.pyimport("micropip");
  await micropip.install(["openpyxl", "python-multipart", "pydantic-settings"]);

  status("저장 공간 준비 중…");
  const FS = pyodide.FS;
  FS.mkdirTree(DATA_DIR);
  try {
    FS.mount(FS.filesystems.IDBFS, {}, DATA_DIR);
    persistent = true;
  } catch (e) {
    console.warn("IDBFS 사용 불가, 새로고침하면 데이터가 사라집니다", e);
  }
  await syncfs(true);
  // 기본 자료(seed.db)가 새 판으로 바뀌었으면 이 브라우저의 예전 자료를 새 기본 자료로 바꾼다
  let seedVer = "";
  try { seedVer = (await (await fetch(`${base}py/seed.ver?v=${version}`, { cache: "no-store" })).text()).trim(); } catch (e) {}
  const verPath = DATA_DIR + "/seed.ver";
  const oldVer = FS.analyzePath(verPath).exists ? FS.readFile(verPath, { encoding: "utf8" }).trim() : "";
  const hasDb = FS.analyzePath(DATA_DIR + "/localhub.db").exists;
  if (hasDb && seedVer && oldVer !== seedVer) {
    status("체험판이 새 판으로 바뀌어 기본 자료를 새로 받습니다 (전에 올린 파일은 지워집니다)…");
    for (const f of ["localhub.db", "localhub.db-wal", "localhub.db-shm"]) {
      if (FS.analyzePath(DATA_DIR + "/" + f).exists) FS.unlink(DATA_DIR + "/" + f);
    }
    postMessage({ type: "reset" });
  }
  if (!FS.analyzePath(DATA_DIR + "/localhub.db").exists) {
    status("기본 자료(학교·공급처·매핑 테이블) 불러오는 중…");
    const db = await (await fetch(`${base}py/seed.db?v=${version}`)).arrayBuffer();
    FS.writeFile(DATA_DIR + "/localhub.db", new Uint8Array(db));
    if (seedVer) FS.writeFile(verPath, seedVer);
    await syncfs(false);
  }

  status("수발주 프로그램 불러오는 중…");
  const zip = await (await fetch(`${base}py/app.zip?v=${version}`)).arrayBuffer();
  FS.mkdirTree(APP_DIR);
  pyodide.unpackArchive(zip, "zip", { extractDir: APP_DIR });
  pyodide.runPython(`
import os, sys
os.environ["DATA_DIR"] = "${DATA_DIR}"
sys.path.insert(0, "${APP_DIR}/backend")
`);
  const bridge = pyodide.pyimport("app.browser_bridge");
  bridge.startup();
  handle = bridge.handle;
  await syncfs(false);
  status("");
}

async function onRequest(m) {
  await ready;
  const body = m.body ? new Uint8Array(m.body) : undefined;
  const res = await handle(m.method, m.path, m.query, JSON.stringify(m.headers), body);
  const [st, headersJson, bodyProxy] = res.toJs();
  res.destroy();
  const bytes = bodyProxy instanceof Uint8Array ? bodyProxy : bodyProxy.toJs();
  if (m.method !== "GET") await syncfs(false);
  const buf = bytes.slice().buffer;
  postMessage({ type: "response", id: m.id, status: st, headers: JSON.parse(headersJson), body: buf }, [buf]);
}

onmessage = (e) => {
  const m = e.data;
  if (m.type === "init") {
    ready = init(m.base, m.version).catch((err) => {
      postMessage({ type: "fatal", text: String(err && err.message || err) });
      throw err;
    });
  } else if (m.type === "request") {
    onRequest(m).catch((err) =>
      postMessage({ type: "response", id: m.id, status: 500, headers: [["content-type", "application/json"]],
        body: new TextEncoder().encode(JSON.stringify({ detail: "체험판 처리 오류: " + String(err && err.message || err) })).buffer }));
  }
};

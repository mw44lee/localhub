// 백엔드 API 호출 모음. 화면은 이 파일을 통해서만 서버와 통신한다.

import { IS_DEMO, demoFetch } from "./demo";

export class ApiError extends Error {}

// 체험판(브라우저)에서는 서버 대신 파이썬 워커로 보낸다.
const doFetch = (path: string, init?: RequestInit) => (IS_DEMO ? demoFetch(path, init) : fetch(path, init));

/** 파일 내려받기. 사무실 PC에서는 주소로 바로 받고, 체험판에서는 워커가 만든 파일을 저장한다. */
export async function download(path: string) {
  if (!IS_DEMO) {
    window.location.href = path;
    return;
  }
  const r = await demoFetch(path);
  if (!r.ok) throw new ApiError(`${r.status} 내려받기 실패`);
  const cd = r.headers.get("content-disposition") ?? "";
  const star = /filename\*=utf-8''([^;]+)/i.exec(cd);
  const plain = /filename="?([^";]+)"?/i.exec(cd);
  const name = star ? decodeURIComponent(star[1]) : plain ? plain[1] : path.split("/").pop() || "download";
  const url = URL.createObjectURL(await r.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await doFetch(path, init);
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try {
      const j = await r.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
    } catch {
      /* 본문 없음 */
    }
    throw new ApiError(msg);
  }
  return r.json() as Promise<T>;
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export type Week = { no: number; start: string; end: string; label: string };
export type Gate = { ok: boolean; reason: string; approved: boolean; mode: string };
export type MatrixCell = { week_no: number; lines: number; order_id: number | null; version: number | null; status: string };
export type Dashboard = {
  ym: string;
  weeks: Week[];
  totals: Record<string, number>;
  schools: { id: number; name: string; region: string; files: number; lines: number; warnings: number; unmapped: number }[];
  stages: Record<string, Gate & { label: string }>;
  send_stages: (Gate & { week_no: number })[];
  matrix: { supplier_id: number; supplier: string; type: string; order_unit: string; has_email: boolean; cells: MatrixCell[] }[];
  mail: MailStatus;
};
export type MailStatus = { configured: boolean; smtp_user: string; test_mode: boolean; test_recipient: string };
export type SourceFile = {
  id: number; filename: string; kind: string; fmt: string; school_id: number | null; school: string;
  order_type: string; meal: string; period: [string | null, string | null]; line_count: number;
  warnings: string[]; uploaded_at: string; error?: string;
};
export type Line = {
  id: number; file_id: number; row: number; line_no: number | null; school_id: number | null; school: string;
  name: string; spec: string; attributes: string; origin: string; total_qty: number; unit_price: number | null;
  food_code: string; category: string; supplier_id: number | null; supplier: string; map_source: string;
  map_status: string; note: string; qty: Record<string, number>; suggest_id: number | null; stock_ok: boolean;
};
export type TableRow = {
  id: number; region: string; school_id: number | null; school: string; name: string; attributes: string;
  category: string; supplier_id: number | null; supplier: string; source: string; source_label: string; count: number; stock_ok: boolean;
};
export type TableChange = { id: number; name: string; school: string; before?: string; after?: string; category?: [string, string]; stock?: [boolean, boolean]; error?: string };
export type Supplier = {
  id: number; name: string; category: string; region: string; contact: string; emails: string; cc: string;
  order_unit: string; type: string; note: string; active: boolean;
};
export type SupplierInput = {
  name: string; categories: string[]; region: string; contact: string; emails: string; cc: string;
  order_unit: string; type: string; note: string;
};
export type School = { id: number; name: string; region: string; aliases: string[] };
export type Order = {
  id: number; week_no: number; supplier_id: number; supplier: string; supplier_type: string; emails: string;
  file: string; version: number; line_count: number; school_count: number; status: string; generated_at: string;
};
export type Preview = {
  title: string; supplier: string; period: [string, string]; dates: string[];
  blocks: { school: string; label: string; lines: { line_no: number | null; name: string; spec: string; attributes: string; qty: Record<string, number>; total: number; unit_price: number | null }[] }[];
};
export type Rule = { id: number; priority: number; rule_type: string; keyword: string; category: string; region: string; supplier_id: number; supplier: string; active: boolean; note: string };
export type EmailLog = { id: number; supplier: string; week_no: number; file: string; to: string; cc: string; subject: string; status: string; error: string; test_mode: boolean; sent_at: string };

export const api = {
  months: () => req<{ ym: string }[]>("/api/months"),
  createMonth: (ym: string) => req("/api/months", json("POST", { ym })),
  dashboard: (ym: string) => req<Dashboard>(`/api/months/${ym}/dashboard`),
  files: (ym: string) => req<SourceFile[]>(`/api/months/${ym}/files`),
  upload: (ym: string, files: File[]) => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    return req<SourceFile[]>(`/api/months/${ym}/files`, { method: "POST", body: fd });
  },
  setFileSchool: (id: number, school_id: number) => req<SourceFile>(`/api/files/${id}`, json("PATCH", { school_id })),
  deleteFile: (id: number) => req(`/api/files/${id}`, { method: "DELETE" }),
  fileLines: (id: number) => req<Line[]>(`/api/files/${id}/lines`),
  lines: (ym: string, p: Record<string, string | number> = {}) =>
    req<Line[]>(`/api/months/${ym}/lines?` + new URLSearchParams(Object.entries(p).map(([k, v]) => [k, String(v)]))),
  patchLines: (body: { ids: number[]; supplier_id?: number | null; category?: string; note?: string; stock_ok?: boolean; remember?: boolean; apply_same?: boolean }) =>
    req<{ updated: number; lines: Line[] }>("/api/lines", json("PATCH", body)),
  remap: (ym: string) => req<Record<string, number>>(`/api/months/${ym}/remap`, { method: "POST" }),
  approve: (ym: string, stage: string, approve: boolean, week_no = 0, comment = "") =>
    req<Gate>(`/api/months/${ym}/approvals`, json("POST", { stage, approve, week_no, comment })),
  workflow: () => req<Record<string, string>>("/api/settings/workflow"),
  setWorkflow: (body: Record<string, string>) => req<Record<string, string>>("/api/settings/workflow", json("PUT", body)),
  preview: (ym: string, supplier_id: number, week_no: number) =>
    req<Preview>(`/api/months/${ym}/preview?supplier_id=${supplier_id}&week_no=${week_no}`),
  generate: (ym: string, week_no: number, supplier_ids?: number[]) =>
    req<Order[]>(`/api/months/${ym}/generate`, json("POST", { week_no, supplier_ids })),
  orders: (ym: string, week_no?: number) => req<Order[]>(`/api/months/${ym}/orders` + (week_no !== undefined ? `?week_no=${week_no}` : "")),
  send: (ym: string, order_ids: number[]) =>
    req<{ order_id: number; supplier: string; status: string; error: string; to?: string; test_mode?: boolean }[]>(`/api/months/${ym}/send`, json("POST", { order_ids })),
  emailLogs: (ym: string) => req<EmailLog[]>(`/api/months/${ym}/email-logs`),
  mailStatus: () => req<MailStatus>("/api/mail/status"),
  schools: () => req<School[]>("/api/schools"),
  saveSchool: (s: Omit<School, "id">) => req("/api/schools", json("POST", s)),
  suppliers: () => req<Supplier[]>("/api/suppliers"),
  saveSupplier: (id: number, s: SupplierInput) => req<Supplier>(id ? `/api/suppliers/${id}` : "/api/suppliers", json(id ? "PUT" : "POST", s)),
  supplierUsage: (id: number) => req<{ table: number; open_lines: number; lines: number; orders: number }>(`/api/suppliers/${id}/usage`),
  deleteSupplier: (id: number) => req(`/api/suppliers/${id}`, { method: "DELETE" }),
  restoreSupplier: (id: number) => req(`/api/suppliers/${id}/restore`, { method: "POST" }),
  importSuppliers: (file: File, apply: boolean) => {
    const fd = new FormData();
    fd.append("file", file);
    return req<{ applied: boolean; rows: number; changes: { name: string; action: string; fields: Record<string, [unknown, unknown]> }[] }>(
      `/api/suppliers/import?apply=${apply}`, { method: "POST", body: fd });
  },
  rules: () => req<Rule[]>("/api/rules"),
  addRule: (r: Partial<Rule>) => req("/api/rules", json("POST", r)),
  deleteRule: (id: number) => req(`/api/rules/${id}`, { method: "DELETE" }),
  table: (p: Record<string, string | number> = {}) =>
    req<{ total: number; unresolved: number; check: number; matched: number; rows: TableRow[] }>(
      "/api/mapping-table?" + new URLSearchParams(Object.entries(p).map(([k, v]) => [k, String(v)]))),
  patchTable: (id: number, body: { supplier_id?: number; category?: string; stock_ok?: boolean }) => req<TableRow>(`/api/mapping-table/${id}`, json("PATCH", body)),
  deleteTable: (id: number) => req(`/api/mapping-table/${id}`, { method: "DELETE" }),
  importTable: (file: File, apply: boolean) => {
    const fd = new FormData();
    fd.append("file", file);
    return req<{ applied: boolean; changes: TableChange[]; remapped?: number }>(`/api/mapping-table/import?apply=${apply}`, { method: "POST", body: fd });
  },
  audit: () => req<{ at: string; actor: string; action: string; detail: string }[]>("/api/audit"),
};

import type {
  AdminActivity,
  AdminAudit,
  AdminCosts,
  AdminHealth,
  AdminOverview,
  AdminRunDetail,
  AdminRunPage,
  AdminSettings,
  AdminUserRow,
  AdminUserUpdate,
  Budget,
  AuthResponse,
  ClaimEvidence,
  Mode,
  PapersAdd,
  ReportView,
  ResearchAnswer,
  Run,
  RunCreate,
  RunState,
  RunSummary,
  SearchResults,
  UserCreate,
  UserLogin,
  UserPublic,
  UserUsage,
} from "@contracts/types";
import { env } from "../config/env";
import { apiUrl, routes } from "./url";

/** Typed failure from the API boundary; callers must surface it, never swallow it (NFR-04). */
export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
    public readonly detail: string | null = null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

function detailOf(body: unknown): string | null {
  if (body && typeof body === "object" && "detail" in body) {
    const d = (body as { detail: unknown }).detail;
    if (typeof d === "string") return d;
    if (d !== undefined) return JSON.stringify(d);
  }
  return null;
}

export function getStoredToken(): string | null {
  try {
    return localStorage.getItem("sarvam_token");
  } catch {
    return null;
  }
}

export function setStoredToken(token: string | null): void {
  try {
    if (token) {
      localStorage.setItem("sarvam_token", token);
    } else {
      localStorage.removeItem("sarvam_token");
    }
  } catch {
    // localStorage not accessible
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getStoredToken();
  const authHeaders: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {};
  const res = await fetch(apiUrl(env.apiBaseUrl, path), {
    ...init,
    headers: { "Content-Type": "application/json", ...authHeaders, ...init?.headers },
  });
  if (!res.ok) {
    if (res.status === 401 && path !== routes.authLogin()) {
      setStoredToken(null);
    }
    let detail: string | null = null;
    try {
      detail = detailOf(await res.json());
    } catch {
      detail = null; // non-JSON error body: status line is all we have
    }
    throw new ApiError(res.status, detail ?? `${res.status} ${res.statusText}`, detail);
  }
  return (await res.json()) as T;
}

export interface Health {
  status: string;
  service: string;
  version: string;
  env: string;
  db_journal_mode: string;
  /** The server has the provider keys a LIVE run needs. */
  live_available: boolean;
  /** An academic run needs a model key but no web-search key. */
  academic_available?: boolean;
  /** Whether anybody may create an account on this server. */
  registration_open?: boolean;
  /** The mode a new run starts on: LIVE only when live_available. */
  default_mode: Mode;
}

/** The run-facing API surface. The mock implements the same interface (see src/mocks). */
export interface RunApi {
  createRun: (body: RunCreate) => Promise<Run>;
  getRun: (id: string) => Promise<RunSummary>;
  getState: (id: string) => Promise<RunState>;
  getClaim: (id: string, claimId: string) => Promise<ClaimEvidence>;
  getReport: (id: string) => Promise<ReportView>;
  stopRun: (id: string) => Promise<RunSummary>;
  /** Word search over what the run stored. Free: no model call. */
  searchRun: (id: string, q: string) => Promise<SearchResults>;
  listQuestions: (id: string) => Promise<ResearchAnswer[]>;
  /** Answers from the stored passages of the run. Uses model credits. */
  askQuestion: (id: string, question: string) => Promise<ResearchAnswer>;
  /** Papers for a finished review to read as well; it is then written again. Uses model credits. */
  addPapers: (id: string, body: PapersAdd) => Promise<RunSummary>;
  addPaperFile: (id: string, file: File, paperId?: string) => Promise<RunSummary>;
  /** The same questions and search over all of the person's finished research. */
  searchAll: (q: string) => Promise<SearchResults>;
  listAllQuestions: () => Promise<ResearchAnswer[]>;
  askAll: (question: string) => Promise<ResearchAnswer>;
  listRuns: (page?: RunPage) => Promise<Run[]>;
}

/** One page of the caller's run history (newest first). */
export interface RunPage {
  limit?: number;
  offset?: number;
}

function runsPath(page?: RunPage): string {
  const q = new URLSearchParams();
  if (page?.limit !== undefined) q.set("limit", String(page.limit));
  if (page?.offset !== undefined) q.set("offset", String(page.offset));
  const qs = q.toString();
  return qs ? `${routes.runs()}?${qs}` : routes.runs();
}

export const realApi: RunApi = {
  createRun: (body) => request<Run>(routes.runs(), { method: "POST", body: JSON.stringify(body) }),
  getRun: (id) => request<RunSummary>(routes.run(id)),
  getState: (id) => request<RunState>(routes.state(id)),
  getClaim: (id, cid) => request<ClaimEvidence>(routes.claim(id, cid)),
  getReport: (id) => request<ReportView>(routes.report(id)),
  searchRun: (id, q) => request<SearchResults>(routes.search(id, q)),
  listQuestions: (id) => request<ResearchAnswer[]>(routes.questions(id)),
  askQuestion: (id, question) => request<ResearchAnswer>(routes.questions(id), { method: "POST", body: JSON.stringify({ question }) }),
  addPapers: (id, body) => request<RunSummary>(routes.papers(id), { method: "POST", body: JSON.stringify(body) }),
  addPaperFile: (id, file, paperId) =>
    request<RunSummary>(routes.paperFile(id, { name: file.name.slice(0, 300), ...(paperId ? { paperId } : {}) }), {
      method: "POST",
      body: file,
      headers: { "Content-Type": "application/pdf" },
    }),
  searchAll: (q) => request<SearchResults>(routes.searchAll(q)),
  listAllQuestions: () => request<ResearchAnswer[]>(routes.questionsAll()),
  askAll: (question) => request<ResearchAnswer>(routes.questionsAll(), { method: "POST", body: JSON.stringify({ question }) }),
  stopRun: (id) => request<RunSummary>(routes.stop(id), { method: "POST" }),
  listRuns: (page?: RunPage) => request<Run[]>(runsPath(page)),
};

export interface UserUpdateData {
  display_name?: string;
  password?: string;
}

/** Domain shapes come from generated contracts (@contracts/types), never hand-written here. */
export const api = {
  health: () => request<Health>(routes.health()),
  register: (body: UserCreate) =>
    request<AuthResponse>(routes.authRegister(), { method: "POST", body: JSON.stringify(body) }),
  login: (body: UserLogin) =>
    request<AuthResponse>(routes.authLogin(), { method: "POST", body: JSON.stringify(body) }),
  logout: () => request<{ ok: boolean }>(routes.authLogout(), { method: "POST" }),
  me: () => request<UserPublic>(routes.authMe()),
  usage: () => request<UserUsage>(routes.authUsage()),
  updateProfile: (body: UserUpdateData) =>
    request<UserPublic>(routes.authMe(), { method: "PATCH", body: JSON.stringify(body) }),
  deleteAccount: () =>
    request<{ ok: boolean }>(routes.authMe(), { method: "DELETE" }),
  listRuns: (page?: RunPage) => request<Run[]>(runsPath(page)),
  stopRun: (id: string) => request<RunSummary>(routes.stop(id), { method: "POST" }),
};


export interface AdminRunsQuery {
  include_hidden?: boolean;
  status?: string;
  mode?: string;
  user_id?: string;
  limit?: number;
  offset?: number;
}

function qs(params: Record<string, string | number | boolean | undefined>): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== "" && v !== false) p.set(k, String(v));
  }
  const s = p.toString();
  return s ? `?${s}` : "";
}

/** Operator console API (ADR B-36, B-37). The server enforces the admin role; 401/403 surface as ApiError. */
export const adminApi = {
  overview: () => request<AdminOverview>(routes.adminOverview()),
  runs: (q: AdminRunsQuery = {}) =>
    request<AdminRunPage>(`${routes.adminRuns()}${qs({ ...q })}`),
  run: (id: string) => request<AdminRunDetail>(routes.adminRun(id)),
  users: () => request<AdminUserRow[]>(routes.adminUsers()),
  costs: (days: 7 | 30 | 90) => request<AdminCosts>(`${routes.adminCosts()}${qs({ days })}`),
  activity: (q: { since_id?: number; type?: string; limit?: number } = {}) =>
    request<AdminActivity>(`${routes.adminActivity()}${qs({ ...q })}`),
  health: () => request<AdminHealth>(routes.adminHealth()),
  updateUser: (id: string, body: AdminUserUpdate) =>
    request<AdminUserRow>(routes.adminUser(id), { method: "PATCH", body: JSON.stringify(body) }),
  deleteUser: (id: string) => request<{ ok: boolean }>(routes.adminUser(id), { method: "DELETE" }),
  stopRun: (id: string) => request<AdminRunDetail>(routes.adminRunStop(id), { method: "POST" }),
  setRunHidden: (id: string, hidden: boolean) =>
    request<AdminRunDetail>(routes.adminRun(id), {
      method: "PATCH",
      body: JSON.stringify({ hidden }),
    }),
  settings: () => request<AdminSettings>(routes.adminSettings()),
  saveSettings: (default_budget: Budget) =>
    request<AdminSettings>(routes.adminSettings(), {
      method: "PUT",
      body: JSON.stringify({ default_budget }),
    }),
  resetSettings: () => request<AdminSettings>(routes.adminSettings(), { method: "DELETE" }),
  audit: (q: { since_id?: number; limit?: number } = {}) =>
    request<AdminAudit>(`${routes.adminAudit()}${qs({ ...q })}`),
};

/** Download a file through fetch so the Authorization header is sent, then hand it to the browser. */
export async function downloadFile(path: string, filename: string): Promise<void> {
  const token = getStoredToken();
  const res = await fetch(apiUrl(env.apiBaseUrl, path), {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) {
    let detail: string | null = null;
    try {
      detail = detailOf(await res.json());
    } catch {
      detail = null;
    }
    throw new ApiError(res.status, detail ?? `${res.status} ${res.statusText}`, detail);
  }
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export const adminDownloads = {
  runs: (q: { status?: string; mode?: string } = {}) =>
    downloadFile(`${routes.adminExportRuns()}${qs({ ...q })}`, "sarvam-runs.csv"),
  costs: (days: 7 | 30 | 90) =>
    downloadFile(`${routes.adminExportCosts()}${qs({ days })}`, "sarvam-costs.csv"),
};

export type LawSource = {
  source_id: string;
  article: string;
  paragraph: string;
  item: string;
  subitem: string;
  title: string;
  content: string;
  highlight_text: string;
};

export type AskResponse = {
  answer: string;
  sources: LawSource[];
  method: string;
  retrieved_articles: string[];
  elapsed_ms: number;
  cache_hit: boolean;
  processing_ms: number;
  total_relevant: number;
  displayed_count: number;
  has_more: boolean;
  status: string;
  missing_fields: string[];
  request_id: string;
  model_usage: Record<string, number | null>;
  resolved_question: string;
};

export type ConversationHistoryItem = {
  question: string;
  answer: string;
  source_articles: string[];
};

export const BUSY_MESSAGE = "현재 사용량이 많습니다. 잠시 뒤에 다시 시도해 주세요.";

/** HTTP 오류. 429(사용량 많음)이면 busy=true, retryAfter는 서버가 알려 준 대기 초. */
export class ApiError extends Error {
  status: number;
  retryAfter: number | null;

  constructor(message: string, status: number, retryAfter: number | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.retryAfter = retryAfter;
  }

  get busy() {
    return this.status === 429;
  }
}

export async function errorFromResponse(response: Response): Promise<ApiError> {
  let message = response.status === 429 ? BUSY_MESSAGE : `요청에 실패했습니다. (${response.status})`;
  try {
    const payload = (await response.json()) as { detail?: unknown };
    if (typeof payload.detail === "string" && payload.detail) message = payload.detail;
  } catch {
    // JSON이 아닌 오류 응답에는 기본 메시지를 사용합니다.
  }
  const retryAfter = Number.parseInt(response.headers.get("Retry-After") ?? "", 10);
  return new ApiError(message, response.status, Number.isFinite(retryAfter) ? retryAfter : null);
}

/** 실패한 준수 점검의 error_code를 사람이 읽을 문장으로. */
export function complianceFailureText(errorCode: string | null) {
  if (errorCode === "rate_limited") return BUSY_MESSAGE;
  return `점검이 실패했습니다 (${errorCode ?? "알 수 없음"}). 잠시 뒤 다시 시도해 주세요.`;
}

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "/api").replace(/\/$/, "");

export function reportUrl(path: string) {
  return `${API_BASE_URL}${path}`;
}

export async function askLaw(
  question: string,
  refresh = false,
  history: ConversationHistoryItem[] = [],
  threadId?: string,
): Promise<AskResponse> {
  const response = await fetch(`${API_BASE_URL}/ask`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, refresh, history, thread_id: threadId }),
  });

  if (!response.ok) throw await errorFromResponse(response);

  return (await response.json()) as AskResponse;
}

export type ComplianceObligation = {
  article: string;
  title: string;
  applies: "해당" | "해당 가능" | "해당 없음" | "판단 정보 부족";
  reason: string;
  actions: string[];
  source_ids: string[];
};

export type ComplianceAssessment = {
  high_impact: "yes" | "no" | "uncertain";
  high_impact_categories: string[];
  is_generative: boolean;
  obligations: ComplianceObligation[];
  confidence: number;
  assumptions: string[];
  summary: string;
  disclaimer: string;
};

export type ComplianceRunStatus = "queued" | "running" | "awaiting_approval" | "completed" | "rejected" | "failed";

export type ComplianceRun = {
  run_id: string;
  status: ComplianceRunStatus;
  source_type: string;
  filename: string | null;
  high_impact: string | null;
  confidence: number | null;
  assessment: ComplianceAssessment | null;
  review: { status: string; reviewer?: string; comment?: string; reasons?: string[] } | null;
  review_request: { reasons: string[]; confidence: number; citation_errors: string[] } | null;
  report_url: string | null;
  error_code: string | null;
  title: string | null;
  created_at: string;
  updated_at: string;
  events_url: string;
};

async function parseJson<T>(response: Response): Promise<T> {
  if (!response.ok) throw await errorFromResponse(response);
  return (await response.json()) as T;
}

export async function startComplianceRun(description: string): Promise<ComplianceRun> {
  const response = await fetch(`${API_BASE_URL}/agents/compliance/runs`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ description }),
  });
  return parseJson<ComplianceRun>(response);
}

export async function uploadComplianceFile(file: File): Promise<ComplianceRun> {
  const form = new FormData();
  form.append("file", file);
  const response = await fetch(`${API_BASE_URL}/agents/compliance/runs/upload`, { method: "POST", body: form });
  return parseJson<ComplianceRun>(response);
}

export async function getComplianceRun(runId: string): Promise<ComplianceRun> {
  return parseJson<ComplianceRun>(await fetch(`${API_BASE_URL}/agents/compliance/runs/${runId}`));
}

export async function decideComplianceRun(runId: string, approved: boolean, reviewer: string, comment: string): Promise<ComplianceRun> {
  const response = await fetch(`${API_BASE_URL}/agents/compliance/runs/${runId}/approve`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ approved, reviewer, comment }),
  });
  return parseJson<ComplianceRun>(response);
}

export async function listComplianceRuns(limit = 30): Promise<ComplianceRun[]> {
  return parseJson<ComplianceRun[]>(await fetch(`${API_BASE_URL}/agents/compliance/runs?limit=${limit}`));
}

export async function deleteComplianceRun(runId: string): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/agents/compliance/runs/${runId}`, { method: "DELETE" });
  if (!response.ok) throw await errorFromResponse(response);
}

export function complianceEventsUrl(runId: string) {
  return `${API_BASE_URL}/agents/compliance/runs/${runId}/events`;
}

export type AnalyticsAnswer = {
  question: string;
  ok: boolean;
  sql: string;
  explanation: string;
  summary: string;
  chart_hint: "table" | "number" | "bar" | "line" | "pie";
  columns: string[];
  rows: unknown[][];
  attempts: number;
  errors: string[];
};

export async function askAnalytics(question: string): Promise<AnalyticsAnswer> {
  const response = await fetch(`${API_BASE_URL}/analytics/ask`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  });
  return parseJson<AnalyticsAnswer>(response);
}

export type ArticleNode = { id: string; title: string; chapter: string; cites: number; cited_by: number; text: string; known: boolean };
export type ReferenceEdge = { source: string; target: string; paragraphs: string[] };
export type ReferenceGraphData = { law_name: string; nodes: ArticleNode[]; edges: ReferenceEdge[] };

export async function getReferenceGraph(includeIsolated = false): Promise<ReferenceGraphData> {
  return parseJson<ReferenceGraphData>(await fetch(`${API_BASE_URL}/law/references/graph?include_isolated=${includeIsolated}`));
}

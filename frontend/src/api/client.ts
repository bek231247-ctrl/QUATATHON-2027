import { ContractError, toContract } from "./adapter";
import type { AccountExplanation, AnalyzeResponse } from "./types";

/** The only module that talks to the server. */

export const IS_MOCK = import.meta.env.VITE_USE_MOCK === "true";
const BASE = ((import.meta.env.VITE_API_URL as string | undefined) ?? "").replace(/\/$/, "");
const TIMEOUT = 120_000;

/** Real phases of the request, in order. */
export type Stage = "upload" | "score" | "read" | "build" | "done";
export type OnStage = (stage: Stage, progress?: number) => void;

export class ApiError extends Error {
  details: string[];
  constructor(message: string, details: string[] = []) {
    super(message);
    this.details = details;
  }
}

export function analyze(file: File, onStage: OnStage, signal: AbortSignal): Promise<AnalyzeResponse> {
  return IS_MOCK ? analyzeMock(onStage, signal) : analyzeHttp(file, onStage, signal);
}

/** Optional backend call for ethical draft account explanation; returns null to use local fallback. */
export async function explainAccount(
  accountId: string,
  jobId?: string,
  review?: { status?: string; note?: string },
): Promise<AccountExplanation | null> {
  if (IS_MOCK) return null;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 15_000);
  try {
    const resp = await fetch(`${BASE}/api/assistant/explain-account`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        account_id: accountId,
        ...(jobId ? { job_id: jobId } : {}),
        ...(review?.status ? { analyst_status: review.status } : {}),
        ...(review?.note ? { analyst_note: review.note } : {}),
      }),
      signal: controller.signal,
    });
    if (!resp.ok) return null;
    const data = (await resp.json()) as Partial<AccountExplanation>;
    if (!data || typeof data.summary !== "string" || !data.summary.trim()) return null;
    return {
      account_id: data.account_id ?? accountId,
      is_draft: true,
      source: data.source === "llm" ? "llm" : "deterministic_fallback",
      disclaimer: data.disclaimer ?? "Черновик подсказки для аналитика. Решение принимает человек.",
      summary: data.summary,
      risk_score: typeof data.risk_score === "number" ? data.risk_score : 0,
      risk_level: data.risk_level ?? "low",
      reasons: Array.isArray(data.reasons) ? data.reasons : [],
      neighbors: Array.isArray(data.neighbors) ? data.neighbors : [],
      transaction_ids: Array.isArray(data.transaction_ids) ? data.transaction_ids : [],
      community_id: data.community_id ?? null,
    };
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

function build(body: unknown, onStage: OnStage): AnalyzeResponse {
  onStage("build");
  try {
    const result = toContract(body);
    onStage("done");
    return result;
  } catch (e) {
    throw new ApiError("Ответ сервера не соответствует контракту", [
      e instanceof ContractError ? e.message : "не удалось разобрать структуру ответа",
    ]);
  }
}

// XMLHttpRequest, unlike fetch, reports upload progress and each phase of the request.
function analyzeHttp(file: File, onStage: OnStage, signal: AbortSignal): Promise<AnalyzeResponse> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${BASE}/api/analyze`);
    xhr.timeout = TIMEOUT;
    xhr.upload.onloadstart = () => onStage("upload", 0);
    xhr.upload.onprogress = (e) => e.lengthComputable && onStage("upload", e.loaded / e.total);
    xhr.upload.onload = () => onStage("score");
    xhr.onreadystatechange = () => {
      if (xhr.readyState === XMLHttpRequest.LOADING && xhr.status === 200) onStage("read");
    };
    xhr.onerror = () => reject(unavailable());
    xhr.ontimeout = () => reject(new ApiError("Сервер не ответил за две минуты", ["Попробуйте ещё раз или загрузите файл меньше."]));
    xhr.onabort = () => reject(new DOMException("Отменено", "AbortError"));
    xhr.onload = () => {
      let body: unknown = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        // Handled below: a non-JSON reply is either a proxy error or a broken server.
      }
      if (xhr.status !== 200) return reject(httpError(xhr.status, body));
      try {
        resolve(build(body, onStage));
      } catch (e) {
        reject(e);
      }
    };
    signal.addEventListener("abort", () => xhr.abort(), { once: true });
    const form = new FormData();
    form.append("file", file);
    xhr.send(form);
  });
}

/** Replays a stored reply of the real engine through the same stages. */
async function analyzeMock(onStage: OnStage, signal: AbortSignal): Promise<AnalyzeResponse> {
  const pause = (ms: number) =>
    new Promise<void>((resolve, reject) => {
      const timer = setTimeout(resolve, ms);
      signal.addEventListener("abort", () => {
        clearTimeout(timer);
        reject(new DOMException("Отменено", "AbortError"));
      }, { once: true });
    });
  for (const part of [0, 0.35, 0.7, 1]) {
    onStage("upload", part);
    await pause(120);
  }
  onStage("score");
  await pause(700);
  onStage("read");
  const { default: body } = await import("./mock/analyze.json");
  await pause(250);
  return build(body, onStage);
}

const unavailable = () =>
  new ApiError("Сервер анализа не отвечает", [
    "Запустите его из корня проекта: python -m uvicorn backend.main:app --port 8000",
  ]);

const KNOWN: [RegExp, string][] = [
  [/Missing required CSV columns/, "В файле не хватает обязательных колонок"],
  [/invalid transaction rows/, "Сервер нашёл ошибки в строках файла"],
  [/must be UTF-8/, "Файл сохранён не в UTF-8"],
  [/no transaction rows/, "В файле нет ни одной операции"],
  [/is empty/, "Файл пустой"],
];

export function httpError(status: number, body: unknown): ApiError {
  const detail = (body as { detail?: Record<string, unknown> } | null)?.detail;
  const raw = typeof detail?.error === "string" ? detail.error : "";
  const details: string[] = [];
  if (Array.isArray(detail?.missing_columns)) details.push(`Добавьте: ${detail.missing_columns.join(", ")}`);
  if (Array.isArray(detail?.row_errors)) {
    for (const r of detail.row_errors as { row: number; errors: string[] }[]) {
      details.push(`Строка ${r.row}: ${r.errors.join("; ")}`);
    }
  }
  const known = KNOWN.find(([re]) => re.test(raw))?.[1];
  if (known) return new ApiError(known, details);
  // The dev proxy answers with a bare 5xx when nothing listens on the backend port.
  if (status >= 500 && !raw) return unavailable();
  return new ApiError(`Сервер вернул ошибку ${status}`, raw ? [raw, ...details] : details);
}

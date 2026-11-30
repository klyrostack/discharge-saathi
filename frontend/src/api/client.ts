import type {
  CarePlanUpsertRequest,
  DashboardSnapshot,
  HealthResponse,
  WhatsAppSummary,
} from "../types/care";

export const DEFAULT_API_BASE_URL = "http://localhost:8000";
export const API_TIMEOUT_MS = 18_000;
export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;

export interface ApiErrorOptions {
  code: string;
  status?: number | null;
  isTimeout?: boolean;
  isNetworkError?: boolean;
}

/** Normalized API error thrown for HTTP failures, timeouts, and network outages. */
export class ApiError extends Error {
  readonly code: string;
  readonly status: number | null;
  readonly isTimeout: boolean;
  readonly isNetworkError: boolean;

  constructor(message: string, options: ApiErrorOptions) {
    super(message);
    this.name = "ApiError";
    this.code = options.code;
    this.status = options.status ?? null;
    this.isTimeout = options.isTimeout ?? false;
    this.isNetworkError = options.isNetworkError ?? false;
  }
}

/** Validates VITE_API_BASE_URL so only clean http:// or https:// origins are used. */
export function resolveApiBaseUrl(rawUrl?: string): string {
  const candidate = (rawUrl ?? import.meta.env.VITE_API_BASE_URL ?? "").trim();
  if (!candidate) {
    return DEFAULT_API_BASE_URL;
  }

  let parsed: URL;
  try {
    parsed = new URL(candidate);
  } catch {
    throw new ApiError("Configured API base URL is invalid.", {
      code: "INVALID_API_URL",
    });
  }

  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    throw new ApiError("API base URL must use http:// or https:// protocol.", {
      code: "INVALID_API_URL",
    });
  }

  if (parsed.username || parsed.password || parsed.search || parsed.hash) {
    throw new ApiError(
      "API base URL cannot contain embedded credentials, query parameters, or fragments.",
      { code: "INVALID_API_URL" },
    );
  }

  const normalizedPath = parsed.pathname.replace(/\/+$/, "");
  return `${parsed.origin}${normalizedPath}`;
}

export interface ApiFetchOptions extends RequestInit {
  timeoutMs?: number;
  baseUrl?: string;
}

function linkAbortSignals(
  controller: AbortController,
  externalSignal?: AbortSignal | null,
): () => void {
  if (!externalSignal) {
    return () => {};
  }
  if (externalSignal.aborted) {
    controller.abort(externalSignal.reason);
    return () => {};
  }
  const onExternalAbort = () => controller.abort(externalSignal.reason);
  externalSignal.addEventListener("abort", onExternalAbort, { once: true });
  return () => externalSignal.removeEventListener("abort", onExternalAbort);
}

function parseErrorBody(rawText: string, status: number): { message: string; code: string } {
  if (!rawText.trim()) {
    return { message: `Request failed with status ${status}`, code: `HTTP_${status}` };
  }
  try {
    const parsed = JSON.parse(rawText) as Record<string, unknown>;
    if (typeof parsed.error === "string") {
      return {
        message: parsed.error,
        code: typeof parsed.code === "string" ? parsed.code : `HTTP_${status}`,
      };
    }
    if (typeof parsed.detail === "string") {
      return { message: parsed.detail, code: `HTTP_${status}` };
    }
  } catch {
    // Non-JSON proxy or server error body; return sanitized status summary.
  }
  return { message: `Request failed with status ${status}`, code: `HTTP_${status}` };
}

function isAbortError(error: unknown): boolean {
  return (
    typeof error === "object" &&
    error !== null &&
    "name" in error &&
    (error as { name: unknown }).name === "AbortError"
  );
}

/**
 * Typed fetch wrapper with 18s AbortController timeout and structured error mapping.
 */
export async function apiFetch<T>(path: string, options: ApiFetchOptions = {}): Promise<T> {
  const { timeoutMs = API_TIMEOUT_MS, baseUrl, signal, headers, body, ...rest } = options;
  const resolvedBase = resolveApiBaseUrl(baseUrl);
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const targetUrl = `${resolvedBase}${normalizedPath}`;

  const controller = new AbortController();
  let timedOut = false;
  const cleanupExternalSignal = linkAbortSignals(controller, signal);
  const timerId = globalThis.setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  const mergedHeaders = new Headers(headers);
  mergedHeaders.set("Accept", "application/json");
  if (typeof body === "string" && !mergedHeaders.has("Content-Type")) {
    mergedHeaders.set("Content-Type", "application/json");
  }

  try {
    const response = await fetch(targetUrl, {
      ...rest,
      body,
      headers: mergedHeaders,
      signal: controller.signal,
    });

    const rawText = await response.text();
    if (!response.ok) {
      const normalized = parseErrorBody(rawText, response.status);
      throw new ApiError(normalized.message, {
        code: normalized.code,
        status: response.status,
      });
    }

    if (!rawText.trim()) {
      throw new ApiError("Server returned an empty JSON response.", {
        code: "EMPTY_RESPONSE",
        status: response.status,
      });
    }

    try {
      return JSON.parse(rawText) as T;
    } catch {
      throw new ApiError("Server returned malformed JSON.", {
        code: "INVALID_JSON",
        status: response.status,
      });
    }
  } catch (error) {
    if (error instanceof ApiError) {
      throw error;
    }
    if (isAbortError(error)) {
      throw new ApiError(
        timedOut ? "Request timed out after 18 seconds." : "Request was cancelled.",
        { code: timedOut ? "TIMEOUT" : "ABORTED", isTimeout: timedOut },
      );
    }
    throw new ApiError("Unable to reach the DischargeSaathi backend API.", {
      code: "NETWORK_ERROR",
      isNetworkError: true,
    });
  } finally {
    globalThis.clearTimeout(timerId);
    cleanupExternalSignal();
  }
}

export interface FileValidationRule {
  maxBytes?: number;
  allowedExtensions: readonly string[];
  allowedMimeTypes?: readonly string[];
}

/** Validates file size and extension/type on the client before sending multipart uploads. */
export function validateUploadFile(file: File, rule: FileValidationRule): void {
  const maxBytes = rule.maxBytes ?? MAX_UPLOAD_BYTES;
  if (file.size <= 0) {
    throw new ApiError("Selected file is empty.", { code: "EMPTY_FILE" });
  }
  if (file.size > maxBytes) {
    throw new ApiError(
      `File size exceeds ${(maxBytes / (1024 * 1024)).toFixed(0)} MB safety limit.`,
      { code: "FILE_TOO_LARGE" },
    );
  }

  const lowerName = file.name.toLowerCase();
  const matchesExtension = rule.allowedExtensions.some((ext) =>
    lowerName.endsWith(ext.toLowerCase()),
  );
  const matchesMime =
    !rule.allowedMimeTypes ||
    file.type === "" ||
    rule.allowedMimeTypes.some((mime) => file.type.toLowerCase().startsWith(mime.toLowerCase()));

  if (!matchesExtension || !matchesMime) {
    throw new ApiError(
      `Unsupported file format. Allowed: ${rule.allowedExtensions.join(", ")}`,
      { code: "UNSUPPORTED_FILE_TYPE" },
    );
  }
}

export function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return apiFetch<HealthResponse>("/api/health", { method: "GET", signal });
}

export function fetchDashboard(patientId: string, signal?: AbortSignal): Promise<DashboardSnapshot> {
  return apiFetch<DashboardSnapshot>(
    `/api/patients/${encodeURIComponent(patientId)}/dashboard`,
    { method: "GET", signal },
  );
}

export function resetDemoSession(signal?: AbortSignal): Promise<DashboardSnapshot> {
  return apiFetch<DashboardSnapshot>("/api/demo/reset", {
    method: "POST",
    signal,
  });
}

export function upsertCarePlan(
  patientId: string,
  payload: CarePlanUpsertRequest,
  signal?: AbortSignal,
): Promise<DashboardSnapshot> {
  return apiFetch<DashboardSnapshot>(
    `/api/patients/${encodeURIComponent(patientId)}/care-plan`,
    {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    },
  );
}

export function fetchWhatsAppSummary(
  patientId: string,
  signal?: AbortSignal,
): Promise<WhatsAppSummary> {
  return apiFetch<WhatsAppSummary>(
    `/api/patients/${encodeURIComponent(patientId)}/whatsapp-summary`,
    { method: "GET", signal },
  );
}

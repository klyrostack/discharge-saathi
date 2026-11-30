import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  DEFAULT_API_BASE_URL,
  MAX_UPLOAD_BYTES,
  apiFetch,
  resolveApiBaseUrl,
  validateUploadFile,
} from "../client";

describe("API Client Foundation", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  it("validates http and https URLs and rejects unsafe protocols", () => {
    expect(resolveApiBaseUrl("")).toBe(DEFAULT_API_BASE_URL);
    expect(resolveApiBaseUrl("http://localhost:8000/")).toBe("http://localhost:8000");
    expect(resolveApiBaseUrl("https://api.dischargesaathi.in/v1/")).toBe(
      "https://api.dischargesaathi.in/v1",
    );

    expect(() => resolveApiBaseUrl("javascript:alert(1)")).toThrowError(ApiError);
    expect(() => resolveApiBaseUrl("ftp://files.example.com")).toThrowError(
      /http:\/\/ or https:\/\//i,
    );
    expect(() => resolveApiBaseUrl("https://user:secret@example.com")).toThrowError(
      /credentials/i,
    );
  });

  it("normalizes backend JSON ErrorResponse payloads cleanly", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          error: "Patient care plan not found.",
          code: "PATIENT_NOT_FOUND",
        }),
        { status: 404, headers: { "Content-Type": "application/json" } },
      ),
    );

    await expect(apiFetch("/api/patients/missing/dashboard")).rejects.toMatchObject({
      name: "ApiError",
      status: 404,
      code: "PATIENT_NOT_FOUND",
      message: "Patient care plan not found.",
    });
  });

  it("maps network failures and AbortController timeouts cleanly", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));
    await expect(apiFetch("/api/health")).rejects.toMatchObject({
      code: "NETWORK_ERROR",
      isNetworkError: true,
    });

    vi.useFakeTimers();
    vi.spyOn(globalThis, "fetch").mockImplementation(
      (_url, init) =>
        new Promise((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () => {
            reject(new DOMException("Aborted", "AbortError"));
          });
        }),
    );

    const pending = apiFetch("/api/health", { timeoutMs: 250 });
    const expectation = expect(pending).rejects.toMatchObject({
      code: "TIMEOUT",
      isTimeout: true,
    });
    await vi.advanceTimersByTimeAsync(260);
    await expectation;
  });

  it("validates upload size and extension before network calls", () => {
    const validPdf = new File(["%PDF-1.4 content"], "discharge.pdf", {
      type: "application/pdf",
    });
    expect(() =>
      validateUploadFile(validPdf, {
        allowedExtensions: [".pdf", ".jpg", ".jpeg", ".png", ".webp"],
      }),
    ).not.toThrow();

    const oversized = new File([new Uint8Array(MAX_UPLOAD_BYTES + 1)], "huge.png", {
      type: "image/png",
    });
    expect(() =>
      validateUploadFile(oversized, { allowedExtensions: [".png"] }),
    ).toThrowError(/exceeds 10 MB/i);

    const badExt = new File(["MZ"], "malware.exe", {
      type: "application/x-msdownload",
    });
    expect(() =>
      validateUploadFile(badExt, { allowedExtensions: [".pdf", ".png"] }),
    ).toThrowError(/Unsupported file format/i);
  });
});

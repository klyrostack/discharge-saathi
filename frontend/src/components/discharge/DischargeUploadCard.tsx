import { useEffect, useRef, useState, type ChangeEvent, type DragEvent } from "react";
import { AlertTriangle, FileUp, Loader2, RefreshCw, XCircle } from "lucide-react";
import { parseDischargeDocument } from "../../api/client";
import type { ParsedDischargePlan } from "../../types/care";

export interface DischargeUploadCardProps {
  onPlanParsed: (plan: ParsedDischargePlan) => void;
}

/**
 * Drag-and-drop & file-picker card accepting hospital discharge PDF/JPEG/PNG/WEBP
 * (max 10 MB) and streaming extracted rules from `POST /api/parse-discharge`.
 */
export function DischargeUploadCard({ onPlanParsed }: DischargeUploadCardProps) {
  const [isDragging, setIsDragging] = useState<boolean>(false);
  const [isParsing, setIsParsing] = useState<boolean>(false);
  const [selectedFileName, setSelectedFileName] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const lastFileRef = useRef<File | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const isMountedRef = useRef<boolean>(true);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
      abortControllerRef.current?.abort();
    };
  }, []);

  const uploadAndParse = async (file: File) => {
    abortControllerRef.current?.abort();
    const controller = new AbortController();
    abortControllerRef.current = controller;

    lastFileRef.current = file;
    setSelectedFileName(file.name);
    setErrorMessage(null);
    setIsParsing(true);

    try {
      const parsed = await parseDischargeDocument(file, controller.signal);
      if (!isMountedRef.current) {
        return;
      }
      onPlanParsed(parsed);
    } catch (caught) {
      const isAbort =
        typeof caught === "object" &&
        caught !== null &&
        "name" in caught &&
        (caught as { name: unknown }).name === "AbortError";

      if (!isAbort && isMountedRef.current) {
        const message =
          caught instanceof Error
            ? caught.message
            : "Discharge summary parse karne mein dikkat aayi.";
        setErrorMessage(message);
      }
    } finally {
      abortControllerRef.current = null;
      if (isMountedRef.current) {
        setIsParsing(false);
      }
    }
  };

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const picked = event.target.files?.[0];
    event.target.value = "";
    if (!picked) {
      return;
    }
    void uploadAndParse(picked);
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setIsDragging(false);
    const dropped = event.dataTransfer.files?.[0];
    if (!dropped) {
      return;
    }
    void uploadAndParse(dropped);
  };

  const handleCancel = () => {
    abortControllerRef.current?.abort();
    abortControllerRef.current = null;
    setIsParsing(false);
  };

  return (
    <section
      aria-label="Upload Hospital Discharge Summary"
      className="rounded-xl border border-slate-200 bg-white p-4"
    >
      <div className="flex items-center gap-2 text-slate-950">
        <FileUp className="h-5 w-5 text-emerald-700" aria-hidden="true" />
        <h3 className="text-base font-bold">
          Upload Hospital Discharge Summary (PDF or Photo)
        </h3>
      </div>
      <p className="mt-1 text-sm text-slate-700">
        Accepts `.pdf`, `.jpg`, `.jpeg`, `.png`, `.webp` (max 10 MB). Always review
        extracted rules below before activating.
      </p>

      <input
        ref={fileInputRef}
        type="file"
        accept=".pdf,application/pdf,.jpg,.jpeg,image/jpeg,.png,image/png,.webp,image/webp"
        data-testid="discharge-file-input"
        onChange={handleFileChange}
        className="sr-only"
      />

      <div
        onDragOver={(e) => {
          e.preventDefault();
          setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={handleDrop}
        data-testid="discharge-dropzone"
        className={`mt-3 flex flex-col items-center justify-center rounded-xl border-2 border-dashed p-5 text-center transition ${
          isDragging
            ? "border-emerald-700 bg-emerald-50"
            : "border-slate-300 bg-slate-50"
        }`}
      >
        {isParsing ? (
          <div className="flex flex-col items-center gap-2">
            <Loader2
              className="h-7 w-7 animate-spin text-emerald-700"
              aria-hidden="true"
            />
            <p className="text-sm font-bold text-slate-900">
              Reading medicines, dose windows, oxygen rules &amp; red flags...
            </p>
            {selectedFileName && (
              <p className="text-xs text-slate-600">{selectedFileName}</p>
            )}
            <button
              type="button"
              onClick={handleCancel}
              className="mt-1 inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-bold text-slate-800 hover:bg-slate-100"
            >
              <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Cancel</span>
            </button>
          </div>
        ) : (
          <>
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              data-testid="select-discharge-file-btn"
              className="inline-flex min-h-[44px] items-center gap-2 rounded-xl bg-slate-900 px-4 py-2 text-sm font-bold text-white transition hover:bg-slate-800"
            >
              <FileUp className="h-4 w-4" aria-hidden="true" />
              <span>Choose Discharge PDF / Image</span>
            </button>
            <p className="mt-2 text-xs text-slate-600">
              Or drag and drop file here {selectedFileName ? `(Last: ${selectedFileName})` : ""}
            </p>
          </>
        )}
      </div>

      {errorMessage && (
        <div
          role="alert"
          data-testid="discharge-upload-error"
          className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-rose-300 bg-rose-50 px-3 py-2.5 text-sm font-medium text-rose-950"
        >
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0 text-rose-700" aria-hidden="true" />
            <span>{errorMessage}</span>
          </div>
          {lastFileRef.current && !isParsing && (
            <button
              type="button"
              onClick={() => {
                if (lastFileRef.current) {
                  void uploadAndParse(lastFileRef.current);
                }
              }}
              className="inline-flex items-center gap-1 rounded-lg border border-rose-700 bg-white px-2.5 py-1 text-xs font-bold text-rose-900 hover:bg-rose-100"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Retry</span>
            </button>
          )}
        </div>
      )}
    </section>
  );
}

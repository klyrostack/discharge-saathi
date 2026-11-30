import { useEffect } from "react";
import { Loader2, Mic, Square, XCircle } from "lucide-react";
import type { RecorderStatus } from "../../hooks/useAudioRecorder";

export interface BigMicButtonProps {
  status: RecorderStatus;
  durationMs: number;
  onStart: () => void;
  onStop: () => void;
  onCancel: () => void;
  enableSpaceShortcut?: boolean;
}

function formatDurationSeconds(ms: number): string {
  const totalSeconds = Math.max(0, Math.floor(ms / 1000));
  const padded = String(totalSeconds).padStart(2, "0");
  return `0:${padded} / 0:30`;
}

function isInteractiveElement(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) {
    return false;
  }
  if (target.isContentEditable) {
    return true;
  }
  const tag = target.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || tag === "BUTTON" || tag === "A") {
    return true;
  }
  const role = target.getAttribute("role");
  return role === "button" || role === "tab" || role === "radio" || role === "switch";
}

/**
 * Giant 120x120 circular Tap-to-Start / Tap-to-Stop senior microphone centerpiece.
 */
export function BigMicButton({
  status,
  durationMs,
  onStart,
  onStop,
  onCancel,
  enableSpaceShortcut = true,
}: BigMicButtonProps) {
  const isRecording = status === "recording";
  const isProcessing = status === "processing";
  const isRequesting = status === "requesting_permission";
  const isBusy = isProcessing || isRequesting;

  useEffect(() => {
    if (!enableSpaceShortcut) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.code !== "Space" || event.repeat) {
        return;
      }
      if (isInteractiveElement(event.target)) {
        return;
      }
      if (isBusy) {
        return;
      }
      event.preventDefault();
      if (isRecording) {
        onStop();
      } else {
        onStart();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [enableSpaceShortcut, isBusy, isRecording, onStart, onStop]);

  const handlePrimaryPress = () => {
    if (isBusy) {
      return;
    }
    if (isRecording) {
      onStop();
      return;
    }
    onStart();
  };

  let primaryLabel = "Bolo / بولیں / Speak";
  if (isRequesting) {
    primaryLabel = "Mic chalu ho raha hai...";
  } else if (isRecording) {
    primaryLabel = "Sun raha hoon... Tap to Stop";
  } else if (isProcessing) {
    primaryLabel = "Check kar raha hoon...";
  }

  return (
    <div className="flex flex-col items-center gap-4 py-2">
      <div className="relative flex items-center justify-center">
        {isRecording && (
          <span
            aria-hidden="true"
            className="absolute h-[144px] w-[144px] animate-ping rounded-full bg-rose-400/50"
          />
        )}
        <button
          type="button"
          onClick={handlePrimaryPress}
          disabled={isBusy}
          aria-pressed={isRecording}
          aria-label={primaryLabel}
          data-testid="big-mic-button"
          className={`relative z-10 flex h-[120px] w-[120px] flex-col items-center justify-center rounded-full border-4 shadow-xl transition focus-visible:ring-4 focus-visible:ring-emerald-400 ${
            isRecording
              ? "border-rose-950 bg-rose-700 text-white hover:bg-rose-800"
              : isProcessing
                ? "border-slate-900 bg-slate-800 text-white"
                : isRequesting
                  ? "border-amber-800 bg-amber-600 text-slate-950"
                  : "border-emerald-950 bg-emerald-700 text-white hover:bg-emerald-800"
          } disabled:cursor-wait`}
        >
          {isProcessing ? (
            <Loader2 className="h-12 w-12 animate-spin" aria-hidden="true" />
          ) : isRecording ? (
            <Square className="h-10 w-10 fill-current" aria-hidden="true" />
          ) : (
            <Mic className="h-12 w-12" aria-hidden="true" />
          )}
        </button>
      </div>

      <p
        data-testid="mic-status-label"
        className="text-center text-2xl font-extrabold leading-snug text-slate-950"
      >
        {primaryLabel}
      </p>

      {isRecording && (
        <div
          data-testid="mic-duration-badge"
          className="inline-flex items-center gap-2 rounded-full border-2 border-rose-700 bg-rose-50 px-4 py-1.5 text-xl font-bold text-rose-950"
        >
          <span className="h-3 w-3 animate-pulse rounded-full bg-rose-700" aria-hidden="true" />
          <span>{formatDurationSeconds(durationMs)}</span>
        </div>
      )}

      {(isRecording || isProcessing || isRequesting) && (
        <button
          type="button"
          onClick={onCancel}
          data-testid="mic-cancel-button"
          className="inline-flex min-h-[64px] items-center justify-center gap-2 rounded-2xl border-2 border-slate-400 bg-slate-100 px-6 py-3 text-xl font-bold text-slate-950 transition hover:bg-slate-200"
        >
          <XCircle className="h-6 w-6 shrink-0" aria-hidden="true" />
          <span>Cancel</span>
        </button>
      )}
    </div>
  );
}

import { useCallback, useEffect, useRef, useState } from "react";

export type RecorderStatus =
  | "idle"
  | "requesting_permission"
  | "recording"
  | "processing"
  | "error";

export type RecorderErrorCode =
  | "PERMISSION_DENIED"
  | "NO_MICROPHONE"
  | "UNSUPPORTED_BROWSER"
  | "TOO_SHORT"
  | "EMPTY_AUDIO"
  | "SUBMIT_FAILED"
  | "RECORDER_ERROR";

export interface RecorderError {
  code: RecorderErrorCode;
  message: string;
  isPermissionBlocked: boolean;
  isHardwareMissing: boolean;
}

export const MIN_RECORDING_DURATION_MS = 400;
export const MAX_RECORDING_DURATION_MS = 30_000;

export const MIC_AUDIO_CONSTRAINTS: MediaTrackConstraints = {
  echoCancellation: true,
  noiseSuppression: true,
  autoGainControl: true,
};

export const AUDIO_MIME_CANDIDATES = [
  "audio/webm;codecs=opus",
  "audio/webm",
  "audio/mp4",
] as const;

export function selectSupportedAudioMimeType(): string {
  if (typeof MediaRecorder === "undefined") {
    return "";
  }
  if (typeof MediaRecorder.isTypeSupported !== "function") {
    return "";
  }
  for (const candidate of AUDIO_MIME_CANDIDATES) {
    if (MediaRecorder.isTypeSupported(candidate)) {
      return candidate;
    }
  }
  return "";
}

function stopMediaStream(stream: MediaStream | null): void {
  if (!stream) {
    return;
  }
  for (const track of stream.getTracks()) {
    try {
      track.stop();
    } catch {
      // Ignore already-stopped tracks safely.
    }
  }
}

function sanitizeErrorText(raw: string, fallback: string): string {
  const cleaned = raw.replace(/[\r\n\t]+/g, " ").replace(/[<>]/g, "").trim();
  if (!cleaned) {
    return fallback;
  }
  return cleaned.length > 200 ? `${cleaned.slice(0, 197)}...` : cleaned;
}

function isAbortError(error: unknown): boolean {
  return (
    typeof error === "object" &&
    error !== null &&
    "name" in error &&
    (error as { name: unknown }).name === "AbortError"
  );
}

function mapMediaError(error: unknown): RecorderError {
  const errorName =
    typeof error === "object" && error !== null && "name" in error
      ? String((error as { name: unknown }).name)
      : "";
  const rawMessage = error instanceof Error ? error.message : "";

  if (
    errorName === "NotAllowedError" ||
    errorName === "PermissionDeniedError" ||
    errorName === "SecurityError"
  ) {
    return {
      code: "PERMISSION_DENIED",
      message:
        "Microphone permission blocked hai. Browser settings mein Mic allow karein ya neeche Sample Voice Clips use karein.",
      isPermissionBlocked: true,
      isHardwareMissing: false,
    };
  }

  if (
    errorName === "NotFoundError" ||
    errorName === "DevicesNotFoundError" ||
    errorName === "NotReadableError"
  ) {
    return {
      code: "NO_MICROPHONE",
      message:
        "Microphone nahi mila. Mic connect karein ya neeche Sample Voice Clips se test karein.",
      isPermissionBlocked: false,
      isHardwareMissing: true,
    };
  }

  return {
    code: "RECORDER_ERROR",
    message: sanitizeErrorText(
      rawMessage,
      "Audio recording shuru karne mein dikkat aayi. Dubara koshish karein.",
    ),
    isPermissionBlocked: false,
    isHardwareMissing: false,
  };
}

export interface UseAudioRecorderOptions {
  onAudioCaptured?: (
    blob: Blob,
    durationMs: number,
    signal: AbortSignal,
  ) => Promise<void>;
  minDurationMs?: number;
  maxDurationMs?: number;
}

export interface UseAudioRecorderResult {
  status: RecorderStatus;
  durationMs: number;
  mimeType: string;
  mediaStream: MediaStream | null;
  error: RecorderError | null;
  startRecording: () => Promise<void>;
  stopRecording: () => void;
  cancelRecording: () => void;
  clearError: () => void;
}

/**
 * Cross-browser MediaRecorder engine for senior zero-keyboard voice capture.
 */
export function useAudioRecorder(
  options: UseAudioRecorderOptions = {},
): UseAudioRecorderResult {
  const {
    onAudioCaptured,
    minDurationMs = MIN_RECORDING_DURATION_MS,
    maxDurationMs = MAX_RECORDING_DURATION_MS,
  } = options;

  const [status, setStatus] = useState<RecorderStatus>("idle");
  const [durationMs, setDurationMs] = useState<number>(0);
  const [mimeType, setMimeType] = useState<string>("");
  const [mediaStream, setMediaStream] = useState<MediaStream | null>(null);
  const [error, setError] = useState<RecorderError | null>(null);

  const isMountedRef = useRef<boolean>(true);
  const isSubmittingRef = useRef<boolean>(false);
  const isRequestingRef = useRef<boolean>(false);
  const cancelPendingPermissionRef = useRef<boolean>(false);
  const discardOnStopRef = useRef<boolean>(false);

  const streamRef = useRef<MediaStream | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const startedAtRef = useRef<number>(0);
  const selectedMimeRef = useRef<string>("");

  const tickTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const maxTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const submitAbortRef = useRef<AbortController | null>(null);
  const onAudioCapturedRef = useRef(onAudioCaptured);

  useEffect(() => {
    onAudioCapturedRef.current = onAudioCaptured;
  }, [onAudioCaptured]);

  const clearTimers = useCallback(() => {
    if (tickTimerRef.current !== null) {
      globalThis.clearInterval(tickTimerRef.current);
      tickTimerRef.current = null;
    }
    if (maxTimerRef.current !== null) {
      globalThis.clearTimeout(maxTimerRef.current);
      maxTimerRef.current = null;
    }
  }, []);

  const releaseStream = useCallback(() => {
    stopMediaStream(streamRef.current);
    streamRef.current = null;
    if (isMountedRef.current) {
      setMediaStream(null);
    }
  }, []);

  const finalizeAudioStop = useCallback(async () => {
    clearTimers();
    const activeRecorder = recorderRef.current;
    recorderRef.current = null;
    releaseStream();

    const shouldDiscard = discardOnStopRef.current;
    discardOnStopRef.current = false;
    const chunks = chunksRef.current;
    chunksRef.current = [];

    if (!isMountedRef.current || shouldDiscard) {
      return;
    }

    const elapsedMs = Math.max(0, Date.now() - startedAtRef.current);
    setDurationMs(elapsedMs);

    if (elapsedMs < minDurationMs) {
      setStatus("error");
      setError({
        code: "TOO_SHORT",
        message: "Bahut chhota tap tha — kam se kam 1 second bolkar rukein.",
        isPermissionBlocked: false,
        isHardwareMissing: false,
      });
      return;
    }

    const resolvedMime =
      activeRecorder?.mimeType ||
      selectedMimeRef.current ||
      chunks[0]?.type ||
      "audio/webm";
    const audioBlob = new Blob(chunks, { type: resolvedMime });

    if (audioBlob.size <= 0) {
      setStatus("error");
      setError({
        code: "EMPTY_AUDIO",
        message: "Awaaz record nahi ho paayi. Mic ke paas bolkar dubara try karein.",
        isPermissionBlocked: false,
        isHardwareMissing: false,
      });
      return;
    }

    const handler = onAudioCapturedRef.current;
    if (!handler) {
      setStatus("idle");
      return;
    }

    if (isSubmittingRef.current) {
      return;
    }

    isSubmittingRef.current = true;
    const controller = new AbortController();
    submitAbortRef.current = controller;
    setStatus("processing");

    try {
      await handler(audioBlob, elapsedMs, controller.signal);
      if (isMountedRef.current) {
        setStatus("idle");
        setError(null);
      }
    } catch (caught) {
      if (!isMountedRef.current) {
        return;
      }
      if (isAbortError(caught)) {
        setStatus("idle");
        return;
      }
      const message =
        caught instanceof Error
          ? sanitizeErrorText(caught.message, "Voice request failed. Please retry.")
          : "Voice request failed. Please retry.";
      setStatus("error");
      setError({
        code: "SUBMIT_FAILED",
        message,
        isPermissionBlocked: false,
        isHardwareMissing: false,
      });
    } finally {
      isSubmittingRef.current = false;
      submitAbortRef.current = null;
    }
  }, [clearTimers, minDurationMs, releaseStream]);

  const stopRecording = useCallback(() => {
    if (isRequestingRef.current) {
      cancelPendingPermissionRef.current = true;
      return;
    }
    const recorder = recorderRef.current;
    if (!recorder || recorder.state === "inactive") {
      return;
    }
    clearTimers();
    try {
      recorder.stop();
    } catch {
      void finalizeAudioStop();
    }
  }, [clearTimers, finalizeAudioStop]);

  const cancelRecording = useCallback(() => {
    cancelPendingPermissionRef.current = isRequestingRef.current;
    clearTimers();

    if (submitAbortRef.current) {
      submitAbortRef.current.abort();
      submitAbortRef.current = null;
      isSubmittingRef.current = false;
    }

    const recorder = recorderRef.current;
    if (recorder && recorder.state !== "inactive") {
      discardOnStopRef.current = true;
      try {
        recorder.stop();
      } catch {
        discardOnStopRef.current = false;
        recorderRef.current = null;
        chunksRef.current = [];
        releaseStream();
      }
    } else {
      recorderRef.current = null;
      chunksRef.current = [];
      releaseStream();
    }

    if (isMountedRef.current) {
      setDurationMs(0);
      setError(null);
      setStatus("idle");
    }
  }, [clearTimers, releaseStream]);

  const startRecording = useCallback(async () => {
    if (
      isRequestingRef.current ||
      isSubmittingRef.current ||
      recorderRef.current?.state === "recording"
    ) {
      return;
    }

    if (
      typeof navigator === "undefined" ||
      !navigator.mediaDevices?.getUserMedia ||
      typeof MediaRecorder === "undefined"
    ) {
      setStatus("error");
      setError({
        code: "UNSUPPORTED_BROWSER",
        message:
          "Is browser mein live microphone supported nahi hai. Neeche Sample Voice Clips se test karein.",
        isPermissionBlocked: false,
        isHardwareMissing: false,
      });
      return;
    }

    isRequestingRef.current = true;
    cancelPendingPermissionRef.current = false;
    discardOnStopRef.current = false;
    setError(null);
    setDurationMs(0);
    setStatus("requesting_permission");

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: MIC_AUDIO_CONSTRAINTS,
      });

      if (!isMountedRef.current || cancelPendingPermissionRef.current) {
        stopMediaStream(stream);
        cancelPendingPermissionRef.current = false;
        if (isMountedRef.current) {
          setStatus("idle");
        }
        return;
      }

      const chosenMime = selectSupportedAudioMimeType();
      selectedMimeRef.current = chosenMime;
      setMimeType(chosenMime || "audio/webm");

      const recorder = chosenMime
        ? new MediaRecorder(stream, { mimeType: chosenMime })
        : new MediaRecorder(stream);

      chunksRef.current = [];
      streamRef.current = stream;
      recorderRef.current = recorder;
      setMediaStream(stream);

      recorder.ondataavailable = (event: BlobEvent) => {
        if (event.data && event.data.size > 0) {
          chunksRef.current.push(event.data);
        }
      };

      recorder.onerror = () => {
        discardOnStopRef.current = true;
        clearTimers();
        releaseStream();
        recorderRef.current = null;
        chunksRef.current = [];
        if (isMountedRef.current) {
          setStatus("error");
          setError({
            code: "RECORDER_ERROR",
            message: "Recording ruk gayi. Dubara mic dabakar bolein.",
            isPermissionBlocked: false,
            isHardwareMissing: false,
          });
        }
      };

      recorder.onstop = () => {
        void finalizeAudioStop();
      };

      startedAtRef.current = Date.now();
      recorder.start();
      setStatus("recording");

      tickTimerRef.current = globalThis.setInterval(() => {
        if (isMountedRef.current) {
          setDurationMs(Math.max(0, Date.now() - startedAtRef.current));
        }
      }, 100);

      maxTimerRef.current = globalThis.setTimeout(() => {
        stopRecording();
      }, maxDurationMs);
    } catch (caught) {
      releaseStream();
      if (isMountedRef.current) {
        setStatus("error");
        setError(mapMediaError(caught));
      }
    } finally {
      isRequestingRef.current = false;
    }
  }, [clearTimers, finalizeAudioStop, maxDurationMs, releaseStream, stopRecording]);

  const clearError = useCallback(() => {
    setError(null);
    setStatus((prev) => (prev === "error" ? "idle" : prev));
  }, []);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
      discardOnStopRef.current = true;
      clearTimers();
      if (submitAbortRef.current) {
        submitAbortRef.current.abort();
      }
      const recorder = recorderRef.current;
      if (recorder && recorder.state !== "inactive") {
        try {
          recorder.stop();
        } catch {
          // Ignore stop errors during unmount cleanup.
        }
      }
      recorderRef.current = null;
      stopMediaStream(streamRef.current);
      streamRef.current = null;
    };
  }, [clearTimers]);

  return {
    status,
    durationMs,
    mimeType,
    mediaStream,
    error,
    startRecording,
    stopRecording,
    cancelRecording,
    clearError,
  };
}

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
} from "react";
import {
  AlertTriangle,
  Camera,
  CheckCircle2,
  Loader2,
  OctagonAlert,
  PhoneCall,
  Siren,
  Upload,
  Video,
  Volume2,
  X,
} from "lucide-react";
import { submitPillCheck } from "../../api/client";
import type { LanguageMode, PillCheckResponse } from "../../types/care";
import type { PlayReplyParams } from "../../hooks/useVoicePlayback";
import { validateAndPrepareImage } from "../../utils/image";

export interface DemoPillSample {
  id: string;
  title: string;
  subtitle: string;
  imageUrl: string;
  filename: string;
}

export const DEMO_PILL_SAMPLES: readonly DemoPillSample[] = [
  {
    id: "telma-h",
    title: "Telma-H 40mg Strip",
    subtitle: "BP blue strip (Double-dose test)",
    imageUrl: "/samples/telma_h_strip.jpg",
    filename: "telma_h_strip.jpg",
  },
  {
    id: "unknown-brufen",
    title: "Unlisted Strip (Brufen)",
    subtitle: "Not on discharge card (Safety test)",
    imageUrl: "/samples/unknown_brufen_strip.jpg",
    filename: "unknown_brufen_strip.jpg",
  },
];

export const LOW_CONFIDENCE_THRESHOLD = 0.65;

export interface PillCameraModalProps {
  isOpen: boolean;
  patientId: string;
  preferredLanguage: LanguageMode;
  onClose: () => void;
  onSpeakReply: (params: PlayReplyParams) => Promise<void>;
  onRefreshDashboard: () => Promise<unknown>;
  onResult?: (result: PillCheckResponse) => void;
}

type PillModalVerdictVariant = "safe" | "blocked" | "emergency" | "uncertain";

function classifyPillResult(result: PillCheckResponse): {
  variant: PillModalVerdictVariant;
  badgeText: string;
  cautionNote: string | null;
} {
  const confidenceTooLow = result.identification.confidence < LOW_CONFIDENCE_THRESHOLD;
  const unclearItem = result.identification.item_type === "unclear";
  const code = result.safety_decision?.verdict_code ?? result.verdict_code;

  if (confidenceTooLow || unclearItem || code === "NEED_CLARIFICATION" || code === "UNKNOWN_MEDICATION_REFUSE") {
    return {
      variant: "uncertain",
      badgeText: "⚠️ NOT CONFIRMED — DO NOT GUESS",
      cautionNote: confidenceTooLow
        ? `Photo confidence kam hai (${Math.round(result.identification.confidence * 100)}%). Doctor ya family se confirm kiye bina dawai na lein.`
        : "Yeh dawai aapke active discharge card mein nahi mili. Family ya doctor se pooche bina na lein.",
    };
  }

  if (code === "VITAL_CRITICAL_RED_FLAG" || result.safety_decision?.call_108) {
    return {
      variant: "emergency",
      badgeText: "🚨 RED FLAG / EMERGENCY",
      cautionNote: "Reading critical range mein hai — turant 108 ya family ko call karein.",
    };
  }

  if (code === "BLOCK_DOUBLE_DOSE") {
    return {
      variant: "blocked",
      badgeText: "⛔ BLOCKED — ALREADY TAKEN TODAY",
      cautionNote: "Dobara mat lein! Aaj ki dose pehle hi register ho chuki hai.",
    };
  }

  if (code === "WARN_WRONG_TIME_SLOT" || code === "VITAL_WARNING_DEVICE_GUIDE") {
    return {
      variant: "uncertain",
      badgeText: "⚠️ CHECK TIMING / READING",
      cautionNote: "Is dawai ka abhi scheduled time nahi hai — family se confirm karein.",
    };
  }

  return {
    variant: "safe",
    badgeText: "✅ SAFE TO TAKE",
    cautionNote: null,
  };
}

function getVerdictCardStyle(variant: PillModalVerdictVariant): string {
  switch (variant) {
    case "safe":
      return "border-emerald-700 bg-emerald-50 text-emerald-950";
    case "blocked":
      return "border-rose-700 bg-rose-50 text-rose-950";
    case "emergency":
      return "border-rose-800 bg-rose-100 text-rose-950 ring-4 ring-rose-500/40";
    case "uncertain":
      return "border-amber-600 bg-amber-50 text-amber-950";
  }
}

/**
 * 1-tap camera / photo upload / live webcam + demo strip verification modal
 * connecting to `POST /api/check-pill`.
 */
export function PillCameraModal({
  isOpen,
  patientId,
  preferredLanguage,
  onClose,
  onSpeakReply,
  onRefreshDashboard,
  onResult,
}: PillCameraModalProps) {
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [isChecking, setIsChecking] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [result, setResult] = useState<PillCheckResponse | null>(null);
  const [webcamActive, setWebcamActive] = useState<boolean>(false);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const webcamStreamRef = useRef<MediaStream | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const previewUrlRef = useRef<string | null>(null);
  const isMountedRef = useRef<boolean>(true);

  const stopWebcam = useCallback(() => {
    const stream = webcamStreamRef.current;
    if (stream) {
      for (const track of stream.getTracks()) {
        try {
          track.stop();
        } catch {
          // Ignore track stop errors cleanly.
        }
      }
      webcamStreamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    if (isMountedRef.current) {
      setWebcamActive(false);
    }
  }, []);

  const revokePreviewUrl = useCallback(() => {
    if (previewUrlRef.current && typeof URL.revokeObjectURL === "function") {
      URL.revokeObjectURL(previewUrlRef.current);
      previewUrlRef.current = null;
    }
    if (isMountedRef.current) {
      setPreviewUrl(null);
    }
  }, []);

  const handleClose = useCallback(() => {
    abortControllerRef.current?.abort();
    abortControllerRef.current = null;
    stopWebcam();
    revokePreviewUrl();
    setResult(null);
    setErrorMessage(null);
    setIsChecking(false);
    onClose();
  }, [onClose, revokePreviewUrl, stopWebcam]);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
      abortControllerRef.current?.abort();
      stopWebcam();
      if (previewUrlRef.current && typeof URL.revokeObjectURL === "function") {
        URL.revokeObjectURL(previewUrlRef.current);
      }
    };
  }, [stopWebcam]);

  useEffect(() => {
    if (!isOpen) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        handleClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [handleClose, isOpen]);

  useEffect(() => {
    if (webcamActive && videoRef.current && webcamStreamRef.current) {
      videoRef.current.srcObject = webcamStreamRef.current;
    }
  }, [webcamActive]);

  const processAndSubmitFile = useCallback(
    async (rawFile: File, fallbackPreviewSrc?: string) => {
      abortControllerRef.current?.abort();
      const controller = new AbortController();
      abortControllerRef.current = controller;

      setErrorMessage(null);
      setResult(null);
      setIsChecking(true);

      try {
        const preparedFile = await validateAndPrepareImage(rawFile);

        revokePreviewUrl();
        if (typeof URL.createObjectURL === "function") {
          try {
            const nextUrl = URL.createObjectURL(preparedFile);
            previewUrlRef.current = nextUrl;
            if (isMountedRef.current) {
              setPreviewUrl(nextUrl);
            }
          } catch {
            if (fallbackPreviewSrc && isMountedRef.current) {
              setPreviewUrl(fallbackPreviewSrc);
            }
          }
        } else if (fallbackPreviewSrc && isMountedRef.current) {
          setPreviewUrl(fallbackPreviewSrc);
        }

        const pillResponse = await submitPillCheck({
          patientId,
          file: preparedFile,
          signal: controller.signal,
        });

        if (!isMountedRef.current) {
          return;
        }

        setResult(pillResponse);
        onResult?.(pillResponse);

        const spokenText =
          preferredLanguage === "english"
            ? pillResponse.patient_message_en
            : pillResponse.patient_message_hinglish;

        void onSpeakReply({
          text: spokenText,
          language: preferredLanguage === "english" ? "english" : "hinglish",
          audioBase64: null,
          audioMimeType: null,
        });

        if (pillResponse.caregiver_alert_logged) {
          void onRefreshDashboard();
        }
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
              : "Dawai photo check karne mein dikkat aayi.";
          setErrorMessage(message);
        }
      } finally {
        abortControllerRef.current = null;
        if (isMountedRef.current) {
          setIsChecking(false);
        }
      }
    },
    [
      onRefreshDashboard,
      onResult,
      onSpeakReply,
      patientId,
      preferredLanguage,
      revokePreviewUrl,
    ],
  );

  const handleFileInputChange = (event: ChangeEvent<HTMLInputElement>) => {
    const selected = event.target.files?.[0];
    event.target.value = "";
    if (!selected) {
      return;
    }
    stopWebcam();
    void processAndSubmitFile(selected);
  };

  const handleDemoSampleClick = async (sample: DemoPillSample) => {
    if (isChecking) {
      return;
    }
    stopWebcam();
    setErrorMessage(null);
    setIsChecking(true);
    try {
      const response = await fetch(sample.imageUrl);
      if (!response.ok) {
        throw new Error(`Demo photo '${sample.title}' load nahi ho paaya.`);
      }
      const rawBlob = await response.blob();
      const buffer = await rawBlob.arrayBuffer();
      const file = new File([buffer], sample.filename, {
        type: rawBlob.type || "image/jpeg",
      });
      await processAndSubmitFile(file, sample.imageUrl);
    } catch (caught) {
      if (isMountedRef.current) {
        setErrorMessage(
          caught instanceof Error
            ? caught.message
            : "Demo pill photo check fail ho gaya.",
        );
        setIsChecking(false);
      }
    }
  };

  const handleStartWebcam = async () => {
    if (webcamActive) {
      stopWebcam();
      return;
    }
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) {
      setErrorMessage(
        "Live webcam is browser mein available nahi hai — Photo Upload ya Demo Pill button use karein.",
      );
      return;
    }
    setErrorMessage(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "environment" },
      });
      if (!isMountedRef.current) {
        for (const track of stream.getTracks()) {
          track.stop();
        }
        return;
      }
      webcamStreamRef.current = stream;
      setWebcamActive(true);
    } catch {
      setErrorMessage(
        "Camera permission blocked hai — Photo Upload ya neeche Demo Pill Photo use karein.",
      );
    }
  };

  const handleCaptureWebcamFrame = () => {
    const video = videoRef.current;
    if (!video || video.videoWidth <= 0 || video.videoHeight <= 0) {
      setErrorMessage("Camera frame ready nahi hua, dubara tap karein.");
      return;
    }
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      setErrorMessage("Camera snapshot capture fail ho gaya.");
      return;
    }
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    canvas.toBlob(
      (blob) => {
        if (!blob) {
          setErrorMessage("Camera snapshot capture fail ho gaya.");
          return;
        }
        stopWebcam();
        const file = new File([blob], "webcam-pill-capture.jpg", {
          type: "image/jpeg",
        });
        void processAndSubmitFile(file);
      },
      "image/jpeg",
      0.85,
    );
  };

  if (!isOpen) {
    return null;
  }

  const verdictInfo = result ? classifyPillResult(result) : null;
  const replyMessage = result
    ? preferredLanguage === "english"
      ? result.patient_message_en
      : result.patient_message_hinglish
    : null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="pill-camera-modal-title"
      data-testid="pill-camera-modal"
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-3 sm:p-6"
    >
      <div className="max-h-[92vh] w-full max-w-lg overflow-y-auto rounded-3xl border-4 border-slate-900 bg-white p-5 text-slate-950 shadow-2xl">
        <div className="flex items-center justify-between gap-3 border-b border-slate-200 pb-3">
          <h2 id="pill-camera-modal-title" className="text-2xl font-extrabold">
            📷 Dawai Strip / Meter Check
          </h2>
          <button
            type="button"
            onClick={handleClose}
            aria-label="Close Camera Modal"
            data-testid="close-pill-modal"
            className="inline-flex h-12 w-12 items-center justify-center rounded-xl border-2 border-slate-300 bg-slate-100 text-slate-950 hover:bg-slate-200"
          >
            <X className="h-6 w-6" aria-hidden="true" />
          </button>
        </div>

        <p className="mt-3 text-xl font-medium text-slate-800">
          Dawai ki strip ya oxygen/BP meter ki photo lein — turant safety check
          milega.
        </p>

        <input
          ref={fileInputRef}
          type="file"
          accept="image/jpeg,image/png,image/webp"
          capture="environment"
          data-testid="pill-file-input"
          onChange={handleFileInputChange}
          className="sr-only"
        />

        <div className="mt-4 grid grid-cols-1 gap-3">
          <button
            type="button"
            disabled={isChecking}
            onClick={() => fileInputRef.current?.click()}
            data-testid="upload-pill-button"
            className="flex min-h-[64px] w-full items-center justify-center gap-3 rounded-2xl bg-emerald-700 px-5 py-4 text-xl font-extrabold text-white shadow-sm transition hover:bg-emerald-800 disabled:opacity-60"
          >
            <Upload className="h-7 w-7 shrink-0" aria-hidden="true" />
            <span>📷 Photo Khinchein / Upload</span>
          </button>

          <button
            type="button"
            disabled={isChecking}
            onClick={() => void handleStartWebcam()}
            data-testid="toggle-webcam-button"
            className="flex min-h-[64px] w-full items-center justify-center gap-3 rounded-2xl border-2 border-slate-900 bg-slate-100 px-5 py-3.5 text-xl font-bold text-slate-950 transition hover:bg-slate-200 disabled:opacity-60"
          >
            <Video className="h-7 w-7 shrink-0" aria-hidden="true" />
            <span>{webcamActive ? "Close Live Camera" : "Use Laptop Camera"}</span>
          </button>
        </div>

        {webcamActive && (
          <div className="mt-4 flex flex-col gap-3 rounded-2xl border-2 border-slate-900 bg-slate-950 p-3 text-white">
            <video
              ref={videoRef}
              autoPlay
              playsInline
              muted
              className="max-h-60 w-full rounded-xl bg-black object-cover"
            />
            <button
              type="button"
              onClick={handleCaptureWebcamFrame}
              className="flex min-h-[64px] w-full items-center justify-center gap-2 rounded-xl bg-emerald-600 px-5 py-3 text-xl font-extrabold text-white hover:bg-emerald-500"
            >
              <Camera className="h-6 w-6" aria-hidden="true" />
              <span>📸 Capture &amp; Check</span>
            </button>
          </div>
        )}

        {previewUrl && (
          <div className="mt-4 overflow-hidden rounded-2xl border-2 border-slate-300 bg-slate-50 p-2">
            <img
              src={previewUrl}
              alt="Selected medication strip preview"
              data-testid="pill-preview-thumbnail"
              className="mx-auto max-h-48 w-full rounded-xl object-contain"
            />
          </div>
        )}

        {isChecking && (
          <div
            role="status"
            data-testid="pill-checking-spinner"
            className="mt-4 flex items-center justify-center gap-3 rounded-2xl border-2 border-emerald-700 bg-emerald-50 p-4 text-xl font-extrabold text-emerald-950"
          >
            <Loader2 className="h-7 w-7 animate-spin text-emerald-700" aria-hidden="true" />
            <span>Dawai check ho rahi hai...</span>
          </div>
        )}

        {errorMessage && (
          <div
            role="alert"
            data-testid="pill-error-alert"
            className="mt-4 flex items-start gap-3 rounded-2xl border-2 border-rose-700 bg-rose-50 p-4 text-xl font-bold text-rose-950"
          >
            <AlertTriangle className="mt-0.5 h-7 w-7 shrink-0 text-rose-700" aria-hidden="true" />
            <span>{errorMessage}</span>
          </div>
        )}

        {result && verdictInfo && replyMessage && (
          <div
            aria-live="polite"
            data-testid={`pill-verdict-${verdictInfo.variant}`}
            className={`mt-4 rounded-2xl border-2 p-4 shadow-sm ${getVerdictCardStyle(verdictInfo.variant)}`}
          >
            <div className="flex items-center gap-2 text-xl font-extrabold">
              {verdictInfo.variant === "safe" && (
                <CheckCircle2 className="h-7 w-7 shrink-0 text-emerald-700" aria-hidden="true" />
              )}
              {verdictInfo.variant === "blocked" && (
                <OctagonAlert className="h-7 w-7 shrink-0 text-rose-700" aria-hidden="true" />
              )}
              {verdictInfo.variant === "emergency" && (
                <Siren className="h-7 w-7 shrink-0 animate-pulse text-rose-800" aria-hidden="true" />
              )}
              {verdictInfo.variant === "uncertain" && (
                <AlertTriangle className="h-7 w-7 shrink-0 text-amber-700" aria-hidden="true" />
              )}
              <span>{verdictInfo.badgeText}</span>
            </div>

            {result.identification.detected_name && (
              <p className="mt-2 text-xl font-bold">
                Detected: {result.identification.detected_name} (
                {Math.round(result.identification.confidence * 100)}%)
              </p>
            )}

            <p data-testid="pill-verdict-message" className="mt-2 text-2xl font-extrabold leading-snug">
              {verdictInfo.variant === "uncertain" && verdictInfo.cautionNote
                ? `${replyMessage} ${verdictInfo.cautionNote}`
                : replyMessage}
            </p>

            {verdictInfo.variant === "emergency" && (
              <a
                href="tel:108"
                className="mt-3 flex min-h-[64px] w-full items-center justify-center gap-2 rounded-2xl bg-rose-700 px-5 py-3 text-2xl font-extrabold text-white"
              >
                <PhoneCall className="h-7 w-7" aria-hidden="true" />
                <span>Call 108</span>
              </a>
            )}

            <button
              type="button"
              onClick={() =>
                void onSpeakReply({
                  text: replyMessage,
                  language: preferredLanguage === "english" ? "english" : "hinglish",
                  audioBase64: null,
                  audioMimeType: null,
                })
              }
              className="mt-3 flex min-h-[64px] w-full items-center justify-center gap-2 rounded-xl border-2 border-slate-900 bg-white px-4 py-3 text-xl font-bold text-slate-950 hover:bg-slate-100"
            >
              <Volume2 className="h-6 w-6 text-emerald-700" aria-hidden="true" />
              <span>🔊 Suniye / Listen Again</span>
            </button>
          </div>
        )}

        {/* 1-Click Demo Pill Photo Test Thumbnails for Judges */}
        <section aria-label="Demo Pill Photo Thumbnails" className="mt-5 border-t border-slate-200 pt-4">
          <h3 className="text-xl font-extrabold text-slate-950">
            Quick Demo Pill Photos (1-Click Vision Check)
          </h3>
          <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
            {DEMO_PILL_SAMPLES.map((sample) => (
              <button
                key={sample.id}
                type="button"
                disabled={isChecking}
                onClick={() => void handleDemoSampleClick(sample)}
                data-testid={`demo-pill-${sample.id}`}
                className="flex flex-col items-start overflow-hidden rounded-2xl border-2 border-slate-300 bg-slate-50 p-3 text-left transition hover:border-emerald-700 hover:bg-emerald-50 disabled:opacity-60"
              >
                <img
                  src={sample.imageUrl}
                  alt={sample.title}
                  className="h-24 w-full rounded-xl border border-slate-200 bg-white object-cover"
                />
                <span className="mt-2 text-xl font-extrabold text-slate-950">
                  {sample.title}
                </span>
                <span className="text-xl font-medium text-slate-700">
                  {sample.subtitle}
                </span>
              </button>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}

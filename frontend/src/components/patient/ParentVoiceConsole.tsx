import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { AlertTriangle, Camera, Volume2 } from "lucide-react";
import { submitVoiceTurn } from "../../api/client";
import { useAudioRecorder } from "../../hooks/useAudioRecorder";
import { useCareSession } from "../../hooks/useCareSession";
import { useVoicePlayback } from "../../hooks/useVoicePlayback";
import { BigMicButton } from "./BigMicButton";
import { PillCameraModal } from "./PillCameraModal";
import { SampleVoiceChips } from "./SampleVoiceChips";
import { VerdictBanner } from "./VerdictBanner";
import { WaveformCanvas } from "./WaveformCanvas";

export interface ParentVoiceConsoleProps {
  /** Optional slot for custom audio controls override. */
  audioExtensionSlot?: ReactNode;
  /** Optional slot for Feature 4 Pill Strip & Medical Device Camera verification. */
  cameraExtensionSlot?: ReactNode;
}

/**
 * Zero-keyboard senior Parent Voice Companion combining BigMicButton,
 * MediaRecorder engine, live WaveformCanvas, TTS playback, and SampleVoiceChips.
 */
export function ParentVoiceConsole({
  audioExtensionSlot,
  cameraExtensionSlot,
}: ParentVoiceConsoleProps) {
  const {
    patientId,
    preferredLanguage,
    dashboard,
    latestVoiceTurn,
    isLoadingDashboard,
    setLatestVoiceTurn,
    refreshDashboard,
  } = useCareSession();

  const [sampleSubmitting, setSampleSubmitting] = useState<boolean>(false);
  const [sampleError, setSampleError] = useState<string | null>(null);
  const [isCameraOpen, setIsCameraOpen] = useState<boolean>(false);
  const lastAutoPlayedTurnRef = useRef<typeof latestVoiceTurn>(null);

  const { isPlaying, autoplayBlocked, playReply, stopPlayback } = useVoicePlayback();

  const handleAudioCaptured = useCallback(
    async (blob: Blob, _durationMs: number, signal: AbortSignal) => {
      const response = await submitVoiceTurn({
        patientId,
        languageHint: preferredLanguage,
        audioBlob: blob,
        signal,
      });
      setLatestVoiceTurn(response);
    },
    [patientId, preferredLanguage, setLatestVoiceTurn],
  );

  const {
    status,
    durationMs,
    mediaStream,
    error,
    startRecording,
    stopRecording,
    cancelRecording,
    clearError,
  } = useAudioRecorder({
    onAudioCaptured: handleAudioCaptured,
  });

  useEffect(() => {
    if (!latestVoiceTurn || lastAutoPlayedTurnRef.current === latestVoiceTurn) {
      return;
    }
    lastAutoPlayedTurnRef.current = latestVoiceTurn;
    void playReply({
      text: latestVoiceTurn.patient_reply_text,
      language: latestVoiceTurn.detected_language || preferredLanguage,
      audioBase64: latestVoiceTurn.audio_base64,
      audioMimeType: latestVoiceTurn.audio_mime_type,
    });
  }, [latestVoiceTurn, playReply, preferredLanguage]);

  const handleMicStart = useCallback(() => {
    setSampleError(null);
    stopPlayback();
    void startRecording();
  }, [startRecording, stopPlayback]);

  const handleMicCancel = useCallback(() => {
    stopPlayback();
    cancelRecording();
  }, [cancelRecording, stopPlayback]);

  const handleSampleCaptured = useCallback(
    async (blob: Blob, clipDurationMs: number, signal: AbortSignal) => {
      stopPlayback();
      cancelRecording();
      setSampleError(null);
      setSampleSubmitting(true);
      try {
        await handleAudioCaptured(blob, clipDurationMs, signal);
      } finally {
        setSampleSubmitting(false);
      }
    },
    [cancelRecording, handleAudioCaptured, stopPlayback],
  );

  const handleListenAgain = useCallback(() => {
    if (!latestVoiceTurn) {
      return;
    }
    void playReply({
      text: latestVoiceTurn.patient_reply_text,
      language: latestVoiceTurn.detected_language || preferredLanguage,
      audioBase64: latestVoiceTurn.audio_base64,
      audioMimeType: latestVoiceTurn.audio_mime_type,
    });
  }, [latestVoiceTurn, playReply, preferredLanguage]);

  const showSampleClipHighlight =
    error !== null &&
    (error.isPermissionBlocked ||
      error.isHardwareMissing ||
      error.code === "UNSUPPORTED_BROWSER");

  const effectiveStatus = sampleSubmitting ? "processing" : status;
  const activeErrorMessage = sampleError ?? error?.message ?? null;

  return (
    <>
      <div
        data-testid="parent-voice-view"
        className="flex flex-col gap-5 bg-white p-4 text-slate-950 sm:p-5"
      >
        <BigMicButton
          status={effectiveStatus}
          durationMs={durationMs}
          onStart={handleMicStart}
          onStop={stopRecording}
          onCancel={handleMicCancel}
        />

        {cameraExtensionSlot ?? (
          <button
            type="button"
            disabled={status === "recording" || effectiveStatus === "processing"}
            onClick={() => {
              stopPlayback();
              setIsCameraOpen(true);
            }}
            data-testid="open-pill-camera-button"
            className="flex min-h-[64px] w-full items-center justify-center gap-3 rounded-2xl border-2 border-slate-900 bg-slate-100 px-5 py-4 text-xl font-extrabold text-slate-950 shadow-sm transition hover:bg-slate-200 disabled:opacity-60"
          >
            <Camera className="h-7 w-7 shrink-0 text-emerald-700" aria-hidden="true" />
            <span>📷 Dawai / Meter Dikhao (Show Pill)</span>
          </button>
        )}

        <WaveformCanvas
          isRecording={status === "recording"}
          isSpeaking={isPlaying}
          mediaStream={mediaStream}
        />

      {activeErrorMessage && (
        <div
          role="alert"
          data-testid="recorder-error-alert"
          className="rounded-2xl border-2 border-amber-600 bg-amber-50 p-4 text-amber-950"
        >
          <div className="flex items-start gap-3">
            <AlertTriangle className="mt-0.5 h-7 w-7 shrink-0 text-amber-700" aria-hidden="true" />
            <div className="min-w-0 flex-1">
              <p className="text-xl font-extrabold leading-snug">{activeErrorMessage}</p>
              {showSampleClipHighlight && (
                <p
                  data-testid="sample-clips-fallback-notice"
                  className="mt-2 flex items-center gap-2 rounded-xl border border-amber-700 bg-white px-3 py-2 text-xl font-bold text-slate-950"
                >
                  <Volume2 className="h-6 w-6 shrink-0 text-emerald-700" aria-hidden="true" />
                  <span>Mic blocked? Neeche Quick Demo Voice Clips par tap karein.</span>
                </p>
              )}
              <button
                type="button"
                onClick={() => {
                  setSampleError(null);
                  clearError();
                }}
                className="mt-3 inline-flex min-h-[64px] items-center justify-center rounded-xl border-2 border-amber-700 bg-white px-5 py-3 text-xl font-bold text-slate-950 hover:bg-amber-100"
              >
                OK, Samajh Gaya
              </button>
            </div>
          </div>
        </div>
      )}

      {latestVoiceTurn && (
        <div className="flex flex-col gap-2">
          <button
            type="button"
            onClick={handleListenAgain}
            data-testid="listen-again-button"
            className={`flex min-h-[64px] w-full items-center justify-center gap-3 rounded-2xl border-2 px-5 py-3.5 text-xl font-extrabold transition ${
              autoplayBlocked
                ? "border-amber-700 bg-amber-100 text-amber-950 ring-2 ring-amber-500/40 hover:bg-amber-200"
                : "border-emerald-700 bg-emerald-50 text-emerald-950 hover:bg-emerald-100"
            }`}
          >
            <Volume2 className="h-7 w-7 shrink-0 text-emerald-700" aria-hidden="true" />
            <span>🔊 Suniye / Listen Again</span>
          </button>
          {autoplayBlocked && (
            <p className="text-center text-xl font-semibold text-amber-950">
              Auto-play ruka hua hai — awaaz sunne ke liye upar button dabayein.
            </p>
          )}
        </div>
      )}

      {audioExtensionSlot}

      <VerdictBanner
        voiceTurn={latestVoiceTurn}
        dashboard={dashboard}
        preferredLanguage={preferredLanguage}
        isLoadingSchedule={isLoadingDashboard}
      />

      <SampleVoiceChips
        disabled={
          status === "recording" ||
          status === "processing" ||
          status === "requesting_permission" ||
          sampleSubmitting
        }
        highlighted={showSampleClipHighlight}
        onAudioCaptured={handleSampleCaptured}
        onError={setSampleError}
      />
      </div>

      {isCameraOpen && (
        <PillCameraModal
          isOpen={isCameraOpen}
          patientId={patientId}
          preferredLanguage={preferredLanguage}
          onClose={() => setIsCameraOpen(false)}
          onSpeakReply={playReply}
          onRefreshDashboard={() => refreshDashboard(patientId)}
        />
      )}
    </>
  );
}

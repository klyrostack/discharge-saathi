import { useCallback, type ReactNode } from "react";
import { AlertTriangle, Camera, Volume2 } from "lucide-react";
import { submitVoiceTurn } from "../../api/client";
import { useAudioRecorder } from "../../hooks/useAudioRecorder";
import { useCareSession } from "../../hooks/useCareSession";
import { BigMicButton } from "./BigMicButton";
import { VerdictBanner } from "./VerdictBanner";

export interface ParentVoiceConsoleProps {
  /** Optional slot for Feature 3 waveform / audio playback & sample clips. */
  audioExtensionSlot?: ReactNode;
  /** Optional slot for Feature 4 Pill Strip & Medical Device Camera verification. */
  cameraExtensionSlot?: ReactNode;
}

/**
 * Zero-keyboard senior Parent Voice Companion combining BigMicButton,
 * MediaRecorder engine, permission fallback guidance, and VerdictBanner.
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
  } = useCareSession();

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
    error,
    startRecording,
    stopRecording,
    cancelRecording,
    clearError,
  } = useAudioRecorder({
    onAudioCaptured: handleAudioCaptured,
  });

  const showSampleClipHighlight =
    error !== null &&
    (error.isPermissionBlocked ||
      error.isHardwareMissing ||
      error.code === "UNSUPPORTED_BROWSER");

  return (
    <div
      data-testid="parent-voice-view"
      className="flex flex-col gap-5 bg-white p-4 text-slate-950 sm:p-5"
    >
      <BigMicButton
        status={status}
        durationMs={durationMs}
        onStart={() => void startRecording()}
        onStop={stopRecording}
        onCancel={cancelRecording}
      />

      {error && (
        <div
          role="alert"
          data-testid="recorder-error-alert"
          className="rounded-2xl border-2 border-amber-600 bg-amber-50 p-4 text-amber-950"
        >
          <div className="flex items-start gap-3">
            <AlertTriangle className="mt-0.5 h-7 w-7 shrink-0 text-amber-700" aria-hidden="true" />
            <div className="min-w-0 flex-1">
              <p className="text-xl font-extrabold leading-snug">{error.message}</p>
              {showSampleClipHighlight && (
                <p
                  data-testid="sample-clips-fallback-notice"
                  className="mt-2 flex items-center gap-2 rounded-xl border border-amber-700 bg-white px-3 py-2 text-xl font-bold text-slate-950"
                >
                  <Volume2 className="h-6 w-6 shrink-0 text-emerald-700" aria-hidden="true" />
                  <span>Mic blocked? Try Sample Voice Clips (Feature 3).</span>
                </p>
              )}
              <button
                type="button"
                onClick={clearError}
                className="mt-3 inline-flex min-h-[64px] items-center justify-center rounded-xl border-2 border-amber-700 bg-white px-5 py-3 text-xl font-bold text-slate-950 hover:bg-amber-100"
              >
                OK, Samajh Gaya
              </button>
            </div>
          </div>
        </div>
      )}

      {audioExtensionSlot}

      <VerdictBanner
        voiceTurn={latestVoiceTurn}
        dashboard={dashboard}
        preferredLanguage={preferredLanguage}
        isLoadingSchedule={isLoadingDashboard}
      />

      {cameraExtensionSlot ?? (
        <div className="flex min-h-[64px] items-center justify-center gap-3 rounded-2xl border-2 border-slate-300 bg-slate-50 px-5 py-4 text-xl font-bold text-slate-900">
          <Camera className="h-7 w-7 shrink-0 text-emerald-700" aria-hidden="true" />
          <span>Pill Strip Camera (Feature 4)</span>
        </div>
      )}
    </div>
  );
}

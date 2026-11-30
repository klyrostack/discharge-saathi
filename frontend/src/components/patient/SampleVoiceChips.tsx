import { useEffect, useRef, useState } from "react";
import { Loader2, Volume2 } from "lucide-react";

export interface SampleVoiceClip {
  id: string;
  title: string;
  languageBadge: string;
  transcriptHint: string;
  fileUrl: string;
}

export const SAMPLE_VOICE_CLIPS: readonly SampleVoiceClip[] = [
  {
    id: "hinglish-double-dose",
    title: "50/50 Hinglish Double-Dose",
    languageBadge: "Hinglish",
    transcriptHint: "Subah wali BP ki goli Telma le li thi kya? Yeh neeli goli abhi kha lu?",
    fileUrl: "/samples/hinglish_double_dose.mp3",
  },
  {
    id: "urdu-sugar-symptom",
    title: "Urdu / Hinglish Sugar & Dizziness",
    languageBadge: "Urdu",
    transcriptHint: "Mera sar chakkar kha raha hai aur sugar 260 aa rahi hai, kya karun?",
    fileUrl: "/samples/urdu_sugar_symptom.mp3",
  },
  {
    id: "hindi-spo2-red-flag",
    title: "Hindi Red-Flag SpO2 89%",
    languageBadge: "Hindi",
    transcriptHint: "Saans phool rahi hai, oxygen meter 89 dikha raha hai.",
    fileUrl: "/samples/hindi_spo2_red_flag.mp3",
  },
  {
    id: "english-lunch-med",
    title: "English Lunch Medication Check",
    languageBadge: "English",
    transcriptHint: "I just finished my lunch, which tablet should I take now?",
    fileUrl: "/samples/english_lunch_med.mp3",
  },
];

export interface SampleVoiceChipsProps {
  disabled?: boolean;
  highlighted?: boolean;
  onAudioCaptured: (
    blob: Blob,
    durationMs: number,
    signal: AbortSignal,
  ) => Promise<void>;
  onError?: (message: string) => void;
}

/**
 * 1-tap pre-recorded real MP3 voice clips fetched as Blobs and routed through the
 * exact same `/api/voice-turn` backend pipeline as live microphone recordings.
 */
export function SampleVoiceChips({
  disabled = false,
  highlighted = false,
  onAudioCaptured,
  onError,
}: SampleVoiceChipsProps) {
  const [activeClipId, setActiveClipId] = useState<string | null>(null);
  const isMountedRef = useRef<boolean>(true);
  const inFlightLockRef = useRef<boolean>(false);
  const abortControllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
      abortControllerRef.current?.abort();
    };
  }, []);

  const handleSelectClip = async (clip: SampleVoiceClip) => {
    if (disabled || inFlightLockRef.current) {
      return;
    }

    inFlightLockRef.current = true;
    setActiveClipId(clip.id);
    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      const response = await fetch(clip.fileUrl, { signal: controller.signal });
      if (!response.ok) {
        throw new Error(`Sample clip '${clip.title}' failed to load (${response.status}).`);
      }
      const rawBlob = await response.blob();
      if (rawBlob.size <= 0) {
        throw new Error("Sample audio file was empty.");
      }
      const audioBlob = rawBlob.type
        ? rawBlob
        : new Blob([rawBlob], { type: "audio/mpeg" });

      await onAudioCaptured(audioBlob, 2500, controller.signal);
    } catch (caught) {
      const isAbort =
        typeof caught === "object" &&
        caught !== null &&
        "name" in caught &&
        (caught as { name: unknown }).name === "AbortError";

      if (!isAbort && isMountedRef.current) {
        const msg =
          caught instanceof Error
            ? caught.message
            : "Sample voice clip chalane mein dikkat aayi.";
        onError?.(msg);
      }
    } finally {
      inFlightLockRef.current = false;
      abortControllerRef.current = null;
      if (isMountedRef.current) {
        setActiveClipId(null);
      }
    }
  };

  return (
    <section
      aria-label="Sample Voice Clips Fallback"
      data-testid="sample-voice-chips"
      className={`rounded-2xl border-2 p-4 transition ${
        highlighted
          ? "border-amber-700 bg-amber-50 ring-4 ring-amber-400/50"
          : "border-slate-300 bg-slate-50"
      }`}
    >
      <div className="flex items-center gap-2 text-slate-950">
        <Volume2 className="h-6 w-6 shrink-0 text-emerald-700" aria-hidden="true" />
        <h3 className="text-xl font-extrabold">Quick Demo Voice Clips</h3>
      </div>
      <p className="mt-1 text-xl font-medium text-slate-800">
        Mic na ho toh kisi ek button par tap karein (real audio to backend):
      </p>

      <div className="mt-3 grid grid-cols-1 gap-2.5">
        {SAMPLE_VOICE_CLIPS.map((clip) => {
          const isRunning = activeClipId === clip.id;
          return (
            <button
              key={clip.id}
              type="button"
              disabled={disabled || activeClipId !== null}
              onClick={() => void handleSelectClip(clip)}
              data-testid={`sample-clip-${clip.id}`}
              className="flex min-h-[64px] w-full flex-col items-start justify-center rounded-2xl border-2 border-slate-300 bg-white px-4 py-3 text-left text-slate-950 transition hover:border-emerald-700 hover:bg-emerald-50 disabled:cursor-wait disabled:opacity-65"
            >
              <div className="flex w-full items-center justify-between gap-2">
                <span className="text-xl font-extrabold">{clip.title}</span>
                <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-emerald-100 px-3 py-0.5 text-xl font-bold text-emerald-950">
                  {isRunning && <Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" />}
                  <span>{clip.languageBadge}</span>
                </span>
              </div>
              <span className="mt-1 text-xl font-medium text-slate-800">
                &ldquo;{clip.transcriptHint}&rdquo;
              </span>
            </button>
          );
        })}
      </div>
    </section>
  );
}

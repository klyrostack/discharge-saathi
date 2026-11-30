import { useCallback, useEffect, useRef, useState } from "react";
import type { LanguageMode } from "../types/care";

export type PlaybackSource = "backend_audio" | "speech_synthesis" | null;

const ALLOWED_CANONICAL_AUDIO_MIMES: Record<string, "audio/mp3" | "audio/wav"> = {
  "audio/mp3": "audio/mp3",
  "audio/mpeg": "audio/mp3",
  "audio/wav": "audio/wav",
  "audio/x-wav": "audio/wav",
  "audio/wave": "audio/wav",
};

const BASE64_PATTERN = /^[A-Za-z0-9+/=\s]+$/;

/**
 * Validates backend base64 audio payloads into a strict
 * `data:audio/mp3;base64,...` or `data:audio/wav;base64,...` URI.
 */
export function buildValidatedAudioDataUri(
  audioBase64: string | null | undefined,
  audioMimeType: string | null | undefined,
): string | null {
  if (!audioBase64 || !audioMimeType) {
    return null;
  }
  const baseMime = audioMimeType.split(";")[0]?.trim().toLowerCase() ?? "";
  const canonicalMime = ALLOWED_CANONICAL_AUDIO_MIMES[baseMime];
  if (!canonicalMime) {
    return null;
  }
  const trimmed = audioBase64.replace(/\s+/g, "");
  if (!trimmed || !BASE64_PATTERN.test(trimmed)) {
    return null;
  }
  return `data:${canonicalMime};base64,${trimmed}`;
}

function resolveSpeechLangPrefix(language: string): string {
  const lowered = language.toLowerCase();
  if (lowered.includes("urdu") || lowered === "ur") {
    return "ur";
  }
  if (lowered.includes("english") || lowered === "en") {
    return "en-IN";
  }
  return "hi-IN";
}

function selectVoiceForLanguage(
  voices: SpeechSynthesisVoice[],
  langPrefix: string,
): SpeechSynthesisVoice | null {
  const exact = voices.find((v) =>
    v.lang.toLowerCase().startsWith(langPrefix.toLowerCase()),
  );
  if (exact) {
    return exact;
  }
  if (langPrefix === "ur") {
    return (
      voices.find((v) => v.lang.toLowerCase().startsWith("hi")) ??
      voices.find((v) => v.lang.toLowerCase().startsWith("en-in")) ??
      null
    );
  }
  if (langPrefix === "hi-IN") {
    return (
      voices.find((v) => v.lang.toLowerCase().startsWith("hi")) ??
      voices.find((v) => v.lang.toLowerCase().startsWith("en-in")) ??
      null
    );
  }
  return voices.find((v) => v.lang.toLowerCase().startsWith("en")) ?? null;
}

export interface PlayReplyParams {
  text: string;
  language?: LanguageMode | string;
  audioBase64?: string | null;
  audioMimeType?: string | null;
}

export interface UseVoicePlaybackResult {
  isPlaying: boolean;
  playbackSource: PlaybackSource;
  autoplayBlocked: boolean;
  playReply: (params: PlayReplyParams) => Promise<void>;
  stopPlayback: () => void;
}

/**
 * Multi-tier TTS playback hook: plays validated backend Sarvam/edge-tts audio,
 * falls back cleanly to browser Web Speech Synthesis, and surfaces autoplay locks.
 */
export function useVoicePlayback(): UseVoicePlaybackResult {
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [playbackSource, setPlaybackSource] = useState<PlaybackSource>(null);
  const [autoplayBlocked, setAutoplayBlocked] = useState<boolean>(false);

  const isMountedRef = useRef<boolean>(true);
  const activeAudioRef = useRef<HTMLAudioElement | null>(null);
  const playSeqRef = useRef<number>(0);

  const stopPlayback = useCallback(() => {
    playSeqRef.current += 1;

    const audio = activeAudioRef.current;
    if (audio) {
      audio.onended = null;
      audio.onerror = null;
      try {
        audio.pause();
        audio.currentTime = 0;
      } catch {
        // Ignore audio element teardown quirks in headless/test environments.
      }
      activeAudioRef.current = null;
    }

    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        // Ignore speechSynthesis cancel errors safely.
      }
    }

    if (isMountedRef.current) {
      setIsPlaying(false);
      setPlaybackSource(null);
    }
  }, []);

  const speakWithWebSpeech = useCallback(
    (text: string, language: string, sequenceId: number): boolean => {
      if (
        !text.trim() ||
        typeof window === "undefined" ||
        !("speechSynthesis" in window) ||
        typeof SpeechSynthesisUtterance === "undefined"
      ) {
        if (isMountedRef.current && playSeqRef.current === sequenceId) {
          setIsPlaying(false);
          setPlaybackSource(null);
        }
        return false;
      }

      try {
        const utterance = new SpeechSynthesisUtterance(text);
        const langPrefix = resolveSpeechLangPrefix(language);
        utterance.lang = langPrefix === "ur" ? "ur-PK" : langPrefix;
        utterance.rate = 0.95;

        const availableVoices =
          typeof window.speechSynthesis.getVoices === "function"
            ? window.speechSynthesis.getVoices()
            : [];
        const matchedVoice = selectVoiceForLanguage(availableVoices, langPrefix);
        if (matchedVoice) {
          utterance.voice = matchedVoice;
        }

        utterance.onend = () => {
          if (isMountedRef.current && playSeqRef.current === sequenceId) {
            setIsPlaying(false);
            setPlaybackSource(null);
          }
        };
        utterance.onerror = () => {
          if (isMountedRef.current && playSeqRef.current === sequenceId) {
            setIsPlaying(false);
            setPlaybackSource(null);
          }
        };

        if (isMountedRef.current && playSeqRef.current === sequenceId) {
          setPlaybackSource("speech_synthesis");
          setIsPlaying(true);
        }
        window.speechSynthesis.speak(utterance);
        return true;
      } catch {
        if (isMountedRef.current && playSeqRef.current === sequenceId) {
          setIsPlaying(false);
          setPlaybackSource(null);
        }
        return false;
      }
    },
    [],
  );

  const playReply = useCallback(
    async ({
      text,
      language = "hinglish",
      audioBase64,
      audioMimeType,
    }: PlayReplyParams): Promise<void> => {
      stopPlayback();
      const sequenceId = playSeqRef.current;

      if (isMountedRef.current) {
        setAutoplayBlocked(false);
      }

      const dataUri = buildValidatedAudioDataUri(audioBase64, audioMimeType);
      if (dataUri && typeof Audio !== "undefined") {
        const audio = new Audio(dataUri);
        activeAudioRef.current = audio;

        audio.onended = () => {
          if (activeAudioRef.current === audio) {
            activeAudioRef.current = null;
          }
          if (isMountedRef.current && playSeqRef.current === sequenceId) {
            setIsPlaying(false);
            setPlaybackSource(null);
          }
        };

        audio.onerror = () => {
          if (activeAudioRef.current === audio) {
            activeAudioRef.current = null;
          }
          if (isMountedRef.current && playSeqRef.current === sequenceId) {
            speakWithWebSpeech(text, language, sequenceId);
          }
        };

        try {
          if (isMountedRef.current && playSeqRef.current === sequenceId) {
            setPlaybackSource("backend_audio");
            setIsPlaying(true);
          }
          await audio.play();
          return;
        } catch (caught) {
          if (activeAudioRef.current === audio) {
            activeAudioRef.current = null;
          }
          const isAutoplayLock =
            typeof caught === "object" &&
            caught !== null &&
            "name" in caught &&
            (caught as { name: unknown }).name === "NotAllowedError";

          if (isAutoplayLock) {
            if (isMountedRef.current && playSeqRef.current === sequenceId) {
              setAutoplayBlocked(true);
              setIsPlaying(false);
              setPlaybackSource(null);
            }
            return;
          }

          if (isMountedRef.current && playSeqRef.current === sequenceId) {
            speakWithWebSpeech(text, language, sequenceId);
          }
          return;
        }
      }

      speakWithWebSpeech(text, language, sequenceId);
    },
    [speakWithWebSpeech, stopPlayback],
  );

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
      stopPlayback();
    };
  }, [stopPlayback]);

  return {
    isPlaying,
    playbackSource,
    autoplayBlocked,
    playReply,
    stopPlayback,
  };
}

import { Activity, Cpu, ShieldCheck, Terminal } from "lucide-react";
import type { VoiceAuditLogRead, VoiceTurnResponse } from "../../types/care";

export interface VoiceEngineTraceProps {
  latestVoiceTurn: VoiceTurnResponse | null;
  latestVoiceAudit: VoiceAuditLogRead | null;
}

/**
 * Transparent 4-box engineering trace proving zero-hallucination separation
 * between STT/LLM extraction and deterministic clinical safety verdicts.
 */
export function VoiceEngineTrace({
  latestVoiceTurn,
  latestVoiceAudit,
}: VoiceEngineTraceProps) {
  if (!latestVoiceTurn && !latestVoiceAudit) {
    return (
      <section
        aria-label="Live Voice Engine Trace"
        data-testid="voice-engine-trace"
        className="rounded-xl border border-slate-200 bg-slate-50 p-4"
      >
        <div className="flex items-center gap-2 text-slate-900">
          <Terminal className="h-4 w-4 text-emerald-700" aria-hidden="true" />
          <h4 className="text-sm font-bold uppercase tracking-wide">
            Voice AI Safety Trace
          </h4>
        </div>
        <p className="mt-1.5 text-sm text-slate-700">
          Speak via the Parent Mic or tap any Quick Demo Voice Clip to inspect live STT,
          structured intent JSON, deterministic rule verdict, and latency telemetry.
        </p>
      </section>
    );
  }

  const transcript =
    latestVoiceTurn?.transcript ?? latestVoiceAudit?.raw_transcript ?? "";
  const detectedLanguage =
    latestVoiceTurn?.detected_language ??
    latestVoiceAudit?.detected_language ??
    "hinglish";
  const intentPayload = latestVoiceTurn
    ? {
        intent: latestVoiceTurn.intent.intent,
        medication_query: latestVoiceTurn.intent.medication_query,
        requested_slot: latestVoiceTurn.intent.requested_slot,
        reported_vitals: latestVoiceTurn.intent.vitals,
        symptoms: latestVoiceTurn.intent.symptoms,
        self_corrected: latestVoiceTurn.intent.user_self_corrected,
      }
    : latestVoiceAudit?.extracted_intent_json ?? {};

  const verdictCode =
    latestVoiceTurn?.safety_decision.verdict_code ??
    latestVoiceAudit?.rule_verdict_code ??
    "UNKNOWN";
  const verdictDetails = latestVoiceTurn?.safety_decision
    ? [
        latestVoiceTurn.safety_decision.matched_med?.drug_name,
        latestVoiceTurn.safety_decision.last_taken_ist_str
          ? `Last taken: ${latestVoiceTurn.safety_decision.last_taken_ist_str}`
          : null,
        latestVoiceTurn.safety_decision.blocked_reason_en,
        latestVoiceTurn.safety_decision.device_instruction,
      ]
        .filter(Boolean)
        .join(" • ")
    : "Persisted audit log verdict";

  const sttMs = latestVoiceTurn?.voice_trace.stt_ms;
  const intentMs = latestVoiceTurn?.voice_trace.intent_ms;
  const safetyMs = latestVoiceTurn?.voice_trace.safety_ms;
  const ttsMs = latestVoiceTurn?.voice_trace.tts_ms;
  const totalMs =
    latestVoiceTurn?.voice_trace.total_ms ?? latestVoiceAudit?.latency_ms ?? 0;

  const sttProvider =
    latestVoiceTurn?.voice_trace.providers_used.stt ??
    latestVoiceAudit?.stt_provider ??
    "stt";
  const ttsProvider =
    latestVoiceTurn?.voice_trace.providers_used.tts ??
    latestVoiceAudit?.tts_provider ??
    "tts";

  return (
    <section
      aria-label="Live Voice Engine Trace"
      data-testid="voice-engine-trace"
      className="rounded-xl border border-slate-200 bg-slate-950 p-4 text-slate-100"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Terminal className="h-4 w-4 text-emerald-400" aria-hidden="true" />
          <h4 className="text-sm font-bold uppercase tracking-wide text-emerald-300">
            Voice AI Safety Trace
          </h4>
        </div>
        <span className="rounded-full bg-slate-800 px-2.5 py-0.5 text-xs font-semibold text-slate-200">
          Total: {totalMs}ms
        </span>
      </div>

      <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
        {/* 1. Raw Spoken Transcript & Detected Language */}
        <div className="rounded-lg border border-slate-800 bg-slate-900 p-3">
          <p className="text-xs font-bold uppercase tracking-wider text-slate-400">
            1. Transcript &amp; Language
          </p>
          <p className="mt-1 text-xs font-semibold text-emerald-300">
            [{detectedLanguage}
            {sttMs !== undefined ? ` · ${sttMs}ms` : ""}]
          </p>
          <p className="mt-1 text-sm text-white">
            &ldquo;{transcript || "(empty transcript)"}&rdquo;
          </p>
        </div>

        {/* 2. Extracted Structured Intent (JSON) */}
        <div className="rounded-lg border border-slate-800 bg-slate-900 p-3">
          <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-400">
            <Cpu className="h-3.5 w-3.5 text-sky-400" aria-hidden="true" />
            <span>2. Extracted Intent JSON</span>
          </div>
          <pre className="mt-1.5 max-h-28 overflow-x-auto whitespace-pre-wrap break-words rounded bg-slate-950 p-2 font-mono text-xs text-sky-200">
            {JSON.stringify(intentPayload, null, 2)}
          </pre>
        </div>

        {/* 3. Deterministic Safety Engine Verdict */}
        <div className="rounded-lg border border-slate-800 bg-slate-900 p-3">
          <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-400">
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" aria-hidden="true" />
            <span>3. Deterministic Safety Verdict</span>
          </div>
          <p className="mt-1 font-mono text-xs font-bold text-amber-300">
            {verdictCode}
          </p>
          {verdictDetails && (
            <p className="mt-1 text-xs text-slate-200">{verdictDetails}</p>
          )}
        </div>

        {/* 4. Latency & Provider Telemetry */}
        <div className="rounded-lg border border-slate-800 bg-slate-900 p-3">
          <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-400">
            <Activity className="h-3.5 w-3.5 text-emerald-400" aria-hidden="true" />
            <span>4. Latency &amp; Providers</span>
          </div>
          <p className="mt-1.5 text-xs leading-relaxed text-slate-200">
            STT: <strong>{sttProvider}</strong>
            {sttMs !== undefined ? ` (${sttMs}ms)` : ""} •{" "}
            {intentMs !== undefined ? `Intent: ${intentMs}ms • ` : ""}
            Rules: <strong>deterministic</strong>
            {safetyMs !== undefined ? ` (${safetyMs}ms)` : ""} • TTS:{" "}
            <strong>{ttsProvider}</strong>
            {ttsMs !== undefined ? ` (${ttsMs}ms)` : ""}
          </p>
        </div>
      </div>
    </section>
  );
}

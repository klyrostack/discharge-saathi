import { useState } from "react";
import { Check, Copy, ExternalLink, MessageSquareShare } from "lucide-react";
import type { DashboardSnapshot } from "../../types/care";

export interface WhatsAppShareCardProps {
  dashboard: DashboardSnapshot;
}

export function buildSafeWhatsAppUrl(
  candidateUrl: string | null | undefined,
  summaryText: string,
): string {
  const cleanSummary = summaryText.replace(/\r\n/g, "\n").trim();
  if (candidateUrl) {
    try {
      const parsed = new URL(candidateUrl);
      if (
        parsed.protocol === "https:" &&
        (parsed.hostname === "wa.me" || parsed.hostname === "api.whatsapp.com")
      ) {
        return parsed.toString();
      }
    } catch {
      // Fall through to canonical encoding below.
    }
  }
  return `https://wa.me/?text=${encodeURIComponent(cleanSummary)}`;
}

function buildFallbackSummaryText(dashboard: DashboardSnapshot): string {
  const takenList = dashboard.medication_schedule
    .filter((item) => item.status === "taken")
    .map((item) => `${item.medication.drug_name} (${item.taken_at_ist_label || "Taken"})`);
  const blockedTotal = dashboard.medication_schedule.reduce(
    (sum, item) => sum + item.blocked_attempt_count,
    0,
  );
  return [
    `DischargeSaathi Daily Update — ${dashboard.patient.display_name} (${dashboard.patient.age}y)`,
    `Taken today: ${takenList.length > 0 ? takenList.join(", ") : "None logged yet"}`,
    `Double-dose blocks today: ${blockedTotal}`,
  ].join("\n");
}

/**
 * 1-tap WhatsApp Caregiver Share Card producing properly encoded `wa.me` links.
 */
export function WhatsAppShareCard({ dashboard }: WhatsAppShareCardProps) {
  const [copied, setCopied] = useState<boolean>(false);
  const summaryText =
    dashboard.whatsapp_summary?.summary_text ||
    buildFallbackSummaryText(dashboard);
  const safeWaUrl = buildSafeWhatsAppUrl(
    dashboard.whatsapp_summary?.wa_me_url,
    summaryText,
  );
  const hasCritical =
    dashboard.whatsapp_summary?.has_critical_alerts ||
    dashboard.alerts.some((a) => a.severity === "critical");

  const handleCopy = async () => {
    try {
      await navigator.clipboard?.writeText(summaryText);
      setCopied(true);
      globalThis.setTimeout(() => setCopied(false), 2000);
    } catch {
      // Ignore clipboard failures in restricted browser frames.
    }
  };

  return (
    <section
      aria-label="WhatsApp Caregiver Summary"
      data-testid="whatsapp-share-card"
      className={`rounded-xl border p-4 ${
        hasCritical
          ? "border-rose-300 bg-rose-50 text-rose-950"
          : "border-emerald-200 bg-emerald-50 text-emerald-950"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <MessageSquareShare className="h-4 w-4 shrink-0" aria-hidden="true" />
          <h4 className="text-sm font-bold">
            1-Tap WhatsApp Brief
            {dashboard.whatsapp_summary?.generated_at_ist
              ? ` (${dashboard.whatsapp_summary.generated_at_ist})`
              : ""}
          </h4>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void handleCopy()}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-bold text-slate-900 hover:bg-slate-100"
          >
            {copied ? (
              <Check className="h-3.5 w-3.5 text-emerald-700" aria-hidden="true" />
            ) : (
              <Copy className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            <span>{copied ? "Copied" : "Copy"}</span>
          </button>

          <a
            href={safeWaUrl}
            target="_blank"
            rel="noopener noreferrer"
            data-testid="whatsapp-share-link"
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-bold text-white transition ${
              hasCritical
                ? "bg-rose-700 hover:bg-rose-800"
                : "bg-emerald-700 hover:bg-emerald-800"
            }`}
          >
            <span>Send on WhatsApp</span>
            <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
          </a>
        </div>
      </div>

      <p className="mt-2 whitespace-pre-line text-sm">{summaryText}</p>
    </section>
  );
}

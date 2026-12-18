"use client";

import React, { useState } from "react";
import { BookOpen, ChevronDown, ChevronUp, ShieldAlert, ShieldCheck, Volume2, VolumeX } from "lucide-react";
import { useVoiceAssistant } from "@/hooks/useVoiceAssistant";
import type { RagVerification } from "@/types/glycadence";

export function VerificationPanel({
  verification,
  compact = false,
}: {
  verification?: RagVerification | null;
  compact?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const { ttsSupported, speaking, speak, stopSpeaking } = useVoiceAssistant();

  if (!verification) return null;

  const isVerified = verification.verification_status === "verified";
  const isPartial = verification.verification_status === "partially_grounded";

  const badgeStyle = isVerified
    ? "border-[#239B62]/40 bg-[#239B62]/12 text-[#239B62]"
    : isPartial
      ? "border-[#F2A93B]/45 bg-[#F2A93B]/15 text-[#D97706] dark:text-[#F2A93B]"
      : "border-[#EF4444]/45 bg-[#EF4444]/12 text-[#EF4444]";

  return (
    <div className={`rounded-2xl border border-[var(--border-clay)] bg-[var(--bg-card)] ${compact ? "p-3" : "p-4"} space-y-2.5`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${badgeStyle}`}>
          {isVerified ? <ShieldCheck className="h-3.5 w-3.5" /> : <ShieldAlert className="h-3.5 w-3.5" />}
          <span>
            {verification.status_label} · {verification.reliability_score_pct}% reliable
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {ttsSupported && verification.voice_walkthrough && (
            <button
              type="button"
              onClick={() => (speaking ? stopSpeaking() : speak(verification.voice_walkthrough))}
              className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border-clay)] bg-[var(--bg-page)] px-3 py-1 text-xs font-semibold text-[var(--text-main)] hover:border-[#EF4444]"
            >
              {speaking ? <VolumeX className="h-3.5 w-3.5 text-[#EF4444]" /> : <Volume2 className="h-3.5 w-3.5 text-[#EF4444]" />}
              {speaking ? "Stop Voice" : "Explain Out Loud"}
            </button>
          )}
          <button
            type="button"
            onClick={() => setOpen((v) => !v)}
            className="inline-flex items-center gap-1 rounded-full bg-[var(--bg-muted)] px-3 py-1 text-xs font-semibold text-[var(--text-main)]"
          >
            <BookOpen className="h-3.5 w-3.5" />
            <span>Sources ({verification.citations.length})</span>
            {open ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
          </button>
        </div>
      </div>

      <p className="text-xs text-[var(--text-muted)] leading-relaxed">{verification.disclaimer}</p>

      {verification.flags.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {verification.flags.map((flag) => (
            <span key={flag} className="rounded-full bg-[#EF4444]/12 px-2.5 py-0.5 text-[11px] font-semibold text-[#EF4444]">
              Caution: {flag.replace(/_/g, " ")}
            </span>
          ))}
        </div>
      )}

      {open && (
        <div className="space-y-2 border-t border-[var(--border-clay)] pt-2.5">
          {verification.citations.map((c) => (
            <div key={c.chunk_key} className="rounded-xl border border-[var(--border-clay)] bg-[var(--bg-page)] p-2.5 text-xs space-y-1">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-[var(--text-main)]">
                  [{c.citation_id}] {c.source_title}
                </span>
                <span className="rounded-full bg-[var(--bg-muted)] px-2 py-0.5 text-[10px] font-semibold text-[var(--text-muted)]">
                  {c.organization} · {c.source_date}
                </span>
              </div>
              <p className="text-[var(--text-muted)] leading-relaxed">{c.snippet}</p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

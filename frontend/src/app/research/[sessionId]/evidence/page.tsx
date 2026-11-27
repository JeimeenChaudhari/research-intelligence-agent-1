"use client";

import { use, useEffect, useState } from "react";
import { SessionTabs } from "@/components/SessionTabs";
import { StatusBadge } from "@/components/StatusBadge";
import { apiClient } from "@/lib/api";
import { MOCK_EVIDENCE, MOCK_SESSION_ID } from "@/lib/mock-data";
import type { EvidenceItemResponse } from "@/types/api";

export default function EvidenceExplorerPage({
  params,
}: {
  params: Promise<{ sessionId: string }>;
}) {
  const { sessionId } = use(params);
  const [items, setItems] = useState<EvidenceItemResponse[]>([]);
  const [isMock, setIsMock] = useState(false);
  const [loading, setLoading] = useState(true);
  const [typeFilter, setTypeFilter] = useState("all");

  useEffect(() => {
    let active = true;
    async function load() {
      if (sessionId === MOCK_SESSION_ID) {
        if (active) {
          setItems(MOCK_EVIDENCE);
          setIsMock(true);
          setLoading(false);
        }
        return;
      }
      try {
        const res = await apiClient.getEvidence(sessionId);
        if (active) {
          setItems(res.items);
          setIsMock(false);
        }
      } catch {
        if (active) setItems([]);
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, [sessionId]);

  const filtered = items.filter(
    (item) => typeFilter === "all" || item.evidence_type === typeFilter
  );

  return (
    <div className="space-y-6">
      <SessionTabs sessionId={sessionId} />

      {isMock && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-800">
          Preview mode: displaying clearly separated mock evidence items.
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-lg font-semibold text-zinc-900">
          Evidence Explorer ({filtered.length})
        </h1>
        <select
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
          aria-label="Filter by evidence type"
          className="rounded-lg border border-zinc-300 bg-white px-3 py-1.5 text-xs text-zinc-800 focus:border-zinc-900 focus:outline-none"
        >
          <option value="all">All types</option>
          <option value="empirical">Empirical</option>
          <option value="benchmark">Benchmark</option>
          <option value="review">Review</option>
          <option value="theoretical">Theoretical</option>
          <option value="survey">Survey</option>
        </select>
      </div>

      {loading ? (
        <div className="rounded-xl border border-zinc-200 bg-white p-8 text-center text-sm text-zinc-500">
          Loading extracted evidence...
        </div>
      ) : filtered.length === 0 ? (
        <div className="rounded-xl border border-zinc-200 bg-white p-8 text-center text-sm text-zinc-500">
          No evidence items available yet.
        </div>
      ) : (
        <div className="space-y-4">
          {filtered.map((ev) => (
            <div key={ev.evidence_id} className="rounded-xl border border-zinc-200 bg-white p-5 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  {ev.evidence_type && <StatusBadge status={ev.evidence_type} />}
                  {ev.extraction_confidence && (
                    <span className="text-xs text-zinc-500">
                      Confidence: {ev.extraction_confidence}
                    </span>
                  )}
                </div>
                {ev.has_missing_fields && (
                  <span className="rounded-md bg-zinc-100 px-2 py-0.5 text-xs text-zinc-600">
                    Some fields unavailable in abstract
                  </span>
                )}
              </div>

              <p className="text-sm font-medium text-zinc-900">{ev.key_findings}</p>

              <dl className="grid gap-2 text-xs text-zinc-600 sm:grid-cols-3">
                <div>
                  <dt className="font-semibold text-zinc-700">Methodology</dt>
                  <dd>{ev.methodology ?? "Not stated in abstract"}</dd>
                </div>
                <div>
                  <dt className="font-semibold text-zinc-700">Dataset / Setting</dt>
                  <dd>{ev.dataset_or_setting ?? "Not stated in abstract"}</dd>
                </div>
                <div>
                  <dt className="font-semibold text-zinc-700">Limitations</dt>
                  <dd>{ev.limitations ?? "Not stated in abstract"}</dd>
                </div>
              </dl>

              {ev.supporting_passage && (
                <blockquote className="border-l-2 border-zinc-300 pl-3 text-xs italic text-zinc-600">
                  &ldquo;{ev.supporting_passage}&rdquo;
                </blockquote>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

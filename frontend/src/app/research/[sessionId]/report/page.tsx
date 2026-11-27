"use client";

import { use, useEffect, useState } from "react";
import { SessionTabs } from "@/components/SessionTabs";
import { StatusBadge } from "@/components/StatusBadge";
import { apiClient } from "@/lib/api";
import { MOCK_REPORT, MOCK_SESSION_ID } from "@/lib/mock-data";
import type { ReportResponse } from "@/types/api";

export default function ResearchReportPage({
  params,
}: {
  params: Promise<{ sessionId: string }>;
}) {
  const { sessionId } = use(params);
  const [report, setReport] = useState<ReportResponse | null>(null);
  const [isMock, setIsMock] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function load() {
      if (sessionId === MOCK_SESSION_ID) {
        if (active) {
          setReport(MOCK_REPORT);
          setIsMock(true);
        }
        return;
      }
      try {
        const data = await apiClient.getReport(sessionId);
        if (active) {
          setReport(data);
          setIsMock(false);
        }
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "Report not available yet.");
        }
      }
    }
    load();
    return () => {
      active = false;
    };
  }, [sessionId]);

  return (
    <div className="space-y-6">
      <SessionTabs sessionId={sessionId} />

      {isMock && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-800">
          Preview mode: displaying clearly separated mock report data.
        </div>
      )}

      {error ? (
        <div className="rounded-xl border border-red-200 bg-red-50 p-6 text-sm text-red-800">
          {error}
        </div>
      ) : !report ? (
        <div className="rounded-xl border border-zinc-200 bg-white p-8 text-center text-sm text-zinc-500">
          Loading research report...
        </div>
      ) : (
        <article className="space-y-6 rounded-xl border border-zinc-200 bg-white p-6 sm:p-8">
          <header className="space-y-2 border-b border-zinc-200 pb-6">
            <p className="text-xs font-medium uppercase tracking-wider text-zinc-500">
              Research Report
            </p>
            <h1 className="text-2xl font-semibold tracking-tight text-zinc-900">
              {report.title}
            </h1>
            <p className="text-sm text-zinc-600">{report.research_question}</p>
            <div className="flex flex-wrap gap-4 pt-2 text-xs text-zinc-500">
              <span>Sources found: {report.total_sources_found ?? 0}</span>
              <span>References cited: {report.references.length}</span>
              <span>Iterations: {report.iterations_completed ?? 0}</span>
            </div>
          </header>

          <section className="space-y-2">
            <h2 className="text-base font-semibold text-zinc-900">Executive Summary</h2>
            <p className="text-sm leading-relaxed text-zinc-700">{report.executive_summary}</p>
          </section>

          <section className="space-y-3">
            <h2 className="text-base font-semibold text-zinc-900">Key Findings</h2>
            <div className="space-y-3">
              {report.key_findings.map((item, i) => (
                <div key={i} className="rounded-lg border border-zinc-200 p-4">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-sm font-medium text-zinc-900">{item.subquestion}</h3>
                    <StatusBadge status={item.confidence} />
                  </div>
                  <p className="mt-1.5 text-sm text-zinc-700">{item.finding}</p>
                </div>
              ))}
            </div>
          </section>

          {report.consensus_findings.length > 0 && (
            <section className="space-y-2">
              <h2 className="text-base font-semibold text-zinc-900">Consensus Findings</h2>
              <ul className="list-disc space-y-1 pl-5 text-sm text-zinc-700">
                {report.consensus_findings.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </section>
          )}

          {report.contradictory_findings.length > 0 && (
            <section className="space-y-3">
              <h2 className="text-base font-semibold text-zinc-900">
                Contradictions &amp; Disagreements
              </h2>
              <div className="space-y-3">
                {report.contradictory_findings.map((c, idx) => (
                  <div key={idx} className="rounded-lg border border-amber-200 bg-amber-50/50 p-4">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-medium text-zinc-900">{c.aspect}</span>
                      <span className="text-xs font-medium capitalize text-amber-800">
                        {c.contradiction_type.replace(/_/g, " ")}
                      </span>
                    </div>
                    <p className="mt-1 text-sm text-zinc-700">{c.description}</p>
                    <p className="mt-1 text-xs text-zinc-600">
                      Explanation: {c.explanation}
                    </p>
                  </div>
                ))}
              </div>
            </section>
          )}

          {report.research_gaps.length > 0 && (
            <section className="space-y-2">
              <h2 className="text-base font-semibold text-zinc-900">Research Gaps</h2>
              <ul className="list-disc space-y-1 pl-5 text-sm text-zinc-700">
                {report.research_gaps.map((gap, idx) => (
                  <li key={idx}>{gap}</li>
                ))}
              </ul>
            </section>
          )}

          <section className="rounded-lg border border-zinc-200 bg-zinc-50 p-4 space-y-1.5">
            <h2 className="text-sm font-semibold text-zinc-900">Limitations &amp; Disclosures</h2>
            <p className="whitespace-pre-line text-xs leading-relaxed text-zinc-700">
              {report.limitations}
            </p>
          </section>

          <section className="space-y-2">
            <h2 className="text-base font-semibold text-zinc-900">Conclusion</h2>
            <p className="text-sm leading-relaxed text-zinc-700">{report.conclusion}</p>
          </section>

          <section className="space-y-3 border-t border-zinc-200 pt-6">
            <h2 className="text-base font-semibold text-zinc-900">
              References &amp; Citation Verification
            </h2>
            <ol className="space-y-2.5">
              {report.references.map((ref) => (
                <li
                  key={ref.ref_id}
                  className="flex flex-col justify-between gap-2 rounded-lg border border-zinc-200 p-3.5 sm:flex-row sm:items-center"
                >
                  <div className="space-y-0.5 text-xs">
                    <p className="font-medium text-zinc-900">
                      [{ref.ref_id}] {ref.title}
                    </p>
                    <p className="text-zinc-600">
                      {ref.authors} {ref.year ? `(${ref.year})` : ""}
                      {ref.doi ? ` · DOI: ${ref.doi}` : ""}
                    </p>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <StatusBadge status={ref.citation_status} />
                    {ref.url && (
                      <a
                        href={ref.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-xs font-medium text-zinc-700 underline hover:text-zinc-900"
                      >
                        Source
                      </a>
                    )}
                  </div>
                </li>
              ))}
            </ol>
          </section>
        </article>
      )}
    </div>
  );
}

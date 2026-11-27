"use client";

import { use, useEffect, useState } from "react";
import Link from "next/link";
import { SessionTabs } from "@/components/SessionTabs";
import { StatusBadge } from "@/components/StatusBadge";
import { apiClient } from "@/lib/api";
import { MOCK_PROGRESS, MOCK_SESSION_ID } from "@/lib/mock-data";
import type { ResearchProgressResponse } from "@/types/api";

const WORKFLOW_STAGES = [
  { id: "research_planner", label: "Planning subquestions" },
  { id: "query_generator", label: "Generating search queries" },
  { id: "search_executor", label: "Searching academic APIs" },
  { id: "deduplicate_and_rank", label: "Deduplicating & ranking sources" },
  { id: "evidence_extractor", label: "Extracting structured evidence" },
  { id: "coverage_evaluator", label: "Evaluating heuristic coverage" },
  { id: "synthesize", label: "Synthesizing claims & contradictions" },
  { id: "citation_verifier", label: "Verifying citations" },
  { id: "report_generator", label: "Generating research report" },
  { id: "completion_handler", label: "Persisting final results" },
];

export default function ResearchProgressPage({
  params,
}: {
  params: Promise<{ sessionId: string }>;
}) {
  const { sessionId } = use(params);
  const [progress, setProgress] = useState<ResearchProgressResponse | null>(null);
  const [isMock, setIsMock] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [cancelling, setCancelling] = useState(false);

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setInterval> | null = null;

    async function load() {
      if (sessionId === MOCK_SESSION_ID) {
        if (active) {
          setProgress(MOCK_PROGRESS);
          setIsMock(true);
        }
        return;
      }
      try {
        const data = await apiClient.getProgress(sessionId);
        if (!active) return;
        setProgress(data);
        setIsMock(false);
        setError(null);

        const isTerminal = ["completed", "failed", "cancelled", "interrupted"].includes(
          data.status
        );
        if (isTerminal && timer) {
          clearInterval(timer);
          timer = null;
        }
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load progress.");
        }
      }
    }

    load();
    if (sessionId !== MOCK_SESSION_ID) {
      timer = setInterval(load, 2000);
    }

    return () => {
      active = false;
      if (timer) clearInterval(timer);
    };
  }, [sessionId]);

  async function handleCancel() {
    if (!progress || isMock) return;
    setCancelling(true);
    try {
      await apiClient.cancelResearch(sessionId);
      setProgress({ ...progress, cancellation_requested: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Cancellation request failed.");
    } finally {
      setCancelling(false);
    }
  }

  const coveragePct =
    progress?.coverage_score != null ? Math.round(progress.coverage_score * 100) : 0;

  return (
    <div className="space-y-6">
      <SessionTabs sessionId={sessionId} />

      {isMock && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-800">
          Preview mode: displaying clearly separated mock progress data.
        </div>
      )}

      {error ? (
        <div className="rounded-xl border border-red-200 bg-red-50 p-6 text-sm text-red-800">
          {error}
        </div>
      ) : !progress ? (
        <div className="rounded-xl border border-zinc-200 bg-white p-8 text-center text-sm text-zinc-500">
          Loading research progress...
        </div>
      ) : (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-zinc-200 bg-white p-6">
            <div className="space-y-1">
              <div className="flex items-center gap-2.5">
                <h1 className="text-lg font-semibold text-zinc-900">Execution Progress</h1>
                <StatusBadge status={progress.status} />
              </div>
              <p className="text-xs text-zinc-500">Session ID: {progress.session_id}</p>
            </div>

            <div className="flex items-center gap-2.5">
              {(progress.status === "pending" || progress.status === "running") && (
                <button
                  type="button"
                  onClick={handleCancel}
                  disabled={cancelling || progress.cancellation_requested}
                  className="rounded-lg border border-red-300 bg-white px-4 py-2 text-xs font-medium text-red-700 hover:bg-red-50 disabled:opacity-50"
                >
                  {progress.cancellation_requested
                    ? "Cancellation Requested"
                    : cancelling
                      ? "Cancelling..."
                      : "Cancel Research"}
                </button>
              )}
              {progress.status === "completed" && (
                <Link
                  href={`/research/${sessionId}/report`}
                  className="rounded-lg bg-zinc-900 px-4 py-2 text-xs font-medium text-white hover:bg-zinc-800"
                >
                  Open Final Report →
                </Link>
              )}
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-3">
            <div className="rounded-xl border border-zinc-200 bg-white p-5">
              <p className="text-xs font-medium text-zinc-500">Iterations</p>
              <p className="mt-1 text-2xl font-semibold text-zinc-900">
                {progress.iteration_count} / {progress.max_iterations}
              </p>
            </div>
            <div className="rounded-xl border border-zinc-200 bg-white p-5">
              <p className="text-xs font-medium text-zinc-500">Unique Sources</p>
              <p className="mt-1 text-2xl font-semibold text-zinc-900">
                {progress.total_sources}
              </p>
            </div>
            <div className="rounded-xl border border-zinc-200 bg-white p-5">
              <p className="text-xs font-medium text-zinc-500">
                Heuristic Coverage (Target {Math.round(progress.coverage_threshold * 100)}%)
              </p>
              <p className="mt-1 text-2xl font-semibold text-zinc-900">{coveragePct}%</p>
              <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-zinc-100">
                <div
                  className="h-full rounded-full bg-zinc-900 transition-all"
                  style={{ width: `${coveragePct}%` }}
                />
              </div>
            </div>
          </div>

          <div className="rounded-xl border border-zinc-200 bg-white p-6">
            <h2 className="mb-4 text-sm font-semibold text-zinc-900">Workflow Stages</h2>
            <ol className="space-y-2.5">
              {WORKFLOW_STAGES.map((stage) => {
                const done = progress.nodes_completed.includes(stage.id);
                const active = progress.current_node === stage.id && progress.status === "running";
                return (
                  <li
                    key={stage.id}
                    className="flex items-center justify-between rounded-lg border border-zinc-100 px-3.5 py-2.5 text-sm"
                  >
                    <span className={done || active ? "font-medium text-zinc-900" : "text-zinc-500"}>
                      {stage.label}
                    </span>
                    <span className="text-xs text-zinc-500">
                      {done ? "Completed" : active ? "In progress" : "Pending"}
                    </span>
                  </li>
                );
              })}
            </ol>
          </div>
        </div>
      )}
    </div>
  );
}

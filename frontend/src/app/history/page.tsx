"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { StatusBadge } from "@/components/StatusBadge";
import { apiClient } from "@/lib/api";
import { MOCK_HISTORY } from "@/lib/mock-data";
import type { ResearchSummaryItem } from "@/types/api";

export default function HistoryPage() {
  const [items, setItems] = useState<ResearchSummaryItem[]>([]);
  const [isMock, setIsMock] = useState(false);
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState("all");
  const [search, setSearch] = useState("");

  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const res = await apiClient.listResearch(1, 50);
        if (active) {
          setItems(res.items);
          setIsMock(false);
        }
      } catch {
        if (active) {
          setItems(MOCK_HISTORY.items);
          setIsMock(true);
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, []);

  const filtered = items.filter((item) => {
    const matchesStatus = statusFilter === "all" || item.status === statusFilter;
    const matchesQuery =
      !search.trim() ||
      item.question.toLowerCase().includes(search.trim().toLowerCase());
    return matchesStatus && matchesQuery;
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-zinc-900">Research History</h1>
          <p className="text-sm text-zinc-600">
            Inspect previous research sessions, progress, and verified reports.
          </p>
        </div>
        <Link
          href="/"
          className="rounded-lg bg-zinc-900 px-4 py-2 text-sm font-medium text-white hover:bg-zinc-800"
        >
          New Research
        </Link>
      </div>

      {isMock && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-800">
          Preview mode: showing clearly separated mock history because the backend API is offline.
        </div>
      )}

      <div className="flex flex-wrap gap-3">
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Filter by question..."
          aria-label="Filter research history"
          className="flex-1 min-w-[220px] rounded-lg border border-zinc-300 bg-white px-3.5 py-2 text-sm focus:border-zinc-900 focus:outline-none"
        />
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          aria-label="Filter by status"
          className="rounded-lg border border-zinc-300 bg-white px-3 py-2 text-sm text-zinc-800 focus:border-zinc-900 focus:outline-none"
        >
          <option value="all">All statuses</option>
          <option value="completed">Completed</option>
          <option value="running">Running</option>
          <option value="pending">Pending</option>
          <option value="interrupted">Interrupted</option>
          <option value="cancelled">Cancelled</option>
          <option value="failed">Failed</option>
        </select>
      </div>

      {loading ? (
        <div className="rounded-xl border border-zinc-200 bg-white p-8 text-center text-sm text-zinc-500">
          Loading research sessions...
        </div>
      ) : filtered.length === 0 ? (
        <div className="rounded-xl border border-zinc-200 bg-white p-8 text-center text-sm text-zinc-500">
          No research sessions match your filters.
        </div>
      ) : (
        <div className="divide-y divide-zinc-200 rounded-xl border border-zinc-200 bg-white">
          {filtered.map((session) => (
            <div
              key={session.session_id}
              className="flex flex-col justify-between gap-3 p-5 sm:flex-row sm:items-center"
            >
              <div className="space-y-1.5">
                <div className="flex items-center gap-2.5">
                  <StatusBadge status={session.status} />
                  <span className="text-xs text-zinc-500">
                    {new Date(session.created_at).toLocaleString()}
                  </span>
                </div>
                <p className="text-sm font-medium text-zinc-900">{session.question}</p>
                <p className="text-xs text-zinc-500">
                  Sources: {session.total_sources}
                  {session.coverage_score !== null &&
                    ` · Heuristic coverage: ${Math.round(session.coverage_score * 100)}%`}
                </p>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <Link
                  href={`/research/${session.session_id}`}
                  className="rounded-md border border-zinc-300 px-3 py-1.5 text-xs font-medium text-zinc-700 hover:bg-zinc-50"
                >
                  Progress
                </Link>
                {session.status === "completed" && (
                  <Link
                    href={`/research/${session.session_id}/report`}
                    className="rounded-md bg-zinc-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-zinc-800"
                  >
                    View Report
                  </Link>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

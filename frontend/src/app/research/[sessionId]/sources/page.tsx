"use client";

import { use, useEffect, useState } from "react";
import { SessionTabs } from "@/components/SessionTabs";
import { apiClient } from "@/lib/api";
import { MOCK_SESSION_ID, MOCK_SOURCES } from "@/lib/mock-data";
import type { SourceSummaryResponse } from "@/types/api";

export default function SourceExplorerPage({
  params,
}: {
  params: Promise<{ sessionId: string }>;
}) {
  const { sessionId } = use(params);
  const [sources, setSources] = useState<SourceSummaryResponse[]>([]);
  const [isMock, setIsMock] = useState(false);
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState("");
  const [sortBy, setSortBy] = useState<"relevance" | "year" | "citations">("relevance");

  useEffect(() => {
    let active = true;
    async function load() {
      if (sessionId === MOCK_SESSION_ID) {
        if (active) {
          setSources(MOCK_SOURCES);
          setIsMock(true);
          setLoading(false);
        }
        return;
      }
      try {
        const res = await apiClient.getSources(sessionId);
        if (active) {
          setSources(res.items);
          setIsMock(false);
        }
      } catch {
        if (active) setSources([]);
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, [sessionId]);

  const filtered = sources
    .filter((s) =>
      !query.trim()
        ? true
        : s.title.toLowerCase().includes(query.trim().toLowerCase()) ||
          (s.venue ?? "").toLowerCase().includes(query.trim().toLowerCase())
    )
    .sort((a, b) => {
      if (sortBy === "year") return (b.publication_year ?? 0) - (a.publication_year ?? 0);
      if (sortBy === "citations") return (b.citation_count ?? 0) - (a.citation_count ?? 0);
      return (b.relevance_score ?? 0) - (a.relevance_score ?? 0);
    });

  return (
    <div className="space-y-6">
      <SessionTabs sessionId={sessionId} />

      {isMock && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-800">
          Preview mode: displaying clearly separated mock sources.
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-lg font-semibold text-zinc-900">
          Source Explorer ({filtered.length})
        </h1>
        <div className="flex flex-wrap gap-2">
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search sources..."
            aria-label="Search sources"
            className="rounded-lg border border-zinc-300 bg-white px-3 py-1.5 text-xs focus:border-zinc-900 focus:outline-none"
          />
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as "relevance" | "year" | "citations")}
            aria-label="Sort sources"
            className="rounded-lg border border-zinc-300 bg-white px-3 py-1.5 text-xs text-zinc-800 focus:border-zinc-900 focus:outline-none"
          >
            <option value="relevance">Sort by Relevance</option>
            <option value="year">Sort by Year</option>
            <option value="citations">Sort by Citations</option>
          </select>
        </div>
      </div>

      {loading ? (
        <div className="rounded-xl border border-zinc-200 bg-white p-8 text-center text-sm text-zinc-500">
          Loading sources...
        </div>
      ) : filtered.length === 0 ? (
        <div className="rounded-xl border border-zinc-200 bg-white p-8 text-center text-sm text-zinc-500">
          No sources found.
        </div>
      ) : (
        <div className="space-y-3">
          {filtered.map((src) => (
            <div
              key={src.source_id}
              className="flex flex-col justify-between gap-3 rounded-xl border border-zinc-200 bg-white p-5 sm:flex-row sm:items-center"
            >
              <div className="space-y-1">
                <h2 className="text-sm font-medium text-zinc-900">{src.title}</h2>
                <p className="text-xs text-zinc-600">
                  {src.authors.map((a) => a.name).slice(0, 3).join(", ") || "Unknown authors"}
                  {src.publication_year ? ` · ${src.publication_year}` : ""}
                  {src.venue ? ` · ${src.venue}` : ""}
                </p>
                <p className="text-xs text-zinc-500">
                  Providers: {src.providers.join(", ") || src.primary_provider || "unknown"}
                  {src.citation_count !== null ? ` · Citations: ${src.citation_count}` : ""}
                  {src.relevance_score !== null
                    ? ` · Heuristic relevance: ${Math.round(src.relevance_score * 100)}%`
                    : ""}
                </p>
              </div>
              {src.url && (
                <a
                  href={src.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="shrink-0 rounded-md border border-zinc-300 px-3 py-1.5 text-xs font-medium text-zinc-700 hover:bg-zinc-50"
                >
                  Open Source ↗
                </a>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

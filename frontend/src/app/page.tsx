"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ApiError, apiClient } from "@/lib/api";
import { MOCK_SESSION_ID } from "@/lib/mock-data";

const EXAMPLE_QUESTIONS = [
  "Are small language models more suitable than large language models for running AI applications locally? Compare performance, latency, cost, hardware requirements, privacy, and practical use cases.",
  "How does retrieval-augmented generation compare to fine-tuning for domain adaptation in specialized technical fields?",
  "What are the tradeoffs between RLHF and Direct Preference Optimization (DPO) for aligning language models?",
];

export default function HomePage() {
  const router = useRouter();
  const [question, setQuestion] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);

    const trimmed = question.trim();
    if (trimmed.length < 10) {
      setError("Please enter a research question of at least 10 characters.");
      return;
    }
    if (trimmed.length > 2000) {
      setError("Research question must be 2000 characters or fewer.");
      return;
    }
    if (dateFrom && dateTo && dateTo < dateFrom) {
      setError("End date must be on or after the start date.");
      return;
    }

    setSubmitting(true);
    try {
      const created = await apiClient.createResearch({
        question: trimmed,
        depth: "standard",
        date_from: dateFrom || null,
        date_to: dateTo || null,
      });
      router.push(`/research/${created.session_id}`);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(`${err.title}: ${err.message}`);
      } else {
        setError(
          "Backend API is not reachable. You can inspect the Phase 12 preview workspace using the demo link below."
        );
      }
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-8">
      <section className="space-y-2">
        <h1 className="text-2xl font-semibold tracking-tight text-zinc-900">
          Autonomous Research Workspace
        </h1>
        <p className="max-w-2xl text-sm text-zinc-600">
          Submit a complex research question. The agent plans subquestions, searches
          OpenAlex, Semantic Scholar, arXiv, and Crossref, extracts evidence from
          abstracts, detects contradictions, and verifies citations.
        </p>
      </section>

      <form
        onSubmit={handleSubmit}
        className="space-y-5 rounded-xl border border-zinc-200 bg-white p-6 shadow-xs"
      >
        <div className="space-y-2">
          <label
            htmlFor="research-question"
            className="block text-sm font-medium text-zinc-900"
          >
            Research Question
          </label>
          <textarea
            id="research-question"
            rows={4}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask a multi-faceted academic or technical research question..."
            className="w-full rounded-lg border border-zinc-300 bg-white px-3.5 py-2.5 text-sm text-zinc-900 placeholder:text-zinc-400 focus:border-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
            maxLength={2000}
            required
          />
          <div className="flex items-center justify-between text-xs text-zinc-500">
            <span>Minimum 10 characters · Abstract-only MVP mode</span>
            <span>{question.length} / 2000</span>
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-3">
          <div>
            <label
              htmlFor="depth"
              className="block text-xs font-medium text-zinc-700"
            >
              Research Depth
            </label>
            <input
              id="depth"
              type="text"
              value="Standard (3 iterations, 70% heuristic target)"
              disabled
              className="mt-1 w-full rounded-md border border-zinc-200 bg-zinc-50 px-3 py-2 text-xs text-zinc-600"
            />
          </div>

          <div>
            <label
              htmlFor="date-from"
              className="block text-xs font-medium text-zinc-700"
            >
              Published From (Optional)
            </label>
            <input
              id="date-from"
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              className="mt-1 w-full rounded-md border border-zinc-300 bg-white px-3 py-2 text-xs text-zinc-900 focus:border-zinc-900 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="date-to"
              className="block text-xs font-medium text-zinc-700"
            >
              Published To (Optional)
            </label>
            <input
              id="date-to"
              type="date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              className="mt-1 w-full rounded-md border border-zinc-300 bg-white px-3 py-2 text-xs text-zinc-900 focus:border-zinc-900 focus:outline-none"
            />
          </div>
        </div>

        {error && (
          <div
            role="alert"
            className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
          >
            {error}
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
          <Link
            href={`/research/${MOCK_SESSION_ID}/report`}
            className="text-xs font-medium text-zinc-600 underline-offset-4 hover:text-zinc-900 hover:underline"
          >
            Preview sample research report (mock data) →
          </Link>

          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center justify-center rounded-lg bg-zinc-900 px-5 py-2.5 text-sm font-medium text-white transition-colors hover:bg-zinc-800 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {submitting ? "Starting Research..." : "Start Research"}
          </button>
        </div>
      </form>

      <section className="space-y-3">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-zinc-500">
          Example Research Questions
        </h2>
        <div className="grid gap-3 md:grid-cols-3">
          {EXAMPLE_QUESTIONS.map((q) => (
            <button
              key={q}
              type="button"
              onClick={() => setQuestion(q)}
              className="rounded-lg border border-zinc-200 bg-white p-4 text-left text-xs leading-relaxed text-zinc-700 transition-colors hover:border-zinc-400 hover:text-zinc-900"
            >
              {q}
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}

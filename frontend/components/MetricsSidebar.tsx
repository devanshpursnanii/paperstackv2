"use client";

import { useSession } from "@/contexts/SessionContext";

export default function MetricsSidebar() {
  const { sessionInfo, queryMetrics, backendMetrics, refreshMetrics, refreshEvals, evalRows } = useSession();

  const totalPrompt = queryMetrics.reduce((s, q) => s + q.prompt_tokens, 0);
  const totalCompletion = queryMetrics.reduce((s, q) => s + q.completion_tokens, 0);

  return (
    <div className="flex h-full min-h-0 flex-col rounded-xl border-2 border-gray-400 bg-white shadow-lg">
      <div className="border-b border-gray-200 p-4">
        <div className="flex items-center justify-between">
          <h2 className="text-xl font-serif font-semibold text-gray-900">Session Activity</h2>
          <div className="flex gap-2">
            <button
              onClick={refreshMetrics}
              className="rounded-md border border-gray-300 px-2 py-1 text-xs text-gray-600 hover:text-gray-900"
            >
              Metrics
            </button>
            <button
              onClick={refreshEvals}
              className="rounded-md border border-gray-300 px-2 py-1 text-xs text-gray-600 hover:text-gray-900"
            >
              Evals
            </button>
          </div>
        </div>
      </div>

      <div className="min-h-0 grid flex-1 gap-2 overflow-y-auto p-4 text-xs text-gray-700">
        <div><strong>Session:</strong> {sessionInfo.session_id ?? "none"}</div>
        <div><strong>Ingest:</strong> {sessionInfo.ingest_status}</div>
        <div><strong>Loaded papers:</strong> {sessionInfo.loaded_papers.length}</div>
        <div><strong>Searches:</strong> {sessionInfo.brain_searches_used}</div>
        <div><strong>Messages:</strong> {sessionInfo.chat_messages_used}</div>
        <div><strong>Prompt tokens (local):</strong> {totalPrompt}</div>
        <div><strong>Completion tokens (local):</strong> {totalCompletion}</div>
        <div><strong>Backend metrics rows:</strong> {backendMetrics.length}</div>
        <div><strong>Eval rows:</strong> {evalRows.length}</div>
      </div>
    </div>
  );
}

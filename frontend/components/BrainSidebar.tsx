"use client";

import { useState } from "react";
import { useSession } from "@/contexts/SessionContext";
import type { SearchMode } from "@/types";
import PaperCard from "./PaperCard";

export default function BrainSidebar() {
  const {
    papers,
    selectedPaperIds,
    loading,
    sessionInfo,
    searchPapersAction,
    loadPapersAction,
    togglePaperSelection,
    clearPapers,
  } = useSession();

  const [query, setQuery] = useState("");
  const [showSearchSettings, setShowSearchSettings] = useState(false);
  const [searchMode, setSearchMode] = useState<SearchMode>("all");

  const modeLabel =
    searchMode === "title"
      ? "Exact Title Match"
      : searchMode === "author"
        ? "Author Search"
        : "Default arXiv Search";

  return (
    <div className="flex h-full min-h-0 flex-col rounded-xl border-2 border-gray-400 bg-white shadow-lg">
      <div className="border-b border-gray-200 p-4">
        <div className="flex items-center justify-between">
          <div className="flex flex-col items-center gap-1 flex-1">
            <h2 className="text-xl font-serif font-semibold text-gray-900">PaperBrain</h2>
            <span className="text-sm text-gray-500">Search → select → ingest</span>
          </div>
          {papers.length > 0 && (
            <button
              onClick={clearPapers}
              className="rounded-lg border-2 border-gray-300 px-3 py-1.5 text-xs font-medium text-gray-700 transition-all hover:border-gray-400 hover:text-gray-900"
              title="Clear search results"
            >
              Clear
            </button>
          )}
        </div>
      </div>

      <div className="p-4">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!query.trim()) return;
            await searchPapersAction(query.trim(), searchMode);
          }}
          className="space-y-3"
        >
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search papers on arXiv..."
            className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm text-gray-900 focus:border-gray-900 focus:outline-none focus:ring-1 focus:ring-gray-900"
          />
          <button
            type="submit"
            disabled={loading}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-gray-900 px-4 py-2 text-sm font-medium text-white hover:bg-gray-800 disabled:cursor-not-allowed disabled:bg-gray-300"
          >
            {loading ? "Searching..." : "Search Papers"}
          </button>

          <div>
            <button
              type="button"
              onClick={() => setShowSearchSettings((v) => !v)}
              className="w-full rounded-lg border border-gray-300 px-3 py-2 text-left text-xs text-gray-700 hover:border-gray-400"
            >
              Search Settings: {modeLabel}
            </button>

            {showSearchSettings && (
              <div className="mt-2 space-y-2 rounded-lg border border-gray-200 bg-gray-50 p-3 text-xs text-gray-700">
                <label className="flex cursor-pointer items-center gap-2">
                  <input
                    type="radio"
                    name="search-mode"
                    checked={searchMode === "all"}
                    onChange={() => setSearchMode("all")}
                  />
                  Default arXiv Search
                </label>
                <label className="flex cursor-pointer items-center gap-2">
                  <input
                    type="radio"
                    name="search-mode"
                    checked={searchMode === "title"}
                    onChange={() => setSearchMode("title")}
                  />
                  Exact Title Match
                </label>
                <label className="flex cursor-pointer items-center gap-2">
                  <input
                    type="radio"
                    name="search-mode"
                    checked={searchMode === "author"}
                    onChange={() => setSearchMode("author")}
                  />
                  Author Search
                </label>
              </div>
            )}
          </div>
        </form>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {papers.length > 0 ? (
          <div className="space-y-3">
            {papers.map((paper, index) => (
              <PaperCard
                key={paper.arxiv_id}
                paper={paper}
                rank={index + 1}
                isSelected={selectedPaperIds.includes(paper.arxiv_id)}
                onToggle={() => togglePaperSelection(paper.arxiv_id)}
              />
            ))}
          </div>
        ) : (
          <div className="flex h-full items-center justify-center text-center">
            <p className="text-sm text-gray-500">Search for papers to get started</p>
          </div>
        )}
      </div>

      {papers.length > 0 && (
        <div className="border-t border-gray-200 p-4">
          <button
            onClick={loadPapersAction}
            disabled={loading || selectedPaperIds.length === 0}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-gray-900 px-4 py-2 text-sm font-medium text-white hover:bg-gray-800 disabled:cursor-not-allowed disabled:bg-gray-300"
          >
            {loading ? "Processing..." : `Load Selected Papers (${selectedPaperIds.length})`}
          </button>
          <div className="mt-2 text-xs text-gray-500">
            Session: {sessionInfo.session_id ?? "not created"} | Ingest: {sessionInfo.ingest_status}
          </div>
        </div>
      )}
    </div>
  );
}

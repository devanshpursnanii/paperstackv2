"use client";

import { useEffect, useRef, useState } from "react";
import { FileText, Loader2, Send } from "lucide-react";
import { useSession } from "@/contexts/SessionContext";

export default function ChatMain() {
  const { messages, loading, sessionInfo, sendMessageAction, clearChat } = useSession();
  const [input, setInput] = useState("");
  const [citationsOpen, setCitationsOpen] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const citations = messages
    .filter((m) => m.role === "assistant" && m.citations)
    .flatMap((m) => m.citations || []);

  const hasPapersLoaded = sessionInfo.loaded_papers.length > 0;

  return (
    <div className="relative flex h-full min-h-0 flex-col overflow-hidden rounded-xl border-2 border-gray-400 bg-white shadow-lg">
      <div className="border-b border-gray-200 p-4">
        <div className="flex items-center justify-between">
          <div className="flex flex-1 flex-col items-center gap-1">
            <h2 className="text-xl font-serif font-semibold text-gray-900">PaperChat</h2>
            <span className="text-sm text-gray-500">
              {sessionInfo.ingest_status === "ready" ? "Ready" : "Waiting for ingestion"}
            </span>
          </div>
          {messages.length > 0 && (
            <button
              onClick={clearChat}
              className="mr-2 rounded-lg border-2 border-gray-300 px-3 py-1.5 text-xs font-medium text-gray-700 transition-all hover:border-gray-400 hover:text-gray-900"
              title="Clear chat messages only"
            >
              Clear Chat
            </button>
          )}
          <div className="flex-shrink-0">
            <button
              onClick={() => setCitationsOpen(!citationsOpen)}
              disabled={citations.length === 0}
              className="group flex items-center gap-2 rounded-lg border-2 border-gray-300 bg-white px-3 py-2 transition-all hover:border-gray-400 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <FileText className="h-4 w-4 text-gray-700 group-hover:text-gray-900" />
              <span className="text-sm font-medium text-gray-700 group-hover:text-gray-900">Citations</span>
              {citations.length > 0 && (
                <span className="ml-1 rounded-full bg-gray-900 px-2 py-0.5 text-xs font-semibold text-white">
                  {citations.length}
                </span>
              )}
            </button>
          </div>
        </div>
      </div>

      <div
        className={`absolute left-0 top-0 z-20 h-full w-[400px] border-r-2 border-gray-400 bg-white shadow-2xl transition-transform duration-300 ease-in-out ${
          citationsOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex h-full flex-col">
          <div className="border-b border-gray-200 p-4">
            <div className="flex items-center justify-between">
              <h3 className="text-lg font-serif font-semibold text-gray-900">Citations</h3>
              <button
                onClick={() => setCitationsOpen(false)}
                className="rounded-lg p-1 transition-colors hover:bg-gray-100"
              >
                <svg className="h-5 w-5 text-gray-600" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            </div>
            <p className="mt-1 text-xs text-gray-500">
              {new Set(citations.map((c) => c.title)).size} papers • {citations.length} citations
            </p>
          </div>

          <div className="flex-1 space-y-3 overflow-y-auto p-4">
            {citations.length === 0 ? (
              <div className="py-8 text-center">
                <FileText className="mx-auto mb-2 h-8 w-8 text-gray-300" />
                <p className="text-sm text-gray-500">No citations yet</p>
              </div>
            ) : (
              citations.map((citation, idx) => (
                <div key={`${citation.title}-${idx}`} className="rounded-lg border border-gray-200 bg-gray-50 p-3 transition-colors hover:bg-gray-100">
                  <p className="mb-1 text-sm font-medium text-gray-900">{citation.title}</p>
                  <p className="text-xs text-gray-600">Page {citation.page ?? "?"}</p>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
        {messages.length === 0 ? (
          <div className="flex h-full items-center justify-center text-center">
            <div className="max-w-md space-y-4">
              {!hasPapersLoaded ? (
                <>
                  <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-full bg-gray-100">
                    <FileText className="h-8 w-8 text-gray-400" />
                  </div>
                  <div>
                    <p className="mb-2 text-base font-medium text-gray-900">No Papers Loaded</p>
                    <p className="mb-1 text-sm text-gray-500">Use PaperBrain to search and load papers first.</p>
                    <p className="text-xs text-gray-400">Then you can ask questions and get answers with citations.</p>
                  </div>
                </>
              ) : (
                <>
                  <p className="mb-2 text-sm text-gray-500">Papers loaded! Start chatting.</p>
                  <p className="text-xs text-gray-400">Ask questions about your research papers and get answers with citations.</p>
                </>
              )}
            </div>
          </div>
        ) : (
          messages.map((message) => (
            <div key={message.id} className={`flex ${message.role === "user" ? "justify-end" : "justify-start"}`}>
              <div
                className={`max-w-[80%] rounded-lg px-4 py-2 ${
                  message.role === "user" ? "bg-gray-900 text-white" : "bg-gray-100 text-gray-900"
                }`}
              >
                {message.isLoading ? (
                  <div className="flex flex-col gap-2 py-2">
                    <div className="flex items-center gap-2 text-sm text-gray-500">
                      <Loader2 className="h-4 w-4 animate-spin" />
                      <span>Generating response...</span>
                    </div>
                    <p className="text-xs text-gray-400">This may take 1-2 minutes for complex queries</p>
                  </div>
                ) : (
                  <div className="text-sm leading-relaxed">
                    {(message.content || "").split("\n").map((line, i) => {
                      const trimmed = line.trim();
                      const headerMatch = trimmed.match(/^(#{1,6})\s+(.+)$/);
                      if (headerMatch) {
                        const level = headerMatch[1].length;
                        const text = headerMatch[2];
                        const sizes = ["text-xl", "text-lg", "text-base", "text-sm", "text-sm", "text-sm"];
                        const weights = ["font-bold", "font-bold", "font-semibold", "font-semibold", "font-medium", "font-medium"];
                        return (
                          <div key={i} className={`${sizes[level - 1]} ${weights[level - 1]} mb-2 mt-4`}>
                            {text}
                          </div>
                        );
                      }

                      if (trimmed.startsWith("-") || trimmed.startsWith("•")) {
                        const content = trimmed.substring(1).trim();
                        return (
                          <div key={i} className="my-1 ml-4 flex gap-2">
                            <span className="mt-1 text-gray-400">•</span>
                            <span
                              className="flex-1"
                              dangerouslySetInnerHTML={{
                                __html: content
                                  .replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>")
                                  .replace(/`([^`]+)`/g, '<code class="bg-gray-100 px-1 rounded text-xs">$1</code>')
                                  .replace(/\[([^\]]+)\]/g, '<span class="text-blue-600 text-xs">[$1]</span>'),
                              }}
                            />
                          </div>
                        );
                      }

                      const numberedMatch = trimmed.match(/^(\d+)\.\s+(.+)$/);
                      if (numberedMatch) {
                        const num = numberedMatch[1];
                        const content = numberedMatch[2];
                        return (
                          <div key={i} className="my-1 ml-4 flex gap-2">
                            <span className="font-medium text-gray-500">{num}.</span>
                            <span
                              className="flex-1"
                              dangerouslySetInnerHTML={{
                                __html: content
                                  .replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>")
                                  .replace(/`([^`]+)`/g, '<code class="bg-gray-100 px-1 rounded text-xs">$1</code>')
                                  .replace(/\[([^\]]+)\]/g, '<span class="text-blue-600 text-xs">[$1]</span>'),
                              }}
                            />
                          </div>
                        );
                      }

                      if (trimmed === "") {
                        return <div key={i} className="h-3" />;
                      }

                      const formatted = line
                        .replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>")
                        .replace(/`([^`]+)`/g, '<code class="bg-gray-100 px-1 rounded text-xs">$1</code>')
                        .replace(/\[([^\]]+)\]/g, '<span class="text-blue-600 text-xs">[$1]</span>');

                      return <div key={i} className="my-1.5 leading-relaxed" dangerouslySetInnerHTML={{ __html: formatted }} />;
                    })}
                  </div>
                )}
              </div>
            </div>
          ))
        )}
        <div ref={endRef} />
      </div>

      <div className="border-t border-gray-200 p-4">
        {!hasPapersLoaded && (
          <div className="mb-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2">
            <p className="text-xs text-amber-800">⚠️ Load papers from PaperBrain before chatting</p>
          </div>
        )}
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!input.trim() || loading || sessionInfo.ingest_status !== "ready") return;
            const text = input;
            setInput("");
            await sendMessageAction(text);
          }}
          className="flex gap-2"
        >
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={
              sessionInfo.ingest_status === "ready" ? "Ask about your papers..." : "Ingest papers first"
            }
            disabled={loading || sessionInfo.ingest_status !== "ready"}
            className="flex-1 rounded-lg border border-gray-300 px-4 py-2 text-sm text-gray-900 focus:border-gray-900 focus:outline-none focus:ring-1 focus:ring-gray-900 disabled:bg-gray-100"
          />
          <button
            type="submit"
            disabled={loading || sessionInfo.ingest_status !== "ready" || !input.trim()}
            className="flex items-center justify-center rounded-lg bg-gray-900 px-4 py-2 text-white hover:bg-gray-800 disabled:cursor-not-allowed disabled:bg-gray-300"
          >
            {loading ? <Loader2 className="h-5 w-5 animate-spin" /> : <Send className="h-5 w-5" />}
          </button>
        </form>
      </div>
    </div>
  );
}

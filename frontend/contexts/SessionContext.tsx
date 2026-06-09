"use client";

import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { Session } from "@supabase/supabase-js";
import type { ChatResponse, EvalRow, LlmMetricRow, Message, PaperResult, QueryMetric, RagConfig, SearchMode, SessionInfo } from "@/types";
import { APIError, enqueueChat, getEvals, getJobStatus, getMetrics, ingestPapers, searchPapers } from "@/lib/api";
import { supabase } from "@/lib/supabase";

interface SessionContextType {
  authReady: boolean;
  authToken: string;
  userEmail: string | null;
  isAuthenticated: boolean;
  signIn: (email: string, password: string) => Promise<void>;
  signUp: (email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;

  sessionInfo: SessionInfo;
  papers: PaperResult[];
  selectedPaperIds: string[];
  messages: Message[];
  queryMetrics: QueryMetric[];
  backendMetrics: LlmMetricRow[];
  evalRows: EvalRow[];

  loading: boolean;
  error: string | null;

  searchPapersAction: (query: string, searchMode?: SearchMode) => Promise<void>;
  loadPapersAction: () => Promise<boolean>;
  sendMessageAction: (message: string) => Promise<void>;
  togglePaperSelection: (paperId: string) => void;
  clearPapers: () => void;
  clearChat: () => void;
  clearError: () => void;
  refreshMetrics: () => Promise<void>;
  refreshEvals: () => Promise<void>;
}

const SessionContext = createContext<SessionContextType | undefined>(undefined);

const DEFAULT_RAG_CONFIG: RagConfig = {
  chunk_size: 256,
  chunk_overlap: 50,
  top_k: 5,
  bm25_weight: 0.4,
  semantic_weight: 0.6,
  reranker_enabled: false,
};

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function pollJobUntilReady(
  token: string,
  jobId: string,
  sessionId?: string,
  maxAttempts = 120,
  intervalMs = 2000,
): Promise<{ status: string; result?: unknown }> {
  for (let i = 0; i < maxAttempts; i += 1) {
    const job = await getJobStatus(token, jobId, sessionId);
    if (job.status === "ready" || job.status === "failed" || job.status === "expired") {
      return job;
    }
    await sleep(intervalMs);
  }
  throw new Error("Job polling timed out");
}

function emptySessionInfo(): SessionInfo {
  return {
    session_id: null,
    ingest_job_id: null,
    ingest_status: "idle",
    brain_searches_used: 0,
    chat_messages_used: 0,
    loaded_papers: [],
    last_activity: new Date().toISOString(),
  };
}

function clearAppState() {
  return {
    sessionInfo: emptySessionInfo(),
    papers: [] as PaperResult[],
    selectedPaperIds: [] as string[],
    messages: [] as Message[],
    queryMetrics: [] as QueryMetric[],
    backendMetrics: [] as LlmMetricRow[],
    evalRows: [] as EvalRow[],
  };
}

const APP_STATE_STORAGE_PREFIX = "paperstack_app_state";
const APP_STATE_TTL_MS = 15 * 60 * 1000;

interface PersistedAppState {
  version: 1;
  saved_at: string;
  session_info: SessionInfo;
  papers: PaperResult[];
  selected_paper_ids: string[];
  messages: Message[];
  query_metrics: QueryMetric[];
  backend_metrics: LlmMetricRow[];
  eval_rows: EvalRow[];
}

function getAppStateStorageKey(userId: string): string {
  return `${APP_STATE_STORAGE_PREFIX}:${userId}`;
}

function readPersistedAppState(userId: string): PersistedAppState | null {
  if (typeof window === "undefined") {
    return null;
  }

  try {
    const raw = localStorage.getItem(getAppStateStorageKey(userId));
    if (!raw) {
      return null;
    }

    const parsed = JSON.parse(raw) as Partial<PersistedAppState> | null;
    if (!parsed || parsed.version !== 1 || !parsed.session_info) {
      return null;
    }

    return {
      version: 1,
      saved_at: typeof parsed.saved_at === "string" ? parsed.saved_at : new Date().toISOString(),
      session_info: parsed.session_info,
      papers: Array.isArray(parsed.papers) ? parsed.papers : [],
      selected_paper_ids: Array.isArray(parsed.selected_paper_ids) ? parsed.selected_paper_ids : [],
      messages: Array.isArray(parsed.messages) ? parsed.messages : [],
      query_metrics: Array.isArray(parsed.query_metrics) ? parsed.query_metrics : [],
      backend_metrics: Array.isArray(parsed.backend_metrics) ? parsed.backend_metrics : [],
      eval_rows: Array.isArray(parsed.eval_rows) ? parsed.eval_rows : [],
    };
  } catch {
    return null;
  }
}

function writePersistedAppState(userId: string, state: PersistedAppState): void {
  if (typeof window === "undefined") {
    return;
  }

  try {
    localStorage.setItem(getAppStateStorageKey(userId), JSON.stringify(state));
  } catch {
    // Ignore storage quota and serialization failures.
  }
}

function removePersistedAppState(userId: string): void {
  if (typeof window === "undefined") {
    return;
  }

  try {
    localStorage.removeItem(getAppStateStorageKey(userId));
  } catch {
    // Ignore storage failures on cleanup.
  }
}

function isPersistedStateExpired(state: PersistedAppState): boolean {
  if (!state.session_info.session_id) {
    return false;
  }

  const timestamp = Date.parse(state.session_info.last_activity || state.saved_at);
  if (Number.isNaN(timestamp)) {
    return false;
  }

  return Date.now() - timestamp > APP_STATE_TTL_MS;
}

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [authReady, setAuthReady] = useState(false);
  const [session, setSession] = useState<Session | null>(null);
  const hydratedUserIdRef = useRef<string | null>(null);

  const [sessionInfo, setSessionInfo] = useState<SessionInfo>(emptySessionInfo);
  const [papers, setPapers] = useState<PaperResult[]>([]);
  const [selectedPaperIds, setSelectedPaperIds] = useState<string[]>([]);
  const [messages, setMessages] = useState<Message[]>([]);
  const [queryMetrics, setQueryMetrics] = useState<QueryMetric[]>([]);
  const [backendMetrics, setBackendMetrics] = useState<LlmMetricRow[]>([]);
  const [evalRows, setEvalRows] = useState<EvalRow[]>([]);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const authToken = session?.access_token || "";
  const userEmail = session?.user?.email || null;
  const isAuthenticated = Boolean(authToken);
  const userId = session?.user?.id || null;

  const resetSessionState = useCallback(() => {
    const cleared = clearAppState();
    setSessionInfo(cleared.sessionInfo);
    setPapers(cleared.papers);
    setSelectedPaperIds(cleared.selectedPaperIds);
    setMessages(cleared.messages);
    setQueryMetrics(cleared.queryMetrics);
    setBackendMetrics(cleared.backendMetrics);
    setEvalRows(cleared.evalRows);
  }, []);

  useEffect(() => {
    if (!authReady || !userId) {
      hydratedUserIdRef.current = null;
      return;
    }

    if (hydratedUserIdRef.current === userId) {
      return;
    }

    const persisted = readPersistedAppState(userId);
    if (!persisted) {
      hydratedUserIdRef.current = userId;
      return;
    }

    if (isPersistedStateExpired(persisted)) {
      removePersistedAppState(userId);
      resetSessionState();
      hydratedUserIdRef.current = userId;
      return;
    }

    setSessionInfo(persisted.session_info);
    setPapers(persisted.papers);
    setSelectedPaperIds(persisted.selected_paper_ids);
    setMessages(persisted.messages);
    setQueryMetrics(persisted.query_metrics);
    setBackendMetrics(persisted.backend_metrics);
    setEvalRows(persisted.eval_rows);
    hydratedUserIdRef.current = userId;
  }, [authReady, resetSessionState, userId]);

  useEffect(() => {
    if (!authReady || !userId || hydratedUserIdRef.current !== userId) {
      return;
    }

    writePersistedAppState(userId, {
      version: 1,
      saved_at: new Date().toISOString(),
      session_info: sessionInfo,
      papers,
      selected_paper_ids: selectedPaperIds,
      messages,
      query_metrics: queryMetrics,
      backend_metrics: backendMetrics,
      eval_rows: evalRows,
    });
  }, [authReady, backendMetrics, evalRows, messages, papers, queryMetrics, selectedPaperIds, sessionInfo, userId]);

  useEffect(() => {
    let mounted = true;

    const init = async () => {
      const { data, error: sessionError } = await supabase.auth.getSession();
      if (!mounted) return;
      if (sessionError) {
        setError(sessionError.message);
      }
      setSession(data.session ?? null);
      setAuthReady(true);
    };

    init();

    const { data } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      setSession(nextSession);
      if (!nextSession) {
        resetSessionState();
      }
    });

    return () => {
      mounted = false;
      data.subscription.unsubscribe();
    };
  }, [resetSessionState]);

  const signIn = useCallback(async (email: string, password: string) => {
    const { data, error: authError } = await supabase.auth.signInWithPassword({
      email,
      password,
    });
    if (authError) {
      setError(authError.message);
      throw authError;
    }
    resetSessionState();
    setSession(data.session ?? null);
    setError(null);
    if (!data.session) {
      setError("Sign in did not return a session.");
      throw new Error("Sign in did not return a session.");
    }
  }, [resetSessionState]);

  const signUp = useCallback(async (email: string, password: string) => {
    const { data, error: authError } = await supabase.auth.signUp({
      email,
      password,
    });
    if (authError) {
      setError(authError.message);
      throw authError;
    }
    resetSessionState();
    if (!data.session) {
      setError("Account created. Check your email to confirm, then sign in.");
      return;
    }
    setSession(data.session);
    setError(null);
  }, [resetSessionState]);

  const signOut = useCallback(async () => {
    const currentUserId = userId;
    await supabase.auth.signOut();
    setSession(null);
    resetSessionState();
    hydratedUserIdRef.current = null;
    if (currentUserId) {
      removePersistedAppState(currentUserId);
    }
  }, [resetSessionState, userId]);

  const clearError = () => setError(null);

  const refreshMetrics = useCallback(async () => {
    if (!isAuthenticated || !sessionInfo.session_id) {
      setBackendMetrics([]);
      return;
    }
    try {
      const rows = await getMetrics(authToken, sessionInfo.session_id);
      setBackendMetrics(rows);
    } catch (e) {
      if (e instanceof APIError && e.status === 404) {
        if (userId) {
          removePersistedAppState(userId);
        }
        resetSessionState();
        return;
      }
      const msg = e instanceof APIError ? `${e.message} (HTTP ${e.status})` : e instanceof Error ? e.message : "Failed to load metrics";
      setError(msg);
    }
  }, [authToken, isAuthenticated, resetSessionState, sessionInfo.session_id, userId]);

  const refreshEvals = useCallback(async () => {
    if (!isAuthenticated || !sessionInfo.session_id) {
      setEvalRows([]);
      return;
    }
    try {
      const rows = await getEvals(authToken, sessionInfo.session_id);
      setEvalRows(rows);
    } catch (e) {
      if (e instanceof APIError && e.status === 404) {
        if (userId) {
          removePersistedAppState(userId);
        }
        resetSessionState();
        return;
      }
      const msg = e instanceof APIError ? `${e.message} (HTTP ${e.status})` : e instanceof Error ? e.message : "Failed to load evals";
      setError(msg);
    }
  }, [authToken, isAuthenticated, resetSessionState, sessionInfo.session_id, userId]);

  const searchPapersAction = useCallback(async (query: string, searchMode: SearchMode = "all") => {
    if (!isAuthenticated) {
      setError("Please sign in first.");
      return;
    }

    try {
      setLoading(true);
      setError(null);
      const found = await searchPapers(authToken, query, searchMode);
      setPapers(found);
      setSelectedPaperIds([]);
      setSessionInfo((s) => ({
        ...s,
        brain_searches_used: s.brain_searches_used + 1,
        last_activity: new Date().toISOString(),
      }));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Search failed");
    } finally {
      setLoading(false);
    }
  }, [authToken, isAuthenticated]);

  const loadPapersAction = useCallback(async () => {
    if (!isAuthenticated) {
      setError("Please sign in first.");
      return false;
    }
    if (selectedPaperIds.length === 0) {
      setError("Select at least one paper.");
      return false;
    }

    try {
      setLoading(true);
      setError(null);
      setMessages([]);
      setQueryMetrics([]);
      setBackendMetrics([]);
      setEvalRows([]);

      const chosen = papers.filter((p) => selectedPaperIds.includes(p.arxiv_id));
      const pdfUrls = chosen.map((p) => p.pdf_url);

      const ingest = await ingestPapers(authToken, {
        pdf_urls: pdfUrls,
        rag_config: DEFAULT_RAG_CONFIG,
        query: chosen[0]?.refined_query_used || "paper_ingest",
        papers: chosen,
      });

      setSessionInfo((s) => ({
        ...s,
        session_id: ingest.session_id,
        ingest_job_id: ingest.job_id,
        ingest_status: "processing",
        brain_searches_used: 0,
        chat_messages_used: 0,
        loaded_papers: chosen.map((c) => c.title),
        last_activity: new Date().toISOString(),
      }));

      const done = await pollJobUntilReady(authToken, ingest.job_id, ingest.session_id, 180, 2000);

      if (done.status !== "ready") {
        setSessionInfo((s) => ({ ...s, ingest_status: done.status as SessionInfo["ingest_status"] }));
        throw new Error(`Ingest job ended with status: ${done.status}`);
      }

      setSessionInfo((s) => ({ ...s, ingest_status: "ready" }));
      await refreshMetrics();
      await refreshEvals();
      return true;
    } catch (e) {
      setSessionInfo((s) => ({ ...s, ingest_status: "failed" }));
      setError(e instanceof Error ? e.message : "Failed to ingest papers");
      return false;
    } finally {
      setLoading(false);
    }
  }, [authToken, isAuthenticated, papers, selectedPaperIds, refreshMetrics, refreshEvals]);

  const sendMessageAction = useCallback(async (message: string) => {
    if (!isAuthenticated) {
      setError("Please sign in first.");
      return;
    }
    if (!sessionInfo.session_id) {
      setError("No active session. Please ingest papers first.");
      return;
    }
    if (sessionInfo.ingest_status !== "ready") {
      setError("Session is not ready yet. Wait for ingestion to complete.");
      return;
    }

    const userMessage: Message = {
      id: `${Date.now()}-user`,
      role: "user",
      content: message,
      timestamp: new Date().toISOString(),
    };

    const loadingId = `${Date.now()}-assistant-loading`;
    const loadingMessage: Message = {
      id: loadingId,
      role: "assistant",
      content: "Generating response...",
      timestamp: new Date().toISOString(),
      isLoading: true,
    };

    setMessages((prev) => [...prev, userMessage, loadingMessage]);

    try {
      setLoading(true);
      setError(null);

      const historyPayload = messages
        .filter((m) => !m.isLoading)
        .map((m) => ({ role: m.role, content: m.content }));

      const queued = await enqueueChat(authToken, {
        session_id: sessionInfo.session_id,
        query: message,
        message_history: historyPayload,
      });

      const done = await pollJobUntilReady(authToken, queued.job_id, undefined, 180, 2000);
      if (done.status !== "ready") {
        throw new Error(`Chat job ended with status: ${done.status}`);
      }

      const resultObj = (done.result || {}) as ChatResponse | Record<string, unknown>;
      if (typeof resultObj !== "object" || resultObj === null || !("answer" in resultObj)) {
        throw new Error("Invalid chat result payload.");
      }
      const result = resultObj as ChatResponse;

      const assistantMessage: Message = {
        id: `${Date.now()}-assistant`,
        role: "assistant",
        content: result.answer,
        citations: result.citations || [],
        timestamp: new Date().toISOString(),
        intent: result.intent ?? null,
        prompt_tokens: result.prompt_tokens,
        completion_tokens: result.completion_tokens,
        rag_latency_ms: result.rag_latency_ms,
        llm_latency_ms: result.llm_latency_ms,
      };

      setMessages((prev) => prev.filter((m) => m.id !== loadingId).concat(assistantMessage));

      setQueryMetrics((prev) => [
        ...prev,
        {
          request_id: queued.job_id,
          query: message,
          prompt_tokens: result.prompt_tokens,
          completion_tokens: result.completion_tokens,
          rag_latency_ms: result.rag_latency_ms,
          llm_latency_ms: result.llm_latency_ms,
          created_at: new Date().toISOString(),
          intent: result.intent ?? null,
        },
      ]);

      setSessionInfo((s) => ({
        ...s,
        chat_messages_used: s.chat_messages_used + 1,
        last_activity: new Date().toISOString(),
      }));

      await refreshMetrics();
      await refreshEvals();
    } catch (e) {
      setMessages((prev) => prev.filter((m) => m.id !== loadingId));
      const msg = e instanceof APIError ? `${e.message} (HTTP ${e.status})` : e instanceof Error ? e.message : "Chat failed";
      setError(msg);
    } finally {
      setLoading(false);
    }
  }, [authToken, isAuthenticated, messages, refreshMetrics, refreshEvals, sessionInfo.ingest_status, sessionInfo.session_id]);

  const togglePaperSelection = useCallback((paperId: string) => {
    setSelectedPaperIds((prev) =>
      prev.includes(paperId) ? prev.filter((id) => id !== paperId) : [...prev, paperId],
    );
  }, []);

  const clearPapers = useCallback(() => {
    setPapers([]);
    setSelectedPaperIds([]);
  }, []);

  const clearChat = useCallback(() => setMessages([]), []);

  const value = useMemo(
    () => ({
      authReady,
      authToken,
      userEmail,
      isAuthenticated,
      signIn,
      signUp,
      signOut,
      sessionInfo,
      papers,
      selectedPaperIds,
      messages,
      queryMetrics,
      backendMetrics,
      evalRows,
      loading,
      error,
      searchPapersAction,
      loadPapersAction,
      sendMessageAction,
      togglePaperSelection,
      clearPapers,
      clearChat,
      clearError,
      refreshMetrics,
      refreshEvals,
    }),
    [
      authReady,
      authToken,
      userEmail,
      isAuthenticated,
      signIn,
      signUp,
      signOut,
      sessionInfo,
      papers,
      selectedPaperIds,
      messages,
      queryMetrics,
      backendMetrics,
      evalRows,
      loading,
      error,
      searchPapersAction,
      loadPapersAction,
      sendMessageAction,
      togglePaperSelection,
      clearPapers,
      clearChat,
      clearError,
      refreshMetrics,
      refreshEvals,
    ],
  );

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession() {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error("useSession must be used within SessionProvider");
  return ctx;
}

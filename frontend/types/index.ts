export interface PaperResult {
  arxiv_id: string;
  title: string;
  authors: string[];
  pdf_url: string;
  published_date: string;
  similarity_score: number;
  refined_query_used: string;
}

export type SearchMode = "all" | "title" | "author";

export interface Citation {
  title: string;
  page: number | null;
}

export interface ChatResponse {
  answer: string;
  citations: Citation[];
  prompt_tokens: number;
  completion_tokens: number;
  rag_latency_ms: number;
  llm_latency_ms: number;
  intent?: string | null;
  retrieval_strategy?: Record<string, unknown> | null;
}

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations?: Citation[];
  timestamp: string;
  intent?: string | null;
  prompt_tokens?: number;
  completion_tokens?: number;
  rag_latency_ms?: number;
  llm_latency_ms?: number;
  isLoading?: boolean;
}

export interface RagConfig {
  chunk_size: number;
  chunk_overlap: number;
  top_k: number;
  bm25_weight: number;
  semantic_weight: number;
  reranker_enabled: boolean;
}

export interface QueryMetric {
  request_id: string;
  query: string;
  prompt_tokens: number;
  completion_tokens: number;
  rag_latency_ms: number;
  llm_latency_ms: number;
  created_at: string;
  intent?: string | null;
}

export interface EvalRow {
  id?: string;
  session_id: string;
  message_index: number;
  query: string;
  response: string;
  intent: string;
  groundedness: number | null;
  citation_accuracy: number | null;
  intent_fulfillment: number | null;
  retrieval_answer_overlap: number;
  context_utilisation: number;
  created_at?: string;
}

export interface SessionInfo {
  session_id: string | null;
  ingest_job_id: string | null;
  ingest_status: "idle" | "processing" | "ready" | "failed" | "expired";
  brain_searches_used: number;
  chat_messages_used: number;
  loaded_papers: string[];
  last_activity: string;
}

export interface LlmMetricRow {
  id?: string;
  session_id: string;
  message_index?: number | null;
  user_id?: string;
  model?: string;
  prompt_tokens?: number;
  completion_tokens?: number;
  rag_latency_ms?: number;
  llm_latency_ms?: number;
  intent?: string | null;
  timestamp?: string;
  eval_result?: Record<string, unknown> | null;
  rag_configs?: Record<string, unknown> | null;
}

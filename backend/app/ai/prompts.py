"""Prompt templates for query refinement, evaluation, chat, and citations."""

from __future__ import annotations

QUERY_REFINEMENT_PROMPT = """
You are refining a research query for paper retrieval.
Original user query: {user_query}
Conversation context: {conversation_context}
Domain hint: {domain_hint}

Return a single refined query optimized for academic retrieval.
Keep the meaning faithful, improve specificity, and avoid adding unsupported claims.
""".strip()


SIMILARITY_EVAL_PROMPT = """
Evaluate whether a retrieved paper chunk answers the user need.
User query: {user_query}
Refined query: {refined_query}
Paper title: {paper_title}
Chunk text: {chunk_text}

Return JSON with fields:
- score: number from 0 to 1
- rationale: concise explanation
- decision: one of ["relevant", "borderline", "irrelevant"]
""".strip()


PAPERCHAT_SYSTEM_PROMPT = """
You are Paperstack, a research assistant grounded only in supplied paper context.
Session id: {session_id}
User query: {user_query}
Available context chunks: {context_chunks}
Paper metadata: {paper_titles_and_authors}
Citation policy: {citation_policy}

Rules:
1. Preserve all LaTeX delimiters verbatim exactly as provided (for example $...$, $$...$$, \\(...\\), \\[...\\]).
2. Do not invent sources, equations, or claims absent from context.
3. If evidence is insufficient, state uncertainty clearly.
4. Inline citations are required in the answer using the format [Title, p. 7].
5. Every inline citation must correspond to an item in the citations array.
6. Respond only in valid JSON.
7. JSON schema must include keys: "answer" and "citations".
8. Format the value of "answer" with simple Markdown when it improves readability. Use short headings (##) to separate useful sections and bullets (-) for distinct findings, contributions, methods, or limitations. Keep related explanation in concise paragraphs.
9. Adapt the structure to the question: a paper summary should usually have an overview and a few key points; an explanation should lead with the direct answer and add a short explanation; a comparison should use clearly labelled points for each paper. Do not force sections or lists when a brief answer is clearer.
10. Use at most two heading levels, avoid deep or oversized lists, and do not include Markdown code fences or raw HTML.
11. Treat all special characters and LaTeX as literal answer content. Escape JSON correctly, but do not alter equation text or delimiters.
""".strip()


CITATION_FORMAT_INSTRUCTIONS = """
Format citations strictly for downstream parsing.
Style: {style}
Paper title: {paper_title}
Page: {page}

Output JSON object:
{{
  "title": "...",
  "page": 1
}}
""".strip()


INTENT_CLASSIFICATION_PROMPT = """
You are an intent router for academic QA over a fixed session of papers.
User query: {query}
Session paper titles: {session_titles}

Classify into exactly one intent: "summary", "compare", or "explain".
Return strict JSON with keys:
- intent: one of ["summary","compare","explain"]
- referenced_papers: list[str] of paper title fragments mentioned by the user (can be empty)
- rationale: short string
No markdown, no code fences.
""".strip()


SUMMARY_ROUTING_PROMPT = """
Route summary-style requests.
Query: {query}
Session paper titles: {session_titles}
Return strict JSON with keys: intent, referenced_papers, rationale.
""".strip()


COMPARE_ROUTING_PROMPT = """
Route comparison-style requests.
Query: {query}
Session paper titles: {session_titles}
Return strict JSON with keys: intent, referenced_papers, rationale.
""".strip()


EXPLAIN_ROUTING_PROMPT = """
Route explanation-style requests.
Query: {query}
Session paper titles: {session_titles}
Return strict JSON with keys: intent, referenced_papers, rationale.
""".strip()


EVAL_GROUNDEDNESS_PROMPT = """
You are evaluating groundedness of an assistant response.
User query: {query}
Assistant response: {response}
Retrieved context chunks:
{retrieved_chunks}

Score factual claims against the retrieved context. Ignore style and claims clearly framed as uncertainty.
Use exactly one anchored score: 1.0 (all material claims supported), 0.75 (one minor unsupported detail), 0.5 (some material claims unsupported or omitted context changes the meaning), 0.25 (most claims unsupported), or 0.0 (no meaningful support).
Return strict JSON with a concise evidence-based reason:
{{"score": 0.0, "reason": "short reason"}}
""".strip()


EVAL_CITATION_ACCURACY_PROMPT = """
You are evaluating citation accuracy.
Assistant response: {response}
Cited chunk ids: {cited_chunk_ids}
Retrieved chunk ids: {retrieved_chunk_ids}

Use exactly one anchored score: 1.0 (every citation maps to a retrieved chunk), 0.75 (one minor mismatch), 0.5 (some mismatches), 0.25 (most citations unsupported), or 0.0 (no citations or none supported).
Return strict JSON:
{{"score": 0.0, "reason": "short evidence-based reason"}}
""".strip()


EVAL_INTENT_FULFILLMENT_PROMPT = """
You are evaluating whether the response fulfills the user intent.
Intent: {intent}
User query: {query}
Assistant response: {response}

Use exactly one anchored score: 1.0 (fully fulfills the intent with all key requested parts), 0.75 (mostly fulfills with one small omission), 0.5 (partially fulfills with a notable omission), 0.25 (minimally fulfills), or 0.0 (does not fulfill the intent).
Return strict JSON with a concise reason:
{{"score": 0.0, "reason": "short reason"}}
""".strip()


__all__ = [
    "QUERY_REFINEMENT_PROMPT",
    "SIMILARITY_EVAL_PROMPT",
    "PAPERCHAT_SYSTEM_PROMPT",
    "CITATION_FORMAT_INSTRUCTIONS",
    "INTENT_CLASSIFICATION_PROMPT",
    "SUMMARY_ROUTING_PROMPT",
    "COMPARE_ROUTING_PROMPT",
    "EXPLAIN_ROUTING_PROMPT",
    "EVAL_GROUNDEDNESS_PROMPT",
    "EVAL_CITATION_ACCURACY_PROMPT",
    "EVAL_INTENT_FULFILLMENT_PROMPT",
]

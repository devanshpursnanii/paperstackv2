"use client";

import Link from "next/link";
import { useEffect, type CSSProperties } from "react";
import { useSession } from "@/contexts/SessionContext";

export default function MetricsPage() {
  const { authReady, backendMetrics, evalRows, refreshMetrics, refreshEvals, sessionInfo, isAuthenticated } = useSession();

  useEffect(() => {
    if (!isAuthenticated) return;
    void refreshMetrics();
    void refreshEvals();
  }, [isAuthenticated, refreshMetrics, refreshEvals, sessionInfo.session_id]);

  if (!authReady) {
    return <div className="p-6 text-sm text-gray-500">Loading authentication…</div>;
  }

  if (!isAuthenticated) {
    return <div className="p-6 text-sm text-gray-700">Please sign in on the home page to view session metrics.</div>;
  }

  const totalPrompt = backendMetrics.reduce((s, r) => s + Number(r.prompt_tokens || 0), 0);
  const totalCompletion = backendMetrics.reduce((s, r) => s + Number(r.completion_tokens || 0), 0);

  return (
    <div style={{ minHeight: "100vh", background: "#f9fafb" }}>
      <header style={{ borderBottom: "1px solid #e5e7eb", background: "#fff", padding: "16px 24px", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <Link href="/" style={{ color: "#4b5563", fontSize: 14 }}>Back to App</Link>
        <div style={{ display: "flex", gap: 8 }}>
          <button onClick={refreshMetrics}>Refresh Metrics</button>
          <button onClick={refreshEvals}>Refresh Evals</button>
        </div>
      </header>

      <main style={{ maxWidth: 1200, margin: "0 auto", padding: 24 }}>
        <h1 style={{ fontSize: 30, marginBottom: 16 }}>Metrics</h1>
        <p style={{ color: "#6b7280", marginBottom: 16 }}>
          Showing metrics for the active session only.
        </p>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(5, 1fr)", gap: 12, marginBottom: 20 }}>
          <MetricCard label="Session" value={sessionInfo.session_id || "n/a"} small />
          <MetricCard label="Rows" value={String(backendMetrics.length)} />
          <MetricCard label="Prompt Tokens" value={String(totalPrompt)} />
          <MetricCard label="Completion Tokens" value={String(totalCompletion)} />
          <MetricCard label="Eval Rows" value={String(evalRows.length)} />
        </div>

        <section style={{ marginBottom: 24 }}>
          <h2 style={{ fontSize: 22, marginBottom: 10 }}>LLM Metrics (Supabase)</h2>
          <div style={{ background: "#fff", border: "1px solid #e5e7eb", borderRadius: 10, overflow: "auto" }}>
            <table style={{ width: "100%", borderCollapse: "collapse" }}>
              <thead style={{ background: "#f3f4f6" }}>
                <tr>
                  <th style={th}>time</th>
                  <th style={th}>session</th>
                  <th style={th}>model</th>
                  <th style={th}>intent</th>
                  <th style={th}>prompt</th>
                  <th style={th}>completion</th>
                  <th style={th}>rag ms</th>
                  <th style={th}>llm ms</th>
                </tr>
              </thead>
              <tbody>
                {backendMetrics.length === 0 ? (
                  <tr><td style={td} colSpan={8}>No rows yet.</td></tr>
                ) : backendMetrics.map((r, i) => (
                  <tr key={`${r.id || i}-${r.timestamp || ""}`}>
                    <td style={td}>{r.timestamp || "-"}</td>
                    <td style={td}>{r.session_id || "-"}</td>
                    <td style={td}>{r.model || "-"}</td>
                    <td style={td}>{r.intent || "-"}</td>
                    <td style={td}>{Number(r.prompt_tokens || 0)}</td>
                    <td style={td}>{Number(r.completion_tokens || 0)}</td>
                    <td style={td}>{Number(r.rag_latency_ms || 0).toFixed(1)}</td>
                    <td style={td}>{Number(r.llm_latency_ms || 0).toFixed(1)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section>
          <h2 style={{ fontSize: 22, marginBottom: 6 }}>Evaluation Rows</h2>
          <p style={{ color: "#6b7280", fontSize: 13, marginBottom: 10 }}>
            Grounding, citation, and intent are model judge estimates on a 0–1 scale. Answer/context overlap is lexical; context used is the share of retrieved chunks cited. Older saved rows are not recalculated.
          </p>
          <div style={{ background: "#fff", border: "1px solid #e5e7eb", borderRadius: 10, overflow: "auto" }}>
            <table style={{ width: "100%", borderCollapse: "collapse" }}>
              <thead style={{ background: "#f3f4f6" }}>
                <tr>
                  <th style={th}>idx</th>
                  <th style={th}>intent</th>
                  <th style={th}>grounded (judge)</th>
                  <th style={th}>citation (judge)</th>
                  <th style={th}>intent (judge)</th>
                  <th style={th}>answer/context overlap</th>
                  <th style={th}>context used</th>
                </tr>
              </thead>
              <tbody>
                {evalRows.length === 0 ? (
                  <tr><td style={td} colSpan={7}>No eval rows yet.</td></tr>
                ) : evalRows.map((e, i) => (
                  <tr key={`${e.id || i}-${e.message_index}`}>
                    <td style={td}>{e.message_index}</td>
                    <td style={td}>{e.intent}</td>
                    <td style={td}>{e.groundedness == null ? "-" : e.groundedness.toFixed(3)}</td>
                    <td style={td}>{e.citation_accuracy == null ? "-" : e.citation_accuracy.toFixed(3)}</td>
                    <td style={td}>{e.intent_fulfillment == null ? "-" : e.intent_fulfillment.toFixed(3)}</td>
                    <td style={td}>{e.retrieval_answer_overlap.toFixed(3)}</td>
                    <td style={td}>{e.context_utilisation.toFixed(3)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </main>
    </div>
  );
}

function MetricCard({ label, value, small = false }: { label: string; value: string; small?: boolean }) {
  return (
    <div style={{ background: "#fff", border: "1px solid #e5e7eb", borderRadius: 10, padding: 14 }}>
      <div style={{ fontSize: 12, color: "#6b7280" }}>{label}</div>
      <div style={{ fontSize: small ? 12 : 22, fontWeight: 700, color: "#111827", overflow: "hidden", textOverflow: "ellipsis" }}>{value}</div>
    </div>
  );
}

const th: CSSProperties = { textAlign: "left", fontSize: 12, color: "#374151", padding: 12, borderBottom: "1px solid #e5e7eb" };
const td: CSSProperties = { textAlign: "left", fontSize: 13, color: "#111827", padding: 12, borderBottom: "1px solid #f3f4f6" };

import Link from "next/link";

export default function AboutPage() {
  return (
    <div style={{ minHeight: "100vh", background: "#f9fafb" }}>
      <header style={{ borderBottom: "1px solid #e5e7eb", background: "#fff", padding: "16px 24px" }}>
        <Link href="/" style={{ color: "#4b5563", fontSize: 14 }}>Back to App</Link>
      </header>

      <main style={{ maxWidth: 900, margin: "0 auto", padding: 24 }}>
        <h1 style={{ fontSize: 40, marginBottom: 8 }}>PaperStack</h1>
        <p style={{ color: "#4b5563", marginBottom: 24 }}>End-to-end research workflow: PaperBrain discovery + async PaperChat + Supabase-backed metrics/evals.</p>

        <section style={{ marginBottom: 24 }}>
          <h2 style={{ fontSize: 24, marginBottom: 8 }}>Flow</h2>
          <ol style={{ color: "#374151", lineHeight: 1.7 }}>
            <li>Paste Supabase Bearer JWT in app header.</li>
            <li>Search on PaperBrain (`/search`).</li>
            <li>Select up to 2 papers and ingest (`/ingest` + `/job/{"{id}"}` polling).</li>
            <li>Chat via async jobs (`/chat` + `/job/{"{id}"}` polling).</li>
            <li>View citations, latency/tokens, backend metrics, and evals.</li>
          </ol>
        </section>

        <section>
          <h2 style={{ fontSize: 24, marginBottom: 8 }}>Notes</h2>
          <p style={{ color: "#374151" }}>
            This frontend is now wired to the current backend endpoints and reflects live queue-based processing and Supabase data.
          </p>
        </section>
      </main>
    </div>
  );
}

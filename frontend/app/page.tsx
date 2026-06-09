"use client";

import { useState, type FormEvent } from "react";
import Header from "@/components/Header";
import ChatMain from "@/components/ChatMain";
import BrainSidebar from "@/components/BrainSidebar";
import MetricsSidebar from "@/components/MetricsSidebar";
import { useSession } from "@/contexts/SessionContext";

export default function HomePage() {
  const { authReady, isAuthenticated, signIn, signUp, error, clearError } = useSession();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [submitting, setSubmitting] = useState(false);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!email.trim() || !password.trim()) return;

    try {
      setSubmitting(true);
      clearError();
      if (mode === "signin") {
        await signIn(email.trim(), password);
      } else {
        await signUp(email.trim(), password);
      }
    } catch (err) {
      // The provider already surfaces user-friendly errors. No extra handling here.
      void err;
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-white">
      <Header />

      {!authReady ? (
        <div className="flex flex-1 items-center justify-center px-6 py-12">
          <div className="rounded-2xl border border-gray-200 bg-white px-6 py-10 text-center shadow-sm">
            <p className="text-sm text-gray-500">Loading authentication…</p>
          </div>
        </div>
      ) : !isAuthenticated ? (
        <div className="flex flex-1 items-center justify-center px-6 py-10">
          <div className="grid w-full max-w-5xl gap-6 rounded-[2rem] border border-gray-200 bg-white p-6 shadow-[0_20px_70px_rgba(0,0,0,0.08)] lg:grid-cols-[1.1fr_0.9fr]">
            <section className="flex flex-col justify-between rounded-[1.5rem] bg-[linear-gradient(160deg,#111827,#1f2937_55%,#374151)] p-8 text-white">
              <div className="max-w-lg space-y-4">
                <p className="text-sm uppercase tracking-[0.25em] text-white/60">Paperstack</p>
                <h1 className="text-4xl font-semibold leading-tight">Search, chat, and evaluate research papers in one place.</h1>
                <p className="text-sm leading-6 text-white/80">
                  Sign in with Supabase to access your private session. Once you authenticate, you’ll land in the same PaperBrain, PaperChat, and metrics workflow you already built.
                </p>
              </div>

              <div className="mt-8 grid gap-3 text-sm text-white/75 sm:grid-cols-3">
                <div className="rounded-2xl border border-white/10 bg-white/5 p-4">
                  <p className="font-medium text-white">Brain</p>
                  <p className="mt-1">Search arXiv and load up to 2 papers per session.</p>
                </div>
                <div className="rounded-2xl border border-white/10 bg-white/5 p-4">
                  <p className="font-medium text-white">Chat</p>
                  <p className="mt-1">Ask questions with citations from the active session only.</p>
                </div>
                <div className="rounded-2xl border border-white/10 bg-white/5 p-4">
                  <p className="font-medium text-white">Metrics</p>
                  <p className="mt-1">View session-scoped logs and evals that expire with the session.</p>
                </div>
              </div>
            </section>

            <section className="flex flex-col justify-center rounded-[1.5rem] border border-gray-200 bg-[#faf7f0] p-8">
              <div className="mb-6">
                <p className="text-sm font-medium uppercase tracking-[0.2em] text-gray-500">Secure access</p>
                <h2 className="mt-2 text-2xl font-semibold text-gray-900">Sign in to Paperstack</h2>
                <p className="mt-2 text-sm text-gray-600">Use your Supabase email and password. New users can create an account right here.</p>
              </div>

              <form className="space-y-4" onSubmit={submit}>
                <label className="block">
                  <span className="mb-1 block text-sm font-medium text-gray-700">Email</span>
                  <input
                    type="email"
                    value={email}
                    onChange={(event) => setEmail(event.target.value)}
                    className="w-full rounded-xl border border-gray-300 bg-white px-4 py-3 text-sm text-gray-900 outline-none transition focus:border-gray-900 focus:ring-1 focus:ring-gray-900"
                    placeholder="you@example.com"
                    autoComplete="email"
                    required
                  />
                </label>

                <label className="block">
                  <span className="mb-1 block text-sm font-medium text-gray-700">Password</span>
                  <input
                    type="password"
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    className="w-full rounded-xl border border-gray-300 bg-white px-4 py-3 text-sm text-gray-900 outline-none transition focus:border-gray-900 focus:ring-1 focus:ring-gray-900"
                    placeholder="Minimum 6 characters"
                    autoComplete={mode === "signin" ? "current-password" : "new-password"}
                    required
                  />
                </label>

                {error && (
                  <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
                    {error}
                  </div>
                )}

                <button
                  type="submit"
                  disabled={submitting}
                  className="w-full rounded-xl bg-gray-900 px-4 py-3 text-sm font-medium text-white transition hover:bg-gray-800 disabled:cursor-not-allowed disabled:bg-gray-400"
                >
                  {submitting ? "Please wait…" : mode === "signin" ? "Sign in" : "Create account"}
                </button>
              </form>

              <div className="mt-4 text-center text-sm text-gray-600">
                {mode === "signin" ? (
                  <button onClick={() => setMode("signup")} className="font-medium text-gray-900 hover:underline">
                    Need an account? Create one
                  </button>
                ) : (
                  <button onClick={() => setMode("signin")} className="font-medium text-gray-900 hover:underline">
                    Already have an account? Sign in
                  </button>
                )}
              </div>
            </section>
          </div>
        </div>
      ) : (
        <div className="flex flex-1 overflow-hidden px-6 pb-6 pt-4">
          <div className="grid h-full min-h-0 w-full grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)] gap-6">
            <div className="min-h-0">
              <ChatMain />
            </div>

            <div className="flex min-h-0 flex-col gap-6">
              <div className="min-h-0 flex-1">
                <BrainSidebar />
              </div>
              <div className="min-h-0 flex-[0.42]">
                <MetricsSidebar />
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

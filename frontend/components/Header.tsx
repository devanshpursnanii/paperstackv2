"use client";

import Link from "next/link";
import { FileText } from "lucide-react";
import { useSession } from "@/contexts/SessionContext";

export default function Header() {
  const { isAuthenticated, userEmail, signOut } = useSession();

  return (
    <header className="border-b border-gray-200 bg-white px-6 py-4">
      <div className="relative flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gray-900">
            <FileText className="h-5 w-5 text-white" />
          </div>
          {isAuthenticated && userEmail && (
            <div className="hidden text-xs text-gray-500 sm:block">
              Signed in as <span className="font-medium text-gray-800">{userEmail}</span>
            </div>
          )}
        </div>

        <h1 className="absolute left-1/2 -translate-x-1/2 text-xl font-semibold text-gray-900">
          PaperStack
        </h1>

        <nav className="flex items-center gap-6">
          <Link href="/" className="text-sm text-gray-600 hover:text-gray-900">
            Home
          </Link>
          {isAuthenticated && (
            <Link href="/metrics" className="text-sm text-gray-600 hover:text-gray-900">
              Metrics
            </Link>
          )}
          <Link href="/about" className="text-sm text-gray-600 hover:text-gray-900">
            About
          </Link>
          {isAuthenticated && (
            <button onClick={() => void signOut()} className="rounded-full border border-gray-300 px-3 py-1 text-sm text-gray-700 hover:border-gray-900 hover:text-gray-900">
              Sign out
            </button>
          )}
        </nav>
      </div>
    </header>
  );
}

import type { Metadata } from "next";
import "./globals.css";
import { SessionProvider } from "@/contexts/SessionContext";

export const metadata: Metadata = {
  title: "PaperStack | AI-Powered Paper Chat",
  description: "Search, load, and chat with research papers using AI",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="h-full bg-white antialiased">
        <SessionProvider>{children}</SessionProvider>
      </body>
    </html>
  );
}

import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import { Suspense } from "react";
import "./globals.css";
import { Navbar } from "@/components/Navbar";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "Research Intelligence Agent",
  description:
    "Autonomous evidence-based academic research assistant with citation verification.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable}`}>
      <body className="min-h-screen bg-zinc-50 text-zinc-900 antialiased">
        <Suspense fallback={<div className="h-14 border-b border-zinc-200 bg-white" />}>
          <Navbar />
        </Suspense>
        <main className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
          <Suspense fallback={<div className="py-8 text-sm text-zinc-500">Loading...</div>}>
            {children}
          </Suspense>
        </main>
      </body>
    </html>
  );
}

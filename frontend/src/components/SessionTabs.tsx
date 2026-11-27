"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

interface SessionTabsProps {
  sessionId: string;
}

export function SessionTabs({ sessionId }: SessionTabsProps) {
  const pathname = usePathname();
  const base = `/research/${sessionId}`;

  const tabs = [
    { href: base, label: "Progress" },
    { href: `${base}/report`, label: "Report" },
    { href: `${base}/evidence`, label: "Evidence" },
    { href: `${base}/sources`, label: "Sources" },
  ];

  return (
    <nav aria-label="Research Session Sections" className="border-b border-zinc-200 bg-white">
      <div className="mx-auto flex max-w-6xl gap-6 px-4 sm:px-6">
        {tabs.map((tab) => {
          const isActive = pathname === tab.href;
          return (
            <Link
              key={tab.href}
              href={tab.href}
              className={`border-b-2 py-3 text-sm font-medium transition-colors ${
                isActive
                  ? "border-zinc-900 text-zinc-900"
                  : "border-transparent text-zinc-500 hover:border-zinc-300 hover:text-zinc-800"
              }`}
            >
              {tab.label}
            </Link>
          );
        })}
      </div>
    </nav>
  );
}

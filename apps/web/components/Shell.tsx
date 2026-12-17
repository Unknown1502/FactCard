"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

const NAV = [
  { href: "/", label: "Overview" },
  { href: "/new", label: "New research" },
  { href: "/about", label: "Documentation" },
];

export function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const active = (href: string) => (href === "/" ? path === "/" || path.startsWith("/runs") : path.startsWith(href));
  return (
    <div className="min-h-screen md:grid md:grid-cols-[232px_1fr]">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-50 focus:rounded focus:bg-surface focus:px-3 focus:py-2">Skip to content</a>
      <aside className="border-b border-rule bg-ink text-white md:sticky md:top-0 md:h-screen md:border-b-0">
        <div className="flex items-center justify-between gap-6 px-5 py-4 md:flex-col md:items-start md:gap-8 md:py-6">
          <Link href="/" className="flex items-center gap-2.5" aria-label="FactCard home">
            <svg width="26" height="26" viewBox="0 0 26 26" aria-hidden><rect x="1" y="3" width="24" height="20" rx="3" fill="#FFFFFF" /><rect x="5" y="8" width="11" height="2.4" fill="#14202C" /><rect x="5" y="13" width="15" height="2.4" fill="#14202C" opacity=".45" /><rect x="5" y="17.4" width="8" height="2.4" fill="#2338C4" /></svg>
            <span className="text-lg font-bold tracking-tight">FactCard</span>
          </Link>
          <nav aria-label="Primary" className="flex gap-1 md:w-full md:flex-col">
            {NAV.map((n) => (
              <Link key={n.href} href={n.href} aria-current={active(n.href) ? "page" : undefined}
                className={`rounded-md px-3 py-2 text-sm font-medium transition-colors ${active(n.href) ? "bg-white text-ink" : "text-white/75 hover:bg-white/10 hover:text-white"}`}>
                {n.label}
              </Link>
            ))}
          </nav>
        </div>
        <p className="hidden px-5 text-[12.5px] leading-snug text-white/55 md:absolute md:bottom-6 md:block md:w-[232px]">
          Public pages only. Local open-weight model. Nothing is sent or published without your approval.
        </p>
      </aside>
      <main id="main" className="min-w-0 px-5 py-7 md:px-10 md:py-9">{children}</main>
    </div>
  );
}

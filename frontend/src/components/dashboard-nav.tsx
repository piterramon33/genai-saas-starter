"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense } from "react";

import { cn } from "@/components/ui";

const NAV = [
  { href: "/dashboard", label: "Overview" },
  { href: "/dashboard/review", label: "New review" },
  { href: "/dashboard/reviews", label: "History" },
  { href: "/dashboard/keys", label: "API keys" },
  { href: "/dashboard/settings", label: "Settings" },
];

function NavLinks({ pathname }: { pathname: string | null }) {
  return (
    <nav className="flex gap-1 overflow-x-auto px-3 pb-3 md:flex-col md:pb-0">
      {NAV.map((item) => {
        // Match whole segments so "/dashboard/reviews" does not also light up "/dashboard/review".
        const active =
          pathname !== null &&
          (pathname === item.href ||
            (item.href !== "/dashboard" && pathname.startsWith(`${item.href}/`)));
        return (
          <Link
            key={item.href}
            href={item.href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "whitespace-nowrap rounded-lg px-3 py-2 text-sm",
              active
                ? "bg-violet-50 font-medium text-violet-700 dark:bg-violet-950 dark:text-violet-300"
                : "text-zinc-600 hover:bg-zinc-100 dark:text-zinc-400 dark:hover:bg-zinc-800",
            )}
          >
            {item.label}
          </Link>
        );
      })}
    </nav>
  );
}

function ActiveNavLinks() {
  return <NavLinks pathname={usePathname()} />;
}

/**
 * Sidebar links. `usePathname` reads request-time URL data, so it lives inside Suspense
 * (required with Cache Components); the fallback is the same list with nothing highlighted.
 */
export function DashboardNav() {
  return (
    <Suspense fallback={<NavLinks pathname={null} />}>
      <ActiveNavLinks />
    </Suspense>
  );
}

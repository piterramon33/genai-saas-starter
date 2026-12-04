import Link from "next/link";

import { formatDate, scoreTone } from "@/lib/format";
import type { ReviewSummary } from "@/lib/types";

import { StatusBadge, cn } from "./ui";

export function ReviewTable({
  reviews,
  emptyMessage = "No reviews yet.",
}: {
  reviews: ReviewSummary[];
  emptyMessage?: string;
}) {
  if (reviews.length === 0) {
    return <p className="py-8 text-center text-sm text-zinc-500">{emptyMessage}</p>;
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="text-xs uppercase tracking-wide text-zinc-500">
          <tr>
            <th className="py-2 pr-4 font-medium">Review</th>
            <th className="py-2 pr-4 font-medium">Score</th>
            <th className="py-2 pr-4 font-medium">Findings</th>
            <th className="py-2 pr-4 font-medium">Source</th>
            <th className="py-2 font-medium">When</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800">
          {reviews.map((r) => (
            <tr key={r.id} className="hover:bg-zinc-50 dark:hover:bg-zinc-800/50">
              <td className="max-w-xs py-3 pr-4">
                <Link href={`/dashboard/reviews/${r.id}`} className="block">
                  <span className="flex items-center gap-2 font-medium">
                    {r.filename ?? `${r.language} snippet`} <StatusBadge status={r.status} />
                  </span>
                  <span className="block truncate text-xs text-zinc-500">{r.summary ?? r.model}</span>
                </Link>
              </td>
              <td className={cn("py-3 pr-4 font-semibold", scoreTone(r.score))}>{r.score ?? "–"}</td>
              <td className="py-3 pr-4">{r.findings_count}</td>
              <td className="py-3 pr-4 text-zinc-500">{r.source}</td>
              <td className="py-3 whitespace-nowrap text-zinc-500">{formatDate(r.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

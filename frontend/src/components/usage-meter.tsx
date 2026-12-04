import { formatNumber } from "@/lib/format";
import type { Usage } from "@/lib/types";

import { Card, cn } from "./ui";

export function UsageMeter({ usage }: { usage: Usage }) {
  const pct = usage.quota ? Math.min(100, Math.round((usage.used / usage.quota) * 100)) : 0;
  const resets = new Date(usage.period_end).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  return (
    <Card>
      <div className="flex items-baseline justify-between">
        <p className="text-sm font-medium text-zinc-500">Reviews this month</p>
        <span className="rounded-md bg-violet-500/10 px-2 py-0.5 text-xs font-medium text-violet-700 dark:text-violet-300">
          {usage.plan.name} plan
        </span>
      </div>
      <p className="mt-2 text-3xl font-semibold">
        {usage.used}
        <span className="text-base font-normal text-zinc-400"> / {usage.quota}</span>
      </p>
      <div className="mt-3 h-2 overflow-hidden rounded-full bg-zinc-100 dark:bg-zinc-800">
        <div
          className={cn("h-full rounded-full", pct >= 90 ? "bg-rose-500" : pct >= 70 ? "bg-amber-500" : "bg-violet-500")}
          style={{ width: `${pct}%` }}
        />
      </div>
      <p className="mt-2 text-xs text-zinc-500">
        {usage.remaining} left · resets {resets} · {formatNumber(usage.input_tokens + usage.output_tokens)} tokens
      </p>
    </Card>
  );
}

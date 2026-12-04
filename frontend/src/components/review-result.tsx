import { scoreTone } from "@/lib/format";
import type { ReviewResult, Severity } from "@/lib/types";

import { Card, SeverityBadge, cn } from "./ui";

const ORDER: Severity[] = ["critical", "high", "medium", "low", "info"];

export function ScoreRing({ score }: { score: number | null }) {
  const value = score ?? 0;
  return (
    <div className="relative grid h-20 w-20 shrink-0 place-items-center">
      <svg viewBox="0 0 36 36" className="absolute inset-0 -rotate-90">
        <circle cx="18" cy="18" r="15.9" fill="none" strokeWidth="3" className="stroke-zinc-200 dark:stroke-zinc-800" />
        <circle
          cx="18"
          cy="18"
          r="15.9"
          fill="none"
          strokeWidth="3"
          strokeLinecap="round"
          strokeDasharray={`${value} 100`}
          className={cn("stroke-current", scoreTone(score))}
        />
      </svg>
      <span className={cn("text-xl font-bold", scoreTone(score))}>{score ?? "–"}</span>
    </div>
  );
}

export function ReviewResultView({ result }: { result: ReviewResult }) {
  const counts = ORDER.map((s) => [s, result.findings.filter((f) => f.severity === s).length] as const).filter(
    ([, n]) => n > 0,
  );
  return (
    <div className="space-y-4">
      <Card className="flex items-center gap-5">
        <ScoreRing score={result.score} />
        <div className="min-w-0">
          <p className="text-sm leading-relaxed text-zinc-700 dark:text-zinc-300">{result.summary}</p>
          {counts.length > 0 && (
            <div className="mt-3 flex flex-wrap gap-2">
              {counts.map(([severity, n]) => (
                <span key={severity} className="inline-flex items-center gap-1.5 text-xs text-zinc-500">
                  <SeverityBadge severity={severity} /> × {n}
                </span>
              ))}
            </div>
          )}
        </div>
      </Card>

      {result.findings.length === 0 ? (
        <Card>
          <p className="text-sm text-zinc-500">No findings. Nice work.</p>
        </Card>
      ) : (
        <ol className="space-y-3">
          {result.findings.map((finding, i) => (
            <li key={i}>
              <Card className="p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <SeverityBadge severity={finding.severity} />
                  <h3 className="font-medium">{finding.title}</h3>
                  {(finding.file || finding.line) && (
                    <code className="ml-auto rounded bg-zinc-100 px-1.5 py-0.5 text-xs text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300">
                      {finding.file ?? "input"}
                      {finding.line ? `:${finding.line}` : ""}
                    </code>
                  )}
                </div>
                <p className="mt-2 text-sm leading-relaxed text-zinc-600 dark:text-zinc-400">{finding.explanation}</p>
                {finding.suggested_fix && (
                  <div className="mt-3">
                    <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-zinc-500">Suggested fix</p>
                    <pre className="overflow-x-auto whitespace-pre-wrap rounded-lg bg-zinc-950 p-3 text-xs text-zinc-100">
                      {finding.suggested_fix}
                    </pre>
                  </div>
                )}
              </Card>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

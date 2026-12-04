"use client";

import Link from "next/link";
import { useParams } from "next/navigation";

import { ReviewResultView } from "@/components/review-result";
import { Alert, Card, PageHeader, Spinner, StatusBadge } from "@/components/ui";
import { formatDate } from "@/lib/format";
import type { Review } from "@/lib/types";
import { useApi } from "@/lib/use-api";

export function ReviewDetail() {
  const params = useParams<{ id: string }>();
  const { data: review, error, loading } = useApi<Review>(`/api/reviews/${encodeURIComponent(params.id)}`);

  return (
    <>
      <Link href="/dashboard/reviews" className="mb-4 inline-block text-sm text-zinc-500 hover:underline">
        ← Back to history
      </Link>
      {error && <Alert>{error}</Alert>}
      {loading && !review && <Spinner />}
      {review && (
        <>
          <PageHeader
            title={review.filename ?? `${review.language} snippet`}
            description={`${formatDate(review.created_at)} · ${review.provider}/${review.model} · ${review.source} · ${
              review.input_tokens + review.output_tokens
            } tokens`}
            action={<StatusBadge status={review.status} />}
          />
          <div className="grid gap-6 lg:grid-cols-2">
            <div className="min-w-0">
              {review.result ? (
                <ReviewResultView result={review.result} />
              ) : (
                <Alert>{review.error ?? "This review has no result."}</Alert>
              )}
            </div>
            <Card className="min-w-0 p-0">
              <p className="border-b border-zinc-200 px-4 py-2 text-xs text-zinc-500 dark:border-zinc-800">Input</p>
              <pre className="max-h-[36rem] overflow-auto p-4 font-mono text-xs leading-relaxed">
                {review.input_text.split("\n").map((line, i) => (
                  <span
                    key={i}
                    className={
                      line.startsWith("+") && !line.startsWith("+++")
                        ? "block bg-emerald-500/10 text-emerald-800 dark:text-emerald-300"
                        : line.startsWith("-") && !line.startsWith("---")
                          ? "block bg-rose-500/10 text-rose-800 dark:text-rose-300"
                          : "block"
                    }
                  >
                    {line || " "}
                  </span>
                ))}
              </pre>
            </Card>
          </div>
        </>
      )}
    </>
  );
}

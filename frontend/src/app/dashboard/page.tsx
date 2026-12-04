"use client";

import Link from "next/link";

import { useAuth } from "@/components/auth-provider";
import { ReviewTable } from "@/components/review-table";
import { Alert, Card, PageHeader, Spinner } from "@/components/ui";
import { UsageMeter } from "@/components/usage-meter";
import type { Overview } from "@/lib/types";
import { useApi } from "@/lib/use-api";

export default function OverviewPage() {
  const { user } = useAuth();
  const { data, error, loading } = useApi<Overview>("/api/overview");

  return (
    <>
      <PageHeader
        title={`Hi${user?.name ? `, ${user.name.split(" ")[0]}` : ""}`}
        description="Your usage this month and latest reviews."
        action={
          <Link
            href="/dashboard/review"
            className="rounded-lg bg-violet-600 px-4 py-2 text-sm font-medium text-white hover:bg-violet-500"
          >
            New review
          </Link>
        }
      />
      {error && <Alert>{error}</Alert>}
      {loading && !data && <Spinner />}
      {data && (
        <div className="space-y-6">
          <div className="grid gap-4 md:grid-cols-3">
            <UsageMeter usage={data.usage} />
            <Card>
              <p className="text-sm font-medium text-zinc-500">Average score (recent)</p>
              <p className="mt-2 text-3xl font-semibold">
                {(() => {
                  const scored = data.recent_reviews.filter((r) => r.score !== null);
                  return scored.length
                    ? Math.round(scored.reduce((sum, r) => sum + (r.score ?? 0), 0) / scored.length)
                    : "–";
                })()}
              </p>
              <p className="mt-2 text-xs text-zinc-500">Across your last {data.recent_reviews.length} reviews</p>
            </Card>
            <Card>
              <p className="text-sm font-medium text-zinc-500">Findings (recent)</p>
              <p className="mt-2 text-3xl font-semibold">
                {data.recent_reviews.reduce((sum, r) => sum + r.findings_count, 0)}
              </p>
              <p className="mt-2 text-xs text-zinc-500">
                Call the API from CI with a key from <Link className="underline" href="/dashboard/keys">API keys</Link>
              </p>
            </Card>
          </div>
          <Card>
            <div className="mb-2 flex items-center justify-between">
              <h2 className="font-medium">Recent reviews</h2>
              <Link href="/dashboard/reviews" className="text-sm text-violet-600 hover:underline">
                View all
              </Link>
            </div>
            <ReviewTable reviews={data.recent_reviews} />
          </Card>
        </div>
      )}
    </>
  );
}

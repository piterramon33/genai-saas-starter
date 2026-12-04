"use client";

import { useEffect, useState } from "react";

import { ReviewTable } from "@/components/review-table";
import { Alert, Button, Card, Input, PageHeader, Select, Spinner } from "@/components/ui";
import type { ReviewPage } from "@/lib/types";
import { useApi } from "@/lib/use-api";

const PAGE_SIZE = 20;

export default function HistoryPage() {
  const [query, setQuery] = useState("");
  const [debounced, setDebounced] = useState("");
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);

  useEffect(() => {
    const t = setTimeout(() => {
      setDebounced(query.trim());
      setOffset(0);
    }, 300);
    return () => clearTimeout(t);
  }, [query]);

  const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(offset) });
  if (debounced) params.set("q", debounced);
  if (status) params.set("status", status);
  const { data, error, loading } = useApi<ReviewPage>(`/api/reviews?${params}`);

  return (
    <>
      <PageHeader title="Review history" description="Search by filename, language, summary or code." />
      <Card>
        <div className="mb-4 flex flex-col gap-3 sm:flex-row">
          <Input
            type="search"
            placeholder="Search reviews…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            aria-label="Search reviews"
          />
          <Select
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setOffset(0);
            }}
            className="sm:w-44"
            aria-label="Filter by status"
          >
            <option value="">All statuses</option>
            <option value="completed">Completed</option>
            <option value="failed">Failed</option>
            <option value="pending">Pending</option>
          </Select>
        </div>
        {error && <Alert>{error}</Alert>}
        {loading && !data ? <Spinner /> : data && (
          <ReviewTable
            reviews={data.items}
            emptyMessage={debounced || status ? "No reviews match these filters." : undefined}
          />
        )}
        {data && data.total > PAGE_SIZE && (
          <div className="mt-4 flex items-center justify-between text-sm text-zinc-500">
            <span>
              {offset + 1}–{Math.min(offset + PAGE_SIZE, data.total)} of {data.total}
            </span>
            <div className="flex gap-2">
              <Button variant="secondary" disabled={offset === 0} onClick={() => setOffset(offset - PAGE_SIZE)}>
                Previous
              </Button>
              <Button
                variant="secondary"
                disabled={offset + PAGE_SIZE >= data.total}
                onClick={() => setOffset(offset + PAGE_SIZE)}
              >
                Next
              </Button>
            </div>
          </div>
        )}
      </Card>
    </>
  );
}

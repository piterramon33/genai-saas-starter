"use client";

import { useState } from "react";

import { Alert, Button, Card, Input, Label, PageHeader, Spinner } from "@/components/ui";
import { API_URL, ApiError, api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import type { ApiKey, ApiKeyCreated } from "@/lib/types";
import { useApi } from "@/lib/use-api";

export default function ApiKeysPage() {
  const { data: keys, error, loading, reload } = useApi<ApiKey[]>("/api/keys");
  const [name, setName] = useState("");
  const [created, setCreated] = useState<ApiKeyCreated | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  async function createKey(e: React.FormEvent) {
    e.preventDefault();
    setActionError(null);
    try {
      setCreated(await api<ApiKeyCreated>("/api/keys", "POST", { name }));
      setName("");
      setCopied(false);
      await reload();
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Could not create the key.");
    }
  }

  async function revoke(id: string) {
    if (!confirm("Revoke this key? Requests using it will start failing immediately.")) return;
    setActionError(null);
    try {
      await api<void>(`/api/keys/${id}`, "DELETE");
      await reload();
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Could not revoke the key.");
    }
  }

  const curl = `curl -X POST ${API_URL}/v1/reviews \\
  -H "Authorization: Bearer ${created?.key ?? "gsk_..."}" \\
  -H "Content-Type: application/json" \\
  -d '{"content": "def f(x):\\n    return eval(x)", "language": "python"}'`;

  return (
    <>
      <PageHeader title="API keys" description="Call the public API from scripts and CI. Keys are stored hashed." />
      <div className="space-y-6">
        <Card>
          <form onSubmit={createKey} className="flex flex-col gap-3 sm:flex-row sm:items-end">
            <div className="flex-1">
              <Label htmlFor="key-name">Key name</Label>
              <Input
                id="key-name"
                required
                maxLength={100}
                placeholder="e.g. GitHub Actions"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </div>
            <Button type="submit">Create key</Button>
          </form>
          {created && (
            <div className="mt-4 space-y-2">
              <Alert tone="success">Copy this key now. It will not be shown again.</Alert>
              <div className="flex gap-2">
                <code className="flex-1 overflow-x-auto rounded-lg bg-zinc-950 px-3 py-2 text-xs text-zinc-100">
                  {created.key}
                </code>
                <Button
                  variant="secondary"
                  type="button"
                  onClick={async () => {
                    await navigator.clipboard.writeText(created.key);
                    setCopied(true);
                  }}
                >
                  {copied ? "Copied" : "Copy"}
                </Button>
              </div>
            </div>
          )}
          {actionError && (
            <div className="mt-4">
              <Alert>{actionError}</Alert>
            </div>
          )}
        </Card>

        <Card>
          <h2 className="mb-3 font-medium">Your keys</h2>
          {error && <Alert>{error}</Alert>}
          {loading && !keys && <Spinner />}
          {keys && keys.length === 0 && <p className="text-sm text-zinc-500">No keys yet.</p>}
          {keys && keys.length > 0 && (
            <ul className="divide-y divide-zinc-100 dark:divide-zinc-800">
              {keys.map((k) => (
                <li key={k.id} className="flex flex-wrap items-center gap-3 py-3 text-sm">
                  <div className="min-w-0 flex-1">
                    <p className="font-medium">
                      {k.name}
                      {k.revoked_at && <span className="ml-2 text-xs font-normal text-rose-600">revoked</span>}
                    </p>
                    <p className="text-xs text-zinc-500">
                      <code>{k.prefix}…</code> · created {formatDate(k.created_at)} ·{" "}
                      {k.last_used_at ? `last used ${formatDate(k.last_used_at)}` : "never used"}
                    </p>
                  </div>
                  {!k.revoked_at && (
                    <Button variant="danger" onClick={() => revoke(k.id)}>
                      Revoke
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card>
          <h2 className="mb-2 font-medium">Quick start</h2>
          <p className="mb-3 text-sm text-zinc-500">
            Add <code>&quot;stream&quot;: true</code> to receive Server-Sent Events. Full reference at{" "}
            <a className="text-violet-600 underline" href={`${API_URL}/docs`} target="_blank" rel="noreferrer">
              /docs
            </a>
            .
          </p>
          <pre className="overflow-x-auto rounded-lg bg-zinc-950 p-4 text-xs text-zinc-100">{curl}</pre>
        </Card>
      </div>
    </>
  );
}

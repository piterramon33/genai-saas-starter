"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { useAuth } from "@/components/auth-provider";
import { ReviewResultView } from "@/components/review-result";
import { Alert, Button, Card, Input, Label, PageHeader, Select, Spinner } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { postSse } from "@/lib/sse";
import type { ModelsInfo, Review } from "@/lib/types";
import { useApi } from "@/lib/use-api";

const MAX_CHARS = 60_000;

const SAMPLE_DIFF = `diff --git a/app/users.py b/app/users.py
--- a/app/users.py
+++ b/app/users.py
@@ -1,6 +1,14 @@
 import sqlite3
+import subprocess
 
 DB_PATH = "app.db"
+API_KEY = "sk-live-4f9a8b7c6d5e"
 
-def find_user(user_id):
-    return None
+def find_user(username):
+    cursor = sqlite3.connect(DB_PATH).cursor()
+    cursor.execute(f"SELECT * FROM users WHERE name = '{username}'")
+    return cursor.fetchone()
+
+def backup(path):
+    subprocess.run(f"tar czf backup.tgz {path}", shell=True)
`;

type Phase = "idle" | "streaming" | "done" | "error";

export default function NewReviewPage() {
  const { user } = useAuth();
  const models = useApi<ModelsInfo>("/api/models");
  const [content, setContent] = useState("");
  const [language, setLanguage] = useState("auto");
  const [filename, setFilename] = useState("");
  const [model, setModel] = useState("");
  const [phase, setPhase] = useState<Phase>("idle");
  const [stream, setStream] = useState("");
  const [review, setReview] = useState<Review | null>(null);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const outputRef = useRef<HTMLPreElement | null>(null);

  useEffect(() => {
    if (outputRef.current) outputRef.current.scrollTop = outputRef.current.scrollHeight;
  }, [stream]);

  useEffect(() => () => abortRef.current?.abort(), []);

  async function onFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    if (file.size > MAX_CHARS * 4) {
      setError("That file is too large to review in one go. Split it into smaller patches.");
      return;
    }
    setContent(await file.text());
    setFilename(file.name);
    setError(null);
  }

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setReview(null);
    setStream("");
    setPhase("streaming");
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      await postSse(
        "/api/reviews",
        { content, language, filename: filename || null, model: model || null, stream: true },
        ({ event, data }) => {
          if (event === "token") setStream((s) => s + String(data.text ?? ""));
          else if (event === "reset") setStream("");
          else if (event === "result") {
            setReview(data as unknown as Review);
            setPhase("done");
          } else if (event === "error") {
            setError(String(data.message ?? "The review failed."));
            setPhase("error");
          }
        },
        controller.signal,
      );
      setPhase((p) => (p === "streaming" ? "error" : p));
    } catch (err) {
      if (controller.signal.aborted) {
        setPhase("idle");
        return;
      }
      setError(err instanceof ApiError ? err.message : "The connection was interrupted.");
      setPhase("error");
    }
  }

  const busy = phase === "streaming";
  const defaultModel = user?.default_model || models.data?.default_model;

  return (
    <>
      <PageHeader title="New review" description="Paste a unified diff or a code snippet, or upload a .patch / .diff file." />
      <div className="grid gap-6 lg:grid-cols-2">
        <form onSubmit={onSubmit} className="space-y-4">
          <Card className="space-y-4">
            <div className="flex items-center justify-between">
              <Label htmlFor="content">Code or diff</Label>
              <div className="flex gap-2">
                <label className="cursor-pointer rounded-lg px-2 py-1 text-xs text-violet-600 hover:bg-violet-50 dark:hover:bg-violet-950">
                  Upload file
                  <input
                    type="file"
                    accept=".patch,.diff,.txt,.py,.ts,.tsx,.js,.jsx,.go,.java,.rs,.rb,.php,.cs,.c,.cpp,.sql,.sh"
                    className="sr-only"
                    onChange={onFile}
                  />
                </label>
                <button
                  type="button"
                  className="rounded-lg px-2 py-1 text-xs text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
                  onClick={() => {
                    setContent(SAMPLE_DIFF);
                    setFilename("users.diff");
                    setLanguage("python");
                  }}
                >
                  Load sample
                </button>
              </div>
            </div>
            <textarea
              id="content"
              required
              value={content}
              onChange={(e) => setContent(e.target.value)}
              spellCheck={false}
              placeholder="diff --git a/... or paste code here"
              className="h-80 w-full resize-y rounded-lg border border-zinc-300 bg-zinc-50 p-3 font-mono text-xs leading-relaxed outline-none focus:border-violet-500 focus:ring-2 focus:ring-violet-500/20 dark:border-zinc-700 dark:bg-zinc-950"
            />
            <p className={content.length > MAX_CHARS ? "text-xs text-rose-600" : "text-xs text-zinc-500"}>
              {content.length.toLocaleString()} / {MAX_CHARS.toLocaleString()} characters
            </p>
            <div className="grid gap-4 sm:grid-cols-3">
              <div>
                <Label htmlFor="language">Language</Label>
                <Select id="language" value={language} onChange={(e) => setLanguage(e.target.value)}>
                  {(models.data?.languages ?? ["auto"]).map((l) => (
                    <option key={l} value={l}>
                      {l}
                    </option>
                  ))}
                </Select>
              </div>
              <div>
                <Label htmlFor="filename">Filename</Label>
                <Input id="filename" value={filename} onChange={(e) => setFilename(e.target.value)} placeholder="optional" />
              </div>
              <div>
                <Label htmlFor="model">Model</Label>
                <Select id="model" value={model} onChange={(e) => setModel(e.target.value)}>
                  <option value="">Default ({defaultModel ?? "…"})</option>
                  {models.data?.models.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </Select>
              </div>
            </div>
          </Card>
          {error && <Alert>{error}</Alert>}
          <div className="flex gap-3">
            <Button type="submit" disabled={busy || !content.trim() || content.length > MAX_CHARS}>
              {busy && <Spinner />}
              {busy ? "Reviewing…" : "Run review"}
            </Button>
            {busy && (
              <Button type="button" variant="secondary" onClick={() => abortRef.current?.abort()}>
                Cancel
              </Button>
            )}
          </div>
        </form>

        <div className="min-w-0 space-y-4">
          {phase === "idle" && !review && (
            <Card className="grid h-full min-h-64 place-items-center text-center text-sm text-zinc-500">
              <p>
                The review streams here token by token,
                <br />
                then turns into a structured report.
              </p>
            </Card>
          )}
          {(busy || (phase === "error" && stream)) && (
            <Card className="p-0">
              <div className="flex items-center gap-2 border-b border-zinc-200 px-4 py-2 text-xs text-zinc-500 dark:border-zinc-800">
                {busy && <Spinner />} Live model output
              </div>
              <pre
                ref={outputRef}
                className="max-h-96 overflow-auto whitespace-pre-wrap p-4 font-mono text-xs text-zinc-700 dark:text-zinc-300"
              >
                {stream || "Waiting for the first token…"}
              </pre>
            </Card>
          )}
          {review?.result && (
            <>
              <ReviewResultView result={review.result} />
              <p className="text-xs text-zinc-500">
                Saved to <Link href={`/dashboard/reviews/${review.id}`} className="underline">history</Link> ·{" "}
                {review.provider}/{review.model} · {review.input_tokens + review.output_tokens} tokens
              </p>
            </>
          )}
        </div>
      </div>
    </>
  );
}

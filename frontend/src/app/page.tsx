import Link from "next/link";

import { Logo } from "@/components/logo";
import { ThemeToggle } from "@/components/theme-toggle";

const FEATURES = [
  ["Streaming reviews", "Findings appear token by token over Server-Sent Events, then lock into a validated result."],
  ["Structured output", "Severity, file, line, explanation and a suggested fix for every finding, plus an overall score."],
  ["Bring your model", "Claude by default; OpenAI, Gemini or a local Ollama model with one environment variable."],
  ["Public REST API", "Create an API key and call POST /v1/reviews from CI, with or without streaming."],
  ["Plans and quotas", "Monthly usage metering per user with clear 429s when a plan runs out."],
  ["Secure by default", "argon2 passwords, httpOnly cookies, refresh rotation, CSRF checks and hashed API keys."],
];

const SAMPLE = `$ curl -N https://api.example.com/v1/reviews \
    -H "Authorization: Bearer gsk_..." \
    -d '{"content": "<your diff>", "stream": true}'

event: token
data: {"text":"{\\"summary\\": \\"Found 3 issue(s)..."}
event: result
data: {"score": 42, "findings": [...]}`;

export default function Home() {
  return (
    <div className="min-h-screen">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-6 py-5">
        <Logo />
        <nav className="flex items-center gap-2 text-sm">
          <ThemeToggle />
          <Link href="/login" className="rounded-lg px-3 py-2 hover:bg-zinc-100 dark:hover:bg-zinc-800">
            Log in
          </Link>
          <Link href="/signup" className="rounded-lg bg-violet-600 px-3 py-2 font-medium text-white hover:bg-violet-500">
            Get started
          </Link>
        </nav>
      </header>

      <main className="mx-auto max-w-6xl px-6 pb-24">
        <section className="grid items-center gap-12 py-16 lg:grid-cols-2">
          <div>
            <p className="mb-4 inline-flex rounded-full border border-violet-200 bg-violet-50 px-3 py-1 text-xs font-medium text-violet-700 dark:border-violet-900 dark:bg-violet-950 dark:text-violet-300">
              AI Code Reviewer · a GenAI SaaS starter
            </p>
            <h1 className="text-4xl font-semibold leading-tight tracking-tight sm:text-5xl">
              Code review in seconds, <span className="text-violet-600 dark:text-violet-400">before</span> your teammates
              see it.
            </h1>
            <p className="mt-5 max-w-xl text-lg text-zinc-600 dark:text-zinc-400">
              Paste a diff or upload a patch. The reviewer streams back a structured review with severity-ranked findings,
              exact lines and suggested fixes, and keeps every review in your history.
            </p>
            <div className="mt-8 flex gap-3">
              <Link href="/signup" className="rounded-lg bg-violet-600 px-5 py-3 font-medium text-white hover:bg-violet-500">
                Start free: 50 reviews/month
              </Link>
              <Link
                href="/login"
                className="rounded-lg border border-zinc-300 px-5 py-3 font-medium hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-800"
              >
                Try the demo
              </Link>
            </div>
          </div>
          <pre className="overflow-x-auto rounded-2xl bg-zinc-950 p-6 text-xs leading-relaxed text-zinc-300 shadow-xl ring-1 ring-zinc-800">
            {SAMPLE}
          </pre>
        </section>

        <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map(([title, body]) => (
            <div key={title} className="rounded-xl border border-zinc-200 bg-white p-5 dark:border-zinc-800 dark:bg-zinc-900">
              <h2 className="font-medium">{title}</h2>
              <p className="mt-2 text-sm text-zinc-600 dark:text-zinc-400">{body}</p>
            </div>
          ))}
        </section>
      </main>
    </div>
  );
}

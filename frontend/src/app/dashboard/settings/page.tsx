"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { useAuth } from "@/components/auth-provider";
import { Alert, Button, Card, Input, Label, PageHeader, Select } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import type { ModelsInfo, User } from "@/lib/types";
import { useApi } from "@/lib/use-api";

export default function SettingsPage() {
  const { user, setUser, logout } = useAuth();
  const router = useRouter();
  const models = useApi<ModelsInfo>("/api/models");
  const [name, setName] = useState(user?.name ?? "");
  const [defaultModel, setDefaultModel] = useState(user?.default_model ?? "");
  const [message, setMessage] = useState<{ tone: "success" | "error"; text: string } | null>(null);
  const [saving, setSaving] = useState(false);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setMessage(null);
    try {
      const updated = await api<User>("/api/me", "PATCH", { name, default_model: defaultModel });
      setUser(updated);
      setMessage({ tone: "success", text: "Settings saved." });
    } catch (err) {
      setMessage({ tone: "error", text: err instanceof ApiError ? err.message : "Could not save settings." });
    } finally {
      setSaving(false);
    }
  }

  if (!user) return null;
  return (
    <>
      <PageHeader title="Settings" description="Profile and review defaults." />
      <div className="max-w-xl space-y-6">
        <Card>
          <form onSubmit={save} className="space-y-4">
            <div>
              <Label htmlFor="email">Email</Label>
              <Input id="email" value={user.email} disabled />
            </div>
            <div>
              <Label htmlFor="name">Name</Label>
              <Input id="name" value={name} maxLength={200} onChange={(e) => setName(e.target.value)} />
            </div>
            <div>
              <Label htmlFor="default-model">Default model</Label>
              <Select id="default-model" value={defaultModel} onChange={(e) => setDefaultModel(e.target.value)}>
                <option value="">Provider default ({models.data?.default_model ?? "…"})</option>
                {models.data?.models.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </Select>
              <p className="mt-1 text-xs text-zinc-500">
                Provider: <code>{models.data?.provider ?? "…"}</code> (set by the server&apos;s LLM_PROVIDER).
              </p>
            </div>
            {message && <Alert tone={message.tone}>{message.text}</Alert>}
            <Button type="submit" disabled={saving}>
              Save changes
            </Button>
          </form>
        </Card>
        <Card>
          <h2 className="font-medium">Plan</h2>
          <p className="mt-1 text-sm text-zinc-500">
            {user.plan.name}: {user.plan.monthly_review_quota} reviews per month.
          </p>
        </Card>
        <Button
          variant="secondary"
          onClick={async () => {
            await logout();
            router.replace("/login");
          }}
        >
          Log out
        </Button>
      </div>
    </>
  );
}

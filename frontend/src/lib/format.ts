export function formatDate(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function scoreTone(score: number | null): string {
  if (score === null) return "text-zinc-400";
  if (score >= 90) return "text-emerald-500";
  if (score >= 70) return "text-lime-500";
  if (score >= 40) return "text-amber-500";
  return "text-rose-500";
}

export function formatNumber(n: number): string {
  return new Intl.NumberFormat().format(n);
}

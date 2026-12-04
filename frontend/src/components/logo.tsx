import Link from "next/link";

export function Logo() {
  return (
    <Link href="/" className="flex items-center gap-2 font-semibold tracking-tight">
      <span className="grid h-7 w-7 place-items-center rounded-lg bg-violet-600 text-sm text-white">{"</>"}</span>
      Code Reviewer
    </Link>
  );
}

const STATUS_STYLES: Record<string, string> = {
  completed: "bg-emerald-50 text-emerald-700 border-emerald-200",
  verified: "bg-emerald-50 text-emerald-700 border-emerald-200",
  running: "bg-blue-50 text-blue-700 border-blue-200",
  pending: "bg-zinc-100 text-zinc-700 border-zinc-200",
  partially_supported: "bg-amber-50 text-amber-700 border-amber-200",
  unverified: "bg-amber-50 text-amber-700 border-amber-200",
  interrupted: "bg-amber-50 text-amber-700 border-amber-200",
  cancelled: "bg-zinc-100 text-zinc-600 border-zinc-200",
  failed: "bg-red-50 text-red-700 border-red-200",
  unsupported: "bg-red-50 text-red-700 border-red-200",
  invalid: "bg-red-50 text-red-700 border-red-200",
};

export function StatusBadge({ status }: { status: string }) {
  const style = STATUS_STYLES[status] ?? "bg-zinc-100 text-zinc-700 border-zinc-200";
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${style}`}
    >
      {status.replace(/_/g, " ")}
    </span>
  );
}

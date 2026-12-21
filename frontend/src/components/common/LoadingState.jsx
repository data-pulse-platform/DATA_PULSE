export default function LoadingState({ label = "Loading" }) {
  return (
    <div className="flex min-h-32 items-center justify-center rounded-xl border border-zinc-200 bg-white">
      <div className="flex items-center gap-3 text-sm text-zinc-500">
        <span className="h-4 w-4 animate-spin rounded-full border-2 border-zinc-200 border-t-ink" />
        {label}
      </div>
    </div>
  );
}

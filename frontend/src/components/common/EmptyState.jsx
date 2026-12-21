export default function EmptyState({ title = "No data available", description }) {
  return (
    <div className="grid min-h-48 place-items-center rounded-xl border border-dashed border-zinc-300 bg-zinc-50/50 px-6 text-center">
      <div>
        <p className="text-sm font-600 text-ink">{title}</p>
        {description && (
          <p className="mt-1 max-w-md text-sm leading-6 text-zinc-500">{description}</p>
        )}
      </div>
    </div>
  );
}

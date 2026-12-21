export default function PageHeader({ title, description, action }) {
  return (
    <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h2 className="text-2xl font-700 tracking-tight text-ink">{title}</h2>
        {description && (
          <p className="mt-1 max-w-2xl text-sm leading-6 text-zinc-500">{description}</p>
        )}
      </div>
      {action}
    </div>
  );
}

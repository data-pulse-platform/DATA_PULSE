export default function ErrorState({ title = "Unable to load data", description }) {
  return (
    <div className="rounded-xl border border-red-200 bg-red-50 px-5 py-4">
      <p className="text-sm font-600 text-red-800">{title}</p>
      {description && <p className="mt-1 text-sm text-red-700">{description}</p>}
    </div>
  );
}

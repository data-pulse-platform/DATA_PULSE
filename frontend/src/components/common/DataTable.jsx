export default function DataTable({ columns = [], rows = [], emptyTitle, emptyDescription }) {
  if (rows.length === 0) {
    return (
      <div className="overflow-hidden rounded-xl border border-zinc-200 bg-white">
        <div className="grid min-h-48 place-items-center px-6 text-center">
          <div>
            <p className="text-sm font-600 text-ink">{emptyTitle ?? "No records"}</p>
            {emptyDescription && (
              <p className="mt-1 text-sm text-zinc-500">{emptyDescription}</p>
            )}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="overflow-x-auto rounded-xl border border-zinc-200 bg-white">
      <table className="w-full border-collapse text-left">
        <thead className="border-b border-zinc-200 bg-zinc-50/70">
          <tr>
            {columns.map((column) => (
              <th key={column.key} className="px-4 py-3 text-xs font-600 text-zinc-500">
                {column.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={row.id ?? index} className="border-b border-zinc-100 last:border-0">
              {columns.map((column) => (
                <td key={column.key} className="whitespace-nowrap px-4 py-3 text-sm text-zinc-600">
                  {typeof column.render === "function"
                    ? column.render(row[column.key], row)
                    : row[column.key] ?? "—"}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

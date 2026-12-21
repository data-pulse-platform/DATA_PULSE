import {
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
} from "recharts";

export default function TrustClassificationChart({ summary }) {
  const data = [
    {
      name: "High trust",
      value: summary.high_trust_assets,
      color: "#AFC7A5",
    },
    {
      name: "Needs attention",
      value: summary.assets_requiring_attention,
      color: "#D8C77F",
    },
    {
      name: "Insufficient information",
      value: summary.assets_with_insufficient_information,
      color: "#9CC8E3",
    },
  ].filter((item) => item.value > 0);

  if (summary.total_assets === 0) return null;

  return (
    <section className="min-w-0 rounded-xl border border-zinc-200 bg-white p-4 sm:p-5">
      <div className="mb-3">
        <h2 className="text-sm font-600 text-ink">Global trust classification</h2>
        <p className="mt-1 text-xs leading-5 text-zinc-500">
          Classification of all {summary.total_assets.toLocaleString()} registered assets.
        </p>
      </div>
      <div className="h-56 min-w-0">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie
              data={data}
              dataKey="value"
              nameKey="name"
              innerRadius="58%"
              outerRadius="82%"
              paddingAngle={2}
              isAnimationActive={false}
            >
              {data.map((entry) => (
                <Cell key={entry.name} fill={entry.color} stroke="#fff" />
              ))}
            </Pie>
            <Tooltip
              formatter={(value, name) => [Number(value).toLocaleString(), name]}
            />
            <Legend verticalAlign="bottom" height={40} />
          </PieChart>
        </ResponsiveContainer>
      </div>
    </section>
  );
}

import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import EmptyState from "../common/EmptyState";

const JOB_STATUSES = [
  { key: "succeeded", label: "Succeeded", color: "#AFC7A5" },
  { key: "failed", label: "Failed", color: "#C98787" },
  { key: "running", label: "Running", color: "#C7B6E5" },
  { key: "queued", label: "Queued", color: "#9CC8E3" },
  { key: "partial", label: "Partial", color: "#D8C77F" },
  { key: "cancelled", label: "Cancelled", color: "#A1A1AA" },
];

const QUALITY_STATUSES = [
  { key: "passed", label: "Passed", color: "#AFC7A5" },
  { key: "warning", label: "Warning", color: "#D8C77F" },
  { key: "failed", label: "Failed", color: "#C98787" },
  { key: "unevaluated", label: "Unevaluated", color: "#9CC8E3" },
];

function ChartPanel({ title, description, children }) {
  return (
    <section className="min-w-0 rounded-xl border border-zinc-200 bg-white p-4 sm:p-5">
      <div className="mb-3">
        <h3 className="text-sm font-600 text-ink">{title}</h3>
        <p className="mt-1 text-xs leading-5 text-zinc-500">{description}</p>
      </div>
      {children}
    </section>
  );
}

function chartTooltip(value, name) {
  return [value == null ? "Unavailable" : Number(value).toLocaleString(), name];
}

function JobStatusChart({ summary }) {
  const data = JOB_STATUSES.map((status) => ({
    name: status.label,
    count: summary.job_status_counts[status.key] ?? 0,
    color: status.color,
  }));
  const total = data.reduce((sum, item) => sum + item.count, 0);

  return (
    <ChartPanel
      title="Ingestion job status"
      description={`All ${total.toLocaleString()} recorded job attempts · global`}
    >
      {total === 0 ? (
        <EmptyState
          title="No ingestion jobs recorded"
          description="Job status counts will appear after ingestion attempts are stored."
        />
      ) : (
        <div className="h-64 min-w-0">
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={data}
                dataKey="count"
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
              <Tooltip formatter={chartTooltip} />
              <Legend verticalAlign="bottom" height={42} />
            </PieChart>
          </ResponsiveContainer>
        </div>
      )}
    </ChartPanel>
  );
}

function QualityStatusChart({ items }) {
  const counts = {
    passed: 0,
    warning: 0,
    failed: 0,
    unevaluated: 0,
  };
  let incompleteCount = 0;
  for (const item of items) {
    if (item.quality_validation) {
      counts[item.quality_validation.status] += 1;
    } else {
      counts.unevaluated += 1;
      if (item.quality_validation_state === "incomplete") incompleteCount += 1;
    }
  }
  const data = QUALITY_STATUSES.map((status) => ({
    name: status.label,
    count: counts[status.key],
    color: status.color,
  }));
  const total = data.reduce((sum, item) => sum + item.count, 0);

  return (
    <ChartPanel
      title="Quality status distribution"
      description={`Batches on the displayed page · ${incompleteCount} incomplete evaluation${incompleteCount === 1 ? "" : "s"} counted as unevaluated`}
    >
      {total === 0 ? (
        <EmptyState
          title="No batches on this page"
          description="Quality status distribution will appear when batches are available."
        />
      ) : (
        <div className="h-64 min-w-0">
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={data}
                dataKey="count"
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
              <Tooltip formatter={chartTooltip} />
              <Legend verticalAlign="bottom" height={42} />
            </PieChart>
          </ResponsiveContainer>
        </div>
      )}
    </ChartPanel>
  );
}

function ReconciliationChart({ items }) {
  const data = items
    .filter((item) => item.reconciliation)
    .map((item) => ({
      batch: item.batch_key,
      missing: item.reconciliation.missing_record_count,
      duplicates: item.reconciliation.duplicate_record_count,
    }));

  return (
    <ChartPanel
      title="Reconciliation overview"
      description="Missing and duplicate records · evaluated batches on the displayed page"
    >
      {data.length === 0 ? (
        <EmptyState
          title="No reconciliation results available"
          description="Only previously persisted reconciliation results are shown here."
        />
      ) : (
        <div className="h-64 min-w-0">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ top: 8, right: 12, bottom: 24, left: 0 }}>
              <CartesianGrid stroke="#E4E4E7" strokeDasharray="3 3" vertical={false} />
              <XAxis
                dataKey="batch"
                tick={{ fill: "#71717A", fontSize: 10 }}
                tickFormatter={(value) => (value.length > 14 ? `${value.slice(0, 12)}…` : value)}
                interval={0}
                angle={-20}
                textAnchor="end"
                height={48}
                label={{ value: "Batch", position: "insideBottom", offset: -18 }}
              />
              <YAxis
                allowDecimals={false}
                tick={{ fill: "#71717A", fontSize: 11 }}
                label={{ value: "Records", angle: -90, position: "insideLeft" }}
              />
              <Tooltip formatter={chartTooltip} />
              <Legend />
              <Bar dataKey="missing" name="Missing records" fill="#9CC8E3" />
              <Bar dataKey="duplicates" name="Duplicate records" fill="#C7B6E5" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </ChartPanel>
  );
}

function IngestionActivityChart({ items }) {
  const countsByDate = new Map();
  for (const item of items) {
    const queuedAt = item.latest_job?.queued_at;
    if (!queuedAt) continue;
    const date = new Date(queuedAt);
    if (Number.isNaN(date.getTime())) continue;
    const dateKey = date.toISOString().slice(0, 10);
    countsByDate.set(dateKey, (countsByDate.get(dateKey) ?? 0) + 1);
  }
  const data = [...countsByDate.entries()]
    .sort(([left], [right]) => left.localeCompare(right))
    .map(([date, jobs]) => ({ date, jobs }));

  return (
    <ChartPanel
      title="Ingestion activity"
      description="Latest job attempt per batch, grouped by queued date · displayed page (UTC)"
    >
      {data.length < 2 ? (
        <EmptyState
          title="Not enough activity to show a trend"
          description="At least two queued dates are needed for a meaningful line chart."
        />
      ) : (
        <div className="h-64 min-w-0">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data} margin={{ top: 8, right: 16, bottom: 4, left: 0 }}>
              <CartesianGrid stroke="#E4E4E7" strokeDasharray="3 3" vertical={false} />
              <XAxis
                dataKey="date"
                tick={{ fill: "#71717A", fontSize: 11 }}
                label={{ value: "Queued date (UTC)", position: "insideBottom", offset: -2 }}
              />
              <YAxis
                allowDecimals={false}
                tick={{ fill: "#71717A", fontSize: 11 }}
                label={{ value: "Batches", angle: -90, position: "insideLeft" }}
              />
              <Tooltip formatter={chartTooltip} />
              <Legend />
              <Line
                type="monotone"
                dataKey="jobs"
                name="Latest attempts queued"
                stroke="#8D79B8"
                strokeWidth={2}
                dot={{ r: 3 }}
                activeDot={{ r: 5 }}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </ChartPanel>
  );
}

export default function MonitoringCharts({ summary, items }) {
  return (
    <div className="grid min-w-0 gap-4 xl:grid-cols-2">
      <JobStatusChart summary={summary} />
      <QualityStatusChart items={items} />
      <ReconciliationChart items={items} />
      <IngestionActivityChart items={items} />
    </div>
  );
}

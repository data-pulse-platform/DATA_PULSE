import { useCallback, useEffect, useRef, useState } from "react";
import axios from "axios";
import { Link } from "react-router-dom";
import { RefreshCw } from "lucide-react";
import DataTable from "../../components/common/DataTable";
import EmptyState from "../../components/common/EmptyState";
import ErrorState from "../../components/common/ErrorState";
import LoadingState from "../../components/common/LoadingState";
import PageHeader from "../../components/common/PageHeader";
import StatCard from "../../components/common/StatCard";
import StatusBadge from "../../components/common/StatusBadge";
import api from "../../services/api";

const HEALTH_SEGMENTS = [
  { key: "healthy", label: "Healthy", color: "#AFC7A5" },
  { key: "warning", label: "Warning", color: "#D8C77F" },
  { key: "failed", label: "Failed", color: "#C98787" },
  { key: "in_progress", label: "In progress", color: "#C7B6E5" },
  { key: "unevaluated", label: "Unevaluated", color: "#9CC8E3" },
];

function formatDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "—"
    : new Intl.DateTimeFormat(undefined, {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(date);
}

function jobTone(status) {
  if (status === "succeeded") return "passed";
  if (status === "partial") return "warning";
  if (status === "failed" || status === "cancelled") return "failed";
  return "neutral";
}

function incidentTone(severity) {
  if (severity === "critical") return "failed";
  if (severity === "high" || severity === "medium") return "warning";
  return "neutral";
}

function overviewErrorMessage(error) {
  if (error.response?.status === 404) {
    return {
      title: "Overview endpoint unavailable",
      description: "The backend does not currently expose the Overview API.",
    };
  }
  if (error.response) {
    return {
      title: "Overview could not be loaded",
      description: `The API returned HTTP ${error.response.status}. Try refreshing.`,
    };
  }
  if (error.request) {
    return {
      title: "Backend unavailable",
      description: "Could not reach the API. Check that the backend is running, then retry.",
    };
  }
  return {
    title: "Overview could not be loaded",
    description: "An unexpected error occurred while loading operational data.",
  };
}

function HealthOverview({ assetHealth }) {
  return (
    <section className="rounded-xl border border-zinc-200 bg-white p-5 sm:p-6">
      <div className="mb-5">
        <h3 className="text-base font-600 text-ink">Data asset health</h3>
        <p className="mt-1 text-sm text-zinc-500">
          Operational health from each asset’s latest batch and its persisted quality results.
          This is distinct from the persisted trust classification shown in the Trust Center.
        </p>
      </div>
      {assetHealth.total_assets === 0 ? (
        <EmptyState
          title="No data assets registered"
          description="Register an asset and run a batch to see its health here."
        />
      ) : (
        <div>
          <div
            role="img"
            aria-label={`Asset health distribution across ${assetHealth.total_assets} assets`}
          >
            <div className="flex h-3 overflow-hidden rounded-full bg-zinc-100">
              {HEALTH_SEGMENTS.map((segment) => {
                const count = assetHealth[segment.key];
                if (count === 0) return null;
                return (
                  <span
                    key={segment.key}
                    title={`${segment.label}: ${count}`}
                    style={{
                      width: `${(count / assetHealth.total_assets) * 100}%`,
                      backgroundColor: segment.color,
                    }}
                  />
                );
              })}
            </div>
          </div>
          <ul className="mt-6 grid gap-x-8 gap-y-3 sm:grid-cols-2">
            {HEALTH_SEGMENTS.map((segment) => (
              <li key={segment.key} className="flex items-center justify-between gap-4">
                  <span className="flex items-center gap-2 text-sm text-zinc-600">
                    <span
                      className="h-2.5 w-2.5 rounded-sm"
                      style={{ backgroundColor: segment.color }}
                    />
                    {segment.label}
                  </span>
                  <span className="text-sm font-600 tabular-nums text-ink">
                    {assetHealth[segment.key]}
                  </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <p className="mt-4 border-t border-zinc-100 pt-3 text-xs leading-5 text-zinc-400">
        {assetHealth.method}
      </p>
    </section>
  );
}

export default function OverviewPage() {
  const [overview, setOverview] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState(null);
  const requestRef = useRef(null);

  const loadOverview = useCallback(async (background = false) => {
    requestRef.current?.abort();
    const controller = new AbortController();
    requestRef.current = controller;
    setError(null);
    if (background) {
      setRefreshing(true);
    } else {
      setLoading(true);
    }

    try {
      const response = await api.get("/overview", {
        params: { limit: 8 },
        signal: controller.signal,
      });
      if (requestRef.current === controller) {
        setOverview(response.data);
      }
    } catch (requestError) {
      if (!axios.isCancel(requestError) && requestRef.current === controller) {
        setError(overviewErrorMessage(requestError));
      }
    } finally {
      if (requestRef.current === controller) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, []);

  useEffect(() => {
    loadOverview();
    return () => requestRef.current?.abort();
  }, [loadOverview]);

  const jobColumns = [
    {
      key: "batch_key",
      label: "Batch",
      render: (batchKey, row) => (
        <Link
          to={`/monitoring?batch_id=${row.batch_id}`}
          className="font-600 text-ink underline decoration-zinc-300 underline-offset-4 hover:decoration-[#8D79B8] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#8D79B8]"
        >
          {batchKey}
        </Link>
      ),
    },
    {
      key: "asset_name",
      label: "Asset",
      render: (assetName, row) => (
        <Link
          to={`/assets/${row.asset_id}`}
          className="text-ink underline decoration-zinc-300 underline-offset-4 hover:decoration-[#8D79B8] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#8D79B8]"
        >
          {assetName}
        </Link>
      ),
    },
    {
      key: "status",
      label: "Status",
      render: (status) => <StatusBadge tone={jobTone(status)}>{status}</StatusBadge>,
    },
    {
      key: "records_written_count",
      label: "Records written",
      render: (count, row) => `${count.toLocaleString()} / ${row.records_read_count.toLocaleString()}`,
    },
    {
      key: "queued_at",
      label: "Queued",
      render: formatDate,
    },
  ];

  const incidentColumns = [
    {
      key: "title",
      label: "Incident",
      render: (title, row) => (
        <div className="max-w-xs whitespace-normal">
          <Link
            to={`/incidents/${row.incident_id}`}
            className="font-600 text-ink underline decoration-zinc-300 underline-offset-4 hover:decoration-[#8D79B8] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#8D79B8]"
          >
            {title}
          </Link>
          <p className="mt-0.5 text-xs text-zinc-400">{row.asset_name ?? row.batch_key ?? "Unlinked"}</p>
        </div>
      ),
    },
    {
      key: "severity",
      label: "Severity",
      render: (severity) => (
        <StatusBadge tone={incidentTone(severity)}>{severity}</StatusBadge>
      ),
    },
    {
      key: "status",
      label: "Status",
      render: (status) => (
        <StatusBadge tone={status === "resolved" || status === "closed" ? "passed" : "neutral"}>
          {status}
        </StatusBadge>
      ),
    },
    {
      key: "detected_at",
      label: "Detected",
      render: formatDate,
    },
  ];

  const activeAttentionAssets = overview
    ? overview.asset_health.warning + overview.asset_health.failed
    : 0;
  const errorState = error;

  return (
    <>
      <PageHeader
        title="Overview"
        description="A current view of data asset health and recent operations."
        action={
          <button
            type="button"
            onClick={() => loadOverview(Boolean(overview))}
            disabled={loading || refreshing}
            className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-zinc-200 bg-white px-3.5 text-sm font-600 text-ink transition hover:bg-zinc-50 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <RefreshCw size={15} className={refreshing ? "animate-spin" : ""} />
            {refreshing ? "Refreshing" : "Refresh"}
          </button>
        }
      />

      {errorState && (
        <div className="mb-5">
          <ErrorState title={errorState.title} description={errorState.description} />
          <button
            type="button"
            onClick={() => loadOverview(Boolean(overview))}
            disabled={loading || refreshing}
            className="mt-2 text-sm font-600 text-zinc-700 underline decoration-zinc-300 underline-offset-4 hover:text-ink disabled:opacity-60"
          >
            Retry
          </button>
        </div>
      )}

      {loading && !overview ? (
        <LoadingState label="Loading operational overview" />
      ) : overview ? (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard
              label="Data assets"
              value={overview.asset_health.total_assets.toLocaleString()}
              detail="Registered in the platform"
              tone="lavender"
            />
            <StatCard
              label="Healthy assets"
              value={overview.asset_health.healthy.toLocaleString()}
              detail="Latest batch checks all passed"
              tone="sage"
            />
            <StatCard
              label="Assets requiring attention"
              value={activeAttentionAssets.toLocaleString()}
              detail={`${overview.asset_health.warning} warning · ${overview.asset_health.failed} failed`}
              tone="sky"
            />
            <StatCard
              label="Active incidents"
              value={overview.active_incidents.toLocaleString()}
              detail="Open or investigating"
              tone="lavender"
            />
          </div>

          <div className="mt-5">
            <HealthOverview assetHealth={overview.asset_health} />
          </div>

          <section className="mt-8">
            <div className="mb-4">
              <h3 className="text-base font-600 text-ink">Recent ingestion jobs</h3>
              <p className="mt-1 text-sm text-zinc-500">Latest ingestion attempts across data assets.</p>
            </div>
            <DataTable
              columns={jobColumns}
              rows={overview.recent_ingestion_jobs}
              emptyTitle="No ingestion jobs yet"
              emptyDescription="Ingestion activity will appear here after a dataset is processed."
            />
          </section>

          <section className="mt-8">
            <div className="mb-4">
              <h3 className="text-base font-600 text-ink">Recent incidents</h3>
              <p className="mt-1 text-sm text-zinc-500">Latest detected incidents and their current status.</p>
            </div>
            <DataTable
              columns={incidentColumns}
              rows={overview.recent_incidents}
              emptyTitle="No incidents recorded"
              emptyDescription="New incidents will appear here when the backend detects an operational issue."
            />
          </section>
        </>
      ) : null}
    </>
  );
}

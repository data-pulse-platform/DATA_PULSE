import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import axios from "axios";
import { Link, useSearchParams } from "react-router-dom";
import { RefreshCw, Search } from "lucide-react";
import DataTable from "../../components/common/DataTable";
import EmptyState from "../../components/common/EmptyState";
import ErrorState from "../../components/common/ErrorState";
import LoadingState from "../../components/common/LoadingState";
import PageHeader from "../../components/common/PageHeader";
import StatCard from "../../components/common/StatCard";
import StatusBadge from "../../components/common/StatusBadge";
import MonitoringDetailsPanel from "./MonitoringDetailsPanel";
import { getMonitoring } from "../../services/monitoring";

const MonitoringCharts = lazy(() => import("../../components/charts/MonitoringCharts"));
const PAGE_SIZE = 25;

const EMPTY_FILTERS = {
  search: "",
  batch_id: "",
  asset_id: "",
  batch_status: "",
  job_status: "",
  start_at: "",
  end_at: "",
};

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

function formatNumber(value) {
  return value == null ? "Unavailable" : Number(value).toLocaleString();
}

function statusTone(status) {
  if (status === "succeeded" || status === "completed" || status === "passed") {
    return "passed";
  }
  if (status === "partial" || status === "warning") return "warning";
  if (status === "failed" || status === "cancelled") return "failed";
  if (status === "queued" || status === "running" || status === "pending" || status === "ingesting") {
    return "placeholder";
  }
  return "neutral";
}

function errorMessage(error) {
  if (error.response?.status === 404) {
    return {
      title: "Identifier not found",
      description:
        "No batch or asset matches the identifier in this link. Clear the filters to see all batches.",
    };
  }
  if (error.response) {
    return {
      title: "Monitoring data could not be loaded",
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
    title: "Monitoring data could not be loaded",
    description: "An unexpected error occurred while loading operational data.",
  };
}

function toApiFilters(filters) {
  const params = {};
  for (const key of ["search", "batch_id", "asset_id", "batch_status", "job_status"]) {
    if (filters[key]) params[key] = filters[key];
  }
  if (filters.start_at) params.start_at = new Date(filters.start_at).toISOString();
  if (filters.end_at) params.end_at = new Date(filters.end_at).toISOString();
  return params;
}

function filtersFromParams(searchParams) {
  const next = {};
  const batchId = searchParams.get("batch_id");
  const assetId = searchParams.get("asset_id");
  if (batchId) next.batch_id = batchId;
  if (assetId) next.asset_id = assetId;
  return next;
}

export default function MonitoringPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState(null);
  const [filterDraft, setFilterDraft] = useState(() => ({
    ...EMPTY_FILTERS,
    batch_id: searchParams.get("batch_id") ?? "",
    asset_id: searchParams.get("asset_id") ?? "",
  }));
  const [activeFilters, setActiveFilters] = useState(() => filtersFromParams(searchParams));
  const [offset, setOffset] = useState(0);
  const [selectedBatchId, setSelectedBatchId] = useState(null);
  const requestRef = useRef(null);

  const syncFiltersToUrl = useCallback(
    (filters) => {
      const params = new URLSearchParams();
      if (filters.batch_id) params.set("batch_id", filters.batch_id);
      if (filters.asset_id) params.set("asset_id", filters.asset_id);
      setSearchParams(params, { replace: true });
    },
    [setSearchParams],
  );

  const loadMonitoring = useCallback(
    async (background = false) => {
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
        const response = await getMonitoring(
          { ...activeFilters, limit: PAGE_SIZE, offset },
          { signal: controller.signal },
        );
        if (requestRef.current === controller) setData(response.data);
      } catch (requestError) {
        if (!axios.isCancel(requestError) && requestRef.current === controller) {
          setError(errorMessage(requestError));
        }
      } finally {
        if (requestRef.current === controller) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    },
    [activeFilters, offset],
  );

  useEffect(() => {
    loadMonitoring();
    return () => requestRef.current?.abort();
  }, [loadMonitoring]);

  useEffect(() => {
    setActiveFilters((current) => {
      const next = { ...current };
      const batchId = searchParams.get("batch_id");
      const assetId = searchParams.get("asset_id");
      if (batchId) next.batch_id = batchId;
      else delete next.batch_id;
      if (assetId) next.asset_id = assetId;
      else delete next.asset_id;
      if (
        (current.batch_id ?? null) === (next.batch_id ?? null) &&
        (current.asset_id ?? null) === (next.asset_id ?? null)
      ) {
        return current;
      }
      return next;
    });
  }, [searchParams]);

  useEffect(() => {
    if (!activeFilters.batch_id || !data) return;
    const match = data.items?.find((item) => item.batch_id === activeFilters.batch_id);
    if (match) setSelectedBatchId(match.batch_id);
  }, [data, activeFilters.batch_id]);

  function updateFilter(event) {
    const { name, value } = event.target;
    setFilterDraft((current) => ({ ...current, [name]: value }));
  }

  function applyFilters(event) {
    event.preventDefault();
    setSelectedBatchId(null);
    setOffset(0);
    const next = toApiFilters(filterDraft);
    setActiveFilters(next);
    syncFiltersToUrl(next);
  }

  function clearFilters() {
    setFilterDraft(EMPTY_FILTERS);
    setActiveFilters({});
    setSelectedBatchId(null);
    setOffset(0);
    syncFiltersToUrl({});
  }

  const rows = data?.items ?? [];
  const selectedItem = rows.find((item) => item.batch_id === selectedBatchId);
  const summary = data?.summary;
  const hasActiveFilters = Object.keys(activeFilters).length > 0;
  const currentPage = data ? Math.floor(data.offset / data.limit) + 1 : 1;
  const pageCount = data ? Math.max(1, Math.ceil(data.total / data.limit)) : 1;

  const columns = [
    {
      key: "batch_key",
      label: "Batch",
      render: (batchKey, row) => (
        <div className="max-w-56 whitespace-normal">
          <p className="font-600 text-ink">{batchKey}</p>
          <p className="mt-1 break-all text-xs text-zinc-400">{row.batch_id}</p>
          <Link
            to={`/incidents?search=${row.batch_id}`}
            className="mt-1 inline-block text-xs font-600 text-[#65558A] underline decoration-[#C7B6E5] underline-offset-4 hover:text-ink"
          >
            Related incidents
          </Link>
        </div>
      ),
    },
    {
      key: "source_asset",
      label: "Source → target",
      render: (source, row) => (
        <div className="max-w-56 whitespace-normal">
          {source?.asset_id ? (
            <Link
              to={`/assets/${source.asset_id}`}
              className="text-ink underline decoration-zinc-300 underline-offset-4 hover:decoration-[#8D79B8]"
            >
              {source.qualified_name}
            </Link>
          ) : (
            <p>{source?.qualified_name ?? "Unavailable"}</p>
          )}
          <p className="my-1 text-[10px] text-zinc-400" aria-hidden="true">to</p>
          {row.target_asset?.asset_id ? (
            <Link
              to={`/assets/${row.target_asset.asset_id}`}
              className="text-ink underline decoration-zinc-300 underline-offset-4 hover:decoration-[#8D79B8]"
            >
              {row.target_asset.qualified_name}
            </Link>
          ) : (
            <p>{row.target_asset?.qualified_name ?? "Unavailable"}</p>
          )}
        </div>
      ),
    },
    {
      key: "status",
      label: "Batch status",
      render: (status) => <StatusBadge tone={statusTone(status)}>{status}</StatusBadge>,
    },
    {
      key: "latest_job",
      label: "Latest job",
      render: (job) =>
        job ? (
          <div>
            <StatusBadge tone={statusTone(job.status)}>{job.status}</StatusBadge>
            <p className="mt-1 text-xs text-zinc-500">Attempt {job.attempt_no}</p>
          </div>
        ) : (
          <span className="text-zinc-400">No job recorded</span>
        ),
    },
    {
      key: "expected_record_count",
      label: "Expected / received",
      render: (expected, row) => `${formatNumber(expected)} / ${formatNumber(row.received_record_count)}`,
    },
    {
      key: "reconciliation",
      label: "Reconciliation",
      render: (result, row) =>
        result ? (
          <StatusBadge tone={statusTone(result.reconciliation_status)}>
            {result.reconciliation_status}
          </StatusBadge>
        ) : (
          <span className="text-zinc-400">
            {row.reconciliation_state === "unevaluated" ? "Unevaluated" : "Unavailable"}
          </span>
        ),
    },
    {
      key: "quality_validation",
      label: "Quality",
      render: (result, row) =>
        result ? (
          <StatusBadge tone={statusTone(result.status)}>{result.status}</StatusBadge>
        ) : (
          <span className="text-zinc-400">
            {row.quality_validation_state === "incomplete" ? "Incomplete" : "Unevaluated"}
          </span>
        ),
    },
    {
      key: "created_at",
      label: "Created",
      render: formatDate,
    },
    {
      key: "batch_id",
      label: "Details",
      render: (batchId, row) => (
        <button
          type="button"
          onClick={() =>
            setSelectedBatchId((current) => (current === batchId ? null : batchId))
          }
          aria-expanded={selectedBatchId === batchId}
          aria-label={`${selectedBatchId === batchId ? "Hide" : "View"} details for ${row.batch_key}`}
          className="rounded-lg border border-zinc-200 px-3 py-1.5 text-xs font-600 text-ink hover:bg-zinc-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#8D79B8]"
        >
          {selectedBatchId === batchId ? "Close" : "View"}
        </button>
      ),
    },
  ];

  return (
    <>
      <PageHeader
        title="Monitoring"
        description="Review stored ingestion activity, batch reconciliation, freshness, and quality results."
        action={
          <button
            type="button"
            onClick={() => loadMonitoring(Boolean(data))}
            disabled={loading || refreshing}
            className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-zinc-200 bg-white px-3.5 text-sm font-600 text-ink transition hover:bg-zinc-50 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <RefreshCw size={15} className={refreshing ? "animate-spin" : ""} />
            {refreshing ? "Refreshing" : "Refresh"}
          </button>
        }
      />

      {error && (
        <div className="mb-5">
          <ErrorState title={error.title} description={error.description} />
          <button
            type="button"
            onClick={() => loadMonitoring(Boolean(data))}
            disabled={loading || refreshing}
            className="mt-2 text-sm font-600 text-zinc-700 underline decoration-zinc-300 underline-offset-4 hover:text-ink disabled:opacity-60"
          >
            Retry
          </button>
        </div>
      )}

      {loading && !data ? (
        <LoadingState label="Loading monitoring data" />
      ) : data ? (
        <>
          <p className="mb-4 text-xs leading-5 text-zinc-500">
            Summary cards and job-status chart are global. Quality, reconciliation, and activity charts describe the displayed batch page. Filters apply to the batch list only.
          </p>

          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard
              label="Monitored batches"
              value={summary.total_batches.toLocaleString()}
              detail="All registered batches"
              tone="lavender"
            />
            <StatCard
              label="Succeeded jobs"
              value={summary.job_status_counts.succeeded.toLocaleString()}
              detail="All recorded attempts"
              tone="sage"
            />
            <StatCard
              label="Failed jobs"
              value={summary.job_status_counts.failed.toLocaleString()}
              detail="All recorded attempts"
              tone="sky"
            />
            <StatCard
              label="Queued or running"
              value={(
                summary.job_status_counts.queued + summary.job_status_counts.running
              ).toLocaleString()}
              detail={`${summary.job_status_counts.queued.toLocaleString()} queued · ${summary.job_status_counts.running.toLocaleString()} running`}
              tone="lavender"
            />
          </div>

          <section className="mt-6">
            <h3 className="mb-3 text-base font-600 text-ink">Operational trends</h3>
            <Suspense fallback={<LoadingState label="Loading monitoring charts" />}>
              <MonitoringCharts summary={summary} items={rows} />
            </Suspense>
          </section>

          <section className="mt-8">
            <div className="mb-4">
              <h3 className="text-base font-600 text-ink">Batch and ingestion inventory</h3>
              <p className="mt-1 text-sm text-zinc-500">
                Latest attempt and persisted evaluation results for each batch.
              </p>
            </div>

            <form
              onSubmit={applyFilters}
              className="mb-4 grid gap-3 rounded-xl border border-zinc-200 bg-white p-4 sm:grid-cols-2 xl:grid-cols-4"
            >
              <label className="sm:col-span-2">
                <span className="mb-1.5 block text-xs font-600 text-zinc-600">Search</span>
                <span className="relative block">
                  <Search
                    size={15}
                    className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-zinc-400"
                  />
                  <input
                    name="search"
                    value={filterDraft.search}
                    onChange={updateFilter}
                    placeholder="Batch, asset, or job identifier"
                    className="h-10 w-full rounded-lg border border-zinc-200 bg-white pl-9 pr-3 text-sm text-ink outline-none focus:border-[#8D79B8] focus:ring-2 focus:ring-[#C7B6E5]/40"
                  />
                </span>
              </label>
              <label>
                <span className="mb-1.5 block text-xs font-600 text-zinc-600">Batch ID</span>
                <input
                  name="batch_id"
                  value={filterDraft.batch_id}
                  onChange={updateFilter}
                  placeholder="Exact UUID"
                  className="h-10 w-full rounded-lg border border-zinc-200 px-3 text-sm outline-none focus:border-[#8D79B8] focus:ring-2 focus:ring-[#C7B6E5]/40"
                />
              </label>
              <label>
                <span className="mb-1.5 block text-xs font-600 text-zinc-600">Asset ID</span>
                <input
                  name="asset_id"
                  value={filterDraft.asset_id}
                  onChange={updateFilter}
                  placeholder="Source or target UUID"
                  className="h-10 w-full rounded-lg border border-zinc-200 px-3 text-sm outline-none focus:border-[#8D79B8] focus:ring-2 focus:ring-[#C7B6E5]/40"
                />
              </label>
              <label>
                <span className="mb-1.5 block text-xs font-600 text-zinc-600">Batch status</span>
                <select
                  name="batch_status"
                  value={filterDraft.batch_status}
                  onChange={updateFilter}
                  className="h-10 w-full rounded-lg border border-zinc-200 bg-white px-3 text-sm outline-none focus:border-[#8D79B8] focus:ring-2 focus:ring-[#C7B6E5]/40"
                >
                  <option value="">All batch statuses</option>
                  {["pending", "ingesting", "completed", "partial", "failed"].map((status) => (
                    <option key={status} value={status}>{status}</option>
                  ))}
                </select>
              </label>
              <label>
                <span className="mb-1.5 block text-xs font-600 text-zinc-600">Latest job status</span>
                <select
                  name="job_status"
                  value={filterDraft.job_status}
                  onChange={updateFilter}
                  className="h-10 w-full rounded-lg border border-zinc-200 bg-white px-3 text-sm outline-none focus:border-[#8D79B8] focus:ring-2 focus:ring-[#C7B6E5]/40"
                >
                  <option value="">All job statuses</option>
                  {["queued", "running", "succeeded", "partial", "failed", "cancelled"].map((status) => (
                    <option key={status} value={status}>{status}</option>
                  ))}
                </select>
              </label>
              <label>
                <span className="mb-1.5 block text-xs font-600 text-zinc-600">Created from</span>
                <input
                  type="datetime-local"
                  name="start_at"
                  value={filterDraft.start_at}
                  onChange={updateFilter}
                  className="h-10 w-full rounded-lg border border-zinc-200 px-3 text-sm outline-none focus:border-[#8D79B8] focus:ring-2 focus:ring-[#C7B6E5]/40"
                />
              </label>
              <label>
                <span className="mb-1.5 block text-xs font-600 text-zinc-600">Created to</span>
                <input
                  type="datetime-local"
                  name="end_at"
                  value={filterDraft.end_at}
                  onChange={updateFilter}
                  className="h-10 w-full rounded-lg border border-zinc-200 px-3 text-sm outline-none focus:border-[#8D79B8] focus:ring-2 focus:ring-[#C7B6E5]/40"
                />
              </label>
              <div className="flex items-end gap-2 sm:col-span-2 xl:col-span-4">
                <button
                  type="submit"
                  disabled={loading || refreshing}
                  className="h-10 rounded-lg bg-ink px-4 text-sm font-600 text-white hover:bg-zinc-700 disabled:opacity-60"
                >
                  Apply filters
                </button>
                <button
                  type="button"
                  onClick={clearFilters}
                  disabled={loading || refreshing}
                  className="h-10 rounded-lg border border-zinc-200 px-4 text-sm font-600 text-zinc-700 hover:bg-zinc-50 disabled:opacity-60"
                >
                  Clear
                </button>
              </div>
            </form>

            {loading && data && (
              <p className="mb-2 text-xs text-zinc-500" role="status">Updating batch inventory…</p>
            )}
            {rows.length === 0 ? (
              <EmptyState
                title={hasActiveFilters ? "No matching batches" : "No batches registered"}
                description={
                  hasActiveFilters
                    ? "Adjust or clear the filters to see other batches."
                    : "Batches will appear here after they are registered by the ingestion system."
                }
              />
            ) : (
              <DataTable columns={columns} rows={rows} />
            )}

            <div className="mt-3 flex flex-col gap-3 text-sm text-zinc-500 sm:flex-row sm:items-center sm:justify-between">
              <p>
                Showing{" "}
                {data.total === 0 ? 0 : data.offset + 1}–{Math.min(data.offset + rows.length, data.total)} of{" "}
                {data.total.toLocaleString()} filtered batches
              </p>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setSelectedBatchId(null);
                    setOffset(Math.max(0, offset - PAGE_SIZE));
                  }}
                  disabled={offset === 0 || loading || refreshing}
                  className="rounded-lg border border-zinc-200 px-3 py-2 font-600 text-ink hover:bg-white disabled:cursor-not-allowed disabled:opacity-50"
                >
                  Previous
                </button>
                <span aria-live="polite">Page {currentPage} of {pageCount}</span>
                <button
                  type="button"
                  onClick={() => {
                    setSelectedBatchId(null);
                    setOffset(offset + PAGE_SIZE);
                  }}
                  disabled={offset + PAGE_SIZE >= data.total || loading || refreshing}
                  className="rounded-lg border border-zinc-200 px-3 py-2 font-600 text-ink hover:bg-white disabled:cursor-not-allowed disabled:opacity-50"
                >
                  Next
                </button>
              </div>
            </div>

            {selectedItem && (
              <MonitoringDetailsPanel
                key={selectedItem.batch_id}
                item={selectedItem}
                onClose={() => setSelectedBatchId(null)}
              />
            )}
          </section>
        </>
      ) : null}
    </>
  );
}

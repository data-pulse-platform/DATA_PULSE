import { useCallback, useEffect, useRef, useState } from "react";
import axios from "axios";
import { Link, useSearchParams } from "react-router-dom";
import { RefreshCw, Search } from "lucide-react";
import DataTable from "../../components/common/DataTable";
import ErrorState from "../../components/common/ErrorState";
import LoadingState from "../../components/common/LoadingState";
import PageHeader from "../../components/common/PageHeader";
import StatCard from "../../components/common/StatCard";
import StatusBadge from "../../components/common/StatusBadge";
import { getIncidents } from "../../services/incidents";

const PAGE_SIZE = 25;

const EMPTY_FILTERS = {
  search: "",
  severity: "",
  status: "",
  category: "",
  start_at: "",
  end_at: "",
};

function formatDate(value) {
  if (!value) return "Not recorded";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Not recorded"
    : new Intl.DateTimeFormat(undefined, {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(date);
}

function statusTone(value) {
  if (value === "resolved" || value === "closed") return "passed";
  if (value === "critical" || value === "high") return "failed";
  if (value === "medium" || value === "investigating") return "warning";
  if (value === "open" || value === "low") return "placeholder";
  return "neutral";
}

function toApiFilters(filters) {
  const params = {};
  for (const key of ["search", "severity", "status", "category"]) {
    if (filters[key]) params[key] = filters[key];
  }
  if (filters.start_at) {
    params.start_at = new Date(`${filters.start_at}T00:00:00`).toISOString();
  }
  if (filters.end_at) {
    params.end_at = new Date(`${filters.end_at}T23:59:59.999`).toISOString();
  }
  return params;
}

function errorMessage(error) {
  if (error.response) {
    return {
      title: "Incidents could not be loaded",
      description: `The API returned HTTP ${error.response.status}. Retry the request.`,
    };
  }
  if (error.request) {
    return {
      title: "Backend unavailable",
      description: "Could not reach the API. Check that the backend is running, then retry.",
    };
  }
  return {
    title: "Incidents could not be loaded",
    description: "An unexpected error occurred while retrieving incidents.",
  };
}

function FilterField({ label, children }) {
  return (
    <label className="block min-w-0">
      <span className="mb-1.5 block text-xs font-600 text-zinc-500">{label}</span>
      {children}
    </label>
  );
}

const controlClass =
  "h-10 w-full rounded-lg border border-zinc-200 bg-white px-3 text-sm text-ink outline-none focus:border-[#9B89C1] focus:ring-2 focus:ring-[#C7B6E5]/40";

export default function IncidentsPage() {
  const [searchParams] = useSearchParams();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState(null);
  const [filterDraft, setFilterDraft] = useState(() => ({
    ...EMPTY_FILTERS,
    search: searchParams.get("search") ?? "",
  }));
  const [activeFilters, setActiveFilters] = useState(() => {
    const initialSearch = searchParams.get("search");
    return initialSearch ? { search: initialSearch } : {};
  });
  const [offset, setOffset] = useState(0);
  const requestRef = useRef(null);

  const loadIncidents = useCallback(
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
        const response = await getIncidents(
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
    loadIncidents();
    return () => requestRef.current?.abort();
  }, [loadIncidents]);

  function updateFilter(event) {
    const { name, value } = event.target;
    setFilterDraft((current) => ({ ...current, [name]: value }));
  }

  function applyFilters(event) {
    event.preventDefault();
    setOffset(0);
    setActiveFilters(toApiFilters(filterDraft));
  }

  function clearFilters() {
    setFilterDraft(EMPTY_FILTERS);
    setActiveFilters({});
    setOffset(0);
  }

  const rows = data?.items ?? [];
  const summary = data?.summary;
  const hasActiveFilters = Object.keys(activeFilters).length > 0;
  const pageCount = data ? Math.max(1, Math.ceil(data.total / data.limit)) : 1;
  const currentPage = data ? Math.floor(data.offset / data.limit) + 1 : 1;

  const columns = [
    {
      key: "title",
      label: "Incident",
      render: (title, incident) => (
        <div className="max-w-72 whitespace-normal">
          <Link
            to={`/incidents/${incident.incident_id}`}
            className="font-600 text-ink underline decoration-zinc-300 underline-offset-4 hover:decoration-[#8D79B8] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#8D79B8]"
          >
            {title}
          </Link>
          <p className="mt-1 break-all text-xs text-zinc-400">{incident.incident_id}</p>
        </div>
      ),
    },
    {
      key: "category",
      label: "Category",
      render: (category) => category.replaceAll("_", " "),
    },
    {
      key: "severity",
      label: "Severity",
      render: (severity) => (
        <StatusBadge tone={statusTone(severity)}>{severity}</StatusBadge>
      ),
    },
    {
      key: "status",
      label: "Status",
      render: (status) => <StatusBadge tone={statusTone(status)}>{status}</StatusBadge>,
    },
    {
      key: "detected_at",
      label: "Detected",
      render: formatDate,
    },
    {
      key: "batch",
      label: "Related batch",
      render: (batch) => (
        <span className="block max-w-48 whitespace-normal text-xs text-zinc-600">
          {batch?.batch_key ?? "Unavailable"}
        </span>
      ),
    },
    {
      key: "asset",
      label: "Related asset",
      render: (asset) => (
        <span className="block max-w-48 whitespace-normal text-xs text-zinc-600">
          {asset?.qualified_name ?? "Unavailable"}
        </span>
      ),
    },
  ];

  return (
    <>
      <PageHeader
        title="Incidents"
        description="Investigate persisted reliability incidents, evidence, and root-cause findings."
        action={
          <button
            type="button"
            onClick={() => loadIncidents(Boolean(data))}
            disabled={loading || refreshing}
            className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-zinc-200 bg-white px-3.5 text-sm font-600 text-ink hover:bg-zinc-50 disabled:opacity-60"
          >
            <RefreshCw size={15} className={refreshing ? "animate-spin" : ""} />
            Refresh
          </button>
        }
      />

      {summary && (
        <section
          aria-label="Global incident summary"
          className="mb-6 grid gap-3 sm:grid-cols-2 xl:grid-cols-4"
        >
          <StatCard
            label="Total incidents"
            value={summary.total_incidents.toLocaleString()}
            detail="Global count · not affected by filters"
            tone="lavender"
          />
          <StatCard
            label="Open"
            value={summary.open_incidents.toLocaleString()}
            detail="Global count"
            tone="sky"
          />
          <StatCard
            label="Investigating"
            value={summary.investigating_incidents.toLocaleString()}
            detail="Global count"
            tone="sage"
          />
          <StatCard
            label="High / critical"
            value={summary.critical_or_high_incidents.toLocaleString()}
            detail="Global count"
            tone="lavender"
          />
        </section>
      )}

      <section className="mb-5 rounded-xl border border-zinc-200 bg-white p-4 sm:p-5">
        <form onSubmit={applyFilters} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <FilterField label="Search incidents">
            <div className="relative">
              <Search
                size={15}
                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-zinc-400"
              />
              <input
                type="search"
                name="search"
                value={filterDraft.search}
                onChange={updateFilter}
                placeholder="Title, ID, batch, or asset"
                className={`${controlClass} pl-9`}
              />
            </div>
          </FilterField>
          <FilterField label="Severity">
            <select
              name="severity"
              value={filterDraft.severity}
              onChange={updateFilter}
              className={controlClass}
            >
              <option value="">All severities</option>
              <option value="critical">Critical</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </select>
          </FilterField>
          <FilterField label="Status">
            <select
              name="status"
              value={filterDraft.status}
              onChange={updateFilter}
              className={controlClass}
            >
              <option value="">All statuses</option>
              <option value="open">Open</option>
              <option value="investigating">Investigating</option>
              <option value="resolved">Resolved</option>
              <option value="closed">Closed</option>
            </select>
          </FilterField>
          <FilterField label="Category">
            <select
              name="category"
              value={filterDraft.category}
              onChange={updateFilter}
              className={controlClass}
            >
              <option value="">All categories</option>
              <option value="ingestion_failure">Ingestion failure</option>
              <option value="record_shortfall">Record shortfall</option>
              <option value="stale_data">Stale data</option>
              <option value="quality_violation">Quality violation</option>
              <option value="lineage_issue">Lineage issue</option>
              <option value="governance_concern">Governance concern</option>
            </select>
          </FilterField>
          <FilterField label="Detected from">
            <input
              type="date"
              name="start_at"
              value={filterDraft.start_at}
              onChange={updateFilter}
              className={controlClass}
            />
          </FilterField>
          <FilterField label="Detected through">
            <input
              type="date"
              name="end_at"
              value={filterDraft.end_at}
              onChange={updateFilter}
              className={controlClass}
            />
          </FilterField>
          <div className="flex items-end gap-2 sm:col-span-2 xl:justify-end">
            <button
              type="submit"
              disabled={loading}
              className="h-10 rounded-lg bg-[#191820] px-4 text-sm font-600 text-white hover:bg-zinc-700 disabled:opacity-60"
            >
              Apply filters
            </button>
            <button
              type="button"
              onClick={clearFilters}
              disabled={loading && !data}
              className="h-10 rounded-lg border border-zinc-200 bg-white px-4 text-sm font-600 text-zinc-600 hover:bg-zinc-50 disabled:opacity-60"
            >
              Clear
            </button>
          </div>
        </form>
      </section>

      {error ? (
        <div>
          <ErrorState title={error.title} description={error.description} />
          <button
            type="button"
            onClick={() => loadIncidents(Boolean(data))}
            disabled={loading || refreshing}
            className="mt-2 text-sm font-600 text-zinc-700 underline decoration-zinc-300 underline-offset-4 hover:text-ink disabled:opacity-60"
          >
            Retry
          </button>
        </div>
      ) : loading && !data ? (
        <LoadingState label="Loading incidents" />
      ) : data ? (
        <>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm text-zinc-500" aria-live="polite">
              {data.total.toLocaleString()} matching incident
              {data.total === 1 ? "" : "s"}
              {hasActiveFilters ? " · filters applied" : ""}
            </p>
            <p className="text-xs text-zinc-400">
              Page {currentPage} of {pageCount}
            </p>
          </div>
          <DataTable
            columns={columns}
            rows={rows.map((incident) => ({ ...incident, id: incident.incident_id }))}
            emptyTitle={hasActiveFilters ? "No matching incidents" : "No incidents recorded"}
            emptyDescription={
              hasActiveFilters
                ? "Try changing the search text or clearing one or more filters."
                : "Persisted data reliability incidents will appear here when available."
            }
          />
          {data.total > PAGE_SIZE && (
            <div className="mt-4 flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setOffset((current) => Math.max(current - PAGE_SIZE, 0))}
                disabled={offset === 0 || loading}
                className="h-9 rounded-lg border border-zinc-200 bg-white px-3 text-sm font-500 text-zinc-700 hover:bg-zinc-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                Previous
              </button>
              <button
                type="button"
                onClick={() => setOffset((current) => current + PAGE_SIZE)}
                disabled={offset + rows.length >= data.total || loading}
                className="h-9 rounded-lg border border-zinc-200 bg-white px-3 text-sm font-500 text-zinc-700 hover:bg-zinc-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                Next
              </button>
            </div>
          )}
        </>
      ) : (
        <LoadingState label="Loading incidents" />
      )}
    </>
  );
}

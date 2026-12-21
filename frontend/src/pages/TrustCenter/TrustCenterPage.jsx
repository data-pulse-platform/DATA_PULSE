import { lazy, Suspense, useEffect, useState } from "react";
import axios from "axios";
import { Link } from "react-router-dom";
import { RefreshCw, Search, X } from "lucide-react";
import DataTable from "../../components/common/DataTable";
import EmptyState from "../../components/common/EmptyState";
import ErrorState from "../../components/common/ErrorState";
import LoadingState from "../../components/common/LoadingState";
import PageHeader from "../../components/common/PageHeader";
import StatCard from "../../components/common/StatCard";
import StatusBadge from "../../components/common/StatusBadge";
import { getTrustAssets, getTrustSummary } from "../../services/trust";

const PAGE_SIZE = 20;
const ClassificationChart = lazy(() => import("./TrustClassificationChart"));

const EMPTY_FILTERS = {
  classification: "",
  freshness_status: "",
  quality_status: "",
  lineage_status: "",
  governance_status: "",
};

const DIMENSION_STATUSES = [
  "passed",
  "warning",
  "failed",
  "unknown",
  "unavailable",
  "available",
];

function formatDate(value) {
  if (!value) return "Not evaluated";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Not evaluated"
    : new Intl.DateTimeFormat(undefined, {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(date);
}

function classificationLabel(value) {
  return {
    high_trust: "High trust",
    needs_attention: "Needs attention",
    insufficient_information: "Insufficient information",
  }[value] ?? "Unknown";
}

function classificationTone(value) {
  if (value === "high_trust") return "passed";
  if (value === "needs_attention") return "warning";
  if (value === "insufficient_information") return "placeholder";
  return "neutral";
}

function dimensionTone(value) {
  if (value === "passed") return "passed";
  if (value === "warning") return "warning";
  if (value === "failed") return "failed";
  if (value === "available") return "placeholder";
  return "neutral";
}

function dimensionLabel(value) {
  return value ? value.replaceAll("_", " ") : "Unavailable";
}

function getErrorMessage(error) {
  if (error.response?.status === 503) {
    return {
      title: "Trust Center unavailable",
      description: "The backend could not retrieve trust data. Try again shortly.",
    };
  }
  if (error.response) {
    return {
      title: "Unable to load trust data",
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
    title: "Unable to load trust data",
    description: "An unexpected error occurred while retrieving trust information.",
  };
}

function FilterSelect({ label, value, onChange, options, placeholder }) {
  return (
    <label className="flex min-w-0 flex-col gap-1.5 text-xs font-600 text-zinc-500">
      {label}
      <select
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="h-10 min-w-0 rounded-lg border border-zinc-200 bg-white px-3 text-sm font-400 text-ink outline-none transition focus:border-[#9A86C3] focus:ring-2 focus:ring-lavender/40"
      >
        <option value="">{placeholder}</option>
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  );
}

export default function TrustCenterPage() {
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [offset, setOffset] = useState(0);
  const [reloadKey, setReloadKey] = useState(0);
  const [summary, setSummary] = useState(null);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearch(search.trim());
      setOffset(0);
    }, 250);
    return () => clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    const controller = new AbortController();
    const params = {
      ...filters,
      search: debouncedSearch || undefined,
      limit: PAGE_SIZE,
      offset,
    };
    for (const [key, value] of Object.entries(params)) {
      if (value === "") delete params[key];
    }

    setLoading(true);
    setError(null);
    Promise.all([
      getTrustSummary({ signal: controller.signal }),
      getTrustAssets(params, { signal: controller.signal }),
    ])
      .then(([summaryResponse, assetsResponse]) => {
        if (!controller.signal.aborted) {
          setSummary(summaryResponse.data);
          setData(assetsResponse.data);
        }
      })
      .catch((requestError) => {
        if (!axios.isCancel(requestError) && !controller.signal.aborted) {
          setError(getErrorMessage(requestError));
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });

    return () => controller.abort();
  }, [debouncedSearch, filters, offset, reloadKey]);

  function updateFilter(key, value) {
    setFilters((current) => ({ ...current, [key]: value }));
    setOffset(0);
  }

  function clearFilters() {
    setSearch("");
    setDebouncedSearch("");
    setFilters(EMPTY_FILTERS);
    setOffset(0);
  }

  const rows = data?.items ?? [];
  const hasFilters = Boolean(
    debouncedSearch || Object.values(filters).some(Boolean),
  );
  const pageCount = data ? Math.max(1, Math.ceil(data.total / data.limit)) : 1;
  const currentPage = data ? Math.floor(data.offset / data.limit) + 1 : 1;
  const columns = [
    {
      key: "qualified_name",
      label: "Asset",
      render: (name, asset) => (
        <div className="max-w-64 whitespace-normal">
          <Link
            to={`/trust/assets/${asset.asset_id}`}
            className="font-600 text-ink underline decoration-zinc-300 underline-offset-4 hover:decoration-[#8D79B8] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#8D79B8]"
          >
            {name}
          </Link>
          <p className="mt-1 text-xs capitalize text-zinc-400">
            {asset.asset_type.replaceAll("_", " ")}
          </p>
        </div>
      ),
    },
    {
      key: "owner",
      label: "Owner",
      render: (owner) => (
        <div>
          <p className="font-500 text-zinc-700">{owner.display_name}</p>
          <p className="mt-0.5 text-xs text-zinc-400">{owner.email}</p>
        </div>
      ),
    },
    {
      key: "score",
      label: "Trust score",
      render: (score) =>
        score == null ? (
          <span className="text-zinc-400">Not evaluated</span>
        ) : (
          <span className="font-600 tabular-nums text-ink">{score.toFixed(2)}</span>
        ),
    },
    {
      key: "trust_classification",
      label: "Classification",
      render: (value) => (
        <StatusBadge tone={classificationTone(value)}>
          {classificationLabel(value)}
        </StatusBadge>
      ),
    },
    ...["freshness", "quality", "lineage", "governance"].map((dimension) => ({
      key: `${dimension}_status`,
      label: dimension[0].toUpperCase() + dimension.slice(1),
      render: (_, asset) => (
        <StatusBadge tone={dimensionTone(asset.dimensions[dimension].status)}>
          {dimensionLabel(asset.dimensions[dimension].status)}
        </StatusBadge>
      ),
    })),
    {
      key: "last_evaluated_at",
      label: "Last evaluated",
      render: (value) => (
        <span className="text-xs text-zinc-600">{formatDate(value)}</span>
      ),
    },
  ];

  return (
    <>
      <PageHeader
        title="Trust Center"
        description="Review persisted trust assessments and the evidence available for each data asset."
        action={
          <button
            type="button"
            onClick={() => setReloadKey((key) => key + 1)}
            disabled={loading}
            className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-zinc-200 bg-white px-3.5 text-sm font-600 text-ink transition hover:bg-zinc-50 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <RefreshCw size={15} className={loading ? "animate-spin" : ""} />
            Refresh
          </button>
        }
      />

      {error && (
        <div className="mb-5">
          <ErrorState title={error.title} description={error.description} />
          <button
            type="button"
            onClick={() => setReloadKey((key) => key + 1)}
            disabled={loading}
            className="mt-2 text-sm font-600 text-zinc-700 underline decoration-zinc-300 underline-offset-4 hover:text-ink disabled:opacity-60"
          >
            Retry
          </button>
        </div>
      )}

      {loading && !summary && !data ? (
        <LoadingState label="Loading Trust Center" />
      ) : (
        <>
          {summary && (
            <>
              <p className="mb-4 text-xs leading-5 text-zinc-500">
                Summary and chart counts are global across registered assets. Inventory totals
                reflect the current filters; the table is paginated.
              </p>
              <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
                <StatCard
                  label="Registered assets"
                  value={summary.total_assets.toLocaleString()}
                  detail="Global asset inventory"
                  tone="lavender"
                />
                <StatCard
                  label="Evaluated assets"
                  value={summary.evaluated_assets.toLocaleString()}
                  detail="Have a persisted TrustScore"
                  tone="sky"
                />
                <StatCard
                  label="High trust"
                  value={summary.high_trust_assets.toLocaleString()}
                  detail="Persisted score ≥ 80"
                  tone="sage"
                />
                <StatCard
                  label="Needs attention"
                  value={summary.assets_requiring_attention.toLocaleString()}
                  detail="Persisted score below 80"
                  tone="sky"
                />
                <StatCard
                  label="Insufficient information"
                  value={summary.assets_with_insufficient_information.toLocaleString()}
                  detail="No persisted TrustScore"
                  tone="lavender"
                />
              </div>
              <div className="mt-5 grid min-w-0 gap-4 xl:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)]">
                <section className="rounded-xl border border-zinc-200 bg-white p-4 sm:p-5">
                  <h2 className="text-sm font-600 text-ink">Assessment method</h2>
                  <p className="mt-2 text-sm leading-6 text-zinc-600">
                    The score shown is a persisted TrustScore. Its database constraint enforces
                    the arithmetic mean of four stored component scores; this page does not
                    recalculate it.
                  </p>
                  <p className="mt-2 text-xs leading-5 text-zinc-500">
                    Classification is a presentation grouping: ≥80 is High trust, below 80 is
                    Needs attention, and no stored score is Insufficient information. It reflects
                    persisted assessment evidence only and is distinct from the operational asset
                    health shown on the Overview.
                  </p>
                </section>
                <Suspense fallback={<div className="min-h-56" role="status">Loading trust distribution…</div>}>
                  <ClassificationChart summary={summary} />
                </Suspense>
              </div>
            </>
          )}

          <section className="mt-8">
            <div className="mb-4">
              <h2 className="text-base font-600 text-ink">Asset trust inventory</h2>
              <p className="mt-1 text-sm text-zinc-500">
                Dimension scores are shown only when stored; evidence status is reported separately.
              </p>
            </div>

            <div className="mb-4 rounded-xl border border-zinc-200 bg-white p-4 sm:p-5">
              <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-5">
                <label className="flex min-w-0 flex-col gap-1.5 text-xs font-600 text-zinc-500 xl:col-span-2">
                  Search assets
                  <span className="relative">
                    <Search
                      size={16}
                      aria-hidden="true"
                      className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-zinc-400"
                    />
                    <input
                      type="search"
                      value={search}
                      onChange={(event) => setSearch(event.target.value)}
                      placeholder="Name, source system, owner, or ID"
                      className="h-10 w-full rounded-lg border border-zinc-200 bg-white pl-9 pr-9 text-sm font-400 text-ink outline-none transition placeholder:text-zinc-400 focus:border-[#9A86C3] focus:ring-2 focus:ring-lavender/40"
                    />
                    {search && (
                      <button
                        type="button"
                        aria-label="Clear search"
                        onClick={() => setSearch("")}
                        className="absolute right-2 top-1/2 grid h-7 w-7 -translate-y-1/2 place-items-center rounded text-zinc-400 hover:bg-zinc-100 hover:text-zinc-700"
                      >
                        <X size={15} />
                      </button>
                    )}
                  </span>
                </label>
                <FilterSelect
                  label="Trust classification"
                  value={filters.classification}
                  onChange={(value) => updateFilter("classification", value)}
                  placeholder="All classifications"
                  options={[
                    { value: "high_trust", label: "High trust" },
                    { value: "needs_attention", label: "Needs attention" },
                    {
                      value: "insufficient_information",
                      label: "Insufficient information",
                    },
                  ]}
                />
                {["freshness_status", "quality_status"].map((key) => (
                  <FilterSelect
                    key={key}
                    label={`${key.split("_")[0]} status`}
                    value={filters[key]}
                    onChange={(value) => updateFilter(key, value)}
                    placeholder={`All ${key.split("_")[0]} statuses`}
                    options={DIMENSION_STATUSES.filter(
                      (status) => status !== "available",
                    ).map((status) => ({
                      value: status,
                      label: dimensionLabel(status),
                    }))}
                  />
                ))}
                {["lineage_status", "governance_status"].map((key) => (
                  <FilterSelect
                    key={key}
                    label={`${key.split("_")[0]} status`}
                    value={filters[key]}
                    onChange={(value) => updateFilter(key, value)}
                    placeholder={`All ${key.split("_")[0]} statuses`}
                    options={["available", "unknown", "unavailable"].map((status) => ({
                      value: status,
                      label: dimensionLabel(status),
                    }))}
                  />
                ))}
              </div>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={clearFilters}
                  disabled={!hasFilters || loading}
                  className="h-9 rounded-lg border border-zinc-200 px-3 text-sm font-600 text-zinc-700 hover:bg-zinc-50 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  Clear filters
                </button>
                {loading && data && (
                  <span className="text-xs text-zinc-500" role="status">
                    Updating inventory…
                  </span>
                )}
              </div>
            </div>

            {loading && !data ? (
              <LoadingState label="Loading asset trust inventory" />
            ) : data?.total === 0 ? (
              <EmptyState
                title={hasFilters ? "No matching assets" : "No assets registered"}
                description={
                  hasFilters
                    ? "Adjust or clear the filters to see other assets."
                    : "Trust assessments will appear after assets and persisted evidence are available."
                }
              />
            ) : (
              <DataTable columns={columns} rows={rows} />
            )}

            {data && data.total > 0 && (
              <div className="mt-3 flex flex-col gap-3 text-sm text-zinc-500 sm:flex-row sm:items-center sm:justify-between">
                <p>
                  Showing {data.offset + 1}–
                  {Math.min(data.offset + rows.length, data.total)} of{" "}
                  {data.total.toLocaleString()} matching assets
                </p>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                    disabled={offset === 0 || loading}
                    className="rounded-lg border border-zinc-200 px-3 py-2 font-600 text-ink hover:bg-white disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    Previous
                  </button>
                  <span aria-live="polite">
                    Page {currentPage} of {pageCount}
                  </span>
                  <button
                    type="button"
                    onClick={() => setOffset(offset + PAGE_SIZE)}
                    disabled={offset + PAGE_SIZE >= data.total || loading}
                    className="rounded-lg border border-zinc-200 px-3 py-2 font-600 text-ink hover:bg-white disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    Next
                  </button>
                </div>
              </div>
            )}
          </section>
        </>
      )}
    </>
  );
}

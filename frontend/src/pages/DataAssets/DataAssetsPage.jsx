import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ChevronLeft, ChevronRight, RefreshCw, Search, X } from "lucide-react";
import DataTable from "../../components/common/DataTable";
import EmptyState from "../../components/common/EmptyState";
import ErrorState from "../../components/common/ErrorState";
import LoadingState from "../../components/common/LoadingState";
import PageHeader from "../../components/common/PageHeader";
import StatusBadge from "../../components/common/StatusBadge";
import { getAssets } from "../../services/assets";

const PAGE_SIZE = 20;

const ASSET_TYPES = [
  ["source_dataset", "Source dataset"],
  ["table", "Table"],
  ["view", "View"],
  ["report", "Report"],
  ["file", "File"],
  ["stream", "Stream"],
];

const CRITICALITIES = ["low", "medium", "high", "critical"];
const CLASSIFICATIONS = ["public", "internal", "confidential", "restricted"];

function formatDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "—"
    : new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(date);
}

function batchTone(status) {
  if (status === "completed") return "passed";
  if (status === "partial" || status === "ingesting") return "warning";
  if (status === "failed") return "failed";
  return "neutral";
}

function getErrorMessage(error) {
  if (error.response?.status === 503) {
    return {
      title: "Asset inventory unavailable",
      description: "The backend could not retrieve assets. Try again shortly.",
    };
  }
  if (error.response) {
    return {
      title: "Unable to load assets",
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
    title: "Unable to load assets",
    description: "An unexpected error occurred while retrieving the asset inventory.",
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

export default function DataAssetsPage() {
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [assetType, setAssetType] = useState("");
  const [criticality, setCriticality] = useState("");
  const [classification, setClassification] = useState("");
  const [offset, setOffset] = useState(0);
  const [reloadKey, setReloadKey] = useState(0);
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
    setLoading(true);
    setError(null);
    getAssets(
      {
        search: debouncedSearch || undefined,
        asset_type: assetType || undefined,
        criticality: criticality || undefined,
        classification: classification || undefined,
        limit: PAGE_SIZE,
        offset,
      },
      { signal: controller.signal },
    )
      .then((response) => setData(response.data))
      .catch((requestError) => {
        if (requestError.code !== "ERR_CANCELED") {
          setError(getErrorMessage(requestError));
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });

    return () => controller.abort();
  }, [assetType, classification, criticality, debouncedSearch, offset, reloadKey]);

  const hasFilters = Boolean(
    debouncedSearch || assetType || criticality || classification,
  );
  const updateFilter = (setter) => (value) => {
    setter(value);
    setOffset(0);
  };

  const columns = [
    {
      key: "qualified_name",
      label: "Asset",
      render: (name, asset) => (
        <div className="max-w-xs whitespace-normal">
          <Link
            to={`/assets/${asset.asset_id}`}
            className="font-600 text-ink decoration-[#9A86C3] underline-offset-4 hover:text-[#65558A] hover:underline"
          >
            {name}
          </Link>
          <p className="mt-1 text-xs text-zinc-400">{asset.asset_type.replaceAll("_", " ")}</p>
        </div>
      ),
    },
    { key: "source_system", label: "Source system" },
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
      key: "criticality",
      label: "Criticality",
      render: (value) => value ?? "Not specified",
    },
    {
      key: "latest_batch_status",
      label: "Latest target batch",
      render: (status) =>
        status ? (
          <StatusBadge tone={batchTone(status)}>{status.replaceAll("_", " ")}</StatusBadge>
        ) : (
          <StatusBadge tone="neutral">No target batch</StatusBadge>
        ),
    },
    {
      key: "created_at",
      label: "Created",
      render: formatDate,
    },
  ];

  const matchingRange = data?.total
    ? `${offset + 1}–${Math.min(offset + data.items.length, data.total)} of ${data.total}`
    : "0";

  return (
    <>
      <PageHeader
        title="Data Assets"
        description="Search registered assets and inspect their ingestion and validation history."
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

      <section className="mb-5 rounded-xl border border-zinc-200 bg-white p-4 sm:p-5">
        <div className="grid gap-3 md:grid-cols-[minmax(240px,1.4fr)_repeat(3,minmax(140px,0.7fr))]">
          <label className="flex min-w-0 flex-col gap-1.5 text-xs font-600 text-zinc-500">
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
                placeholder="Name, source, description, or ID"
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
            label="Asset type"
            value={assetType}
            onChange={updateFilter(setAssetType)}
            options={ASSET_TYPES.map(([value, label]) => ({ value, label }))}
            placeholder="All types"
          />
          <FilterSelect
            label="Criticality"
            value={criticality}
            onChange={updateFilter(setCriticality)}
            options={CRITICALITIES.map((value) => ({
              value,
              label: value[0].toUpperCase() + value.slice(1),
            }))}
            placeholder="All criticalities"
          />
          <FilterSelect
            label="Classification"
            value={classification}
            onChange={updateFilter(setClassification)}
            options={CLASSIFICATIONS.map((value) => ({
              value,
              label: value[0].toUpperCase() + value.slice(1),
            }))}
            placeholder="All classifications"
          />
        </div>
      </section>

      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-zinc-500">
          {loading && !data ? "Loading inventory…" : `${matchingRange} matching assets`}
        </p>
        {data && (
          <p className="text-xs text-zinc-400">
            Status reflects the latest batch; completed does not imply quality checks passed.
          </p>
        )}
      </div>

      {error ? (
        <div>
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
      ) : loading ? (
        <LoadingState label="Loading data assets" />
      ) : data?.total === 0 ? (
        <EmptyState
          title={hasFilters ? "No assets match these filters" : "No data assets registered"}
          description={
            hasFilters
              ? "Try adjusting the search text or filters."
              : "Registered assets will appear here when they are added to the platform."
          }
        />
      ) : (
        <>
          <DataTable
            columns={columns}
            rows={data?.items ?? []}
            emptyTitle="No assets on this page"
          />
          <div className="mt-4 flex items-center justify-between gap-3">
            <p className="text-xs text-zinc-500">
              {matchingRange} assets
            </p>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setOffset((current) => Math.max(current - PAGE_SIZE, 0))}
                disabled={offset === 0 || loading}
                className="inline-flex h-9 items-center gap-1 rounded-lg border border-zinc-200 bg-white px-3 text-sm font-500 text-zinc-700 hover:bg-zinc-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <ChevronLeft size={15} />
                Previous
              </button>
              <button
                type="button"
                onClick={() => setOffset((current) => current + PAGE_SIZE)}
                disabled={!data || offset + data.items.length >= data.total || loading}
                className="inline-flex h-9 items-center gap-1 rounded-lg border border-zinc-200 bg-white px-3 text-sm font-500 text-zinc-700 hover:bg-zinc-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                Next
                <ChevronRight size={15} />
              </button>
            </div>
          </div>
        </>
      )}
    </>
  );
}

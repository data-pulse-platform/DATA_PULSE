import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { RefreshCw, Search, X } from "lucide-react";
import EmptyState from "../../components/common/EmptyState";
import ErrorState from "../../components/common/ErrorState";
import LoadingState from "../../components/common/LoadingState";
import PageHeader from "../../components/common/PageHeader";
import StatusBadge from "../../components/common/StatusBadge";
import { getLineage } from "../../services/lineage";
import LineageGraph from "./LineageGraph";

const PAGE_SIZE = 30;

const RELATIONSHIP_TYPES = [
  ["derived_from", "Derived from"],
  ["copied_from", "Copied from"],
  ["joins_with", "Joins with"],
  ["references", "References"],
];

function relationshipLabel(value) {
  return value.replaceAll("_", " ");
}

function getErrorMessage(error) {
  if (error.response) {
    return {
      title: "Unable to load data lineage",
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
    title: "Unable to load data lineage",
    description: "An unexpected error occurred while retrieving lineage relationships.",
  };
}

function SelectControl({ label, value, onChange, children, disabled = false }) {
  return (
    <label className="flex min-w-0 flex-col gap-1.5 text-xs font-600 text-zinc-500">
      {label}
      <select
        value={value}
        onChange={(event) => onChange(event.target.value)}
        disabled={disabled}
        className="h-10 min-w-0 rounded-lg border border-zinc-200 bg-white px-3 text-sm font-400 text-ink outline-none transition focus:border-[#9A86C3] focus:ring-2 focus:ring-lavender/40 disabled:cursor-not-allowed disabled:bg-zinc-50 disabled:text-zinc-400"
      >
        {children}
      </select>
    </label>
  );
}

function RelationshipList({ title, relationships, assetId, side }) {
  const relevant = relationships.filter((relationship) =>
    side === "incoming"
      ? relationship.downstream_asset_id === assetId
      : relationship.upstream_asset_id === assetId,
  );

  return (
    <div>
      <h4 className="text-xs font-600 uppercase tracking-wide text-zinc-400">
        {title} ({relevant.length})
      </h4>
      {relevant.length ? (
        <ul className="mt-2 space-y-2">
          {relevant.map((relationship) => {
            const relatedAsset =
              side === "incoming"
                ? relationship.upstream_asset
                : relationship.downstream_asset;
            return (
              <li
                key={relationship.lineage_relationship_id}
                className="rounded-lg border border-zinc-100 bg-zinc-50 px-3 py-2"
              >
                <p className="break-words text-xs font-600 text-ink">
                  {relatedAsset?.qualified_name ?? "Asset details unavailable"}
                </p>
                <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-zinc-500">
                  <span>{relationshipLabel(relationship.relationship_type)}</span>
                  <span aria-hidden="true">·</span>
                  <span>{relationship.is_active ? "Active" : "Inactive"}</span>
                </div>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="mt-2 text-xs text-zinc-400">None in the displayed relationships.</p>
      )}
    </div>
  );
}

function AssetDetails({ asset, relationships }) {
  if (!asset) {
    return (
      <EmptyState
        title="Select an asset"
        description="Choose a node in the graph to inspect its available metadata and connections."
      />
    );
  }

  const metadata = asset.asset;
  return (
    <section className="rounded-xl border border-zinc-200 bg-white p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="break-words text-base font-600 text-ink">
            {metadata?.qualified_name ?? "Asset details unavailable"}
          </h3>
          <p className="mt-1 break-all text-xs text-zinc-400">{asset.id}</p>
        </div>
        <StatusBadge tone={metadata ? "placeholder" : "neutral"}>
          {metadata?.asset_type ?? "Metadata unavailable"}
        </StatusBadge>
      </div>

      <div className="mt-4 flex flex-wrap gap-2 border-t border-zinc-100 pt-4">
        <Link
          to={`/assets/${asset.id}`}
          className="inline-flex h-9 items-center rounded-lg border border-zinc-200 bg-white px-3 text-xs font-600 text-ink hover:bg-zinc-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#9A86C3]"
        >
          Open asset detail
        </Link>
        <Link
          to={`/trust/assets/${asset.id}`}
          className="inline-flex h-9 items-center rounded-lg border border-zinc-200 bg-white px-3 text-xs font-600 text-ink hover:bg-zinc-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#9A86C3]"
        >
          Trust assessment
        </Link>
      </div>

      <dl className="mt-4 grid gap-3">
        <div>
          <dt className="text-xs font-600 text-zinc-400">Source system</dt>
          <dd className="mt-1 break-words text-sm text-ink">
            {metadata?.source_system ?? "Unavailable"}
          </dd>
        </div>
        <div>
          <dt className="text-xs font-600 text-zinc-400">Owner</dt>
          <dd className="mt-1 break-words text-sm text-ink">
            {metadata?.owner?.display_name ?? "Unavailable"}
          </dd>
          <dd className="break-all text-xs text-zinc-400">
            {metadata?.owner?.email ?? "Owner details unavailable"}
          </dd>
        </div>
        <div>
          <dt className="text-xs font-600 text-zinc-400">Criticality</dt>
          <dd className="mt-1 text-sm text-ink">
            {metadata?.criticality ?? "Not specified"}
          </dd>
        </div>
        <div>
          <dt className="text-xs font-600 text-zinc-400">Classification</dt>
          <dd className="mt-1 text-sm text-ink">
            {metadata?.classification ?? "Not specified"}
          </dd>
        </div>
      </dl>

      <div className="mt-5 space-y-5 border-t border-zinc-100 pt-4">
        <RelationshipList
          title="Incoming from upstream"
          relationships={relationships}
          assetId={asset.id}
          side="incoming"
        />
        <RelationshipList
          title="Outgoing downstream"
          relationships={relationships}
          assetId={asset.id}
          side="outgoing"
        />
      </div>
      <p className="mt-4 text-[11px] leading-5 text-zinc-400">
        Connection counts reflect relationships on the current page.
      </p>
    </section>
  );
}

export default function LineagePage() {
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [relationshipType, setRelationshipType] = useState("");
  const [includeInactive, setIncludeInactive] = useState(false);
  const [direction, setDirection] = useState("both");
  const [offset, setOffset] = useState(0);
  const [reloadKey, setReloadKey] = useState(0);
  const [data, setData] = useState(null);
  const [selectedAsset, setSelectedAsset] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  useEffect(() => {
    const timer = setTimeout(() => {
      const nextSearch = search.trim();
      if (nextSearch !== debouncedSearch) {
        setDebouncedSearch(nextSearch);
        setOffset(0);
        setSelectedAsset(null);
        setDirection("both");
      }
    }, 250);
    return () => clearTimeout(timer);
  }, [debouncedSearch, search]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    getLineage(
      {
        search: debouncedSearch || undefined,
        relationship_type: relationshipType || undefined,
        include_inactive: includeInactive,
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
  }, [debouncedSearch, includeInactive, offset, relationshipType, reloadKey]);

  const pageRelationships = data?.items ?? [];
  const visibleRelationships = useMemo(() => {
    if (!selectedAsset || direction === "both") return pageRelationships;
    return pageRelationships.filter((relationship) =>
      direction === "upstream"
        ? relationship.downstream_asset_id === selectedAsset.id
        : relationship.upstream_asset_id === selectedAsset.id,
    );
  }, [direction, pageRelationships, selectedAsset]);

  const updateRelationshipType = (value) => {
    setRelationshipType(value);
    setOffset(0);
    setSelectedAsset(null);
    setDirection("both");
  };

  const resetGraphView = useCallback(() => {
    setSelectedAsset(null);
    setDirection("both");
  }, []);

  const hasSearchOrType = Boolean(debouncedSearch || relationshipType);
  const range = data?.total
    ? `${offset + 1}–${Math.min(offset + pageRelationships.length, data.total)}`
    : "0";

  return (
    <>
      <PageHeader
        title="Data Lineage"
        description="Understand how data flows between connected assets."
        action={
          <button
            type="button"
            onClick={() => setReloadKey((key) => key + 1)}
            disabled={loading}
            className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-zinc-200 bg-white px-3.5 text-sm font-600 text-ink transition hover:bg-zinc-50 disabled:cursor-not-allowed disabled:opacity-60 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#9A86C3]"
          >
            <RefreshCw size={15} className={loading ? "animate-spin" : ""} />
            Refresh
          </button>
        }
      />

      <section className="mb-5 rounded-xl border border-zinc-200 bg-white p-4 sm:p-5">
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-[minmax(240px,1.5fr)_repeat(2,minmax(170px,1fr))_auto] xl:items-end">
          <label className="flex min-w-0 flex-col gap-1.5 text-xs font-600 text-zinc-500">
            Search assets
            <span className="relative">
              <Search
                size={15}
                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-zinc-400"
              />
              <input
                type="search"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Asset name, system, or ID"
                className="h-10 w-full rounded-lg border border-zinc-200 bg-white pl-9 pr-9 text-sm font-400 text-ink outline-none transition placeholder:text-zinc-400 focus:border-[#9A86C3] focus:ring-2 focus:ring-lavender/40"
              />
              {search && (
                <button
                  type="button"
                  aria-label="Clear asset search"
                  onClick={() => setSearch("")}
                  className="absolute right-2 top-1/2 grid h-6 w-6 -translate-y-1/2 place-items-center rounded text-zinc-400 hover:bg-zinc-100 hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#9A86C3]"
                >
                  <X size={14} />
                </button>
              )}
            </span>
          </label>

          <SelectControl
            label="Relationship type"
            value={relationshipType}
            onChange={updateRelationshipType}
          >
            <option value="">All relationship types</option>
            {RELATIONSHIP_TYPES.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </SelectControl>

          <SelectControl
            label="Direction from selected asset"
            value={direction}
            onChange={setDirection}
            disabled={!selectedAsset}
          >
            <option value="both">Both directions</option>
            <option value="upstream">Upstream neighbors</option>
            <option value="downstream">Downstream neighbors</option>
          </SelectControl>

          <label className="flex min-h-10 items-center gap-2 text-sm text-zinc-600">
            <input
              type="checkbox"
              checked={includeInactive}
              onChange={(event) => {
                setIncludeInactive(event.target.checked);
                setOffset(0);
                setSelectedAsset(null);
                setDirection("both");
              }}
              className="h-4 w-4 rounded border-zinc-300 accent-[#78658F] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#9A86C3]"
            />
            Include inactive
          </label>
        </div>
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-zinc-100 pt-3">
          <p className="text-xs text-zinc-500">
            {includeInactive
              ? "Showing active and inactive relationships."
              : "Showing current relationships only. Historical and future links are hidden."}
          </p>
          {data?.total > 0 && (
            <p className="text-xs text-zinc-400" aria-live="polite">
              {range} of {data.total} relationships
            </p>
          )}
        </div>
      </section>

      {error ? (
        <div>
          <ErrorState title={error.title} description={error.description} />
          <button
            type="button"
            onClick={() => setReloadKey((key) => key + 1)}
            disabled={loading}
            className="mt-2 text-sm font-600 text-zinc-700 underline decoration-zinc-300 underline-offset-4 hover:text-ink disabled:opacity-60 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#9A86C3]"
          >
            Retry
          </button>
        </div>
      ) : loading ? (
        <LoadingState label="Loading lineage relationships" />
      ) : data?.total === 0 ? (
        <EmptyState
          title={
            hasSearchOrType
              ? "No relationships match these filters"
              : includeInactive
                ? "No lineage relationships have been registered"
                : "No active lineage relationships"
          }
          description={
            hasSearchOrType
              ? "Try a different asset search or relationship type."
              : includeInactive
                ? "Stored upstream and downstream relationships will appear here."
                : "Enable Include inactive to check for historical or future relationships."
          }
        />
      ) : (
        <>
          <div className="grid min-w-0 gap-5 xl:grid-cols-[minmax(0,1.8fr)_minmax(300px,0.8fr)]">
            <div className="min-w-0">
              {visibleRelationships.length ? (
                <LineageGraph
                  relationships={visibleRelationships}
                  selectedAssetId={selectedAsset?.id ?? null}
                  onSelectAsset={(asset) => {
                    setSelectedAsset(asset);
                    setDirection("both");
                  }}
                  onResetView={resetGraphView}
                />
              ) : (
                <EmptyState
                  title="No relationships in this direction"
                  description="Choose another direction or reset the graph view to see all displayed relationships."
                />
              )}
            </div>
            <AssetDetails
              asset={selectedAsset}
              relationships={pageRelationships}
            />
          </div>
          {data.total > PAGE_SIZE && (
            <div className="mt-5 flex flex-wrap items-center justify-between gap-3">
              <p className="text-xs text-zinc-500">
                Graph pages show at most {PAGE_SIZE} relationships at a time.
              </p>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setOffset((current) => Math.max(current - PAGE_SIZE, 0));
                    setSelectedAsset(null);
                    setDirection("both");
                  }}
                  disabled={offset === 0 || loading}
                  className="h-9 rounded-lg border border-zinc-200 bg-white px-3 text-sm font-500 text-zinc-700 hover:bg-zinc-50 disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#9A86C3]"
                >
                  Previous
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setOffset((current) => current + PAGE_SIZE);
                    setSelectedAsset(null);
                    setDirection("both");
                  }}
                  disabled={offset + pageRelationships.length >= data.total || loading}
                  className="h-9 rounded-lg border border-zinc-200 bg-white px-3 text-sm font-500 text-zinc-700 hover:bg-zinc-50 disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#9A86C3]"
                >
                  Next
                </button>
              </div>
            </div>
          )}
        </>
      )}
    </>
  );
}

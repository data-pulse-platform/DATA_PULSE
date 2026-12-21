import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, ChevronLeft, ChevronRight, RefreshCw } from "lucide-react";
import DataTable from "../../components/common/DataTable";
import EmptyState from "../../components/common/EmptyState";
import ErrorState from "../../components/common/ErrorState";
import LoadingState from "../../components/common/LoadingState";
import PageHeader from "../../components/common/PageHeader";
import StatusBadge from "../../components/common/StatusBadge";
import { getAssetDetail } from "../../services/assets";

const BATCH_PAGE_SIZE = 10;

function formatDate(value, includeTime = false) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    ...(includeTime ? { timeStyle: "short" } : {}),
  }).format(date);
}

function statusTone(status) {
  if (status === "passed" || status === "completed" || status === "succeeded") return "passed";
  if (status === "warning" || status === "partial" || status === "ingesting") return "warning";
  if (status === "failed" || status === "error") return "failed";
  return "neutral";
}

function StatePanel({ title, children }) {
  return (
    <section className="rounded-xl border border-zinc-200 bg-white p-5 sm:p-6">
      <h3 className="text-base font-600 text-ink">{title}</h3>
      <div className="mt-4">{children}</div>
    </section>
  );
}

function Metric({ label, value }) {
  return (
    <div className="rounded-lg bg-zinc-50 px-3 py-3">
      <p className="text-xs text-zinc-500">{label}</p>
      <p className="mt-1 text-sm font-600 text-ink">{value ?? "—"}</p>
    </div>
  );
}

function getErrorMessage(error) {
  if (error.response?.status === 404) {
    return {
      title: "Asset not found",
      description: "This asset may have been removed or the link may be incorrect.",
    };
  }
  if (error.response) {
    return {
      title: "Unable to load asset details",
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
    title: "Unable to load asset details",
    description: "An unexpected error occurred while retrieving this asset.",
  };
}

export default function AssetDetailPage() {
  const { assetId } = useParams();
  const [detail, setDetail] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [batchOffset, setBatchOffset] = useState(0);
  const [reloadKey, setReloadKey] = useState(0);

  const loadDetail = useCallback((signal) => {
    setLoading(true);
    setError(null);
    getAssetDetail(
      assetId,
      { batch_limit: BATCH_PAGE_SIZE, batch_offset: batchOffset },
      { signal },
    )
      .then((response) => setDetail(response.data))
      .catch((requestError) => {
        if (requestError.code !== "ERR_CANCELED") {
          setError(getErrorMessage(requestError));
        }
      })
      .finally(() => {
        if (!signal.aborted) setLoading(false);
      });
  }, [assetId, batchOffset]);

  useEffect(() => {
    const controller = new AbortController();
    loadDetail(controller.signal);
    return () => controller.abort();
  }, [loadDetail, reloadKey]);

  const batchColumns = [
    {
      key: "batch_key",
      label: "Batch",
      render: (batchKey, batch) => (
        <Link
          to={`/monitoring?batch_id=${batch.batch_id}`}
          className="font-600 text-ink underline decoration-zinc-300 underline-offset-4 hover:decoration-[#8D79B8] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#8D79B8]"
        >
          {batchKey}
        </Link>
      ),
    },
    {
      key: "asset_role",
      label: "Relationship",
      render: (role) => role.replaceAll("_", " "),
    },
    {
      key: "status",
      label: "Status",
      render: (status) => <StatusBadge tone={statusTone(status)}>{status}</StatusBadge>,
    },
    {
      key: "received_record_count",
      label: "Records received",
      render: (count, batch) =>
        `${count.toLocaleString()}${batch.expected_record_count === null ? "" : ` / ${batch.expected_record_count.toLocaleString()} expected`}`,
    },
    {
      key: "created_at",
      label: "Created",
      render: (date) => formatDate(date),
    },
  ];

  const reconciliation = detail?.latest_reconciliation;
  const quality = detail?.latest_quality_validation;
  const job = detail?.latest_ingestion_job;
  const batchRange = detail?.batches_total
    ? `${batchOffset + 1}–${Math.min(batchOffset + detail.batches.length, detail.batches_total)} of ${detail.batches_total}`
    : "0";

  return (
    <>
      <PageHeader
        title={detail?.qualified_name ?? "Asset details"}
        description="Asset metadata, ingestion activity, and persisted validation results."
        action={
          <div className="flex flex-wrap items-center gap-2">
            <Link
              to={`/trust/assets/${assetId}`}
              className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-zinc-200 bg-white px-3.5 text-sm font-600 text-ink transition hover:bg-zinc-50"
            >
              Trust assessment
            </Link>
            <Link
              to="/assets"
              className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-zinc-200 bg-white px-3.5 text-sm font-600 text-ink transition hover:bg-zinc-50"
            >
              <ArrowLeft size={15} />
              All assets
            </Link>
          </div>
        }
      />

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
      ) : loading && !detail ? (
        <LoadingState label="Loading asset details" />
      ) : detail ? (
        <>
          <section className="rounded-xl border border-zinc-200 bg-white p-5 sm:p-6">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge tone="placeholder">{detail.asset_type.replaceAll("_", " ")}</StatusBadge>
                  {detail.latest_batch_status ? (
                    <StatusBadge tone={statusTone(detail.latest_batch_status)}>
                      Latest target batch: {detail.latest_batch_status}
                    </StatusBadge>
                  ) : (
                    <StatusBadge tone="neutral">No target batch</StatusBadge>
                  )}
                </div>
                {detail.description && (
                  <p className="mt-3 max-w-3xl text-sm leading-6 text-zinc-500">
                    {detail.description}
                  </p>
                )}
              </div>
              <button
                type="button"
                onClick={() => setReloadKey((key) => key + 1)}
                disabled={loading}
                aria-label="Refresh asset details"
                className="grid h-9 w-9 place-items-center rounded-lg border border-zinc-200 text-zinc-600 hover:bg-zinc-50 disabled:opacity-60"
              >
                <RefreshCw size={15} className={loading ? "animate-spin" : ""} />
              </button>
            </div>
            {loading && detail && (
              <p className="mt-3 text-xs text-zinc-400">Refreshing asset details…</p>
            )}
            <div className="mt-6 grid gap-4 border-t border-zinc-100 pt-5 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <p className="text-xs font-600 text-zinc-400">Source system</p>
                <p className="mt-1 text-sm font-500 text-ink">{detail.source_system}</p>
              </div>
              <div>
                <p className="text-xs font-600 text-zinc-400">Owner</p>
                <p className="mt-1 text-sm font-500 text-ink">{detail.owner.display_name}</p>
                <p className="mt-0.5 text-xs text-zinc-400">{detail.owner.email}</p>
              </div>
              <div>
                <p className="text-xs font-600 text-zinc-400">Criticality</p>
                <p className="mt-1 text-sm font-500 text-ink">{detail.criticality ?? "Not specified"}</p>
              </div>
              <div>
                <p className="text-xs font-600 text-zinc-400">Classification</p>
                <p className="mt-1 text-sm font-500 text-ink">{detail.classification ?? "Not specified"}</p>
              </div>
              <div>
                <p className="text-xs font-600 text-zinc-400">Created</p>
                <p className="mt-1 text-sm font-500 text-ink">{formatDate(detail.created_at, true)}</p>
              </div>
            </div>
          </section>

          <section className="mt-6 grid gap-4 xl:grid-cols-3">
            <StatePanel title="Latest ingestion job">
              {job ? (
                <div className="space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-sm font-600 text-ink">{job.batch_key}</p>
                    <StatusBadge tone={statusTone(job.status)}>{job.status}</StatusBadge>
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <Metric label="Attempt" value={job.attempt_no} />
                    <Metric
                      label="Records read / written"
                      value={`${job.records_read_count.toLocaleString()} / ${job.records_written_count.toLocaleString()}`}
                    />
                  </div>
                  <p className="text-xs text-zinc-500">
                    Queued {formatDate(job.queued_at, true)}
                    {job.completed_at ? ` · Completed ${formatDate(job.completed_at, true)}` : ""}
                  </p>
                  {job.failure_summary && (
                    <p className="rounded-lg bg-red-50 px-3 py-2 text-xs leading-5 text-red-700">
                      {job.failure_code ? `${job.failure_code}: ` : ""}
                      {job.failure_summary}
                    </p>
                  )}
                </div>
              ) : (
                <EmptyState
                  title="No ingestion job recorded"
                  description="A job will appear after an ingestion attempt is stored for this asset."
                />
              )}
            </StatePanel>

            <StatePanel title="Latest reconciliation">
              {reconciliation ? (
                <div className="space-y-4">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm text-zinc-500">{reconciliation.batch_key}</span>
                    <StatusBadge tone={statusTone(reconciliation.reconciliation_status)}>
                      {reconciliation.reconciliation_status}
                    </StatusBadge>
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <Metric label="Expected records" value={reconciliation.expected_record_count?.toLocaleString()} />
                    <Metric label="Received records" value={reconciliation.received_record_count.toLocaleString()} />
                    <Metric label="Missing records" value={reconciliation.missing_record_count?.toLocaleString()} />
                    <Metric label="Duplicate records" value={reconciliation.duplicate_record_count.toLocaleString()} />
                  </div>
                  {reconciliation.anomalies.length > 0 && (
                    <ul className="space-y-2 border-t border-zinc-100 pt-3">
                      {reconciliation.anomalies.map((anomaly) => (
                        <li key={anomaly.code} className="text-xs leading-5 text-zinc-600">
                          <span className="font-600 text-ink">{anomaly.code}: </span>
                          {anomaly.description}
                        </li>
                      ))}
                    </ul>
                  )}
                  <p className="text-xs text-zinc-400">
                    Evaluated {formatDate(reconciliation.evaluated_at, true)}
                  </p>
                </div>
              ) : (
                <EmptyState
                  title="Not evaluated"
                  description="No persisted reconciliation result is available for this asset yet."
                />
              )}
            </StatePanel>

            <StatePanel title="Latest quality validation">
              {quality ? (
                <div className="space-y-4">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm text-zinc-500">{quality.batch_key}</span>
                    <StatusBadge tone={statusTone(quality.status)}>{quality.status}</StatusBadge>
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <Metric label="Freshness" value={quality.freshness.state} />
                    <Metric label="Field quality" value={quality.field_quality.status} />
                    <Metric label="Duplicate rows" value={quality.field_quality.duplicate_record_count.toLocaleString()} />
                    <Metric label="Invalid values" value={quality.field_quality.invalid_value_count.toLocaleString()} />
                  </div>
                  {quality.freshness.source_updated_at ? (
                    <p className="text-xs text-zinc-500">
                      Source updated {formatDate(quality.freshness.source_updated_at, true)}
                    </p>
                  ) : (
                    <p className="text-xs text-zinc-500">
                      Source update timestamp was not recorded.
                    </p>
                  )}
                  <p className="text-xs text-zinc-400">
                    Evaluated {formatDate(quality.evaluated_at, true)}
                  </p>
                </div>
              ) : (
                <EmptyState
                  title="Not evaluated"
                  description="No persisted freshness and field-quality result is available for this asset yet."
                />
              )}
            </StatePanel>
          </section>

          <section className="mt-8">
            <div className="mb-4 flex flex-wrap items-end justify-between gap-2">
              <div>
                <h3 className="text-base font-600 text-ink">Related batches</h3>
                <p className="mt-1 text-sm text-zinc-500">
                  {detail.batches_total} recorded batches for this asset.
                </p>
              </div>
              {detail.batches_total > 0 && (
                <p className="text-xs text-zinc-400">{batchRange} batches</p>
              )}
            </div>
            <DataTable
              columns={batchColumns}
              rows={detail.batches}
              emptyTitle="No batches recorded"
              emptyDescription="              Batches will appear when this asset is used as a source or target."
            />
            {detail.batches_total > BATCH_PAGE_SIZE && (
              <div className="mt-4 flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setBatchOffset((current) => Math.max(current - BATCH_PAGE_SIZE, 0))}
                  disabled={batchOffset === 0 || loading}
                  className="inline-flex h-9 items-center gap-1 rounded-lg border border-zinc-200 bg-white px-3 text-sm font-500 text-zinc-700 hover:bg-zinc-50 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <ChevronLeft size={15} />
                  Previous
                </button>
                <button
                  type="button"
                  onClick={() => setBatchOffset((current) => current + BATCH_PAGE_SIZE)}
                  disabled={batchOffset + detail.batches.length >= detail.batches_total || loading}
                  className="inline-flex h-9 items-center gap-1 rounded-lg border border-zinc-200 bg-white px-3 text-sm font-500 text-zinc-700 hover:bg-zinc-50 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  Next
                  <ChevronRight size={15} />
                </button>
              </div>
            )}
          </section>
        </>
      ) : (
        <LoadingState label="Loading asset details" />
      )}
    </>
  );
}

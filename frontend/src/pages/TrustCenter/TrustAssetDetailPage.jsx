import { useCallback, useEffect, useState } from "react";
import axios from "axios";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, RefreshCw } from "lucide-react";
import EmptyState from "../../components/common/EmptyState";
import ErrorState from "../../components/common/ErrorState";
import LoadingState from "../../components/common/LoadingState";
import PageHeader from "../../components/common/PageHeader";
import StatusBadge from "../../components/common/StatusBadge";
import { getTrustAssetDetail } from "../../services/trust";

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

function statusTone(value) {
  if (value === "passed") return "passed";
  if (value === "warning") return "warning";
  if (value === "failed") return "failed";
  if (value === "available") return "placeholder";
  return "neutral";
}

function statusLabel(value) {
  return value ? value.replaceAll("_", " ") : "unavailable";
}

function requestError(error) {
  if (error.response?.status === 404) {
    return {
      notFound: true,
      title: "Asset not found",
      description: "This asset does not exist in the current inventory.",
    };
  }
  if (error.response?.status === 503) {
    return {
      notFound: false,
      title: "Trust details unavailable",
      description: "The backend could not retrieve this assessment. Retry the request.",
    };
  }
  if (error.response) {
    return {
      notFound: false,
      title: "Unable to load trust details",
      description: `The API returned HTTP ${error.response.status}. Retry the request.`,
    };
  }
  if (error.request) {
    return {
      notFound: false,
      title: "Backend unavailable",
      description: "Could not reach the API. Check that the backend is running, then retry.",
    };
  }
  return {
    notFound: false,
    title: "Unable to load trust details",
    description: "An unexpected error occurred while retrieving this asset.",
  };
}

function EvidenceList({ evidence }) {
  if (!evidence?.length) {
    return (
      <p className="mt-4 text-sm text-zinc-500">
        No direct evidence references are available for this dimension.
      </p>
    );
  }
  return (
    <ul className="mt-4 divide-y divide-zinc-100">
      {evidence.map((item, index) => (
        <li key={`${item.type}-${item.id ?? index}`} className="py-3 first:pt-0 last:pb-0">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <p className="text-sm leading-5 text-zinc-700">{item.summary}</p>
            {item.status && (
              <StatusBadge tone={statusTone(item.status)}>{statusLabel(item.status)}</StatusBadge>
            )}
          </div>
          <p className="mt-1 break-all text-xs leading-5 text-zinc-400">
            {item.type.replaceAll("_", " ")}
            {item.id ? ` · ${item.id}` : ""}
            {item.batch_id ? ` · batch ${item.batch_id}` : ""}
            {item.observed_at ? ` · ${formatDate(item.observed_at)}` : ""}
          </p>
        </li>
      ))}
    </ul>
  );
}

function QualityEvidence({ dimension, kind }) {
  const details = dimension.details ?? {};
  if (kind === "freshness") {
    return (
      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <div>
          <p className="text-xs font-600 uppercase tracking-wide text-zinc-400">
            Source update timestamp
          </p>
          <p className="mt-1 text-sm text-zinc-700">
            {formatDate(details.source_updated_at)}
          </p>
        </div>
        <div>
          <p className="text-xs font-600 uppercase tracking-wide text-zinc-400">
            Batch ingestion timestamp
          </p>
          <p className="mt-1 text-sm text-zinc-700">
            {formatDate(details.batch_ingestion_at)}
          </p>
          <p className="mt-1 text-xs text-zinc-400">
            Displayed as persisted metadata; not used as a substitute source timestamp.
          </p>
        </div>
        <div>
          <p className="text-xs font-600 uppercase tracking-wide text-zinc-400">
            Observed delay
          </p>
          <p className="mt-1 text-sm text-zinc-700">
            {details.delay_hours == null ? "Unavailable" : `${details.delay_hours} hours`}
          </p>
        </div>
        {details.issues?.length > 0 && (
          <div className="sm:col-span-2">
            <p className="text-xs font-600 uppercase tracking-wide text-zinc-400">Issues</p>
            <ul className="mt-2 space-y-1">
              {details.issues.map((issue) => (
                <li key={issue.code} className="text-sm text-zinc-700">
                  {issue.description}
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    );
  }

  const metrics = [
    ["Duplicate records", details.duplicate_record_count],
    ["Null fields", details.null_field_count],
    ["Invalid values", details.invalid_value_count],
    ["Schema fields", details.schema_field_count],
  ];
  return (
    <div className="mt-4">
      <dl className="grid gap-3 sm:grid-cols-2">
        {metrics.map(([label, value]) => (
          <div key={label} className="rounded-lg bg-zinc-50 px-3 py-2.5">
            <dt className="text-xs text-zinc-500">{label}</dt>
            <dd className="mt-1 text-sm font-600 tabular-nums text-ink">
              {value == null ? "Unavailable" : Number(value).toLocaleString()}
            </dd>
          </div>
        ))}
      </dl>
      {details.issues?.length > 0 && (
        <ul className="mt-3 space-y-1">
          {details.issues.map((issue) => (
            <li key={issue.code} className="text-sm text-zinc-700">
              {issue.description}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function LineageEvidence({ dimension }) {
  const details = dimension.details ?? {};
  const relationships = details.relationships ?? [];
  return (
    <div className="mt-4">
      <p className="text-xs font-600 uppercase tracking-wide text-zinc-400">Source system</p>
      <p className="mt-1 text-sm text-zinc-700">{details.source_system || "Unavailable"}</p>
      {relationships.length > 0 ? (
        <ul className="mt-3 divide-y divide-zinc-100">
          {relationships.map((relationship) => (
            <li
              key={relationship.lineage_relationship_id}
              className="flex flex-wrap items-center justify-between gap-2 py-2.5"
            >
              <p className="min-w-0 text-sm text-zinc-700">
                <span className="break-all">
                  {relationship.upstream_asset?.qualified_name ?? "Unavailable"}
                </span>{" "}
                <span className="text-zinc-400">
                  {relationship.relationship_type.replaceAll("_", " ")}
                </span>{" "}
                <span className="break-all">
                  {relationship.downstream_asset?.qualified_name ?? "Unavailable"}
                </span>
              </p>
              <StatusBadge tone={relationship.is_active ? "passed" : "neutral"}>
                {relationship.is_active ? "active" : "inactive"}
              </StatusBadge>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-2 text-sm text-zinc-500">
          No lineage relationships are recorded. The source-system value above is the available origin evidence.
        </p>
      )}
      {details.truncated && (
        <p className="mt-2 text-xs text-zinc-400">
          Showing the first 100 persisted relationships.
        </p>
      )}
    </div>
  );
}

function GovernanceEvidence({ asset, dimension }) {
  const details = dimension.details ?? {};
  const reviews = details.reviews ?? [];
  return (
    <div className="mt-4 space-y-4">
      <dl className="grid gap-3 sm:grid-cols-2">
        <div>
          <dt className="text-xs font-600 uppercase tracking-wide text-zinc-400">Owner</dt>
          <dd className="mt-1 text-sm text-zinc-700">
            {asset.owner.display_name}
            {!asset.owner.is_active && (
              <span className="ml-2 text-xs text-zinc-400">(inactive account)</span>
            )}
          </dd>
        </div>
        <div>
          <dt className="text-xs font-600 uppercase tracking-wide text-zinc-400">
            Asset classification
          </dt>
          <dd className="mt-1 text-sm capitalize text-zinc-700">
            {asset.asset_classification ?? "Not specified"}
          </dd>
        </div>
        <div>
          <dt className="text-xs font-600 uppercase tracking-wide text-zinc-400">
            Criticality
          </dt>
          <dd className="mt-1 text-sm capitalize text-zinc-700">
            {asset.criticality ?? "Not specified"}
          </dd>
        </div>
      </dl>
      {reviews.length > 0 ? (
        <div>
          <h4 className="text-xs font-600 uppercase tracking-wide text-zinc-400">
            Persisted governance reviews
          </h4>
          <ul className="mt-2 divide-y divide-zinc-100">
            {reviews.map((review) => (
              <li key={review.governance_review_id} className="py-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-sm text-zinc-700">
                    {review.status.replaceAll("_", " ")}
                  </p>
                  <span className="text-xs text-zinc-400">{formatDate(review.created_at)}</span>
                </div>
                {review.decisions?.length > 0 && (
                  <p className="mt-1 text-xs text-zinc-500">
                    Decisions: {review.decisions.map((decision) => decision.action).join(", ")}
                  </p>
                )}
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <p className="text-sm text-zinc-500">
          No governance review is recorded for this asset&apos;s consumer runs.
        </p>
      )}
    </div>
  );
}

function DimensionCard({ name, dimension, asset }) {
  const score = dimension.score;
  return (
    <section className="min-w-0 rounded-xl border border-zinc-200 bg-white p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-base font-600 capitalize text-ink">{name}</h2>
          <p className="mt-1 text-sm leading-5 text-zinc-500">{dimension.explanation}</p>
        </div>
        <StatusBadge tone={statusTone(dimension.status)}>
          {statusLabel(dimension.status)}
        </StatusBadge>
      </div>

      <div className="mt-4">
        <div className="flex items-center justify-between text-xs text-zinc-500">
          <span>Persisted component score</span>
          <span className="font-600 tabular-nums text-ink">
            {score == null ? "Not scored" : `${score.toFixed(2)} / 100`}
          </span>
        </div>
        {score != null && (
          <div
            className="mt-2 h-2 overflow-hidden rounded-full bg-zinc-100"
            aria-label={`${name} score ${score} out of 100`}
          >
            <div
              className="h-full rounded-full bg-[#9B89C1]"
              style={{ width: `${score}%` }}
            />
          </div>
        )}
      </div>

      {name === "freshness" || name === "quality" ? (
        <QualityEvidence dimension={dimension} kind={name} />
      ) : name === "lineage" ? (
        <LineageEvidence dimension={dimension} />
      ) : (
        <GovernanceEvidence asset={asset} dimension={dimension} />
      )}

      <div className="mt-4 border-t border-zinc-100 pt-4">
        <h3 className="text-xs font-600 uppercase tracking-wide text-zinc-400">
          Evidence references
        </h3>
        <EvidenceList evidence={dimension.evidence} />
      </div>
    </section>
  );
}

export default function TrustAssetDetailPage() {
  const { assetId } = useParams();
  const [asset, setAsset] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [reloadKey, setReloadKey] = useState(0);

  const loadAsset = useCallback(async (signal) => {
    setLoading(true);
    setError(null);
    try {
      const response = await getTrustAssetDetail(assetId, { signal });
      if (!signal.aborted) setAsset(response.data);
    } catch (requestErrorValue) {
      if (!axios.isCancel(requestErrorValue) && !signal.aborted) {
        setError(requestError(requestErrorValue));
        setAsset(null);
      }
    } finally {
      if (!signal.aborted) setLoading(false);
    }
  }, [assetId]);

  useEffect(() => {
    const controller = new AbortController();
    loadAsset(controller.signal);
    return () => controller.abort();
  }, [loadAsset, reloadKey]);

  return (
    <>
      <PageHeader
        title={asset?.qualified_name ?? "Trust assessment"}
        description="Inspect the persisted assessment, dimension results, and supporting evidence."
        action={
          <div className="flex flex-wrap items-center gap-2">
            <Link
              to={`/assets/${assetId}`}
              className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-zinc-200 bg-white px-3.5 text-sm font-600 text-ink transition hover:bg-zinc-50"
            >
              Asset detail
            </Link>
            <Link
              to={`/monitoring?asset_id=${assetId}`}
              className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-zinc-200 bg-white px-3.5 text-sm font-600 text-ink transition hover:bg-zinc-50"
            >
              Monitoring
            </Link>
            <Link
              to="/trust"
              className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-zinc-200 bg-white px-3.5 text-sm font-600 text-ink transition hover:bg-zinc-50"
            >
              <ArrowLeft size={15} />
              Trust Center
            </Link>
          </div>
        }
      />

      {loading && !asset && !error ? (
        <LoadingState label="Loading trust assessment" />
      ) : error ? (
        <div>
          <ErrorState title={error.title} description={error.description} />
          {!error.notFound && (
            <button
              type="button"
              onClick={() => setReloadKey((key) => key + 1)}
              disabled={loading}
              className="mt-2 inline-flex items-center gap-2 text-sm font-600 text-zinc-700 underline decoration-zinc-300 underline-offset-4 hover:text-ink disabled:opacity-60"
            >
              <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
              Retry
            </button>
          )}
        </div>
      ) : asset ? (
        <>
          <section className="grid gap-4 xl:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)]">
            <div className="rounded-xl border border-zinc-200 bg-white p-5 sm:p-6">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="text-sm text-zinc-500">Overall trust score</p>
                  <p className="mt-2 text-4xl font-700 tracking-tight text-ink">
                    {asset.score == null ? "—" : asset.score.toFixed(2)}
                    {asset.score != null && (
                      <span className="ml-1 text-sm font-500 text-zinc-400">/ 100</span>
                    )}
                  </p>
                </div>
                <StatusBadge tone={classificationTone(asset.trust_classification)}>
                  {classificationLabel(asset.trust_classification)}
                </StatusBadge>
              </div>
              <p className="mt-4 text-sm leading-6 text-zinc-600">
                {asset.calculation_explanation}
              </p>
              <dl className="mt-4 grid gap-3 border-t border-zinc-100 pt-4 sm:grid-cols-2">
                <div>
                  <dt className="text-xs font-600 uppercase tracking-wide text-zinc-400">
                    Last evaluated
                  </dt>
                  <dd className="mt-1 text-sm text-zinc-700">
                    {formatDate(asset.last_evaluated_at)}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs font-600 uppercase tracking-wide text-zinc-400">
                    Scoring model version
                  </dt>
                  <dd className="mt-1 break-all text-sm text-zinc-700">
                    {asset.model_version ?? "No persisted evaluation"}
                  </dd>
                </div>
                {asset.trust_score_id && (
                  <div className="sm:col-span-2">
                    <dt className="text-xs font-600 uppercase tracking-wide text-zinc-400">
                      Assessment evidence
                    </dt>
                    <dd className="mt-1 break-all text-xs leading-5 text-zinc-600">
                      TrustScore {asset.trust_score_id}
                      {asset.assessment_batch_id
                        ? ` · target batch ${asset.assessment_batch_id}`
                        : ""}
                    </dd>
                  </div>
                )}
              </dl>
            </div>

            <div className="rounded-xl border border-zinc-200 bg-white p-5 sm:p-6">
              <h2 className="text-sm font-600 text-ink">Asset identity</h2>
              <p className="mt-1 break-all text-sm text-zinc-500">{asset.asset_id}</p>
              {asset.description && (
                <p className="mt-3 text-sm leading-6 text-zinc-600">{asset.description}</p>
              )}
              <dl className="mt-4 grid gap-x-6 gap-y-3 sm:grid-cols-2">
                <div>
                  <dt className="text-xs font-600 uppercase tracking-wide text-zinc-400">
                    Asset type
                  </dt>
                  <dd className="mt-1 capitalize text-sm text-zinc-700">
                    {asset.asset_type.replaceAll("_", " ")}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs font-600 uppercase tracking-wide text-zinc-400">
                    Source system
                  </dt>
                  <dd className="mt-1 break-all text-sm text-zinc-700">
                    {asset.source_system}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs font-600 uppercase tracking-wide text-zinc-400">
                    Owner
                  </dt>
                  <dd className="mt-1 text-sm text-zinc-700">
                    {asset.owner.display_name}
                    <span className="mt-0.5 block break-all text-xs text-zinc-400">
                      {asset.owner.email}
                    </span>
                  </dd>
                </div>
                <div>
                  <dt className="text-xs font-600 uppercase tracking-wide text-zinc-400">
                    Classification / criticality
                  </dt>
                  <dd className="mt-1 capitalize text-sm text-zinc-700">
                    {asset.asset_classification ?? "Not specified"} ·{" "}
                    {asset.criticality ?? "Not specified"}
                  </dd>
                </div>
              </dl>
            </div>
          </section>

          {asset.missing_information.length > 0 && (
            <section className="mt-5 rounded-xl border border-zinc-200 bg-zinc-50 p-4 sm:p-5">
              <h2 className="text-sm font-600 text-ink">Missing or unknown information</h2>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-sm leading-5 text-zinc-600">
                {asset.missing_information.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </section>
          )}

          <section className="mt-8">
            <div className="mb-4">
              <h2 className="text-base font-600 text-ink">Trust dimensions</h2>
              <p className="mt-1 text-sm text-zinc-500">
                A dimension&apos;s evidence status is separate from its persisted component score.
              </p>
            </div>
            <div className="grid min-w-0 gap-4 xl:grid-cols-2">
              {Object.entries(asset.dimensions).map(([name, dimension]) => (
                <DimensionCard
                  key={name}
                  name={name}
                  dimension={dimension}
                  asset={asset}
                />
              ))}
            </div>
          </section>
        </>
      ) : (
        <EmptyState
          title="Trust assessment unavailable"
          description="No asset assessment data is available for this request."
        />
      )}
    </>
  );
}

import { useCallback, useEffect, useRef, useState } from "react";
import axios from "axios";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Play, RefreshCw } from "lucide-react";
import EmptyState from "../../components/common/EmptyState";
import ErrorState from "../../components/common/ErrorState";
import LoadingState from "../../components/common/LoadingState";
import PageHeader from "../../components/common/PageHeader";
import StatusBadge from "../../components/common/StatusBadge";
import {
  getIncidentAnalyses,
  getIncidentDetail,
  getIncidentEvidence,
  getRcaAnalysis,
  getRcaAnalysisEvidence,
  runIncidentRca,
} from "../../services/incidents";
import HypothesisReviewPanel from "./HypothesisReviewPanel";

const EVIDENCE_PAGE_SIZE = 100;
const ANALYSIS_PAGE_SIZE = 100;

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
  if (value === "resolved" || value === "closed" || value === "accepted") return "passed";
  if (value === "critical" || value === "high" || value === "rejected") return "failed";
  if (value === "medium" || value === "investigating") return "warning";
  if (value === "open" || value === "low") return "placeholder";
  return "neutral";
}

function apiError(error) {
  const detail = error.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (error.response) return `The API returned HTTP ${error.response.status}.`;
  if (error.request) return "The backend could not be reached.";
  return "An unexpected error occurred.";
}

function getIncidentError(error) {
  if (error.response?.status === 404) {
    return {
      title: "Incident not found",
      description: "This incident may have been removed or the link may be incorrect.",
    };
  }
  if (error.response) {
    return {
      title: "Incident details could not be loaded",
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
    title: "Incident details could not be loaded",
    description: "An unexpected error occurred while retrieving this incident.",
  };
}

function Panel({ title, action, children, className = "" }) {
  return (
    <section className={`min-w-0 rounded-xl border border-zinc-200 bg-white p-4 sm:p-5 ${className}`}>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-base font-600 text-ink">{title}</h3>
        {action}
      </div>
      {children}
    </section>
  );
}

function DetailValue({ label, children }) {
  return (
    <div className="min-w-0">
      <p className="text-xs font-600 text-zinc-400">{label}</p>
      <div className="mt-1 break-words text-sm text-ink">{children || "Unavailable"}</div>
    </div>
  );
}

function EvidenceCard({ evidence, labels = [] }) {
  const snapshot = evidence.evidence_snapshot ?? {};
  const preview =
    snapshot.message ??
    snapshot.description ??
    snapshot.details ??
    snapshot.event_code ??
    null;

  return (
    <article className="rounded-lg border border-zinc-200 bg-white p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="break-all text-sm font-600 text-ink">
            {evidence.source_type.replaceAll("_", " ")}
          </p>
          <p className="mt-1 break-all text-xs text-zinc-400">
            Source ID: {evidence.source_id}
          </p>
        </div>
        {labels.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {labels.map((label, index) => (
              <StatusBadge
                key={`${label.text}-${label.tone}-${index}`}
                tone={label.tone}
              >
                {label.text}
              </StatusBadge>
            ))}
          </div>
        )}
      </div>

      <div className="mt-3 grid gap-2 text-xs text-zinc-500 sm:grid-cols-2">
        <p>Evidence role: {evidence.evidence_role || "Not recorded"}</p>
        <p>Observed: {formatDate(evidence.observed_at)}</p>
        {snapshot.severity != null && <p>Severity: {String(snapshot.severity)}</p>}
        {snapshot.event_code != null && <p>Event code: {String(snapshot.event_code)}</p>}
        {evidence.relevance_score != null && (
          <p>Stored relevance score: {Number(evidence.relevance_score).toFixed(2)}</p>
        )}
      </div>
      {preview != null && (
        <p className="mt-3 whitespace-pre-wrap text-sm leading-6 text-zinc-600">
          {String(preview)}
        </p>
      )}
      <details className="mt-3 border-t border-zinc-100 pt-2">
        <summary className="cursor-pointer text-xs font-600 text-zinc-600 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#8D79B8]">
          Inspect stored context
        </summary>
        <pre className="mt-2 max-h-72 overflow-auto rounded-lg bg-zinc-50 p-3 text-xs leading-5 text-zinc-600">
          {JSON.stringify(snapshot, null, 2)}
        </pre>
      </details>
    </article>
  );
}

function FindingCard({ finding, index, analysisId, analysisEvidence, onReviewSubmitted }) {
  const snapshots = new Map(
    analysisEvidence.map((item) => [item.evidence_id, item]),
  );
  const evidenceLabels = {
    supports: { text: "Supporting", tone: "passed" },
    contradicts: { text: "Contradicting", tone: "warning" },
  };

  return (
    <article className="rounded-xl border border-zinc-200 bg-white p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge tone={index === 0 ? "placeholder" : "neutral"}>
              Rank {index + 1}
            </StatusBadge>
            <StatusBadge tone="neutral">{finding.cause_code.replaceAll("_", " ")}</StatusBadge>
            <StatusBadge tone={statusTone(finding.automated_state)}>
              {finding.automated_state}
            </StatusBadge>
          </div>
          <h4 className="mt-3 text-sm font-600 leading-6 text-ink">
            {finding.explanation}
          </h4>
        </div>
        <div className="shrink-0 rounded-lg bg-lavender/30 px-3 py-2 text-right">
          <p className="text-[11px] font-600 uppercase tracking-wide text-zinc-500">
            Evidence strength
          </p>
          <p className="mt-1 text-sm font-700 text-ink">
            {finding.confidence_label} · {Number(finding.confidence).toFixed(2)}
          </p>
        </div>
      </div>

      <p className="mt-3 text-xs leading-5 text-zinc-500">
        {finding.confidence_interpretation}
      </p>
      <p className="mt-1 text-xs text-zinc-400">
        Generated by {finding.generated_by}
      </p>

      <div className="mt-4">
        <h5 className="mb-2 text-xs font-600 text-zinc-600">Linked evidence</h5>
        {finding.evidence.length > 0 ? (
          <div className="space-y-2">
            {finding.evidence.map((link) => {
              const record = snapshots.get(link.evidence_id);
              return (
                <article
                  key={link.evidence_id}
                  className="rounded-lg border border-zinc-200 bg-zinc-50/60 p-3"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge tone={evidenceLabels[link.stance]?.tone ?? "neutral"}>
                      {link.stance === "supports" ? "Supporting evidence" : "Contradicting evidence"}
                    </StatusBadge>
                    <span className="break-all text-xs text-zinc-500">
                      {link.source_type.replaceAll("_", " ")} · {link.source_id}
                    </span>
                  </div>
                  {link.weight != null && (
                    <p className="mt-2 text-xs text-zinc-500">
                      Stored evidence weight: {Number(link.weight).toFixed(2)}
                    </p>
                  )}
                  {record ? (
                    <details className="mt-2">
                      <summary className="cursor-pointer text-xs font-600 text-zinc-600">
                        Inspect linked snapshot
                      </summary>
                      <pre className="mt-2 max-h-64 overflow-auto rounded-lg bg-white p-3 text-xs leading-5 text-zinc-600">
                        {JSON.stringify(record.evidence_snapshot, null, 2)}
                      </pre>
                    </details>
                  ) : (
                    <p className="mt-2 text-xs text-zinc-400">
                      Snapshot unavailable from this analysis response.
                    </p>
                  )}
                </article>
              );
            })}
          </div>
        ) : (
          <p className="text-sm text-zinc-500">
            No supporting or contradicting evidence links were stored for this hypothesis.
          </p>
        )}
      </div>

      <HypothesisReviewPanel
        key={`${analysisId}-${finding.hypothesis_id}`}
        analysisId={analysisId}
        finding={finding}
        onReviewSubmitted={onReviewSubmitted}
      />
    </article>
  );
}

export default function IncidentDetailPage() {
  const { incidentId } = useParams();
  const [incident, setIncident] = useState(null);
  const [evidence, setEvidence] = useState([]);
  const [evidenceHasMore, setEvidenceHasMore] = useState(false);
  const [evidenceLoading, setEvidenceLoading] = useState(false);
  const [evidenceError, setEvidenceError] = useState(null);
  const [analyses, setAnalyses] = useState([]);
  const [analysesHasMore, setAnalysesHasMore] = useState(false);
  const [analysesLoading, setAnalysesLoading] = useState(false);
  const [analysesError, setAnalysesError] = useState(null);
  const [selectedAnalysisId, setSelectedAnalysisId] = useState(null);
  const [analysis, setAnalysis] = useState(null);
  const [analysisEvidence, setAnalysisEvidence] = useState([]);
  const [analysisLoading, setAnalysisLoading] = useState(false);
  const [analysisError, setAnalysisError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState(null);
  const [refreshing, setRefreshing] = useState(false);
  const [runLoading, setRunLoading] = useState(false);
  const [runError, setRunError] = useState(null);
  const [runSuccess, setRunSuccess] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const [analysisRefreshKey, setAnalysisRefreshKey] = useState(0);
  const [evidenceMoreLoading, setEvidenceMoreLoading] = useState(false);
  const [analysesMoreLoading, setAnalysesMoreLoading] = useState(false);
  const pageRequest = useRef(null);
  const analysisRequest = useRef(null);
  const moreEvidenceRequest = useRef(null);
  const moreAnalysesRequest = useRef(null);

  const loadPage = useCallback(async (signal) => {
    setLoading(true);
    setEvidenceLoading(true);
    setAnalysesLoading(true);
    setPageError(null);
    const [incidentResult, evidenceResult, analysesResult] = await Promise.allSettled([
      getIncidentDetail(incidentId, { signal }),
      getIncidentEvidence(
        incidentId,
        { limit: EVIDENCE_PAGE_SIZE, offset: 0 },
        { signal },
      ),
      getIncidentAnalyses(
        incidentId,
        { limit: ANALYSIS_PAGE_SIZE, offset: 0 },
        { signal },
      ),
    ]);

    if (signal.aborted) return;
    if (incidentResult.status === "rejected") {
      setPageError(getIncidentError(incidentResult.reason));
      setLoading(false);
      setEvidenceLoading(false);
      setAnalysesLoading(false);
      setRefreshing(false);
      return;
    }

    const incidentData = incidentResult.value.data;
    setIncident(incidentData);

    if (evidenceResult.status === "fulfilled") {
      setEvidence(evidenceResult.value.data);
      setEvidenceHasMore(evidenceResult.value.data.length === EVIDENCE_PAGE_SIZE);
      setEvidenceError(null);
    } else {
      setEvidence([]);
      setEvidenceHasMore(false);
      setEvidenceError(apiError(evidenceResult.reason));
    }
    setEvidenceLoading(false);

    if (analysesResult.status === "fulfilled") {
      const history = analysesResult.value.data;
      setAnalyses(history);
      setAnalysesHasMore(history.length === ANALYSIS_PAGE_SIZE);
      setAnalysesError(null);
      setSelectedAnalysisId((current) =>
        history.some((item) => item.analysis_id === current)
          ? current
          : history[0]?.analysis_id ?? null,
      );
    } else {
      setAnalyses([]);
      setAnalysesHasMore(false);
      setAnalysesError(apiError(analysesResult.reason));
      setSelectedAnalysisId(null);
    }
    setAnalysesLoading(false);
    setLoading(false);
    setRefreshing(false);
  }, [incidentId]);

  useEffect(() => {
    pageRequest.current?.abort();
    const controller = new AbortController();
    pageRequest.current = controller;
    loadPage(controller.signal);
    return () => controller.abort();
  }, [loadPage, refreshKey]);

  useEffect(
    () => () => {
      moreEvidenceRequest.current?.abort();
      moreAnalysesRequest.current?.abort();
    },
    [],
  );

  useEffect(() => {
    analysisRequest.current?.abort();
    setAnalysis(null);
    setAnalysisEvidence([]);
    if (!selectedAnalysisId) {
      setAnalysisError(null);
      setAnalysisLoading(false);
      return undefined;
    }

    const controller = new AbortController();
    analysisRequest.current = controller;
    setAnalysisLoading(true);
    setAnalysisError(null);
    Promise.all([
      getRcaAnalysis(selectedAnalysisId, { signal: controller.signal }),
      getRcaAnalysisEvidence(
        selectedAnalysisId,
        { limit: 500, offset: 0 },
        { signal: controller.signal },
      ),
    ])
      .then(([analysisResponse, evidenceResponse]) => {
        if (analysisRequest.current === controller) {
          setAnalysis(analysisResponse.data);
          setAnalysisEvidence(evidenceResponse.data);
        }
      })
      .catch((error) => {
        if (!axios.isCancel(error) && analysisRequest.current === controller) {
          setAnalysisError(apiError(error));
          setAnalysis(null);
          setAnalysisEvidence([]);
        }
      })
      .finally(() => {
        if (analysisRequest.current === controller) setAnalysisLoading(false);
      });

    return () => controller.abort();
  }, [selectedAnalysisId, analysisRefreshKey]);

  async function loadMoreEvidence() {
    moreEvidenceRequest.current?.abort();
    const controller = new AbortController();
    moreEvidenceRequest.current = controller;
    setEvidenceMoreLoading(true);
    setEvidenceError(null);
    try {
      const response = await getIncidentEvidence(
        incidentId,
        { limit: EVIDENCE_PAGE_SIZE, offset: evidence.length },
        { signal: controller.signal },
      );
      if (moreEvidenceRequest.current === controller) {
        setEvidence((current) => [...current, ...response.data]);
        setEvidenceHasMore(response.data.length === EVIDENCE_PAGE_SIZE);
      }
    } catch (error) {
      if (!axios.isCancel(error) && moreEvidenceRequest.current === controller) {
        setEvidenceError(apiError(error));
      }
    } finally {
      if (moreEvidenceRequest.current === controller) setEvidenceMoreLoading(false);
    }
  }

  async function loadMoreAnalyses() {
    moreAnalysesRequest.current?.abort();
    const controller = new AbortController();
    moreAnalysesRequest.current = controller;
    setAnalysesMoreLoading(true);
    setAnalysesError(null);
    try {
      const response = await getIncidentAnalyses(
        incidentId,
        { limit: ANALYSIS_PAGE_SIZE, offset: analyses.length },
        { signal: controller.signal },
      );
      if (moreAnalysesRequest.current === controller) {
        setAnalyses((current) => [...current, ...response.data]);
        setAnalysesHasMore(response.data.length === ANALYSIS_PAGE_SIZE);
      }
    } catch (error) {
      if (!axios.isCancel(error) && moreAnalysesRequest.current === controller) {
        setAnalysesError(apiError(error));
      }
    } finally {
      if (moreAnalysesRequest.current === controller) setAnalysesMoreLoading(false);
    }
  }

  async function runRca() {
    setRunLoading(true);
    setRunError(null);
    setRunSuccess("");
    try {
      const response = await runIncidentRca(incidentId);
      const newSummary = {
        analysis_id: response.data.analysis_id,
        incident_id: response.data.incident_id,
        sequence_no: response.data.sequence_no,
        rule_version: response.data.rule_version,
        conclusion: response.data.conclusion,
        summary: response.data.summary,
        evidence_count: response.data.evidence_count,
        finding_count: response.data.findings.length,
        created_at: response.data.created_at,
      };
      setAnalyses((current) => [
        newSummary,
        ...current.filter((item) => item.analysis_id !== newSummary.analysis_id),
      ]);
      setSelectedAnalysisId(response.data.analysis_id);
      setRunSuccess(`Analysis ${response.data.sequence_no} was persisted.`);
      try {
        const historyResponse = await getIncidentAnalyses(incidentId, {
          limit: ANALYSIS_PAGE_SIZE,
          offset: 0,
        });
        setAnalyses(historyResponse.data);
        setAnalysesHasMore(historyResponse.data.length === ANALYSIS_PAGE_SIZE);
        setAnalysesError(null);
      } catch (historyError) {
        if (!axios.isCancel(historyError)) {
          setAnalysesError(`Analysis persisted, but history could not be refreshed: ${apiError(historyError)}`);
        }
      }
    } catch (error) {
      if (!axios.isCancel(error)) setRunError(apiError(error));
    } finally {
      setRunLoading(false);
    }
  }

  function refreshPage() {
    setRefreshing(true);
    setRefreshKey((current) => current + 1);
  }

  function retryAnalysis() {
    setAnalysisRefreshKey((current) => current + 1);
  }

  const findingAssociations = new Map();
  for (const finding of (
    analysis?.analysis_id === selectedAnalysisId ? analysis.findings : []
  )) {
    for (const link of finding.evidence) {
      const current = findingAssociations.get(link.evidence_id) ?? [];
      current.push({ stance: link.stance, causeCode: finding.cause_code });
      findingAssociations.set(link.evidence_id, current);
    }
  }
  const latestAnalysis = analyses[0] ?? null;

  if (pageError && !incident) {
    return (
      <>
        <PageHeader
          title={pageError.title}
          description="Incident investigation details and persisted evidence."
          action={
            <Link
              to="/incidents"
              className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-zinc-200 bg-white px-3.5 text-sm font-600 text-ink hover:bg-zinc-50"
            >
              <ArrowLeft size={15} />
              All incidents
            </Link>
          }
        />
        <ErrorState title={pageError.title} description={pageError.description} />
        <button
          type="button"
          onClick={refreshPage}
          className="mt-2 text-sm font-600 text-zinc-700 underline decoration-zinc-300 underline-offset-4"
        >
          Retry
        </button>
      </>
    );
  }

  if (loading && !incident) {
    return <LoadingState label="Loading incident investigation" />;
  }

  if (!incident) return <LoadingState label="Loading incident investigation" />;

  return (
    <>
      <PageHeader
        title={incident.title}
        description={`Incident ${incident.incident_id}`}
        action={
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={refreshPage}
              disabled={refreshing}
              aria-label="Refresh incident details"
              className="grid h-10 w-10 place-items-center rounded-lg border border-zinc-200 bg-white text-zinc-600 hover:bg-zinc-50 disabled:opacity-60"
            >
              <RefreshCw size={15} className={refreshing ? "animate-spin" : ""} />
            </button>
            <Link
              to="/incidents"
              className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-zinc-200 bg-white px-3.5 text-sm font-600 text-ink hover:bg-zinc-50"
            >
              <ArrowLeft size={15} />
              All incidents
            </Link>
          </div>
        }
      />

      {pageError && (
        <div className="mb-4">
          <ErrorState title="Incident refresh failed" description={pageError.description} />
        </div>
      )}
      {refreshing && (
        <p className="mb-3 text-xs text-zinc-400" role="status">Refreshing investigation…</p>
      )}

      <section className="rounded-xl border border-zinc-200 bg-white p-4 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex flex-wrap gap-2">
            <StatusBadge tone={statusTone(incident.severity)}>{incident.severity}</StatusBadge>
            <StatusBadge tone={statusTone(incident.status)}>{incident.status}</StatusBadge>
            <StatusBadge tone="neutral">{incident.category.replaceAll("_", " ")}</StatusBadge>
          </div>
          {latestAnalysis && (
            <StatusBadge tone="placeholder">RCA available</StatusBadge>
          )}
        </div>
        <p className="mt-4 max-w-4xl whitespace-pre-wrap text-sm leading-6 text-zinc-600">
          {incident.description || "No description was recorded."}
        </p>
        <div className="mt-5 grid gap-4 border-t border-zinc-100 pt-4 sm:grid-cols-2 xl:grid-cols-4">
          <DetailValue label="Detected">{formatDate(incident.detected_at)}</DetailValue>
          <DetailValue label="Resolved">{formatDate(incident.resolved_at)}</DetailValue>
          <DetailValue label="Persisted evidence count">
            {incident.evidence_count.toLocaleString()}
          </DetailValue>
          <DetailValue label="Latest RCA analysis">
            {latestAnalysis ? (
              <span className="break-all text-xs">{latestAnalysis.analysis_id}</span>
            ) : (
              "No analysis recorded"
            )}
          </DetailValue>
        </div>
      </section>

      <section className="mt-4 grid gap-4 lg:grid-cols-2">
        <Panel title="Related batch">
          {incident.batch ? (
            <div className="grid gap-3 sm:grid-cols-2">
              <DetailValue label="Batch key">
                <Link
                  to={`/monitoring?batch_id=${incident.batch.batch_id}`}
                  className="text-[#65558A] underline decoration-[#C7B6E5] underline-offset-4 hover:text-ink"
                >
                  {incident.batch.batch_key}
                </Link>
              </DetailValue>
              <DetailValue label="Status">
                <StatusBadge tone={statusTone(incident.batch.status)}>
                  {incident.batch.status}
                </StatusBadge>
              </DetailValue>
              <DetailValue label="Batch ID">
                <span className="text-xs">{incident.batch.batch_id}</span>
              </DetailValue>
              <DetailValue label="Expected / received records">
                {incident.batch.expected_record_count == null
                  ? `Unavailable / ${incident.batch.received_record_count.toLocaleString()}`
                  : `${incident.batch.expected_record_count.toLocaleString()} / ${incident.batch.received_record_count.toLocaleString()}`}
              </DetailValue>
            </div>
          ) : (
            <p className="text-sm text-zinc-500">No related batch is recorded for this incident.</p>
          )}
        </Panel>
        <Panel title="Related asset">
          {incident.asset ? (
            <div className="grid gap-3 sm:grid-cols-2">
              <DetailValue label="Asset">
                <Link
                  to={`/assets/${incident.asset.asset_id}`}
                  className="text-[#65558A] underline decoration-[#C7B6E5] underline-offset-4 hover:text-ink"
                >
                  {incident.asset.qualified_name}
                </Link>
              </DetailValue>
              <DetailValue label="Type">{incident.asset.asset_type.replaceAll("_", " ")}</DetailValue>
              <DetailValue label="Source system">{incident.asset.source_system}</DetailValue>
              <DetailValue label="Asset ID">
                <span className="text-xs">{incident.asset.asset_id}</span>
              </DetailValue>
              <DetailValue label="Investigate">
                <div className="flex flex-wrap gap-x-4 gap-y-1">
                  <Link
                    to={`/trust/assets/${incident.asset.asset_id}`}
                    className="text-[#65558A] underline decoration-[#C7B6E5] underline-offset-4 hover:text-ink"
                  >
                    Trust assessment
                  </Link>
                  <Link
                    to="/lineage"
                    className="text-[#65558A] underline decoration-[#C7B6E5] underline-offset-4 hover:text-ink"
                  >
                    Lineage
                  </Link>
                </div>
              </DetailValue>
            </div>
          ) : (
            <p className="text-sm text-zinc-500">No related asset is recorded for this incident.</p>
          )}
        </Panel>
      </section>

      <section className="mt-4 grid min-w-0 gap-4 xl:grid-cols-[minmax(0,1.35fr)_minmax(280px,0.65fr)]">
        <Panel
          title="Root cause analysis"
          action={
            <button
              type="button"
              onClick={runRca}
              disabled={runLoading}
              aria-busy={runLoading}
              className="inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-[#191820] px-3.5 text-sm font-600 text-white hover:bg-zinc-700 disabled:cursor-not-allowed disabled:opacity-60"
            >
              <Play size={14} />
              {runLoading ? "Analyzing evidence…" : "Run RCA"}
            </button>
          }
        >
          <p className="mb-4 text-sm leading-6 text-zinc-500">
            RCA analyzes evidence already available for this incident and persists a new, append-only analysis. It runs only when you select this action.
          </p>
          {runError && (
            <div className="mb-4">
              <ErrorState title="RCA execution failed" description={runError} />
            </div>
          )}
          {runSuccess && (
            <p className="mb-4 text-sm text-emerald-700" role="status">{runSuccess}</p>
          )}
          {runLoading && <LoadingState label="Analyzing persisted evidence" />}

          {selectedAnalysisId ? (
            analysisLoading ? (
              <LoadingState label="Loading selected analysis" />
            ) : analysisError ? (
              <div>
                <ErrorState title="Analysis details unavailable" description={analysisError} />
                <button
                  type="button"
                  onClick={retryAnalysis}
                  className="mt-2 text-sm font-600 text-zinc-700 underline decoration-zinc-300 underline-offset-4"
                >
                  Retry analysis
                </button>
              </div>
            ) : analysis ? (
              <div>
                <div className="rounded-lg bg-zinc-50 p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusBadge tone={analysis.conclusion === "identified" ? "passed" : "warning"}>
                        {analysis.conclusion}
                      </StatusBadge>
                      <span className="text-xs text-zinc-500">
                        Analysis {analysis.sequence_no} · {analysis.rule_version}
                      </span>
                    </div>
                    <time className="text-xs text-zinc-400" dateTime={analysis.created_at}>
                      {formatDate(analysis.created_at)}
                    </time>
                  </div>
                  <p className="mt-3 text-sm leading-6 text-zinc-700">{analysis.summary}</p>
                  <p className="mt-2 text-xs text-zinc-500">
                    {analysis.evidence_count.toLocaleString()} evidence record
                    {analysis.evidence_count === 1 ? "" : "s"} analyzed
                  </p>
                  <p className="mt-2 rounded-lg border border-[#D8CDEA] bg-white px-3 py-2 text-xs leading-5 text-zinc-600">
                    {analysis.confidence_interpretation}
                  </p>
                </div>

                <div className="mt-4 space-y-3">
                  {analysis.findings.length > 0 ? (
                    analysis.findings.map((finding, index) => (
                      <FindingCard
                        key={finding.hypothesis_id}
                        finding={finding}
                        index={index}
                        analysisId={analysis.analysis_id}
                        analysisEvidence={analysisEvidence}
                      />
                    ))
                  ) : (
                    <EmptyState
                      title="No ranked hypotheses"
                      description="This persisted analysis did not find a candidate that met its evidence-strength threshold."
                    />
                  )}
                </div>
              </div>
            ) : (
              <LoadingState label="Loading selected analysis" />
            )
          ) : analysesError ? (
            <div>
              <ErrorState title="RCA history unavailable" description={analysesError} />
              <button
                type="button"
                onClick={refreshPage}
                className="mt-2 text-sm font-600 text-zinc-700 underline decoration-zinc-300 underline-offset-4"
              >
                Retry history
              </button>
            </div>
          ) : (
            <EmptyState
              title="No RCA analysis yet"
              description="No analysis is run automatically. Use Run RCA to analyze the evidence currently available for this incident."
            />
          )}
        </Panel>

        <Panel title="Analysis history">
          {analysesError ? (
            <div>
              <ErrorState title="Analysis history unavailable" description={analysesError} />
              <button
                type="button"
                onClick={refreshPage}
                className="mt-2 text-sm font-600 text-zinc-700 underline decoration-zinc-300 underline-offset-4"
              >
                Retry history
              </button>
            </div>
          ) : analyses.length > 0 ? (
            <div className="space-y-2">
              {analyses.map((item) => {
                const selected = item.analysis_id === selectedAnalysisId;
                return (
                  <button
                    key={item.analysis_id}
                    type="button"
                    onClick={() => setSelectedAnalysisId(item.analysis_id)}
                    aria-pressed={selected}
                    className={`w-full rounded-lg border px-3 py-3 text-left transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#8D79B8] ${
                      selected
                        ? "border-[#B8A7D5] bg-lavender/25"
                        : "border-zinc-200 bg-white hover:bg-zinc-50"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-sm font-600 text-ink">
                        Analysis {item.sequence_no}
                      </span>
                      <StatusBadge tone={item.conclusion === "identified" ? "passed" : "warning"}>
                        {item.conclusion}
                      </StatusBadge>
                    </div>
                    <p className="mt-2 line-clamp-3 text-xs leading-5 text-zinc-600">
                      {item.summary}
                    </p>
                    <p className="mt-2 text-xs text-zinc-400">
                      {formatDate(item.created_at)} · {item.finding_count} hypothesis
                      {item.finding_count === 1 ? "" : "es"}
                    </p>
                    {selected && (
                      <span className="mt-2 inline-block text-[11px] font-600 text-[#65558A]">
                        Currently selected
                      </span>
                    )}
                  </button>
                );
              })}
              {analysesHasMore && (
                <button
                  type="button"
                  onClick={loadMoreAnalyses}
                  disabled={analysesMoreLoading}
                  className="h-9 w-full rounded-lg border border-zinc-200 bg-white px-3 text-sm font-600 text-zinc-600 hover:bg-zinc-50 disabled:opacity-60"
                >
                  {analysesMoreLoading ? "Loading older analyses…" : "Load older analyses"}
                </button>
              )}
            </div>
          ) : analysesLoading ? (
            <LoadingState label="Loading analysis history" />
          ) : (
            <EmptyState
              title="No saved analyses"
              description="Previous analyses will appear here after they are explicitly run."
            />
          )}
        </Panel>
      </section>

      <Panel
        title={`Incident evidence (${incident.evidence_count.toLocaleString()} stored)`}
        className="mt-4"
      >
        <p className="mb-3 text-sm leading-6 text-zinc-500">
          Supporting and contradicting labels below come only from the selected analysis’s persisted hypothesis-evidence links. Evidence without such a link remains general for this analysis.
        </p>
        {evidenceError && (
          <div className="mb-3">
            <ErrorState title="Incident evidence unavailable" description={evidenceError} />
            <button
              type="button"
              onClick={refreshPage}
              className="mt-2 text-sm font-600 text-zinc-700 underline decoration-zinc-300 underline-offset-4"
            >
              Retry evidence
            </button>
          </div>
        )}
        {evidenceLoading ? (
          <LoadingState label="Loading incident evidence" />
        ) : evidence.length > 0 ? (
          <div className="space-y-3">
            {evidence.map((item) => {
              const associations = findingAssociations.get(item.evidence_id) ?? [];
              const labels = associations.length
                ? associations.map((association) => ({
                    text: `${association.stance === "supports" ? "Supporting" : "Contradicting"} · ${association.causeCode.replaceAll("_", " ")}`,
                    tone: association.stance === "supports" ? "passed" : "warning",
                  }))
                : [
                    {
                      text: analysisError
                        ? "Analysis evidence links unavailable"
                        : selectedAnalysisId && analysisLoading
                          ? "Checking selected analysis links"
                          : selectedAnalysisId
                            ? "General evidence · no link in selected analysis"
                            : "General evidence · no analysis selected",
                      tone: analysisError ? "warning" : "neutral",
                    },
                  ];
              return (
                <EvidenceCard
                  key={item.evidence_id}
                  evidence={item}
                  labels={labels}
                />
              );
            })}
            {evidenceHasMore && (
              <button
                type="button"
                onClick={loadMoreEvidence}
                disabled={evidenceMoreLoading}
                className="h-9 rounded-lg border border-zinc-200 bg-white px-3 text-sm font-600 text-zinc-600 hover:bg-zinc-50 disabled:opacity-60"
              >
                {evidenceMoreLoading ? "Loading evidence…" : "Load more evidence"}
              </button>
            )}
          </div>
        ) : (
          <EmptyState
            title="No evidence attached"
            description="No incident evidence records are currently available. Running RCA will analyze only evidence that is already persisted."
          />
        )}
      </Panel>
    </>
  );
}

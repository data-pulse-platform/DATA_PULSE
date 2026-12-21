import { useCallback, useEffect, useRef, useState } from "react";
import axios from "axios";
import { Link } from "react-router-dom";
import { X } from "lucide-react";
import EmptyState from "../../components/common/EmptyState";
import ErrorState from "../../components/common/ErrorState";
import LoadingState from "../../components/common/LoadingState";
import StatusBadge from "../../components/common/StatusBadge";
import { getBatchJobs, getBatchLogs } from "../../services/monitoring";

const LOG_PAGE_SIZE = 25;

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

function formatNumber(value) {
  return value == null ? "Unavailable" : Number(value).toLocaleString();
}

function statusTone(status) {
  if (status === "passed" || status === "succeeded") return "passed";
  if (status === "warning" || status === "partial") return "warning";
  if (status === "failed" || status === "error") return "failed";
  if (status === "running" || status === "queued" || status === "pending") {
    return "placeholder";
  }
  return "neutral";
}

function requestError(error) {
  if (error.response) return `The API returned HTTP ${error.response.status}.`;
  if (error.request) return "The backend could not be reached.";
  return "An unexpected error occurred.";
}

function DetailTab({ id, selected, children, onClick }) {
  return (
    <button
      id={`${id}-tab`}
      type="button"
      role="tab"
      aria-selected={selected}
      aria-controls={`${id}-panel`}
      onClick={onClick}
      className={`rounded-md px-3 py-2 text-sm font-600 transition ${
        selected ? "bg-lavender/50 text-ink" : "text-zinc-500 hover:bg-zinc-100 hover:text-ink"
      }`}
    >
      {children}
    </button>
  );
}

function Metric({ label, value }) {
  return (
    <div className="min-w-0 rounded-lg bg-zinc-50 px-3 py-2.5">
      <p className="text-xs text-zinc-500">{label}</p>
      <p className="mt-1 break-words text-sm font-600 text-ink">{value}</p>
    </div>
  );
}

function EvaluationPanel({ item }) {
  const reconciliation = item.reconciliation;
  const quality = item.quality_validation;

  return (
    <div className="space-y-5">
      <section>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h4 className="text-sm font-600 text-ink">Reconciliation</h4>
          <StatusBadge tone={statusTone(reconciliation?.reconciliation_status)}>
            {reconciliation?.reconciliation_status ?? item.reconciliation_state}
          </StatusBadge>
        </div>
        {reconciliation ? (
          <>
            <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
              <Metric
                label="Missing records"
                value={formatNumber(reconciliation.missing_record_count)}
              />
              <Metric
                label="Missing percentage"
                value={
                  reconciliation.missing_percentage == null
                    ? "Unavailable"
                    : `${reconciliation.missing_percentage}%`
                }
              />
              <Metric
                label="Duplicate records"
                value={formatNumber(reconciliation.duplicate_record_count)}
              />
              <Metric
                label="Volume change"
                value={
                  reconciliation.volume_change_percentage == null
                    ? "Unavailable"
                    : `${reconciliation.volume_change_percentage}%`
                }
              />
            </div>
            <p className="mt-2 text-xs text-zinc-500">
              Evaluated {formatDate(reconciliation.evaluated_at)}
            </p>
            {reconciliation.anomalies.length > 0 && (
              <ul className="mt-3 space-y-2">
                {reconciliation.anomalies.map((anomaly, index) => (
                  <li
                    key={`${anomaly.code}-${index}`}
                    className="rounded-lg border border-zinc-200 px-3 py-2"
                  >
                    <p className="text-sm font-600 text-ink">{anomaly.code}</p>
                    <p className="mt-1 text-sm text-zinc-600">{anomaly.description}</p>
                  </li>
                ))}
              </ul>
            )}
          </>
        ) : (
          <p className="text-sm text-zinc-500">
            No persisted reconciliation result is available for this batch.
          </p>
        )}
      </section>

      <section className="border-t border-zinc-200 pt-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h4 className="text-sm font-600 text-ink">Quality and freshness</h4>
          <StatusBadge tone={statusTone(quality?.status)}>
            {quality?.status ?? item.quality_validation_state}
          </StatusBadge>
        </div>
        {quality ? (
          <>
            <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
              <Metric label="Freshness state" value={quality.freshness.state} />
              <Metric
                label="Freshness delay"
                value={
                  quality.freshness.delay_hours == null
                    ? "Unavailable"
                    : `${quality.freshness.delay_hours.toLocaleString()} hours`
                }
              />
              <Metric
                label="Source updated"
                value={formatDate(quality.freshness.source_updated_at)}
              />
              <Metric
                label="Duplicate field-quality records"
                value={formatNumber(quality.field_quality.duplicate_record_count)}
              />
              <Metric
                label="Null field issues"
                value={formatNumber(quality.field_quality.null_field_count)}
              />
              <Metric
                label="Invalid value issues"
                value={formatNumber(quality.field_quality.invalid_value_count)}
              />
              <Metric
                label="Schema fields checked"
                value={formatNumber(quality.field_quality.schema_field_count)}
              />
              <Metric
                label="Evaluated"
                value={formatDate(quality.evaluated_at)}
              />
            </div>
            {(quality.freshness.issues.length > 0 ||
              quality.field_quality.issues.length > 0) && (
              <ul className="mt-3 space-y-2">
                {[...quality.freshness.issues, ...quality.field_quality.issues].map(
                  (issue, index) => (
                    <li
                      key={`${issue.code}-${index}`}
                      className="rounded-lg border border-zinc-200 px-3 py-2"
                    >
                      <p className="text-sm font-600 text-ink">{issue.code}</p>
                      <p className="mt-1 text-sm text-zinc-600">{issue.description}</p>
                    </li>
                  ),
                )}
              </ul>
            )}
          </>
        ) : (
          <p className="text-sm text-zinc-500">
            {item.quality_validation_state === "incomplete"
              ? "Only part of the stored quality evaluation is available; no overall status is inferred."
              : "No persisted quality and freshness evaluation is available for this batch."}
          </p>
        )}
      </section>
    </div>
  );
}

export default function MonitoringDetailsPanel({ item, onClose }) {
  const [activeTab, setActiveTab] = useState("attempts");
  const [jobs, setJobs] = useState(null);
  const [jobsLoading, setJobsLoading] = useState(true);
  const [jobsError, setJobsError] = useState(null);
  const [logs, setLogs] = useState([]);
  const [logsLoading, setLogsLoading] = useState(false);
  const [logsError, setLogsError] = useState(null);
  const [logsLoaded, setLogsLoaded] = useState(false);
  const [logsNextOffset, setLogsNextOffset] = useState(0);
  const [logsHaveMore, setLogsHaveMore] = useState(false);
  const jobsRequest = useRef(null);
  const logsRequest = useRef(null);

  const loadJobs = useCallback(async () => {
    jobsRequest.current?.abort();
    const controller = new AbortController();
    jobsRequest.current = controller;
    setJobsLoading(true);
    setJobsError(null);
    try {
      const response = await getBatchJobs(item.batch_id, 500, {
        signal: controller.signal,
      });
      if (jobsRequest.current === controller) setJobs(response.data);
    } catch (error) {
      if (!axios.isCancel(error) && jobsRequest.current === controller) {
        setJobsError(requestError(error));
      }
    } finally {
      if (jobsRequest.current === controller) setJobsLoading(false);
    }
  }, [item.batch_id]);

  const loadLogs = useCallback(
    async (offset, append) => {
      logsRequest.current?.abort();
      const controller = new AbortController();
      logsRequest.current = controller;
      setLogsLoading(true);
      setLogsError(null);
      try {
        const response = await getBatchLogs(
          item.batch_id,
          { offset, limit: LOG_PAGE_SIZE },
          { signal: controller.signal },
        );
        if (logsRequest.current === controller) {
          setLogs((current) => (append ? [...current, ...response.data] : response.data));
          setLogsNextOffset(offset + response.data.length);
          setLogsHaveMore(response.data.length === LOG_PAGE_SIZE);
          setLogsLoaded(true);
        }
      } catch (error) {
        if (!axios.isCancel(error) && logsRequest.current === controller) {
          setLogsError(requestError(error));
        }
      } finally {
        if (logsRequest.current === controller) setLogsLoading(false);
      }
    },
    [item.batch_id],
  );

  useEffect(() => {
    loadJobs();
    return () => jobsRequest.current?.abort();
  }, [loadJobs]);

  useEffect(
    () => () => {
      logsRequest.current?.abort();
    },
    [],
  );

  function openLogs() {
    setActiveTab("logs");
    if (!logsLoaded && !logsLoading) loadLogs(0, false);
  }

  const source = item.source_asset;
  const target = item.target_asset;

  return (
    <section className="mt-5 rounded-xl border border-zinc-200 bg-white">
      <div className="flex flex-col gap-3 border-b border-zinc-200 p-4 sm:flex-row sm:items-start sm:justify-between sm:p-5">
        <div className="min-w-0">
          <p className="text-xs font-600 uppercase tracking-wide text-zinc-400">
            Selected batch
          </p>
          <h3 className="mt-1 break-words text-base font-700 text-ink">{item.batch_key}</h3>
          <p className="mt-1 break-all text-xs text-zinc-500">{item.batch_id}</p>
          <p className="mt-2 text-sm text-zinc-600">
            {source?.asset_id ? (
              <Link
                to={`/assets/${source.asset_id}`}
                className="text-ink underline decoration-zinc-300 underline-offset-4 hover:decoration-[#8D79B8]"
              >
                {source.qualified_name}
              </Link>
            ) : (
              source?.qualified_name ?? "Source asset unavailable"
            )}
            <span className="mx-2 text-zinc-300" aria-hidden="true">→</span>
            {target?.asset_id ? (
              <Link
                to={`/assets/${target.asset_id}`}
                className="text-ink underline decoration-zinc-300 underline-offset-4 hover:decoration-[#8D79B8]"
              >
                {target.qualified_name}
              </Link>
            ) : (
              target?.qualified_name ?? "Target asset unavailable"
            )}
          </p>
          <Link
            to={`/incidents?search=${item.batch_id}`}
            className="mt-2 inline-block text-xs font-600 text-[#65558A] underline decoration-[#C7B6E5] underline-offset-4 hover:text-ink"
          >
            View related incidents
          </Link>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close batch details"
          className="inline-flex h-9 w-9 shrink-0 items-center justify-center self-end rounded-lg border border-zinc-200 text-zinc-500 hover:bg-zinc-50 hover:text-ink sm:self-start"
        >
          <X size={16} />
        </button>
      </div>

      <div className="p-4 sm:p-5">
        <div className="mb-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
          <Metric label="Batch status" value={item.status} />
          <Metric
            label="Expected / received"
            value={`${formatNumber(item.expected_record_count)} / ${formatNumber(item.received_record_count)}`}
          />
          <Metric label="Missing records" value={formatNumber(item.missing_record_count)} />
          <Metric label="Created" value={formatDate(item.created_at)} />
        </div>

        <div className="mb-4 flex flex-wrap gap-1 border-b border-zinc-200 pb-2" role="tablist" aria-label="Batch monitoring details">
          <DetailTab
            id="attempts"
            selected={activeTab === "attempts"}
            onClick={() => setActiveTab("attempts")}
          >
            Ingestion attempts
          </DetailTab>
          <DetailTab
            id="evaluations"
            selected={activeTab === "evaluations"}
            onClick={() => setActiveTab("evaluations")}
          >
            Reconciliation and quality
          </DetailTab>
          <DetailTab id="logs" selected={activeTab === "logs"} onClick={openLogs}>
            Ingestion logs
          </DetailTab>
        </div>

        {activeTab === "attempts" && (
          <div id="attempts-panel" role="tabpanel" aria-labelledby="attempts-tab">
            {jobsLoading ? (
              <LoadingState label="Loading ingestion attempts" />
            ) : jobsError ? (
              <>
                <ErrorState title="Job history unavailable" description={jobsError} />
                <button
                  type="button"
                  onClick={loadJobs}
                  className="mt-2 text-sm font-600 text-zinc-700 underline underline-offset-4"
                >
                  Retry job history
                </button>
              </>
            ) : jobs?.length ? (
              <div className="space-y-3">
                {jobs.map((job) => (
                  <article
                    key={job.ingestion_job_id}
                    className="rounded-lg border border-zinc-200 p-3 sm:p-4"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <h4 className="text-sm font-600 text-ink">
                          Attempt {job.attempt_no}
                        </h4>
                        <p className="mt-1 break-all text-xs text-zinc-500">
                          {job.ingestion_job_id}
                        </p>
                      </div>
                      <StatusBadge tone={statusTone(job.status)}>{job.status}</StatusBadge>
                    </div>
                    <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                      <Metric label="Queued" value={formatDate(job.queued_at)} />
                      <Metric label="Started" value={formatDate(job.started_at)} />
                      <Metric label="Completed" value={formatDate(job.completed_at)} />
                      <Metric
                        label="Read / written"
                        value={`${formatNumber(job.records_read_count)} / ${formatNumber(job.records_written_count)}`}
                      />
                    </div>
                    {job.failure_code || job.failure_summary ? (
                      <div className="mt-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">
                        {job.failure_code && (
                          <p className="font-600">{job.failure_code}</p>
                        )}
                        {job.failure_summary && <p className="mt-1">{job.failure_summary}</p>}
                      </div>
                    ) : null}
                  </article>
                ))}
              </div>
            ) : (
              <EmptyState
                title="No ingestion attempts"
                description="This batch has no stored ingestion job records."
              />
            )}
          </div>
        )}

        {activeTab === "evaluations" && (
          <div id="evaluations-panel" role="tabpanel" aria-labelledby="evaluations-tab">
            <EvaluationPanel item={item} />
          </div>
        )}

        {activeTab === "logs" && (
          <div id="logs-panel" role="tabpanel" aria-labelledby="logs-tab">
            {logsLoading && logs.length === 0 ? (
              <LoadingState label="Loading ingestion logs" />
            ) : logsError && logs.length === 0 ? (
              <>
                <ErrorState title="Ingestion logs unavailable" description={logsError} />
                <button
                  type="button"
                  onClick={() => loadLogs(0, false)}
                  className="mt-2 text-sm font-600 text-zinc-700 underline underline-offset-4"
                >
                  Retry logs
                </button>
              </>
            ) : logs.length === 0 ? (
              <EmptyState
                title="No ingestion logs"
                description="No log events have been stored for this batch."
              />
            ) : (
              <>
                <ol className="space-y-2">
                  {logs.map((log) => (
                    <li
                      key={log.job_log_id}
                      className="rounded-lg border border-zinc-200 px-3 py-3"
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusBadge
                          tone={log.severity === "error" ? "failed" : log.severity === "warning" ? "warning" : "neutral"}
                        >
                          {log.severity}
                        </StatusBadge>
                        <span className="text-xs font-600 text-zinc-600">{log.event_code}</span>
                        <time className="ml-auto text-xs text-zinc-400">
                          {formatDate(log.occurred_at)}
                        </time>
                      </div>
                      <p className="mt-2 break-words text-sm text-ink">{log.message}</p>
                      <p className="mt-1 text-xs text-zinc-500">
                        Attempt {log.attempt_no} · {log.job_status}
                      </p>
                      {log.context && (
                        <details className="mt-2">
                          <summary className="cursor-pointer text-xs font-600 text-zinc-600 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-lavender">
                            Context
                          </summary>
                          <pre className="mt-2 max-h-56 overflow-auto rounded-lg bg-zinc-50 p-3 text-xs text-zinc-600">
                            {JSON.stringify(log.context, null, 2)}
                          </pre>
                        </details>
                      )}
                    </li>
                  ))}
                </ol>
                {logsError && (
                  <div className="mt-3">
                    <ErrorState title="More logs could not be loaded" description={logsError} />
                    <button
                      type="button"
                      onClick={() => loadLogs(logsNextOffset, true)}
                      className="mt-2 text-sm font-600 text-zinc-700 underline underline-offset-4"
                    >
                      Retry
                    </button>
                  </div>
                )}
                {logsHaveMore && !logsError && (
                  <button
                    type="button"
                    onClick={() => loadLogs(logsNextOffset, true)}
                    disabled={logsLoading}
                    className="mt-3 rounded-lg border border-zinc-200 px-3 py-2 text-sm font-600 text-ink hover:bg-zinc-50 disabled:opacity-60"
                  >
                    {logsLoading ? "Loading logs…" : "Load more logs"}
                  </button>
                )}
              </>
            )}
          </div>
        )}
      </div>
    </section>
  );
}

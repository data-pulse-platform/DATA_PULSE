import { useEffect, useRef, useState } from "react";
import axios from "axios";
import { ChevronDown, ChevronUp } from "lucide-react";
import ErrorState from "../../components/common/ErrorState";
import StatusBadge from "../../components/common/StatusBadge";
import {
  getHypothesisReviews,
  submitHypothesisReview,
} from "../../services/incidents";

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

function apiError(error) {
  const detail = error.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (error.response) return `The API returned HTTP ${error.response.status}.`;
  if (error.request) return "The backend could not be reached.";
  return "An unexpected error occurred.";
}

export default function HypothesisReviewPanel({ analysisId, finding }) {
  const [expanded, setExpanded] = useState(false);
  const [reviewerId, setReviewerId] = useState("");
  const [action, setAction] = useState("accepted");
  const [note, setNote] = useState("");
  const [history, setHistory] = useState(null);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState(null);
  const [successMessage, setSuccessMessage] = useState("");
  const historyRequest = useRef(null);
  const latestReview = history?.length
    ? history[history.length - 1]
    : finding.latest_review;

  useEffect(
    () => () => historyRequest.current?.abort(),
    [],
  );

  async function loadHistory() {
    historyRequest.current?.abort();
    const controller = new AbortController();
    historyRequest.current = controller;
    setHistoryLoading(true);
    setHistoryError(null);
    try {
      const response = await getHypothesisReviews(
        analysisId,
        finding.hypothesis_id,
        { limit: 100, offset: 0 },
        { signal: controller.signal },
      );
      if (historyRequest.current === controller) setHistory(response.data);
    } catch (error) {
      if (!axios.isCancel(error) && historyRequest.current === controller) {
        setHistoryError(apiError(error));
      }
    } finally {
      if (historyRequest.current === controller) setHistoryLoading(false);
    }
  }

  async function toggleHistory() {
    const nextExpanded = !expanded;
    setExpanded(nextExpanded);
    if (nextExpanded && history === null && !historyLoading) await loadHistory();
  }

  async function submitReview(event) {
    event.preventDefault();
    setSubmitError(null);
    setSuccessMessage("");
    if (!reviewerId.trim()) {
      setSubmitError("Enter the reviewer’s existing user ID.");
      return;
    }
    if (action === "rejected" && !note.trim()) {
      setSubmitError("A note is required when rejecting a hypothesis.");
      return;
    }

    setSubmitting(true);
    try {
      await submitHypothesisReview(analysisId, finding.hypothesis_id, {
        reviewer_user_id: reviewerId.trim(),
        action,
        note: note.trim() || null,
      });
      setNote("");
      setSuccessMessage("Review decision recorded.");
      await loadHistory();
    } catch (error) {
      if (!axios.isCancel(error)) setSubmitError(apiError(error));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="mt-4 rounded-lg border border-zinc-200 bg-zinc-50/70 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h5 className="text-sm font-600 text-ink">Human review</h5>
          <p className="mt-1 text-xs leading-5 text-zinc-500">
            RCA hypothesis review is separate from governance decisions. Reviewer ID is client-supplied and is not authenticated.
          </p>
        </div>
        <button
          type="button"
          onClick={toggleHistory}
          aria-expanded={expanded}
          className="inline-flex h-9 items-center gap-1 rounded-lg border border-zinc-200 bg-white px-3 text-xs font-600 text-zinc-700 hover:bg-zinc-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#8D79B8]"
        >
          {expanded ? "Hide review history" : "Review history"}
          {expanded ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
        </button>
      </div>

      {latestReview && (
        <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-zinc-600">
          <span>Latest decision</span>
          <StatusBadge tone={latestReview.action === "accepted" ? "passed" : "warning"}>
            {latestReview.action}
          </StatusBadge>
          <span>{formatDate(latestReview.created_at)}</span>
        </div>
      )}

      {expanded && (
        <div className="mt-4 space-y-4 border-t border-zinc-200 pt-4">
          {historyLoading ? (
            <p className="text-sm text-zinc-500">Loading review history…</p>
          ) : historyError ? (
            <div>
              <ErrorState title="Review history unavailable" description={historyError} />
              <button
                type="button"
                onClick={loadHistory}
                className="mt-2 text-sm font-600 text-zinc-700 underline decoration-zinc-300 underline-offset-4"
              >
                Retry history
              </button>
            </div>
          ) : history?.length ? (
            <ol className="space-y-2">
              {history.map((review) => (
                <li
                  key={review.review_decision_id}
                  className="rounded-lg border border-zinc-200 bg-white px-3 py-2.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <StatusBadge tone={review.action === "accepted" ? "passed" : "warning"}>
                        {review.action}
                      </StatusBadge>
                      <span className="text-xs text-zinc-500">
                        Review {review.sequence_no}
                      </span>
                    </div>
                    <time className="text-xs text-zinc-400" dateTime={review.created_at}>
                      {formatDate(review.created_at)}
                    </time>
                  </div>
                  <p className="mt-2 break-all text-xs text-zinc-600">
                    Reviewer ID: {review.actor_user_id}
                  </p>
                  <p className="mt-1 whitespace-pre-wrap text-sm text-zinc-600">
                    {review.note || "No review note recorded."}
                  </p>
                </li>
              ))}
            </ol>
          ) : (
            <p className="text-sm text-zinc-500">No review decisions have been recorded.</p>
          )}

          <form onSubmit={submitReview} className="grid gap-3 border-t border-zinc-200 pt-4">
            <label className="block">
              <span className="mb-1.5 block text-xs font-600 text-zinc-600">
                Reviewer user ID
              </span>
              <input
                type="text"
                value={reviewerId}
                onChange={(event) => setReviewerId(event.target.value)}
                maxLength={36}
                required
                placeholder="Existing active AppUser UUID"
                className="h-10 w-full rounded-lg border border-zinc-200 bg-white px-3 text-sm text-ink outline-none focus:border-[#9B89C1] focus:ring-2 focus:ring-[#C7B6E5]/40"
              />
            </label>
            <label className="block">
              <span className="mb-1.5 block text-xs font-600 text-zinc-600">
                Decision
              </span>
              <select
                value={action}
                onChange={(event) => setAction(event.target.value)}
                className="h-10 w-full rounded-lg border border-zinc-200 bg-white px-3 text-sm text-ink outline-none focus:border-[#9B89C1] focus:ring-2 focus:ring-[#C7B6E5]/40"
              >
                <option value="accepted">Accept hypothesis</option>
                <option value="rejected">Reject hypothesis</option>
              </select>
            </label>
            <label className="block">
              <span className="mb-1.5 block text-xs font-600 text-zinc-600">
                Review note {action === "rejected" ? "(required)" : "(optional)"}
              </span>
              <textarea
                value={note}
                onChange={(event) => setNote(event.target.value)}
                maxLength={4000}
                rows={3}
                required={action === "rejected"}
                className="w-full resize-y rounded-lg border border-zinc-200 bg-white px-3 py-2 text-sm text-ink outline-none focus:border-[#9B89C1] focus:ring-2 focus:ring-[#C7B6E5]/40"
              />
            </label>
            {submitError && (
              <p className="text-sm text-red-700" role="alert">{submitError}</p>
            )}
            {successMessage && (
              <p className="text-sm text-emerald-700" role="status">{successMessage}</p>
            )}
            <div>
              <button
                type="submit"
                disabled={submitting}
                className="h-10 rounded-lg bg-[#191820] px-4 text-sm font-600 text-white hover:bg-zinc-700 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {submitting ? "Submitting review…" : "Record review"}
              </button>
            </div>
          </form>
        </div>
      )}
    </section>
  );
}

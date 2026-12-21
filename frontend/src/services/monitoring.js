import api from "./api";

export function getMonitoring(params, config = {}) {
  return api.get("/monitoring", { ...config, params });
}

export function getBatchJobs(batchId, limit = 500, config = {}) {
  return api.get("/ingestion-jobs", {
    ...config,
    params: { batch_id: batchId, limit },
  });
}

export function getBatchLogs(batchId, params, config = {}) {
  return api.get(`/batches/${batchId}/logs`, { ...config, params });
}

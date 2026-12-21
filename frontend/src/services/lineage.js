import api from "./api";

export function getLineage(params, config = {}) {
  return api.get("/lineage", { ...config, params });
}

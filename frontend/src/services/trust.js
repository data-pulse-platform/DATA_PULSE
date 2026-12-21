import api from "./api";

export function getTrustSummary(config = {}) {
  return api.get("/trust/summary", config);
}

export function getTrustAssets(params, config = {}) {
  return api.get("/trust/assets", { ...config, params });
}

export function getTrustAssetDetail(assetId, config = {}) {
  return api.get(`/trust/assets/${assetId}`, config);
}

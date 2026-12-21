import api from "./api";

export function getAssets(params, config = {}) {
  return api.get("/assets", { ...config, params });
}

export function getAssetDetail(assetId, params, config = {}) {
  return api.get(`/assets/${assetId}`, { ...config, params });
}

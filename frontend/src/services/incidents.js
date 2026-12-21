import api from "./api";

export function getIncidents(params, config = {}) {
  return api.get("/incidents", { ...config, params });
}

export function getIncidentDetail(incidentId, config = {}) {
  return api.get(`/incidents/${incidentId}`, config);
}

export function getIncidentEvidence(incidentId, params, config = {}) {
  return api.get(`/incidents/${incidentId}/evidence`, { ...config, params });
}

export function getIncidentAnalyses(incidentId, params, config = {}) {
  return api.get(`/incidents/${incidentId}/rca/analyses`, { ...config, params });
}

export function getRcaAnalysis(analysisId, config = {}) {
  return api.get(`/rca/analyses/${analysisId}`, config);
}

export function getRcaAnalysisEvidence(analysisId, params, config = {}) {
  return api.get(`/rca/analyses/${analysisId}/evidence`, { ...config, params });
}

export function runIncidentRca(incidentId, config = {}) {
  return api.post(`/incidents/${incidentId}/rca`, null, config);
}

export function getHypothesisReviews(analysisId, hypothesisId, params, config = {}) {
  return api.get(
    `/rca/analyses/${analysisId}/hypotheses/${hypothesisId}/reviews`,
    { ...config, params },
  );
}

export function submitHypothesisReview(analysisId, hypothesisId, payload, config = {}) {
  return api.post(
    `/rca/analyses/${analysisId}/hypotheses/${hypothesisId}/reviews`,
    payload,
    config,
  );
}

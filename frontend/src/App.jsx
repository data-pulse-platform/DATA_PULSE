import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import AppLayout from "./components/layout/AppLayout";
import OverviewPage from "./pages/Overview/OverviewPage";
import DataAssetsPage from "./pages/DataAssets/DataAssetsPage";
import AssetDetailPage from "./pages/DataAssets/AssetDetailPage";
import LineagePage from "./pages/Lineage/LineagePage";
import MonitoringPage from "./pages/Monitoring/MonitoringPage";
import IncidentsPage from "./pages/Incidents/IncidentsPage";
import IncidentDetailPage from "./pages/Incidents/IncidentDetailPage";
import TrustCenterPage from "./pages/TrustCenter/TrustCenterPage";
import TrustAssetDetailPage from "./pages/TrustCenter/TrustAssetDetailPage";
import GovernancePage from "./pages/Governance/GovernancePage";

const titles = {
  "/overview": ["Overview", "Platform overview"],
  "/assets": ["Data Assets", "Asset inventory"],
  "/lineage": ["Data Lineage", "Data lineage"],
  "/monitoring": ["Monitoring", "Data monitoring"],
  "/incidents": ["Incidents", "Incident operations"],
  "/trust": ["Trust Center", "Trust and reliability"],
  "/governance": ["Governance", "Data governance"],
};

export default function App() {
  const location = useLocation();
  const isAssetDetail = /^\/assets\/[^/]+$/.test(location.pathname);
  const isIncidentDetail = /^\/incidents\/[^/]+$/.test(location.pathname);
  const isTrustAssetDetail = /^\/trust\/assets\/[^/]+$/.test(location.pathname);
  const [title, breadcrumb] = isAssetDetail
    ? ["Asset details", "Data Assets"]
    : isIncidentDetail
      ? ["Incident investigation", "Incidents"]
      : isTrustAssetDetail
        ? ["Trust assessment", "Trust Center"]
        : titles[location.pathname] ?? ["Overview", "Platform overview"];

  return (
    <Routes>
      <Route element={<AppLayout title={title} breadcrumb={breadcrumb} />}>
        <Route path="/" element={<Navigate to="/overview" replace />} />
        <Route path="/overview" element={<OverviewPage />} />
        <Route path="/assets" element={<DataAssetsPage />} />
        <Route path="/assets/:assetId" element={<AssetDetailPage />} />
        <Route path="/lineage" element={<LineagePage />} />
        <Route path="/monitoring" element={<MonitoringPage />} />
        <Route path="/incidents" element={<IncidentsPage />} />
        <Route path="/incidents/:incidentId" element={<IncidentDetailPage />} />
        <Route path="/trust" element={<TrustCenterPage />} />
        <Route path="/trust/assets/:assetId" element={<TrustAssetDetailPage />} />
        <Route path="/governance" element={<GovernancePage />} />
        <Route path="*" element={<Navigate to="/overview" replace />} />
      </Route>
    </Routes>
  );
}

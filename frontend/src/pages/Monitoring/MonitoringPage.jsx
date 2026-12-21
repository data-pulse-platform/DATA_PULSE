import PageHeader from "../../components/common/PageHeader";
import EmptyState from "../../components/common/EmptyState";

export default function MonitoringPage() {
  return (
    <>
      <PageHeader
        title="Monitoring"
        description="Review ingestion, reconciliation, freshness, and quality checks."
      />
      <EmptyState
        title="No monitoring runs"
        description="Batch validations and monitoring history will appear here."
      />
    </>
  );
}

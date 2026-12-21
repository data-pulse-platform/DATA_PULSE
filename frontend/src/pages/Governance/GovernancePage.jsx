import PageHeader from "../../components/common/PageHeader";
import EmptyState from "../../components/common/EmptyState";

export default function GovernancePage() {
  return (
    <>
      <PageHeader
        title="Governance"
        description="Review governance decisions and operational approvals."
      />
      <EmptyState
        title="No governance records"
        description="Governance reviews and decisions will appear here after backend integration."
      />
    </>
  );
}

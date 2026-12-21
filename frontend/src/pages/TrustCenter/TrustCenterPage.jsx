import PageHeader from "../../components/common/PageHeader";
import EmptyState from "../../components/common/EmptyState";

export default function TrustCenterPage() {
  return (
    <>
      <PageHeader
        title="Trust Center"
        description="Understand data trust scores and reliability components."
      />
      <EmptyState
        title="Trust scores unavailable"
        description="Trust scoring components will appear here after backend integration."
      />
    </>
  );
}

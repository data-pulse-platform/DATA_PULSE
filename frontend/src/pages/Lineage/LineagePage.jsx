import PageHeader from "../../components/common/PageHeader";
import EmptyState from "../../components/common/EmptyState";

export default function LineagePage() {
  return (
    <>
      <PageHeader
        title="Lineage"
        description="Explore relationships between data sources and downstream assets."
      />
      <EmptyState
        title="Lineage map unavailable"
        description="Lineage relationships will appear here after backend integration."
      />
    </>
  );
}

import PageHeader from "../../components/common/PageHeader";
import StatusBadge from "../../components/common/StatusBadge";
import DataTable from "../../components/common/DataTable";

export default function DataAssetsPage() {
  return (
    <>
      <PageHeader
        title="Data Assets"
        description="Inventory and ownership of registered data assets."
        action={<StatusBadge tone="placeholder">Placeholder</StatusBadge>}
      />
      <DataTable
        columns={[
          { key: "name", label: "Asset" },
          { key: "source", label: "Source" },
          { key: "owner", label: "Owner" },
          { key: "status", label: "Status" },
        ]}
        rows={[]}
        emptyTitle="No data assets"
        emptyDescription="Registered assets will appear here after backend integration."
      />
    </>
  );
}

import PageHeader from "../../components/common/PageHeader";
import DataTable from "../../components/common/DataTable";

export default function IncidentsPage() {
  return (
    <>
      <PageHeader
        title="Incidents"
        description="Investigate data reliability incidents and root-cause findings."
      />
      <DataTable
        columns={[
          { key: "incident", label: "Incident" },
          { key: "severity", label: "Severity" },
          { key: "status", label: "Status" },
          { key: "detected", label: "Detected" },
        ]}
        rows={[]}
        emptyTitle="No incidents"
        emptyDescription="Incident and evidence records will appear here after backend integration."
      />
    </>
  );
}

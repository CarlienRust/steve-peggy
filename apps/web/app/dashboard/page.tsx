import { DashboardPage } from "@/components/DashboardPage";
import { PrefetchBoundary } from "@/components/PrefetchBoundary";

export default function DashboardRoute() {
  return (
    <PrefetchBoundary extra="dashboard">
      <DashboardPage />
    </PrefetchBoundary>
  );
}

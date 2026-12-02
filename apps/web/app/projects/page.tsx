import { ProjectHubPage } from "@/components/ProjectHubPage";
import { PrefetchBoundary } from "@/components/PrefetchBoundary";

export default function ProjectHubRoute() {
  return (
    <PrefetchBoundary>
      <ProjectHubPage />
    </PrefetchBoundary>
  );
}

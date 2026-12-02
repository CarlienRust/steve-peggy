import { ProjectAdminFeature } from "@/features/project-admin/ProjectAdminFeature";
import { PrefetchBoundary } from "@/components/PrefetchBoundary";

export default function ProjectAdminPage() {
  return (
    <PrefetchBoundary extra="project-admin">
      <ProjectAdminFeature />
    </PrefetchBoundary>
  );
}

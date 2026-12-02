import { AnalysisToolFeature } from "@/features/analysis-tool/AnalysisToolFeature";
import { PrefetchBoundary } from "@/components/PrefetchBoundary";

export default function AnalysisToolPage() {
  return (
    <PrefetchBoundary>
      <AnalysisToolFeature />
    </PrefetchBoundary>
  );
}

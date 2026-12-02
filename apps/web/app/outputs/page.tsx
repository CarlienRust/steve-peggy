import { OutputsFeature } from "@/features/outputs/OutputsFeature";
import { PrefetchBoundary } from "@/components/PrefetchBoundary";

export default function OutputsRoute() {
  return (
    <PrefetchBoundary>
      <OutputsFeature />
    </PrefetchBoundary>
  );
}

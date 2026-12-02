import { LabBookFeature } from "@/features/lab-book/LabBookFeature";
import { PrefetchBoundary } from "@/components/PrefetchBoundary";

export default function LabBookPage() {
  return (
    <PrefetchBoundary extra="lab-book">
      <LabBookFeature />
    </PrefetchBoundary>
  );
}

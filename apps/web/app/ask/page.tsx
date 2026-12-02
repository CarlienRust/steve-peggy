import { HomeAskPeggyFeature } from "@/features/chat/HomeAskPeggyFeature";
import { PrefetchBoundary } from "@/components/PrefetchBoundary";

export default function HomeAskPage() {
  return (
    <PrefetchBoundary>
      <HomeAskPeggyFeature />
    </PrefetchBoundary>
  );
}

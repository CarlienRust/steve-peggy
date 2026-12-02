import { HomePage } from "@/components/HomePage";
import { PrefetchBoundary } from "@/components/PrefetchBoundary";

export default function HomeRoute() {
  return (
    <PrefetchBoundary>
      <HomePage />
    </PrefetchBoundary>
  );
}

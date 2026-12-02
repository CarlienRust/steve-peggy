import { PrefetchBoundary } from "@/components/PrefetchBoundary";

export default function ResultsLayout({ children }: { children: React.ReactNode }) {
  return <PrefetchBoundary>{children}</PrefetchBoundary>;
}

import { PrefetchBoundary } from "@/components/PrefetchBoundary";

export default function StudyDesignLayout({ children }: { children: React.ReactNode }) {
  return <PrefetchBoundary>{children}</PrefetchBoundary>;
}

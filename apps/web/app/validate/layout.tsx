import { PrefetchBoundary } from "@/components/PrefetchBoundary";

export default function ValidateLayout({ children }: { children: React.ReactNode }) {
  return <PrefetchBoundary>{children}</PrefetchBoundary>;
}

import { PropsWithChildren } from "react";
import { PrefetchBoundary } from "@/components/PrefetchBoundary";
import { SetupStateProvider } from "@/components/setup/SetupState";

export default function SetupLayout({ children }: PropsWithChildren) {
  return (
    <PrefetchBoundary>
      <SetupStateProvider>{children}</SetupStateProvider>
    </PrefetchBoundary>
  );
}

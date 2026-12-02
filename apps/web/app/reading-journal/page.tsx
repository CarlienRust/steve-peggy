import { ReadingJournalFeature } from "@/features/reading-journal/ReadingJournalFeature";
import { PrefetchBoundary } from "@/components/PrefetchBoundary";

export default function ReadingJournalPage() {
  return (
    <PrefetchBoundary extra="reading-journal">
      <ReadingJournalFeature />
    </PrefetchBoundary>
  );
}

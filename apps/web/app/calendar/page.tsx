import { CalendarFeature } from "@/features/calendar/CalendarFeature";
import { PrefetchBoundary } from "@/components/PrefetchBoundary";

export default function CalendarPage() {
  return (
    <PrefetchBoundary extra="calendar">
      <CalendarFeature />
    </PrefetchBoundary>
  );
}

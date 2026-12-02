import { ChatFeature } from "@/features/chat/ChatFeature";
import { PrefetchBoundary } from "@/components/PrefetchBoundary";

export default function ChatPage() {
  return (
    <PrefetchBoundary>
      <ChatFeature />
    </PrefetchBoundary>
  );
}

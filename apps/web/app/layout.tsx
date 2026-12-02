import { Inter, JetBrains_Mono } from "next/font/google";
import { ConditionalShell } from "@/components/ConditionalShell";
import { getActiveWorkspaceIdFromCookie, getServerUserId } from "@/lib/serverApi";
import { Providers } from "./providers";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });
const jetbrains = JetBrains_Mono({ subsets: ["latin"], variable: "--font-jetbrains" });

export const metadata = {
  title: "Peggy — Research Assistant",
  description: "Evidence-grounded literature review and gap analysis",
  icons: { icon: "/icon.svg" },
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const [initialWorkspaceId, initialUserId] = await Promise.all([
    getActiveWorkspaceIdFromCookie(),
    getServerUserId(),
  ]);
  return (
    <html lang="en" className={`${inter.variable} ${jetbrains.variable}`}>
      <body>
        <Providers initialUserId={initialUserId}>
          <ConditionalShell initialWorkspaceId={initialWorkspaceId}>{children}</ConditionalShell>
        </Providers>
      </body>
    </html>
  );
}

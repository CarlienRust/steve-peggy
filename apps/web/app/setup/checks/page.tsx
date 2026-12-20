import { redirect } from "next/navigation";

export default function SetupChecksRedirectPage() {
  redirect("/settings?tab=setup");
}
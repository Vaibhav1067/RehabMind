import { redirect } from "next/navigation";

import { ROLE_HOME } from "@/lib/api/schemas";
import { getCurrentUser } from "@/lib/api/server";

export default async function Home() {
  const me = await getCurrentUser();
  // Signed out: the patient's area sends them on, into the demo or to sign in.
  redirect(ROLE_HOME[me?.role ?? "patient"]);
}

import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { BrandMark } from "@/components/BrandMark";
import { ROLE_HOME } from "@/lib/api/schemas";
import { isDemoOpen } from "@/lib/api/server";

import { OpenDemo } from "./OpenDemo";

export const metadata: Metadata = { title: "Opening the demo" };

/** The open demo's way in: prepares the visitor's own copy, then shows the app. */
export default async function StartPage({ searchParams }: PageProps<"/start">) {
  if (!(await isDemoOpen())) redirect("/login");
  const { to } = await searchParams;
  return (
    <main
      id="main"
      className="flex min-h-dvh flex-col items-center justify-center gap-6 px-6 text-center"
    >
      <BrandMark large />
      <OpenDemo to={ROLE_HOME[to === "clinician" ? "clinician" : "patient"]} />
    </main>
  );
}

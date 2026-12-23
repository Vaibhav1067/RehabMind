import Link from "next/link";

import { cn } from "@/lib/utils";

export type DemoView = "patient" | "clinician";

const VIEWS: { view: DemoView; href: string; label: string }[] = [
  { view: "patient", href: "/patient", label: "Patient" },
  { view: "clinician", href: "/clinician", label: "Clinician" },
];

/** Open demo: both sides of the same patient's practice, one tap apart. */
export function DemoTabs({ view }: { view: DemoView }) {
  return (
    <nav aria-label="Choose a side of the app">
      <ul className="flex overflow-hidden rounded-control border-2 border-accent bg-surface">
        {VIEWS.map((v) => (
          <li key={v.view}>
            <Link
              href={v.href}
              aria-current={v.view === view ? "true" : undefined}
              className={cn(
                // The box clips an outer focus ring, so it is drawn inside.
                "inline-flex min-h-target items-center px-3 font-bold transition-colors focus-visible:-outline-offset-4 sm:px-6",
                v.view === view
                  ? "bg-accent text-white focus-visible:outline-white"
                  : "text-accent hover:bg-accent-soft",
              )}
            >
              {v.label}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

// `more` is left out on phones, where the patient's one-screen pages need the height.
const NOTES: Record<DemoView, { who: string; more: string }> = {
  patient: {
    who: "You are Alex, practising at home.",
    more: "Your answers show up under Clinician.",
  },
  clinician: {
    who: "You are Alex’s clinician.",
    more: "The plan you set decides what Alex practises.",
  },
};

/** What the visitor is looking at, and that none of it is real. */
export function DemoNote({ view, width }: { view: DemoView; width: string }) {
  return (
    <div className="border-t border-line bg-surface">
      <p
        className={`mx-auto ${width} px-4 py-1.5 text-sm leading-snug text-ink-muted sm:px-6`}
      >
        <span className="font-bold text-ink">
          {NOTES[view].who}{" "}
          <span className="max-sm:hidden">{NOTES[view].more}</span>
        </span>{" "}
        Made-up data: please don&rsquo;t enter real health details.
      </p>
    </div>
  );
}

"use client";

import { LoaderCircle } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { ApiError, apiFetch } from "@/lib/api/client";
import { MeSchema } from "@/lib/api/schemas";

export function OpenDemo({ to }: { to: string }) {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const started = useRef(false);

  const open = useCallback(async () => {
    try {
      await apiFetch("/demo", { method: "POST" }, MeSchema);
      router.replace(to);
      router.refresh();
    } catch (e) {
      setError(
        e instanceof ApiError
          ? e.message
          : "Something went wrong. Please try again.",
      );
    }
  }, [router, to]);

  useEffect(() => {
    if (started.current) return; // once per visit, also in React's development double run
    started.current = true;
    void open();
  }, [open]);

  if (error) {
    return (
      <div className="flex max-w-md flex-col items-center gap-4">
        <h1 className="text-2xl font-bold">The demo didn&rsquo;t open</h1>
        <Alert tone="error">{error}</Alert>
        <Button
          size="lg"
          onClick={() => {
            setError(null);
            void open();
          }}
        >
          Try again
        </Button>
      </div>
    );
  }
  return (
    <div role="status" className="flex items-center gap-3 text-xl text-ink-muted">
      <LoaderCircle
        aria-hidden="true"
        className="size-6 animate-spin motion-reduce:animate-none"
      />
      <h1 className="text-xl">Opening the demo…</h1>
    </div>
  );
}

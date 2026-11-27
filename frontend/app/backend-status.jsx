"use client";

import { useEffect, useState } from "react";

const labels = {
  checking: "Checking backend connection…",
  connected: "Backend connected",
  unavailable: "Backend unavailable",
};

export default function BackendStatus() {
  const [status, setStatus] = useState("checking");

  useEffect(() => {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 5000);
    let active = true;

    async function checkBackend() {
      try {
        const response = await fetch("/api/health", {
          cache: "no-store",
          signal: controller.signal,
        });

        if (!response.ok) {
          throw new Error("The health endpoint returned an error.");
        }

        const body = await response.json();
        if (active) {
          setStatus(body?.status === "ok" ? "connected" : "unavailable");
        }
      } catch {
        if (active) {
          setStatus("unavailable");
        }
      } finally {
        window.clearTimeout(timeout);
      }
    }

    void checkBackend();

    return () => {
      active = false;
      window.clearTimeout(timeout);
      controller.abort();
    };
  }, []);

  return (
    <p role="status" className="text-sm font-medium text-stone-700">
      {labels[status]}
    </p>
  );
}

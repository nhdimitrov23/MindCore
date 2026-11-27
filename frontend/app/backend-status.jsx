"use client";

import { useEffect, useState } from "react";

export default function BackendStatus({ labels }) {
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
    <p role="status" className={"api-status api-status-" + status}>
      <span aria-hidden="true" />{labels[status]}
    </p>
  );
}

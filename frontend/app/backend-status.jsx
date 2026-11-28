"use client";

import { useEffect, useState } from "react";

const apiOrigin = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

const messages = {
  loading: "Проверяваме връзката…",
  ready: "Връзката с API работи.",
  error: "Връзката с API не е потвърдена.",
};

export default function BackendStatus() {
  const [status, setStatus] = useState("loading");

  useEffect(() => {
    const controller = new AbortController();
    let active = true;

    const timeout = window.setTimeout(() => controller.abort(), 5000);

    async function checkHealth() {
      try {
        const response = await fetch(new URL("/health", apiOrigin), {
          cache: "no-store",
          signal: controller.signal,
        });

        if (!response.ok) {
          throw new Error("Unsuccessful health response");
        }

        const health = await response.json();
        if (active) {
          setStatus(health?.status === "ok" ? "ready" : "error");
        }
      } catch {
        if (active) {
          setStatus("error");
        }
      } finally {
        window.clearTimeout(timeout);
      }
    }

    void checkHealth();

    return () => {
      active = false;
      window.clearTimeout(timeout);
      controller.abort();
    };
  }, []);

  return (
    <section
      aria-labelledby="backend-heading"
      data-register="calm"
      className="mt-10 border-l-4 border-signal px-5 py-5 sm:px-7"
    >
      <h2 id="backend-heading" className="text-base font-semibold">
        Състояние на системата
      </h2>
      <p role="status" className="mt-2 text-lg">
        {messages[status]}
      </p>
    </section>
  );
}

# Architecture

The Next.js frontend uses the App Router, JavaScript, JSX, React, and Tailwind CSS. The Python backend uses FastAPI and Pydantic. Both services remain independently runnable on loopback, with Next.js on port 3000 and Uvicorn on port 8000.

## Reverse Test

1. The browser saves personal rules in local storage. The pasted advertisement and terms stay in the current review session.
2. The browser sends the advertisement, terms, selected rules, and available offer context to `POST /api/reverse-test`. A targeted Next.js rewrite forwards it to FastAPI at `POST /reverse-test`.
3. Pydantic validates input. Python locates supported Bulgarian wording for promotional periods, their end, and recurring euro prices. Apply a rule only where the evidence supports the relevant offer and consequence.
4. Return one result per rule with a status, brief explanation, and exact excerpts tagged as ad or terms. Use `meets`, `conflicts`, and `insufficient_evidence` as the response statuses. The frontend presents the comparison and focuses the supporting excerpt on selection.

A finding describes fit with a personal rule. A disclosed charge can conflict with the user’s boundary. Use the same billing checks for both documented cases and preserve the original excerpts. Processing runs locally with no paid API. CSS perspective, lighting, and layered surfaces provide the cinematic effect.

## Health check

The existing `GET /api/health` rewrite reaches FastAPI at `GET /health`, which returns HTTP 200 with `{"status":"ok"}`. See [the README](../README.md) for local startup.

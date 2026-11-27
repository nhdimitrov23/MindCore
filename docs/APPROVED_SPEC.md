# Approved specification

## Foundation

- Provide separate frontend and backend directories with Windows CMD setup, run, and verification steps.
- Use Next.js, React, JavaScript, JSX, and Tailwind CSS for the frontend. Use FastAPI and Pydantic for the backend.
- Expose `GET /health` on FastAPI. Its successful response is HTTP 200 with `{"status":"ok"}`. The browser reaches it through `/api/health` and shows an unavailable state when the check fails.
- Maintain the project brief, approved specification, architecture, decisions, status, handoff, and idea inbox.
- Confirm lint, production build, and direct and proxied health responses before reviewing and pushing the initial commit to `main`.

## Product scope

Define the core workflow, source requirements, design, and deployment needs once the official challenge is available.

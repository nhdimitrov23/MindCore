# LiberHack

A Next.js frontend and a FastAPI backend with a live connection check. The team records the official challenge and product scope in [the project brief](docs/PROJECT_BRIEF.md) and [the approved specification](docs/APPROVED_SPEC.md).

## Local setup on Windows

Use CMD from the root of your clone. The reference environment is Node.js 24, npm 12, and Python 3.14.

```cmd
py -3.14 -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
npm --prefix frontend ci
```

On initial setup, run `npm --prefix frontend install` to generate `frontend/package-lock.json` if the lockfile has yet to be committed. Commit it with the frontend manifest.

## Run

Keep each process running in a separate CMD window at the repository root.

Backend

```cmd
backend\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Frontend

```cmd
npm --prefix frontend run dev
```

Open [the frontend](http://127.0.0.1:3000). The connection status comes from FastAPI. For a different backend address, set `BACKEND_URL` in the frontend CMD window before launching the frontend or running a production build. The default is `http://127.0.0.1:8000`.

## Verify

Run these commands from the repository root. Run the build before starting the development server, or stop that server first.

```cmd
npm --prefix frontend run lint
npm --prefix frontend run build
backend\.venv\Scripts\python.exe -m pip check
```

With both servers running, use a third CMD window for the smoke checks.

```cmd
curl.exe --fail --show-error --include http://127.0.0.1:8000/health
curl.exe --fail --show-error --include http://127.0.0.1:3000/api/health
```

Both requests should return HTTP 200 and `{"status":"ok"}`. With the frontend open, stop the backend and reload the page. The status should change to **Backend unavailable**. Restart the backend and reload to confirm that **Backend connected** returns.

See [contributor instructions](AGENTS.md), [architecture](docs/ARCHITECTURE.md), and [session handoff](docs/SESSION_HANDOFF.md).

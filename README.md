# Dead Air

Dead Air is a coordination platform for funded, confidential appointments in specialists’ free slots. This foundation displays a live API connection check.

## Windows CMD setup

Run all commands from the repository root. Use Node.js 24.18.0, npm 12.2.3, and Python 3.14.5.

```cmd
npm --prefix frontend ci
py -3.14 -m venv backend\.venv-dead-air
backend\.venv-dead-air\Scripts\python.exe -m pip install -r backend\requirements.txt
```

## Start both servers

Run the backend in one CMD window.

```cmd
backend\.venv-dead-air\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Run the frontend in another CMD window.

```cmd
npm --prefix frontend run dev -- --hostname 127.0.0.1 --port 3000
```

Open [the local frontend](http://127.0.0.1:3000) and look for **Връзката с API работи.** Use the address shown so the browser origin matches the backend CORS settings.

The local defaults work without an environment file. To change the frontend origin, set `FRONTEND_ORIGIN` in the backend’s CMD window before starting Uvicorn. To change the API origin, put `NEXT_PUBLIC_API_URL` in `frontend/.env.local` and restart Next.js. A value prefixed with `NEXT_PUBLIC_` is visible to browsers.

## Verify

```cmd
backend\.venv-dead-air\Scripts\python.exe -m pip check
npm --prefix frontend run build
curl.exe --fail --show-error --include -H "Origin: http://127.0.0.1:3000" http://127.0.0.1:8000/health
```

The health response should be HTTP 200 with `{"status":"ok"}` and an `Access-Control-Allow-Origin` header for the frontend origin. For the browser error check, stop Uvicorn and reload. The page should display **Връзката с API не е потвърдена.** Restart Uvicorn and reload to recheck the connection. The frontend needs network access at build time to fetch the Cyrillic and Latin font files that it serves locally.

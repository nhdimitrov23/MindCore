# Architecture

The frontend and backend are separate local processes. Next.js serves the UI at port 3000. FastAPI serves the API at port 8000 through Uvicorn. Both bind to loopback for local development.

The browser requests `GET /api/health` from Next.js. A rewrite forwards that request to `GET /health` on FastAPI. The backend returns HTTP 200 with `{"status":"ok"}`, defined by its Pydantic response model. The UI treats a failed request, an unexpected response, or a five-second timeout as an unavailable backend. The check runs on page load.

See [Next.js rewrites](https://nextjs.org/docs/app/api-reference/config/next-config-js/rewrites) and [FastAPI response models](https://fastapi.tiangolo.com/tutorial/response-model/).

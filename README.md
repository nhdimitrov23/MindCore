# Fine Print — The People’s Firewall

A consumer tool for comparing subscription advertisements with their terms. Paste English or Bulgarian excerpts, inspect the evidence, and prepare a follow-up. The interface supports English and Bulgarian independently from the source language. See the [project brief](docs/PROJECT_BRIEF.md) and [approved specification](docs/APPROVED_SPEC.md).

## Local setup on Windows

Run these CMD commands from the root of your clone. The reference environment is Node.js 24, npm 12, and Python 3.14.

```cmd
py -3.14 -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
npm --prefix frontend ci
```

## Run

Use two CMD windows at the repository root. Start the backend in one window.

```cmd
backend\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Start the frontend in the other window.

```cmd
npm --prefix frontend run dev
```

Open [Fine Print](http://127.0.0.1:3000). Use **Load a public example** to try either sourced case, or paste the advertisement and terms for your own offer. Open **My terms** to inspect or change the optional personal rules. The default backend URL is `http://127.0.0.1:8000`. Set `BACKEND_URL` before starting or building the frontend if the backend uses a different address.

## Verify

Run these commands before starting the frontend or after stopping it.

```cmd
backend\.venv\Scripts\python.exe -m pip check
backend\.venv\Scripts\python.exe -m unittest backend.test_reverse_test -v
npm --prefix frontend run lint -- --max-warnings=0
npm --prefix frontend run build
```

With both services running, check the health endpoints.

```cmd
curl.exe --fail --show-error --include http://127.0.0.1:8000/health
curl.exe --fail --show-error --include http://127.0.0.1:3000/api/health
```

Both should return HTTP 200 and `{"status":"ok"}`.

For the live check, load **Vivacom · Storytel** and choose **Check the evidence**. The terms add a recurring charge. With the default rule enabled, it conflicts with the rule. Then load **A1 · Ucha.se** and check again. That case meets the default rule. Select a quoted excerpt to highlight it in the input. Use **Prepare an editable request** to check the follow-up and its quotations.

Switch between **EN** and **BG** with a result on screen. The inputs and evidence should stay in place. On reload, the language and rules should persist. The automated Python suite covers English and mixed-language inputs, mismatched scope, and explicit price contradictions.

See the [architecture](docs/ARCHITECTURE.md), [team handoff](docs/SESSION_HANDOFF.md), and [MIT license](LICENSE). The source excerpts are attributed separately in the [project brief](docs/PROJECT_BRIEF.md) and in the app.

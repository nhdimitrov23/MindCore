# Architecture

The Next.js App Router frontend uses JavaScript, JSX, React, and Tailwind CSS. FastAPI and Pydantic provide the Python backend. Both services run on loopback for local use. Next.js uses port 3000 and Uvicorn uses port 8000.

## Review workflow

1. The browser stores personal rules and the selected interface language locally. Pasted text, calculated results, and any edited request stay in the current review session.
2. The browser sends the ad, terms, optional selected rules, and available offer context to `POST /api/reverse-test`. Next.js forwards the request to FastAPI at `POST /reverse-test`.
3. Pydantic validates the input. Deterministic rules recognize supported English and Bulgarian phrases for promotional periods, monthly euro charges, and automatic termination. Conflicting plan names, conflicting durations, and uncertain billing remain insufficient evidence.
4. The response reports a document comparison and one result per selected personal rule. The comparison kinds are `matches`, `qualification`, `contradiction`, and `insufficient_evidence`. Personal rules use `meets`, `conflicts`, and `insufficient_evidence`. Both include source excerpts and reason codes. The backend also retains the explanation string for existing API callers.
5. The browser uses the reason code and amounts to render English or Bulgarian messages. Excerpts carry UTF-16 offsets to select the original passage. A local template prepares an editable follow-up with the excerpts and available public source links.

Billing resolution is local. The browser switches interface language independently from document content, and the same rules check both supported languages. Source references and observed billing consequences remain tied to the applicable offer.

## Health check

The existing `GET /api/health` rewrite reaches FastAPI at `GET /health`, which returns HTTP 200 with `{"status":"ok"}`. See [the README](../README.md) for startup and verification.

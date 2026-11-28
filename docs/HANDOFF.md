## Where we are

Dead Air has completed M1, the PostgreSQL foundation. The checked-in Compose setup creates the local application database and dedicated role, and the backend can apply migrations and seed fictional data. Flask serves the API, and the UI currently shows the Bulgarian API status page. This checkout has no persistent demo accounts yet, and M2 is the next feature milestone.

## Works and verified

- Validated the Compose configuration and connected from the Arch host to PostgreSQL 18.7 as the non-superuser `dead_air_app` on `dead_air`. Queried the migration ledger and matched it to the checked-in file `001_initial.sql`.
- Ran `python -m unittest backend.test_database -v` against the running Docker database. All three tests passed. They verified repeatable migrations and seeding, preservation of password hashes and an edited fund balance, rejection of the wrong database, and rejection of a second reservation for one slot. The tests used and removed their own temporary schema.
- Ran backend Ruff lint and `python -m pip check`. Both passed. The Next.js production build passed, and `npm --prefix frontend audit` reported zero vulnerabilities.
- Ran the three Flask API tests for health JSON, origin handling, and GET preflight. All passed. Started Flask and Next.js on Arch. A direct `/health` request returned HTTP 200, `{"status":"ok"}`, and the expected CORS header. Chromium showed the Bulgarian connected and disconnected states with Flask running and stopped.

## Broken or unfinished

- The current local volume contains zero persistent demo accounts. On the receiving computer, apply migrations and run the interactive seed with an operator-chosen demo password before testing sign-in. Seed reruns preserve existing rows and balances.
- Sign-in, role enforcement, published slots, bookings, and sponsor totals are absent from the running app. Use the verified health flow until M2 and M3 are complete.
- The Windows CMD steps are documented and need a run on the receiving computer if it uses Windows. The Python advisory audit remains due before final submission. `pip check` verifies dependency consistency.

## Exact next task

1. Reproduce M1 locally from the [README](../README.md). Connect using the dedicated role, apply migrations, create the three fictional accounts, rerun the database tests, and check the health page. The local volume and passwords from the previous computer do not transfer through Git.
2. After approval, implement **M2 — Accounts, slots and reservations (5 hours)**. Wire the API in `backend/main.py`, reuse `backend/db.py`, and plan `backend/auth.py` and `backend/slots.py` for sign-in and slot/reservation behavior. Add `backend/migrations/002_sessions.sql` if sessions require a table, and add integration tests under `backend/`. Plan Bulgarian sign-in and slot screens under `frontend/app/` and keep the health page working.
3. Acceptance requires all three seeded roles to sign in using server-side sessions, the API to reject unauthenticated or wrong-role requests, a specialist to publish a slot, a person to reserve it once, and a repeat reservation to fail. Verify keyboard operation, visible focus, and loading, empty, and error states. The main risks are session cookie and CORS settings across the two app ports, ownership checks, and concurrent reservations. Keep the database uniqueness constraint as the final reservation guard. See the [approved specification](SPEC.md) for scope.

## Decisions made since the last handoff

- Keep one PostgreSQL Compose service and named volume. On an empty volume, it creates `dead_air` and assigns ownership to the dedicated non-superuser `dead_air_app`.
- Run database regression tests in a disposable schema in that same database so they exercise the real constraints without changing persistent demo accounts or balances. Both decisions are in [DECISIONS.md](DECISIONS.md).

## Environment

- Verified on Arch with Git 2.56.1, Node.js 24.22.3, npm 12.2.3, Python 3.14.10, Docker CLI 29.10.1, Docker Compose 5.8.1, and PostgreSQL 18.7. App versions are Next.js 16.4.6, React 19.3.1, Tailwind 4.3.5, Flask 3.1.3, Pydantic 2.14.3, and Psycopg 3.3.9. Local backend lint used Ruff 0.17.6.
- The next computer needs its own GitHub account with access to the private repo, Git, the language runtimes, and access to a running Docker engine with Compose 2.23.1 or later. Use the platform steps in the [README](../README.md#postgresql-in-docker). The initial install and build need network access to fetch dependencies, the image, and fonts.
- Create a private local `.env` from `.env.example`. Required database variables are `POSTGRES_PASSWORD`, `DEAD_AIR_APP_PASSWORD`, and `DATABASE_URL`. Set `DATABASE_URL` in the shell that runs the database commands. Optional variables are `FRONTEND_ORIGIN` and `NEXT_PUBLIC_API_URL`. Choose a separate password of at least 12 characters for the fictional account seed.
- From the clone root, create and activate the Python virtual environment using the README. Then run `python -m pip install -r backend/requirements.txt` and `npm --prefix frontend ci`. After PostgreSQL is running, run `python -m backend.db migrate`, `python -m backend.db seed`, and `python -m unittest backend.test_database -v`. Rerun migration and seed to verify repeatability. Run `python -m pip check` and `npm --prefix frontend run build` for the app checks. Run `python -m unittest backend.test_api -v` for the Flask health tests.

## Git state

- Private repository `https://github.com/nhdimitrov23/liberhack.git`, branch `main`. The previous pushed checkpoint is `90386341e30625aaad2b11afc1c283bfd4e4db61`. Before starting work, use `git rev-parse HEAD` and `git rev-parse origin/main` to confirm its SHA.
- Latest demo tag is `demo-ok-1` at `327badf4842e813d990b307aa12efee19d9a4b88`. It marks the health foundation.
- Local-only items are `.env`, database and demo passwords, the PostgreSQL volume, the Python virtual environment, npm packages, and build output.

## Demo status

**Full booking and funding demo: No.** The intended sequence is specialist sign-in and slot publishing, person sign-in and sponsored booking, then sponsor sign-in to see updated totals. Those steps need M2 and M3.

**Foundation health demo: Yes.** From the repo root and with the virtual environment active, run these in separate terminals.

```text
python -m flask --app backend.main run --host 127.0.0.1 --port 8000
npm --prefix frontend run dev -- --hostname 127.0.0.1 --port 3000
```

Open [the frontend](http://127.0.0.1:3000) and confirm **Връзката с API работи.** Check [the API directly](http://127.0.0.1:8000/health) for `{"status":"ok"}`. Stop Flask and reload the page to confirm **Връзката с API не е потвърдена.** Restart the API and reload to confirm recovery.

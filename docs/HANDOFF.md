## Where we are

Dead Air has completed M1, the PostgreSQL foundation. Compose creates the application database and dedicated role, and the project can apply migrations and seed fictional data. One Flask process renders the Bulgarian status page and serves health JSON. The current local volume has no persistent demo accounts. M2 is the next feature milestone.

## Works and verified

- Validated the Compose setup and verified the non-superuser `dead_air_app` on `dead_air`. The live database has the `001_initial.sql` migration applied.
- All six tests passed with `python -m unittest backend.test_api backend.test_database -v` against the live PostgreSQL container. They cover the Flask homepage, stylesheet, and health JSON, plus repeatable database setup, database identity, and rejection of a second reservation for one slot. Database tests remove their temporary schema.
- Ruff and `python -m pip check` passed. A single Flask server served the Bulgarian page in Chromium, the stylesheet at `/static/site.css`, and HTTP 200 with `{"status":"ok"}` at `/health`.

## Broken or unfinished

- Apply migrations and run the interactive seed with an operator-chosen demo password on the receiving computer. The current local volume has zero persistent demo accounts. Seed reruns preserve existing rows and balances.
- Sign-in, role enforcement, published slots, bookings, and sponsor totals are absent from the running app. Use the verified health flow until M2 and M3 are complete.
- Windows CMD setup is documented and needs a run on the receiving computer if it uses Windows. Before final submission, run the Python dependency advisory audit. `pip check` verifies dependency consistency.

## Exact next task

1. Reproduce M1 on the new computer using the [README](../README.md). Connect with the dedicated role, apply migrations, seed the three fictional accounts, rerun the database tests, and open the Flask homepage.
2. After approval, implement **M2 — Accounts, slots and reservations (5 hours)**. Wire Flask routes in `backend/main.py`, reuse `backend/db.py`, and plan `backend/auth.py` and `backend/slots.py` for sign-in and reservations. Add `backend/migrations/002_sessions.sql` if sessions need a table. Add integration tests under `backend/` and Bulgarian screens under `backend/templates/` with plain CSS under `backend/static/`.
3. All three seeded roles must sign in with server-side sessions. The app must reject unauthenticated or wrong-role requests, let a specialist publish a slot, let a person reserve it once, and reject a repeat reservation. Verify keyboard operation, focus, and feedback states. Session and form protection, ownership checks, and concurrent reservations are the main risks. Keep the existing database uniqueness constraint. See the [approved specification](SPEC.md).

## Decisions made since the last handoff

- Keep one PostgreSQL Compose service and named volume. On an empty volume it creates `dead_air` and assigns ownership to the dedicated non-superuser `dead_air_app`.
- Run database regression tests in a disposable schema in that same database to protect persistent demo accounts and balances.
- Serve pages, CSS, and JSON routes from one Flask process. See [DECISIONS.md](DECISIONS.md).

## Environment

- Verified on Arch with Git 2.56.1, Python 3.14.10, Docker CLI 29.10.1, Docker Compose 5.8.1, and PostgreSQL 18.7. Python app versions are Flask 3.1.3, Pydantic 2.14.3, and Psycopg 3.3.9. Local lint used Ruff 0.17.6.
- The next computer needs a GitHub account with access to the private repo, Git, Python 3.14, and Docker with Compose 2.23.1 or later for the database. Use the platform steps in the [README](../README.md). Initial setup needs network access to fetch Python packages and the database image.
- Create a private local `.env` from `.env.example`. Database variables are `POSTGRES_PASSWORD`, `DEAD_AIR_APP_PASSWORD`, and `DATABASE_URL`. Set `DATABASE_URL` in the terminal that runs the database commands. Choose a separate password of at least 12 characters for the fictional account seed.
- From the clone root, create and activate the Python virtual environment using the README. Run `python -m pip install -r backend/requirements.txt`, `python -m pip check`, and `python -m unittest backend.test_api -v`. With PostgreSQL running, run `python -m backend.db migrate`, `python -m backend.db seed`, and `python -m unittest backend.test_database -v`. Rerun migration and seed to verify repeatability.

## Git state

- Private repository `https://github.com/nhdimitrov23/liberhack.git`, branch `main`. The pushed backend change before the single-server migration is `2f1c5c0cd51d6cf35b76b1476d284e64cdb9c77b`. Check `git rev-parse HEAD` and `git rev-parse origin/main` after syncing.
- Latest verified demo tag is `demo-ok-1` at `327badf4842e813d990b307aa12efee19d9a4b88`. It marks the health foundation.
- Local-only items include `.env`, database and demo passwords, the PostgreSQL volume, and the Python virtual environment.

## Demo status

**Full booking and funding demo: No.** The intended sequence is specialist sign-in and slot publishing, person sign-in and sponsored booking, then sponsor sign-in to see updated totals. Those steps need M2 and M3.

**Foundation health demo: Yes.** With the virtual environment active, run this from the clone root.

```text
python -m flask --app backend.main run --host 127.0.0.1 --port 8000
```

Open [Dead Air](http://127.0.0.1:8000/) and confirm **Приложението работи.** Check [the health endpoint](http://127.0.0.1:8000/health) for `{"status":"ok"}`. Both routes are available before setting up PostgreSQL.

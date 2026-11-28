## Where we are

M2 provides the first working booking flow in Flask. The three fictional accounts sign in with PostgreSQL-backed sessions. A specialist can publish a standard appointment, and a person can reserve it. The Bulgarian health page and JSON endpoint remain available from the same server.

## Works and verified

- Ruff and dependency consistency checks passed in the Windows validation environment. The Python modules, Jinja templates, and static assets loaded successfully.
- All 14 tests in the API, M2, and database suites passed against a temporary PostgreSQL 18.7 instance using the dedicated application role. The test covered login for all three roles, form protection, role failures, overlapping specialist slots, session revocation on logout, and two simultaneous reservations for one slot. Exactly one reservation succeeded.
- Chromium verified the rendered forms with fixture responses at a mobile viewport. Keyboard focus, loading feedback, empty states, contrast, and reduced motion passed the checks. The status page and `/health` also passed their Flask tests.

## Broken or unfinished

- The sponsored booking and sponsor totals belong to M3. The sponsor screen currently confirms access to the fictional role and explains that funding is upcoming.
- The persistent database on the demo laptop still needs its own migration, fictional seed, and browser walkthrough. The temporary test database was stopped at the end of validation.
- The Python advisory audit and the final live demo rehearsal are due before submission.

## Exact next task

1. Sync the checkout and prepare the local PostgreSQL database using the README when the database setup resumes. Run migrations and the fictional seed, then run the API, M2, and database tests below.
2. After approval, implement M3 using the existing PostgreSQL connection and reservation code. Add sponsored and remaining appointment types, debit the shared fund and insert its ledger entry in the same transaction as the sponsored reservation, and expose aggregate funding totals to the sponsor role.
3. Acceptance requires a funded reservation to debit the simulated fund once, reject insufficient funds and repeat booking attempts, and update sponsor totals while keeping the M2 standard booking flow working.

## Decisions made since the last handoff

- Store opaque session-token digests and expiries in PostgreSQL. The signed Flask cookie holds the form-protection token. Session data and role checks remain on the server.
- M2 publishes and books a simulated standard slot. The availability form and listings show UTC until the appointment experience supports local time explicitly.
- Keep Flask and Jinja as the application. Shared controls use the calm register and plain CSS.

## Environment

- Tested on Windows with Python 3.14, Flask 3.1.3, Pydantic 2.14.3, Psycopg 3.3.9, and PostgreSQL 18.7. The active checkout uses the dependencies in the README.
- Environment variable names are POSTGRES_PASSWORD, DEAD_AIR_APP_PASSWORD, and DATABASE_URL. Set DATABASE_URL in the shell running migrations, tests, and Flask. Keep the local role and fictional demo passwords private.
- With the Python virtual environment active and PostgreSQL running, use these commands from the repository root.

    python -m backend.db migrate
    python -m backend.db seed
    python -m unittest backend.test_api backend.test_m2 backend.test_database -v
    python -m flask --app backend.main run --host 127.0.0.1 --port 8000

## Git state

- Repository https://github.com/nhdimitrov23/liberhack.git, branch main. The verified base for the M2 changes was 58265b6d34b9501747a630ca417ae55269efa66a. Check the current checkpoint SHA and compare it to origin/main after fetching.
- The latest full demo tag is demo-ok-1 at 327badf4842e813d990b307aa12efee19d9a4b88. It marks the health foundation.
- The database volume, local environment file, and passwords stay on each computer. Follow the README to recreate them.

## Demo status

**M2 standard booking:** The end-to-end Flask flow passed against real PostgreSQL. On a seeded laptop, open [Dead Air](http://127.0.0.1:8000/). Sign in as the demo specialist, publish a future UTC slot, and sign out. Sign in as the demo person, reserve the slot, and confirm it appears under **Вашите резервации**. A repeated reservation returns an unavailable message. Sign in as the demo sponsor to verify the sponsor role.

**Full sponsored booking and updated sponsor totals:** Pending M3. The health check remains available at [the local JSON endpoint](http://127.0.0.1:8000/health).

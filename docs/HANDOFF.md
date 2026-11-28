## Where we are

M2 is committed on `main`. Flask serves the Bulgarian status page, seeded sign-in, standard slot publishing, and one-time reservations. Computer #1 finished the code and verification. Its persistent Docker database setup is deferred. The receiving computer should prepare its own database and pick up M3, sponsor funding and the remaining appointment types.

## Works and verified

- The M2 implementation in the checkout matches the tested source. Its commit is `3549d56d7afece94033c5d04b7bc533b5528b010`.
- On Computer #1, reran the 10 database-independent API and M2 tests, Python syntax checks, Ruff, and `pip check`. All passed. `/` and `/health` passed through the Flask test client.
- M2 validation ran all 14 tests against temporary PostgreSQL 18.7. All passed, including sign-in for three seeded roles, session revocation, authorization, overlap checks, and simultaneous attempts to reserve one slot. Exactly one booking succeeded. The temporary database was stopped after testing.
- Chromium verified keyboard navigation, visible focus, form loading feedback, mobile layout, contrast, reduced motion, and the empty specialist view with fixture responses.

## Broken or unfinished

- The persistent Docker database and seeded sign-in were deferred on Computer #1. Set them up on the receiving computer using the README. The receiving computer needs its own database passwords and demo password.
- Computer #1's manual Flask start reported a Windows bind error on port `8000`. Use `8081` if the error recurs in Windows CMD. The fallback still needs a manual check on Computer #1. The default is `8000` on the receiving computer.
- The full funded-booking demo, sponsor totals, final dependency advisory audit, and final laptop rehearsal remain open. M2 currently supports simulated standard bookings.

## Exact next task

**M3 — Sponsor funding, estimated four hours.** Verify the receiving checkout and the M2 regression tests. Present the milestone plan for approval before editing.

1. Extend `backend/slots.py` and `backend/templates/slots.html` to publish, list, and reserve all four approved slot types. Keep the seeded sign-in and standard booking workflow. Use the simulated prices in [SPEC.md](SPEC.md) and the labels in [CLAIMS.md](CLAIMS.md).
2. Use the existing tables in `backend/migrations/001_initial.sql`. A sponsored reservation must insert the booking, debit the shared simulated fund by €40, and insert the funding ledger entry in one PostgreSQL transaction. Charge the proposed €1 participant fee in the simulated booking record. Apply the other rates from the specification. Keep actual payment processing out of the demo.
3. Use the existing server role checks and extend the sponsor view to show aggregate fund balance and funded-booking count. Update the route and integration tests under `backend/`. Extend the CSS only as needed for the existing calm register.
4. Acceptance requires all four types to be bookable. One funded reservation changes the balance and count once. An insufficient balance or a duplicate booking leaves the fund and ledger intact. Test the race between requests, unauthorized sponsor access, and the standard booking regression.
5. Main risks are double charging, concurrent bookings against the same fund, and exposing participant details to sponsors. Use the existing unique booking constraint, a guarded fund update inside the booking transaction, and aggregate-only sponsor queries.

## Decisions made since the last handoff

- M2 uses opaque PostgreSQL-backed sessions and separate form protection. The standard slot flow shows UTC and uses seeded fictional profiles. These decisions are already in [DECISIONS.md](DECISIONS.md).
- The team is transferring continued development to the next computer. The receiving computer will provision its own database volume and credentials.

## Environment

- Use your own GitHub credentials with repo access. Install Git, Python 3.14, Docker, and Docker Compose 2.23.1 or later. The project pins Flask 3.1.3, Pydantic 2.14.3, and Psycopg 3.3.9. Compose uses PostgreSQL 18.7 on loopback port `5432`.
- Clone or fast-forward `main` in your own folder. Follow the [README](../README.md) for platform-specific virtual environment, Compose startup, and database connection setup. Install packages with `python -m pip install -r backend/requirements.txt` in the virtual environment.
- Environment variable names are `POSTGRES_PASSWORD`, `DEAD_AIR_APP_PASSWORD`, and `DATABASE_URL`. Keep credentials and `.env` local. The Compose database is `dead_air` and its dedicated app role is `dead_air_app`. Set `DATABASE_URL` in the same shell that starts Flask and runs the database commands. Choose a separate private password when the fictional seed prompts for it.
- With the virtual environment active and PostgreSQL running, run these in order from the repository root.

```text
python -m pip check
python -m backend.db migrate
python -m backend.db seed
python -m unittest backend.test_api backend.test_m2 backend.test_database -v
python -m flask --app backend.main run --host 127.0.0.1 --port 8000
```

## Git state

- Repository `https://github.com/nhdimitrov23/liberhack.git`, branch `main`. M2 was verified at `3549d56d7afece94033c5d04b7bc533b5528b010`. This document belongs to the subsequent handoff checkpoint. After fetching, compare `git rev-parse HEAD` with `git rev-parse origin/main` and use `git log -1 --oneline` to identify the checkpoint.
- Latest demo tag `demo-ok-1` points to the foundation at `327badf4842e813d990b307aa12efee19d9a4b88`. The local `.env`, database volume, demo password, and virtual environment are machine-specific.

## Demo status

**M2 standard booking can run once the receiving database is seeded.** Open [Dead Air](http://127.0.0.1:8000/), or use `8081` if that is the chosen Flask port. Select **Вход за демото**. Sign in as `specialist@dead-air.example`, publish a future UTC slot, and sign out. Sign in as `person@dead-air.example`, reserve the slot, and verify it appears under **Вашите резервации**. To test the conflict, open the slot in two signed-in browser sessions before trying to reserve it from both.

**The full sponsored demo is pending M3.** After M3, repeat the flow with a sponsored slot, then sign in as `sponsor@dead-air.example`. Confirm one funded booking and a €40 simulated debit. The homepage and the [health endpoint](http://127.0.0.1:8000/health) work before account setup.

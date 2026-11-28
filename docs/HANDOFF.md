## Where we are

M3 adds all four simulated booking types and a sponsor dashboard to the existing Flask app. Sponsored bookings use the existing PostgreSQL fund and ledger. The health page, seeded sign-in, and standard booking remain available on the same server. The next milestone is M4, interface and presentation.

## Works and verified

- All 19 tests passed against local PostgreSQL 18.7 in temporary schemas. They verify the four prices, role checks, sponsor isolation, competing reservations for one slot, competing debits against the last €40, and rollback when a ledger insert fails.
- In Chromium at 390 px, the specialist published a sponsored slot, the participant saw the proposed €1 fee and confirmed the reservation, and the sponsor saw the seeded fund go from €400 to €360 and the funded count from 0 to 1. PostgreSQL contained one booking and one €40 ledger entry. The sponsor view showed aggregate totals only.
- Ruff, Python dependency consistency, and Python and Jinja compilation checks passed. The live health endpoint returned HTTP 200. Tests and the browser walkthrough used disposable schemas and preserved persistent demo data.

## Broken or unfinished

- Restart the development Flask process to load M3. The changes use the existing schema and demo accounts. Check the current local fund balance before rehearsing.
- M4 interface polish, the final Python dependency advisory audit, and the final jury rehearsal remain open. The M3 browser walkthrough was verified on Arch Linux.

## Exact next task

1. Approve **M4 — Interface and presentation (2 hours)** before editing. Start with `backend/templates/slots.html`, shared templates under `backend/templates/`, and `backend/static/site.css`. Use the [design tokens](DESIGN.md) and keep the existing Flask flow.
2. Make the appointment type, simulated price, reservation confirmation, and sponsor balance easy to identify during the walkthrough. Use motion only where it clarifies state and honor reduced-motion settings. Verify keyboard focus, contrast, error and empty states, mobile layout, and the M3 regression suite.
3. Main risks are visual changes hiding controls or labels and presentation copy implying real payments or real partners. Keep standard and sponsored booking functional, distinguish proposed prices and simulated totals, and verify claims against [CLAIMS.md](CLAIMS.md).

## Decisions made since the last handoff

- A sponsored reservation books the slot, debits the existing shared demo fund, and writes one funding entry in the same PostgreSQL transaction. Sponsor pages read the signed-in sponsor's aggregate totals. See [DECISIONS.md](DECISIONS.md).
- A freshly loaded page shows an underfunded sponsored slot as unavailable. The database still guards stale and simultaneous submissions.

## Environment

- Verified on Arch with the existing Python 3.14 environment and PostgreSQL 18.7. Dependencies remain Flask 3.1.3, Pydantic 2.14.3, and Psycopg 3.3.9. Follow the [README](../README.md) for clone setup, Docker, and virtual environment commands.
- Environment variable names are `POSTGRES_PASSWORD`, `DEAD_AIR_APP_PASSWORD`, and `DATABASE_URL`. Start PostgreSQL and export the existing `DATABASE_URL` in the terminal that runs Flask. Keep the private local environment and demo password on this computer.
- With the virtual environment active, run `python -m backend.db migrate`, `python -m backend.db seed` if the fictional accounts are missing, and `python -m unittest backend.test_api backend.test_m2 backend.test_database backend.test_m3 -v`. Start the app with `python -m flask --app backend.main run --host 127.0.0.1 --port 8000`.

## Git state

- Private repository `https://github.com/nhdimitrov23/liberhack.git`, branch `main`. The base before the M3 changes is `fa17d8883f1d735249f7a34193236dbfcef94b64`. Check `git rev-parse HEAD` and `git rev-parse origin/main` after the next sync.
- The latest pushed demo tag is `demo-ok-1` at `327badf4842e813d990b307aa12efee19d9a4b88`. Local-only items include `.env`, passwords, the Python virtual environment, and the PostgreSQL volume.

## Demo status

**Sponsored booking flow: Yes.** Start Flask and open [Dead Air](http://127.0.0.1:8000/). Sign in as `sponsor@dead-air.example` and note the balance and funded count. Sign out, sign in as `specialist@dead-air.example`, and publish a future UTC slot of type **Финансиран**. Sign out, sign in as `person@dead-air.example`, and reserve that slot. Check **Вашите резервации** for confirmation. Sign back in as the sponsor. The balance should be €40 lower and the funded count one higher. All amounts are simulated.

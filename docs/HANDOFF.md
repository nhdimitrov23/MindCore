## Where we are

M4 makes the existing booking demo easier to follow. The dashboards emphasize appointment types, and the participant can see proposed prices and fund coverage before booking. Successful publishes and reservations show a focused confirmation. The sponsor dashboard emphasizes the simulated balance and funded count. The next milestone is M5, browse and supporting pages.

## Works and verified

- All 19 tests passed with local PostgreSQL 18.7. The suite covers the four prices, role checks, sponsor isolation, competing reservations and debits, and rollback on a failed ledger write. Updated tests also verify that a successful notice is consumed once and a failed retry clears any pending success.
- Chromium verified the full sponsored booking flow at 390 px, the two-column dashboard at 1280 px, the keyboard skip link, visible focus, pending state, inline error and empty states, the confirmation and balance colors, and reduced motion. The simulated €1 fee and €40 coverage were visible, the fund went from €400 to €360, and the funded count went from 0 to 1. PostgreSQL contained one booking and one €40 ledger entry. The sponsor view showed aggregate totals only.
- Ruff, Python dependency consistency, JavaScript syntax, and Python and Jinja compilation checks passed. The live health endpoint returned HTTP 200. Tests and the browser walkthrough used disposable schemas and preserved persistent demo data.

## Broken or unfinished

- Restart the development Flask process to load M4. Use the existing schema and demo accounts. Check the current local fund balance before rehearsing.
- The final Python dependency advisory audit and jury rehearsal remain open. The M4 browser walkthrough ran on Arch Linux. Windows setup and screen-reader use were outside this run.

## Exact next task

1. Approve **M5 — Browse and supporting pages (1 hour)** before editing. Start with the participant's available-slot view in `backend/slots.py` and `backend/templates/slots.html`. Add a useful time filter if it fits the existing model. Add basic fictional specialist details or static supporting pages as time allows.
2. Verify that a participant can find and book the published demo slot with keyboard or mouse on mobile. Check empty results, preserved filter values, and the existing sponsored booking flow.
3. Keep the booking POST and role checks working. Potential risks include time zone boundaries hiding slots and public details implying professional verification. The current slot data has no appointment format field.

## Decisions made since the last handoff

- Successful publish and reserve actions show a focused confirmation on the resulting page. Only that notice animates, and the animation respects the browser's reduced-motion preference. See [DECISIONS.md](DECISIONS.md).

## Environment

- Verified on Arch with the existing Python 3.14 environment and PostgreSQL 18.7. Dependencies remain Flask 3.1.3, Pydantic 2.14.3, and Psycopg 3.3.9. Follow the [README](../README.md) for clone setup, Docker, and virtual environment commands.
- Environment variable names are `POSTGRES_PASSWORD`, `DEAD_AIR_APP_PASSWORD`, and `DATABASE_URL`. Start PostgreSQL and export the existing `DATABASE_URL` in the terminal that runs Flask. Keep the private local environment and demo password on this computer.
- With the virtual environment active, run `python -m backend.db migrate`, `python -m backend.db seed` if the fictional accounts are missing, and `python -m unittest backend.test_api backend.test_m2 backend.test_database backend.test_m3 -v`. Start the app with `python -m flask --app backend.main run --host 127.0.0.1 --port 8000`.

## Git state

- Private repository `https://github.com/nhdimitrov23/liberhack.git`, branch `main`. M4 is local at this handoff. Its pushed base is the M3 commit `77ae57596b1d6e89c28b3de5af4e32c6871959f6`. Check `git rev-parse HEAD` and `git rev-parse origin/main` after the next sync.
- The latest pushed demo tag is `demo-ok-1` at `327badf4842e813d990b307aa12efee19d9a4b88`. Local-only items include `.env`, passwords, the Python virtual environment, and the PostgreSQL volume.

## Demo status

**Sponsored booking flow: Yes.** Start Flask and open [Dead Air](http://127.0.0.1:8000/). Sign in as `sponsor@dead-air.example` and note the balance and funded count. Sign out, sign in as `specialist@dead-air.example`, and publish a future UTC slot of type **Финансиран**. Look for **Часът е публикуван.** Sign out, sign in as `person@dead-air.example`, and reserve that slot. Look for **Резервацията е потвърдена.** and the slot under **Вашите резервации**. Sign out and sign back in as the sponsor. The balance should be €40 lower and the funded count one higher. All amounts are simulated.

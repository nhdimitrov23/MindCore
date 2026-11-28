## Where we are

M5 adds participant filters for UTC start date and booking type, along with a Bulgarian page that explains the demo. The selected filters remain visible after booking, and the reservation appears in its own panel. The next milestone is M6, verification and demo setup.

## Works and verified

- All 22 tests passed with local PostgreSQL 18.7. New cases cover filtering by UTC date across midnight with the database session in Sofia time, malformed input, preserving filters after booking, and the public help route. The suite still covers role checks, competing reservations and debits, and rollback on a failed ledger write.
- Chromium at 390 px verified keyboard submission of the filters, the empty result, clearing filters with a mouse, finding and booking the sponsored slot by keyboard, and navigating to and from the help page. The simulated fund went from €400 to €360 and the funded count went from 0 to 1. PostgreSQL contained one booking and one €40 ledger entry.
- Ruff, Python dependency consistency, JavaScript syntax, and Python and Jinja compilation checks passed. The live health endpoint returned HTTP 200. Tests and the browser walkthrough used disposable schemas and preserved persistent demo data.

## Broken or unfinished

- Restart Flask to load M5. Use the existing schema and demo accounts. Check the local demo fund balance before rehearsal.
- The final Python dependency advisory audit and jury rehearsal remain open. Browser verification ran on Arch Linux in Chromium. Windows setup and screen-reader use still need verification.

## Exact next task

1. Approve **M6 — Verification and demo setup (3 hours)** before editing. Start with `backend/requirements.txt`, the README setup and demo steps, and the existing tests. Audit pinned Python dependencies. Recheck sign-in, roles, form protection, accessibility, and the claims ledger.
2. Rehearse the full sponsored booking on Arch Linux from a clean, disposable demo database. The sponsor balance and count should change once. Record the setup, checks, and rehearsal result in the README and handoff.
3. Rehearse the UTC date step and ensure the demo fund has sufficient balance. Keep persistent demo data intact while verifying fresh setup. Prepare a backup recording during the stabilization window.

## Decisions made since the last handoff

- The participant's filters use the start date in UTC and the existing booking type. A successful booking keeps the selected filters and shows the new booking in its own panel. See [DECISIONS.md](DECISIONS.md).

## Environment

- Verified on Arch with the existing Python 3.14 environment and PostgreSQL 18.7. Dependencies remain Flask 3.1.3, Pydantic 2.14.3, and Psycopg 3.3.9. Follow the [README](../README.md) for clone setup, Docker, and virtual environment commands.
- Environment variable names are `POSTGRES_PASSWORD`, `DEAD_AIR_APP_PASSWORD`, and `DATABASE_URL`. Start PostgreSQL and export the existing `DATABASE_URL` in the terminal that runs Flask. Keep the private local environment and demo password on this computer.
- With the virtual environment active, run `python -m backend.db migrate`, `python -m backend.db seed` if the fictional accounts are missing, and `python -m unittest backend.test_api backend.test_m2 backend.test_database backend.test_m3 -v`. Start the app with `python -m flask --app backend.main run --host 127.0.0.1 --port 8000`.

## Git state

- Private repository `https://github.com/nhdimitrov23/liberhack.git`, branch `main`. GitHub contains the M5 app changes at `bd37f7f62e7e19c71d6fd4ff419ba98c8d1ca8ed`. At this handoff, follow-up test and documentation edits are local. Check `git rev-parse HEAD` and `git rev-parse origin/main` after the next sync.
- The latest pushed demo tag is `demo-ok-1` at `327badf4842e813d990b307aa12efee19d9a4b88`. Local-only items include `.env`, passwords, the Python virtual environment, and the PostgreSQL volume.

## Demo status

**Sponsored booking flow: Yes.** Start Flask and open [Dead Air](http://127.0.0.1:8000/). Sign in as `sponsor@dead-air.example` and note the balance and funded count. Sign out and sign in as `specialist@dead-air.example`. Publish a future UTC slot of type **Финансиран**. Sign out and sign in as `person@dead-air.example`. Set **Дата (UTC)** and **Финансиран**, select **Покажете часовете**, and reserve the matching slot. Check **Резервацията е потвърдена.** and **Вашите резервации**. Sign out and sign back in as the sponsor. The balance should be €40 lower and the funded count one higher. All amounts are simulated.

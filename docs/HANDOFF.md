## Where we are

M6 verified the demo from a fresh Python install and PostgreSQL schema on Arch Linux. It adds regression tests for form protection and session invalidation, keeps confirmation text readable during its slide animation, and records the setup and source checks. The next step is the stabilization and rehearsal window.

## Works and verified

- All 24 tests passed with PostgreSQL 18.7. They cover missing and mismatched CSRF tokens, session expiry and replacement, role checks, UTC filtering, competing reservations and debits, and rollback after a failed ledger insert.
- The Arch rehearsal used a fresh virtual environment and a disposable schema in the running PostgreSQL service. The CLI applied two migrations, applied zero on the second run, and seeded the demo. Chromium at 390 px verified publishing, keyboard filtering and booking, and the sponsor change from €400 to €360 and from 0 to 1 funded booking. PostgreSQL contained one booking and one €40 ledger entry. `/health` returned HTTP 200.
- Axe-core 4.14.1 reported zero automated violations across 11 page states, including the first frame of the confirmation animation. The browser checks also covered keyboard focus, validation errors, empty results, and reduced motion.
- Pip-audit 2.10.1 found no known PyPI advisories in the 14 resolved runtime packages on 28 November 2026. Ruff, dependency consistency, JavaScript syntax, and Python and Jinja compilation checks passed. The two public case sources were checked against the [claims ledger](CLAIMS.md).

## Broken or unfinished

- Restart Flask to load M6. Check the persistent demo fund and choose a new future slot before the live rehearsal.
- The final team rehearsal and backup recording remain open. Windows and a live screen reader remain outside the verified Arch browser checks.

## Exact next task

1. Use the [README walkthrough](../README.md#jury-rehearsal-on-arch-linux) and the [claims ledger](CLAIMS.md) for the team rehearsal. Confirm Flask and the database are responding on the jury laptop and the current demo fund has at least €40.
2. Publish a new future slot, find it by UTC date and type, book it as the participant, and show the single €40 debit and one additional funded booking. Rehearse the actual opening balance and use the observed before and after figures.
3. Record a backup run with the fictional accounts. Keep the shared demo password with the operator and rehearse the transition between accounts before presenting.

## Decisions made since the last handoff

- Keep the success notice fully opaque during animation. Cite the national strategy and municipal directory as public context for the case. See [DECISIONS.md](DECISIONS.md) and [CLAIMS.md](CLAIMS.md).

## Environment

- Verified on Arch with Python 3.14.10, Docker 29.10.1, Compose 5.8.1, PostgreSQL 18.7, and Chromium 158. Runtime dependencies are Flask 3.1.3, Pydantic 2.14.3, and Psycopg 3.3.9. Follow the [README](../README.md) for clone setup, Docker, and virtual environment commands.
- Environment variable names are `POSTGRES_PASSWORD`, `DEAD_AIR_APP_PASSWORD`, and `DATABASE_URL`. Start PostgreSQL and export the existing `DATABASE_URL` in the terminal that runs Flask. Keep the private local environment and demo password on this computer.
- With the virtual environment active, run `python -m backend.db migrate`, `python -m backend.db seed` if the fictional accounts are missing, and `python -m unittest backend.test_api backend.test_m2 backend.test_database backend.test_m3 -v`. Start the app with `python -m flask --app backend.main run --host 127.0.0.1 --port 8000`.

## Git state

- Private repository `https://github.com/nhdimitrov23/liberhack.git`, branch `main`. The synced M5 base is `318655a4d0470a71304f73c12e50f21a553795db`. M6 edits are local at this handoff. Check `git rev-parse HEAD` and `git rev-parse origin/main` after saving and syncing.
- The latest pushed demo tag is `demo-ok-1` at `327badf4842e813d990b307aa12efee19d9a4b88`. Local-only items include `.env`, passwords, the Python virtual environment, and the PostgreSQL volume.

## Demo status

**Sponsored booking flow: Yes.** Start Flask and open [Dead Air](http://127.0.0.1:8000/). Sign in as `sponsor@dead-air.example` and note the balance and funded count. Sign out and sign in as `specialist@dead-air.example`. Publish a future UTC slot of type **Финансиран**. Sign out and sign in as `person@dead-air.example`. Set **Дата (UTC)** and **Финансиран**, select **Покажете часовете**, and reserve the matching slot. Check **Резервацията е потвърдена.** and **Вашите резервации**. Sign out and sign back in as the sponsor. The balance should be €40 lower and the funded count one higher. All amounts are simulated.

## Where we are

M6 is on `main`. This handoff rewrites the README for Docker Engine and Compose on Linux and Docker Desktop on macOS and Windows. It documents restoring a private `.env`, adds fictional settings to the environment template, and explains how to check the PostgreSQL login, apply migrations, seed, and start Flask on a receiving computer.

## Homepage and registration

- The Bulgarian homepage has a hero with sign-in and sign-up links, an About section, and a booking walkthrough. The existing sample accounts still work, and the README lists their email addresses for rehearsal.
- Registration accepts email and a password of at least eight characters with a required 18+ self-declaration. An unchecked declaration shows the adults-only message first. It creates participant accounts only. Age is self-declared, email ownership is unverified, and payments are simulated.
- Apply the third migration to update the display names of existing sample accounts. All 25 tests passed on macOS with PostgreSQL 18.7, including registration, sign-in, and sponsor funding.

## Accounts, administration, and coordination

- The updated site adds participant and therapist registration, profile editing, therapist approval, sponsor account creation and budget controls, an application queue, public therapist locations, a session comparison page, and private booking messages. The account and funding upgrade was tested against a schema with an existing sponsored booking and preserved its ledger entries and balance. The full suite passed 43 tests on macOS.
- Run the database migrations before starting the updated app. To create a separate admin login, run `python -m backend.db create-admin <email>` in your terminal and choose the password at the prompts.
- Approve a fictional therapist with a public office and coordinates to rehearse the map. The address list is available without external tiles. Rehearse one volunteer application, one sponsor adjustment and a booking conversation with fictional details.

## Booking and availability

- Participants can book from the availability search, filter by therapist and time, request another time, and check other therapists for the same start. Therapists can offer an open slot in response, and the participant decides whether to book it.
- A saved participant city now centers the map when opened and puts local specialists first in the directory, booking filters, and appointment results. The directory accepts a temporary city choice. Approximate ranking uses office pins when present and city centers otherwise. Unrecognized or missing places use the default view. [GeoNames data](https://www.geonames.org/export/)
- Specialists land on the Hours tab, where approved accounts see who booked, when, and can cancel an upcoming slot. The separate Profile tab contains account details and the office map. Cancelling preserves the reservation history and atomically returns simulated funding. Migration 010 normalizes specialist role aliases and default names, preserving profile names and approval status.

## Security hardening

- The global request guard protects state-changing routes with a session CSRF token and same-origin checks. Sign-in and signup have PostgreSQL-backed rate limits. Login and booking tests use disposable database schemas.
- Migration 011 adds the rate-limit table. Public HTTPS settings and the optional trusted proxy are documented in the README. Local development mode uses loopback hosts.

## Works and verified

- All 24 tests passed with PostgreSQL 18.7. They cover missing and mismatched CSRF tokens, session expiry and replacement, role checks, UTC filtering, competing reservations and debits, and rollback after a failed ledger insert.
- The Arch rehearsal used a fresh virtual environment and a disposable schema in the running PostgreSQL service. The CLI applied two migrations, applied zero on the second run, and seeded the demo. Chromium at 390 px verified publishing, keyboard filtering and booking, and the sponsor change from €400 to €360 and from 0 to 1 funded booking. PostgreSQL contained one booking and one €40 ledger entry. `/health` returned HTTP 200.
- Axe-core 4.14.1 reported zero automated violations across 11 page states, including the first frame of the confirmation animation. The browser checks also covered keyboard focus, validation errors, empty results, and reduced motion.
- Pip-audit 2.10.1 found no known PyPI advisories in the 14 resolved runtime packages on 28 November 2026. Ruff, dependency consistency, JavaScript syntax, and Python and Jinja compilation checks passed. The two public case sources were checked against the [claims ledger](CLAIMS.md).
- For this handoff, Docker Compose validated `.env.example` and resolved a single `db` service on `127.0.0.1:5432`. Bash and Fish loaded the example URL with both Unix and Windows line endings. The real `.env` is Git-ignored.

## Broken or unfinished

- Run the macOS and Windows setup on the receiving machines. The Docker Desktop instructions were checked against official documentation, and the verified live rehearsal was on Arch Linux.
- The final team rehearsal, backup recording, and live screen-reader check remain open.

## Exact next task

1. On the next computer, switch to its own clone on `main` and pull after these docs are shared. Follow the [platform setup](../README.md#2-install-and-start-docker). Place the backed-up `.env` beside `compose.yaml` and start one `db` service. Expected results are a healthy container and an app login as `dead_air_app`.
2. Set up the Python environment and confirm the project’s .env includes DATABASE_URL. Migrate the database, then run `python -m backend.db seed` on a fresh volume and choose a shared demo sign-in password at the prompt. Start Flask, check `/health`, and sign in with a fictional account. The backup carries settings. The database volume, accounts, bookings, and fund are local to each computer.
3. Use the [jury walkthrough](../README.md#jury-rehearsal-on-arch-linux) and the [claims ledger](CLAIMS.md). Check the current fund balance, rehearse one new sponsored booking, and record a backup run with fictional accounts.

## Decisions made since the last handoff

- Use one PostgreSQL Compose service on all three platforms. The tracked `.env.example` shows fictional values, and AGENTS.md documents that convention. Each computer uses its private `.env` and its own PostgreSQL volume.

## Environment

- Use Git, Python 3.14, and Docker Compose 2.23.1 or newer. On Linux use Docker Engine and the Compose CLI. On macOS and Windows use Docker Desktop. Arch verification used Python 3.14.10, Docker 29.10.1, Compose 5.8.1, PostgreSQL 18.7, and Chromium 158. See the [README](../README.md).
- The environment variables are `POSTGRES_PASSWORD`, `DEAD_AIR_APP_PASSWORD`, and `DATABASE_URL`. The team has backed up the private `.env` for receiving computers. Flask reads `DATABASE_URL` from the project’s `.env`. Export it in the terminal only to override the file. Set a local demo sign-in password when seeding new fictional accounts.
- With the virtual environment active, run `python -m backend.db migrate`, `python -m backend.db seed` if the fictional accounts are missing, and `python -m unittest discover -s backend -v`. Start the app with `python -m flask --app backend.main run --host 127.0.0.1 --port 8000`.

## Git state

- Private repository `https://github.com/nhdimitrov23/liberhack.git`, branch `main`. The cross-platform handoff was published at `ad07663e0fcf92c1e6a16a0c5b93311ac5b5dee1`. Compare `git rev-parse HEAD` and `git rev-parse origin/main` after saving and syncing.
- The latest pushed demo tag is `demo-ok-1` at `327badf4842e813d990b307aa12efee19d9a4b88`. Local-only items include `.env`, passwords, the Python virtual environment, and the PostgreSQL volume.

## Demo status

**Sponsored booking flow: Yes.** Start Flask and open [Dead Air](http://127.0.0.1:8000/). Sign in as `sponsor@dead-air.example` and note the balance and funded count. Sign out and sign in as `specialist@dead-air.example`. Publish a future UTC slot of type **Финансиран**. Sign out and sign in as `person@dead-air.example`. Set **Дата (UTC)** and **Финансиран**, select **Покажете часовете**, and reserve the matching slot. Check **Резервацията е потвърдена.** and **Вашите резервации**. Sign out and sign back in as the sponsor. The balance should be €40 lower and the funded count one higher. All amounts are simulated.

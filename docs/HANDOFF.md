## Current product revision

- The app is now Mind Core. Before starting an existing installation, follow the [database upgrade in the README](../README.md#upgrade-an-existing-local-postgresql-volume). Migration 025 updates the seeded demo sign-in addresses in place. Sign in again after upgrading and use the new addresses for the demo.
- Verified 97 tests, Compose configuration, Flask health, and desktop and mobile Firefox rendering on Fedora. Tested a fresh PostgreSQL 18.7 database and upgraded a seeded previous-release database using Podman. The upgrade preserved the funded booking, ledger, account IDs, and balances. All three seeded accounts signed in with their existing passwords.
- Apply pending migrations before starting this revision. Bookings store the approved office shown at checkout. For older bookings we recover addresses from earlier approved reviews and ask the participant to confirm the location where history is missing. The booking history query now has a participant index.
- Apply migration 026 for course holds and account closeout. Closing a specialist or removing the specialist from the admin panel retires support tied to their courses and frees the reserved funds. A participant can request support for another course.
- Participant and specialist closure both check for unused packages. After active appointments are resolved, an administrator can refund a participant's unused visits separately so the participant can review the receipt before closing their account. The account removal form can also refund unused visits and close the account together. The simulated refund total uses actual visit payouts and splits the unused amount among the original payers in exact cents. The same admin action handles unused visits on already disabled accounts.
- Upcoming and ongoing reservations remain on the participant dashboard. Open the reservation history link for earlier appointments, twenty per page.
- A local public donation stays with the browser across sign-in and form reloads. An unused first-session voucher releases its hold after an uncancelled appointment has started.

- Signup, profile editing and discovery use Burgas as the only service area. The catalogue, map and new booking paths exclude specialists with an explicitly non-local profile. Approved public names appear in the booking menu. Legacy generic labels fall back to a profile number until a name is approved.

- The Mind Core homepage highlights lower-cost routes and faster access to available slots. The public catalogue links profiles to bookable hours, with office mapping available in a separate view. The session prices page links directly to first-session vouchers and course discounts.
- Participants can request private affordability support for a first session or a course. The team approves requests against an available simulated pool. Standard and reduced sessions are €40 and €20. The first-session voucher is the only reason for the €1 fee, including when a session is donated.
- Participants can choose a therapy topic and share a short fictional description with approved specialists under a random request number. They can review a profile before accepting or declining an offer. Closing the request removes the description. Existing platform-navigation requests remain available to approved volunteers. Booking chat stores messages for the two people on a reservation and refreshes on request.
- Public donation and partnership pages share a common funding ledger and an admin-only inquiry inbox. Online processing remains simulated. In hosted mode the public donation page directs donors to the partnership form.
- Run `python -m backend.db migrate` before using the revised app. Pending migrations preserve booking records and grandfather existing issued codes. Follow the [README](../README.md) for setup and the sponsored booking walkthrough.

## Earlier handoff

## Where we are

M6 is on `main`. This handoff rewrites the README for Docker Engine and Compose on Linux and Docker Desktop on macOS and Windows. It documents restoring a private `.env`, adds fictional settings to the environment template, and explains how to check the PostgreSQL login, apply migrations, seed, and start Flask on a receiving computer.

## Homepage and registration

- The Bulgarian homepage has a hero with sign-in and sign-up links, an About section, and a booking walkthrough. The existing sample accounts still work, and the README lists their email addresses for rehearsal.
- Registration accepts email and a password of at least eight characters with a required 18+ self-declaration. An unchecked declaration shows the adults-only message first. Registration offers participant and specialist accounts. Participants may enter a city at signup to personalize discovery immediately. Age is self-declared, email ownership is unverified, and payments are simulated.
- Apply the third migration to update the display names of existing sample accounts. All 25 tests passed on macOS with PostgreSQL 18.7, including registration, sign-in, and sponsor funding.

## Accounts, administration, and coordination

- The updated site adds participant and therapist registration, profile editing, therapist approval, sponsor account creation and budget controls, an application queue, public therapist locations, a session comparison page, and private booking messages. The account and funding upgrade was tested against a schema with an existing sponsored booking and preserved its ledger entries and balance. The full suite passed 43 tests on macOS.
- Run the database migrations before starting the updated app. To create a separate admin login, run `python -m backend.db create-admin <email>` in your terminal and choose the password at the prompts.
- Approve a fictional therapist with a public office and coordinates to rehearse the map. The address list is available without external tiles. Rehearse one volunteer application, one sponsor adjustment, and a booking conversation with fictional details. Use separate throwaway accounts to rehearse reauthentication and closure. The chat shows incoming and outgoing bubbles, sender names, and timestamps. Signed-in participants and specialists can open **Моят профил** from the rightmost homepage navigation link. The profile changes email or password and closes the account with the current password. Each operation signs the account out on all devices. Closure waits for confirmed appointments to finish or be cancelled and preserves records.

## Booking and availability

- Participants can book from the availability search, filter by therapist and time, request another time, and check other therapists for the same start. Therapists can offer an open slot in response, and the participant decides whether to book it.
- A saved participant city now centers the map when opened and puts local specialists first in the directory, booking filters, and appointment results. The directory accepts a temporary city choice and can filter out specialists without a bookable upcoming appointment. Approximate ranking uses office pins when present and city centers otherwise. Unrecognized or missing places use the default view. [GeoNames data](https://www.geonames.org/export/)
- Specialists land on the Hours tab, where approved accounts see who booked, when, and can cancel an upcoming slot. The separate Profile tab contains account details and the office map. Cancelling preserves the reservation history and atomically returns simulated funding. Migration 010 normalizes specialist role aliases and default names, preserving profile names and approval status.

## Security hardening

- The global request guard protects state-changing routes with a session CSRF token and same-origin checks. Sign-in and signup have PostgreSQL-backed rate limits. Login and booking tests use disposable database schemas.
- Migration 011 adds the rate-limit table. Public HTTPS settings and the optional trusted proxy are documented in the README. Local development mode uses loopback hosts.

## Works and verified

- All 73 tests passed on Windows against local PostgreSQL with disposable schemas, including credential changes, session revocation, account closure, available specialist filtering, and the sponsored booking flow. Lint passed for the changed Python files.
- Chromium at 390 px and 1140 px verified the rightmost Profile link, visible keyboard focus, recovery after an incorrect current password, profile city saving, saved-city map centering, and the availability filter's empty state. External map tiles were blocked during the check.
- The signup and chat follow-up passed all 69 tests against local PostgreSQL in disposable schemas. Chromium checked the optional city field, role switching, chat layout, timestamps, wrapping, and keyboard access at 390 px and 1140 px.
- All 68 tests passed with the city discovery changes and disposable PostgreSQL 18.7. Coverage includes saved-city discovery and overrides, UTC calendar availability, voucher checkout, role checks, competing bookings and debits, cancellation, and rollback after a failed ledger insert.
- Mobile Chromium and Leaflet verified the saved Burgas view, a temporary Varna search, the nationwide view, and map focus with fictional specialists. The browser test blocked external tiles.
- During the earlier M6 Arch rehearsal, Chromium at 390 px verified publishing, keyboard filtering and booking, and the sponsor change from €400 to €360 and from 0 to 1 funded booking. PostgreSQL contained one booking and one €40 ledger entry. `/health` returned HTTP 200.
- Axe-core 4.14.1 reported zero automated violations across 11 page states, including the first frame of the confirmation animation. The browser checks also covered keyboard focus, validation errors, empty results, and reduced motion.
- At M6, pip-audit 2.10.1 found no known PyPI advisories in the 14 resolved runtime packages on 28 November 2026. Ruff, dependency consistency, JavaScript syntax, and Python and Jinja compilation checks passed for that checkpoint. The two public case sources were checked against the [claims ledger](CLAIMS.md).
- For this handoff, Docker Compose validated `.env.example` and resolved a single `db` service on `127.0.0.1:5432`. Bash and Fish loaded the example URL with both Unix and Windows line endings. The real `.env` is Git-ignored.

## Broken or unfinished

- Run the macOS and Windows setup on the receiving machines. The Docker Desktop instructions were checked against official documentation, and the verified live rehearsal was on Arch Linux.
- The jury laptop still needs a team browser rehearsal of the current voucher and demo-card flow, a backup recording, and a live screen-reader check.

## Exact next task

1. On the Arch rehearsal computer, sync `main` once this revision is shared. Follow the [platform setup](../README.md#2-install-and-start-docker) and restore the private `.env`. Use the [upgrade instructions](../README.md#upgrade-an-existing-local-postgresql-volume) if the computer already has a PostgreSQL volume from the previous release. Verify that the `db` service is healthy and the app can log in as `mind_core_app`.
2. Set up the Python environment and confirm the project’s .env includes DATABASE_URL. Migrate the database, then run `python -m backend.db seed` on a fresh volume and choose a shared demo sign-in password at the prompt. Start Flask, check `/health`, and sign in with a fictional account. The backup carries settings. The database volume, accounts, bookings, and fund are local to each computer.
3. Use the [sponsored booking walkthrough](../README.md#try-a-sponsored-booking) and the [claims ledger](CLAIMS.md). Create a fictional admin if needed, issue a first-session voucher to an eligible participant, check the fund balance, and rehearse the €1 simulated checkout. Record a backup run with fictional accounts.

## Decisions made since the last handoff

- Email and password changes and account closure require the current password and end all active sessions. Closing a profile preserves booking history and waits for active and future appointments to be resolved. The map keeps participant location at city level and accepts only a specialist's published office pin.
- Use one PostgreSQL Compose service on all three platforms. The tracked `.env.example` shows fictional values, and AGENTS.md documents that convention. Each computer uses its private `.env` and its own PostgreSQL volume.

## Environment

- Use Git, Python 3.14, and Docker Compose 2.23.1 or newer. On Linux use Docker Engine and the Compose CLI. On macOS and Windows use Docker Desktop. Arch verification used Python 3.14.10, Docker 29.10.1, Compose 5.8.1, PostgreSQL 18.7, and Chromium 158. See the [README](../README.md).
- The environment variables are `POSTGRES_PASSWORD`, `MIND_CORE_APP_PASSWORD`, and `DATABASE_URL`. The team has backed up the private `.env` for receiving computers. Flask reads `DATABASE_URL` from the project’s `.env`. Export it in the terminal only to override the file. Set a local demo sign-in password when seeding new fictional accounts.
- With the virtual environment active, run `python -m backend.db migrate`, `python -m backend.db seed` if the fictional accounts are missing, and `python -m unittest discover -s backend -v`. Start the app with `python -m flask --app backend.main run --host 127.0.0.1 --port 8000`.

## Git state

- Private repository `https://github.com/nhdimitrov23/liberhack.git`, branch `main`. The Mind Core rename started from the synced commit `536795d`. Compare `git rev-parse HEAD` and `git rev-parse origin/main` after saving and syncing.
- The latest pushed demo tag is `demo-ok-1` at `327badf4842e813d990b307aa12efee19d9a4b88`. Local-only items include `.env`, passwords, the Python virtual environment, and the PostgreSQL volume.

## Demo status

**Sponsored booking flow:** The voucher path passed PostgreSQL integration tests. Start Flask and follow the [README walkthrough](../README.md#try-a-sponsored-booking).

1. Sign in as a demo administrator, open `/admin/checkout`, and issue a first-session voucher to a fictional participant with no prior uncancelled booking.
2. Record the sponsor's starting balance and funded count. Sign in as the approved demo specialist and publish a future **Стандартен** slot in UTC.
3. Sign in as the voucher recipient, select the date and start time, and enter the code. Review the €1 total, then select **Попълни демо карта** and **Плати 1 €**. Check the confirmed receipt and the entry under **Вашите резервации**.
4. With one seeded sponsor, verify the balance drops by €40 and the funded count rises by one. If several sponsors cover the booking, check their combined €40 debit.

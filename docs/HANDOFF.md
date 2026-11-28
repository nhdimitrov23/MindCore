# Session handoff

## Where we are

Dead Air has the M1 database foundation. The app still serves the Bulgarian health page, and FastAPI's `/health` checks the API only. The PostgreSQL 18.7 Docker database is running and verified on Arch Linux.

## Works and verified

- The production frontend build, backend Ruff lint, and `pip check` passed on Arch with Node.js 24.22.3, npm 12.2.3, and Python 3.14.10. The API returned HTTP 200 with the expected JSON and CORS header. Chromium showed the correct Bulgarian status with FastAPI running and stopped.
- An isolated native PostgreSQL 18.7 instance accepted a password-authenticated host connection on `127.0.0.1:5432` as the dedicated, non-superuser `dead_air_app` on `dead_air`. The migration ran once and applied zero files on the next run.
- The three database integration tests passed. The tests refused the wrong database and ran in a temporary schema that was removed. CLI verification also rejected the bootstrap role and confirmed that seed reruns preserve the changed fund balance, password hashes, and existing rows. PostgreSQL rejected a second booking for one slot.
- Docker Compose validation passed and the operator confirmed the container was healthy. A live host connection as the dedicated role passed. The M1 migration applied to the container, its second run did nothing, and all three integration tests passed against the container.

## Broken or unfinished

- The persistent demo accounts still need an operator-chosen password via the seed command in the [README](../README.md). The integration tests provision and remove their own fictional seed data.
- Sign-in, server-side role checks, slot publishing, booking, and the sponsor workflow are later milestones.

## Exact next task

1. Run the persistent demo seed using the operator's chosen demo account password when the demo accounts are needed. The live migration, rerun, and integration tests are already verified.
2. Once M1 is accepted and M2 is approved, implement seeded sign-in with server-side sessions and role checks, specialist slot publishing, and person reservations. The M2 estimate is 5 hours. Verify that all three roles can sign in, unauthorized access is rejected, one valid reservation succeeds, and a second reservation fails. Use the scope in [the approved specification](SPEC.md).

## Environment

- Compose reads `POSTGRES_PASSWORD` for its admin and `DEAD_AIR_APP_PASSWORD` for the app role. `DATABASE_URL` is for the backend and must use the dedicated application role. `FRONTEND_ORIGIN` and `NEXT_PUBLIC_API_URL` have local defaults.
- The application driver is Psycopg 3.3.9 with its binary wheel. Ruff 0.17.6 was installed locally for linting. The seed uses only fictional accounts and simulated cents.
- Keep the database on loopback, use a fresh local volume on first setup, and never replace an existing volume without checking with the operator.

## Git state and demo

- Shared branch `main`. M1 started from `07b8292a2f1a148da54845d3294c6975c84a9373`; `demo-ok-1` remains the verified foundation checkpoint. M1 changes were left unstaged for review.
- The foundation health page works on Arch. The full booking and sponsor demo is pending M2 and M3.

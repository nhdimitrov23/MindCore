# Decisions

| Date | Decision | Reason |
| --- | --- | --- |
| 2026-11-28 | Use the documented Bulgarian access case and seeded demo accounts and transactions. | The team confirmed organizer acceptance of labelled simulated workflow data grounded in a real Bulgarian case. |
| 2026-11-28 | Cover four booking types, with one sponsored booking as the live walkthrough. | The team wants all four types. One shared flow keeps the demonstration focused. |
| 2026-11-28 | Use a simulated €40 sponsor debit and treat the €1 participant fee separately. | Shows the fund accounting without suggesting a real provider rate or proven operating model. |
| 2026-11-28 | Run PostgreSQL in Docker from M1. Pause setup on Computer #1 and continue development and demo validation on Arch Linux. | Both platforms can use the same pinned image. Provision the database and secrets locally on the active laptop. |
| 2026-11-28 | Follow the team's six-build roadmap and reduce the estimates to fit the remaining time. | This preserves the sequence of work and the six-hour freeze before submission. |
| 2026-11-28 | Use seeded adult accounts and structured inputs. Defer unstructured requests and real verification. | The prototype can prove its coordination flow without collecting sensitive information. |
| 2026-11-28 | Make M1 database-only. Put login, role enforcement, and the slot workflow in M2. | The receiving computer can establish and verify the database before starting the app features. |
| 2026-11-28 | Keep one PostgreSQL Compose service and named volume. On an empty volume it creates the app database and assigns ownership to a dedicated non-superuser role. | Makes local setup repeatable and preserves initialized volumes between starts. |
| 2026-11-28 | Run database regression tests in a disposable schema inside the app database. | Tests migrations, seeding, and constraints on the same PostgreSQL instance without changing persistent demo accounts or balances. |
| 2026-11-28 | Use Flask for the backend HTTP server and retain Pydantic validation. | The team selected Flask. The frontend keeps the existing health endpoint and PostgreSQL setup. |
| 2026-11-28 | Serve the UI, CSS, and JSON routes from one Flask process using Jinja templates. | One Python workflow serves both the page and API from the same origin. |
| 2026-11-28 | Use opaque PostgreSQL-backed web sessions with separate form protection. | Sessions can expire or be revoked, and the API gets identity and role from a database lookup rather than form inputs. |
| 2026-11-28 | M2 demonstrates a standard appointment with UTC times. | The specialist and person can complete one booking using the existing unique constraint. The funding transaction and additional types follow in M3. |
| 2026-11-28 | Use one transaction for sponsored reservations, the shared fund debit, and the funding ledger. Scope sponsor totals to the signed-in account. | Prevents partial or double charges and keeps participant details out of sponsor views. |
| 2026-11-28 | Mark sponsored slots as unavailable when the fund cannot cover them. | The page reflects the current balance, and the transaction guard covers stale pages and simultaneous bookings. |
| 2026-11-28 | Show and focus a confirmation after a successful publish or reservation. Animate its appearance only when the browser allows motion. | The demo makes the result of each action clear and respects the user's motion preference. |
| 2026-11-28 | Filter available slots by UTC start date and booking type. Keep the selected filters after a successful booking. | UTC matches the publish form and displayed times. Participants can continue browsing while seeing their new reservation. |
| 2026-11-28 | Keep confirmation text fully opaque throughout the slide animation. | The confirmation stays readable from its first frame and remains still when reduced motion is enabled. |
| 2026-11-28 | Limit participant discovery to a city. Specialists choose the public office address and pin. | Enables proximity sorting without collecting a participant's home street address. |
| 2026-11-28 | Offer an optional bookable-slots filter on the specialist map and directory. | Uses the booking calendar's availability and funding rules while keeping the full approved directory browsable. |
| 2026-11-28 | Reauthenticate and revoke all sessions after a participant or specialist changes sign-in details or closes their account. Close by disabling access when there are no upcoming or ongoing bookings. | Protects sensitive actions, preserves booking and funding records, and lets participants and specialists resolve existing appointments before closing. |
| 2026-11-29 | Snapshot the reviewed office on in-person bookings. Recover old addresses only from approved review history dated by the recorded booking time. | Keeps profile moves out of existing reservations and makes uncertain locations visible. |
| 2026-11-29 | Resolve unused visits explicitly on specialist removal. Prorate each recorded contribution and retain the original purchase and fund entries. | Participants can see their simulated refund and unused support returns to the funds which supplied it. |
| 2026-11-29 | Bind started public donations to a browser-specific token kept across account changes. Treat drafts as signed form data. | Signing in still rotates form protection, and browsing donation forms keeps existing checkouts accessible to the same browser. |
| 2026-11-29 | Hold unused first-visit support until the voucher expires or an uncancelled visit starts. | A future visit can still be cancelled. Once it starts the unused hold and active offer no longer block other support. |
| 2026-11-29 | Rename the app and its setup identifiers to Mind Core. Upgrade existing database volumes in place and update seeded login addresses through a migration. | Keeps the product name consistent and preserves account, booking, and funding records. |

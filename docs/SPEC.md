# Approved specification

## Demo

1. A seeded specialist signs in and publishes a sponsored appointment.
2. A seeded adult signs in, sees the four booking types, and books the sponsored appointment. The app confirms the booking and records the simulated charge and funding in one transaction.
3. A seeded sponsor signs in and sees the available fund balance decrease by €40 and the funded-booking count increase by one. The sponsor sees aggregate figures.

## Scope

| Simulated booking type | Person pays | Specialist receives | Funding source |
| --- | ---: | ---: | --- |
| Standard | €40 | €40 | Person |
| Reduced | €20 | €20 | Person |
| Sponsored | €1 | €40 | Shared fund covers the specialist payment. The €1 is a proposed platform fee. |
| Specialist-donated | €0 | €0 | Specialist volunteers the time. |

All four types use the same reservation workflow. Standard and reduced amounts go fully to the specialist. Only sponsored reservations debit the shared fund or increase the funded-booking count. All amounts and money movements are simulated. Use equal-duration slots when comparing Standard and Reduced in the demo.

- **Must have.** Seeded login for person, specialist, and sponsor, published availability, booking confirmation, sponsor totals, and Bulgarian interface copy. Handle loading, empty, and error states. Support keyboard access, visible focus, contrast, and reduced motion.
- **Homepage and registration.** The Bulgarian homepage explains Dead Air and links to sign-in and registration. Registration requires an email, a password of at least eight characters, and an 18+ declaration. It offers participant and therapist accounts. Therapist accounts require approval before publishing. Age and email verification are outside this release.
- **Profiles and roles.** Participants and therapists can edit their profile. A public directory lists approved therapists. Therapists with public office addresses can place a pin on the map from their profiles. Sponsor dashboards show the sponsor's own balance and aggregate activity.
- **Administration.** Create the first administrator locally. Admins can manage therapist and volunteer applications, see upcoming appointment metadata, create sponsors, adjust and audit their simulated balances, and remove accounts. Deactivation preserves linked history.
- **Coordination.** Participants can request another time from a therapist and book a proposed slot. Therapists see their booked participants and times and can cancel upcoming slots. Cancelling an appointment preserves booking history and restores simulated sponsor contributions. Participants and therapists can exchange scheduling messages on a shared booking. Psychology students can apply to volunteer and view their own application status.
- **Browsing.** Participants can filter available slots by UTC start date, start time, therapist, and booking type, or check other therapists at the same time. Standard and reduced rates have a dedicated comparison page. The help page explains sign-in, booking, and what the simulated fund covers.
- **Should have.** A repeatable demo reset and an appointment format filter if format is added to the slot data.
- **Later.** Public launch, live payments, real specialist verification, anonymous requests, delivery of therapy by trainees, recurring subsidies, and validation of the funding model. Therapy delivery, diagnosis, chatbots, and emergency triage are outside the platform scope.

## Architecture and security

- One Flask application serves Jinja pages, plain CSS, and JSON routes. Use Pydantic for request validation and PostgreSQL in Docker for persistence. The next development computer and the local jury demo run Arch Linux. The README also documents Windows CMD setup.
- Hash account passwords, use server-side sessions, and check roles and ownership at the API. Retain fictional accounts for rehearsals. Keep credentials outside the repo and list variable names only in the environment template.
- Use a unique reservation constraint and one PostgreSQL transaction for the reservation and, when sponsored, the debits and ledger entries across active sponsor funds. Reject insufficient funds and overlapping attempts against the same slot.
- Return sponsor totals only. Chat is limited to members of the same booking and intended for coordination. Use fictional accounts, offices, applications, and conversations for rehearsal.
- Audit Python dependencies before the final submission. Keep `/health` working across milestones.

## Milestones

| Milestone | Estimated hours | Acceptance |
| --- | ---: | --- |
| M1 Database foundation | 3 | PostgreSQL runs in Docker on Arch. A dedicated application role connects, migrations and fictional seeding are repeatable, and the initial constraints pass database tests. |
| M2 Accounts, slots and reservations | 5 | Three seeded roles can sign in and API role checks reject unauthorized access. A specialist can publish a slot, a person can reserve it, and a second reservation is rejected. |
| M3 Sponsor funding | 4 | All four types are bookable. A sponsored booking debits the fund once and updates aggregate sponsor figures. |
| M4 Interface and presentation | 2 | The main demo screens follow the design tokens and use motion only where it clarifies state. |
| M5 Browse and supporting pages | 1 | People can find the demo slot. Add basic specialist details and static supporting pages as time allows. |
| M6 Verification and demo setup | 3 | Security, accessibility, and claim checks pass. The final README and local Arch Linux setup are verified with the demo flow. |
| Freeze and rehearsal | 6 | Stabilize the build and rehearse from a clean seed. Prepare a backup demo recording. |

Target feature completion by 07:00 Bulgarian time on Sunday. Reserve 07:00–13:00 for stabilization and rehearsal before the repository submission deadline.

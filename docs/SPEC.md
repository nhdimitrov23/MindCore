# Approved specification

## Demo

1. An administrator can review a participant’s private request for funding and issue an account-bound first-session voucher or course discount. For a rehearsal, an administrator can also issue a voucher directly. The seeded specialist publishes a future standard appointment.
2. The participant finds the appointment on the UTC calendar, applies the voucher, and confirms the simulated €1 checkout. The app records the booking, charge, and funding in one transaction and shows a receipt.
3. With one seeded sponsor, the sponsor dashboard shows a €40 drop in the available balance and one additional funded booking. When multiple sponsors contribute, their combined debit is €40.

## Scope

| Simulated booking type | Person pays before optional discounts | Specialist receives | Session funding |
| --- | ---: | ---: | --- |
| Standard | €40 | €40 | Person |
| Reduced | €20 | €20 | Person |
| Standard with first-session voucher | €1 commitment fee | €40 | Shared sponsor funds |
| Specialist-donated with first-session voucher | €1 | €0 | Specialist volunteers the time. |

The €1 commitment fee applies only to a first-session voucher, including a voucher redeemed on a donated appointment. Redeemed package visits are €0 at booking. The pooled budget covers eligible first-session vouchers and course discounts. An unused first-session voucher releases its hold once an uncancelled appointment starts and makes the voucher permanently inapplicable. All amounts and money movements are simulated. Use equal-duration slots when comparing Standard and Reduced in the demo.

- **Must have.** Seeded login for person, specialist, and sponsor, published availability, booking confirmation, sponsor totals, and Bulgarian interface copy. Handle loading, empty, and error states. Support keyboard access, visible focus, contrast, and reduced motion.
- **Homepage and registration.** The Bulgarian homepage explains Mind Core and links to sign-in and registration. Registration requires an email, a password of at least eight characters, and an 18+ declaration. It offers participant accounts, therapist accounts, and volunteer applications. Therapist accounts require approval before publishing. Age and email verification are outside this release.
- **Profiles and roles.** Participants and therapists can edit their profile, change email or password, and close the account after confirming their password. Closure disables access and preserves records. An ongoing or upcoming confirmed booking must be resolved before closure. The public catalogue lists approved therapists with links to individual profiles and bookable hours. The office map and catalogue are scoped to Burgas and can filter by upcoming slots. In-person bookings keep the city, office address, and directions shown at checkout. An office change before confirmation requires a fresh review. Legacy bookings recover details from a prior approved review when available. Otherwise the participant is asked to confirm the location with the specialist. Therapists can publish an office address and pin. Sponsor dashboards show the sponsor's own balance and aggregate activity.
- **Administration.** Create the first administrator locally. Admins can manage therapist and volunteer applications, see upcoming appointment metadata, create sponsors, adjust and audit their simulated balances, and remove accounts. Deactivation preserves linked history. When a specialist or participant has unused prepaid visits, closure is blocked until an administrator explicitly resolves them. The administrator can record a participant's simulated refund before self-closure or resolve it during removal. Calculate the refund from recorded payments less completed visit payouts, allocated among the original payers in whole cents. If a specialist becomes unavailable through account closure, support for their courses ends and the participant can apply again.
- **Coordination.** Participants can request another time from a therapist and book a proposed slot. Therapists see their booked participants and times and can cancel upcoming slots. Cancelling an appointment preserves booking history and restores simulated sponsor contributions. Participants and therapists can exchange scheduling messages on a shared booking. Psychology students can apply to volunteer and view their own application status.
- **Browsing.** Participants can filter available slots by UTC start date, start time, therapist, meeting format, and booking type. Administrators approve therapist qualifications and subsequent public profile edits. In-person listings can include directions. Approved volunteer applicants can opt into a separate public list.
- **Anonymous matching.** Participants choose a therapy topic and add a short fictional description for the rehearsal. Approved specialists see the request under a random number and can make an offer. Participants review profiles and accept or decline. Closing a request clears the description.
- **Should have.** A repeatable demo reset.
- **Later.** Public launch, live payments, real specialist verification, delivery of therapy by trainees, recurring subsidies, and validation of the funding model. Therapy delivery, diagnosis, chatbots, and emergency triage are outside the platform scope.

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

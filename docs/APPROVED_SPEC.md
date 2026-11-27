# Approved specification

## Scope

**Fine Print — The People’s Firewall** helps consumers compare a subscription advertisement with the pricing terms for the same offer. The current milestone is a local tool for pasted Bulgarian or English excerpts. Selecting and rehearsing the judge demo is a later step.

| Feature | Required behavior |
| --- | --- |
| Claim comparison | Show the advertised promise beside the corresponding terms. Report whether the prices match, the terms add a condition, the prices conflict, or the evidence is insufficient. Every shown excerpt comes from the pasted text. |
| Personal rules | Save and edit the rule against recurring charges or a maximum monthly price in euros. Apply selected rules separately from the claim comparison. |
| Editable follow-up | Prepare one question or proposed change using relevant wording from the review. The consumer can edit it and copy it for their own use. |

The billing checks cover clearly stated monthly euro prices and what happens when a promotion ends. The roadmap includes photo scanning, the broader power-imbalance score, and community contributions.

## Experience and design

- Open in English and offer a visible EN / BG switch. Remember the interface preference across reloads. Keep the review on screen when the language changes.
- Accept both input languages independently of the interface setting. Preserve quotations as written and show explanations in the selected interface language.
- Lead with the two sources in a print-inspired layout. Use typographic hierarchy and color to help readers connect findings with their evidence. Stack the sources on narrow screens and support keyboard access and reduced motion.
- Keep pasted text and any edited follow-up in the current review session.

## Acceptance

- Both existing Bulgarian reference cases retain their expected personal-rule results. English excerpts and mixed-language source pairs are covered by the backend checks.
- Separate a disclosed charge from a price contradiction. Leave incomplete, ambiguous, or mismatched source pairs inconclusive. Clicking evidence selects the exact substring in the original input.
- An editable follow-up contains the supporting excerpts. The language switch preserves the inputs and results, and a reload restores the language and rules.
- Pass backend regression checks, frontend lint, and the production build. Verify the live page with keyboard navigation and at a narrow viewport.

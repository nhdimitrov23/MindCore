# Approved specification

## Scope

**Fine Print — The People’s Firewall** helps Bulgarian consumers check subscription add-ons against their own rules. The first milestone is a local laptop demo with pasted text and three working features.

| Feature | Required behavior |
| --- | --- |
| Personal Constitution | Save and edit a rule against recurring charges after a promotion or a maximum monthly add-on price in euros. Restore the saved rules on reload. |
| Interrogation | Accept pasted ad and terms text in separate inputs. Show the advertised promise next to the applicable billing detail and link the result to exact excerpts. |
| Reverse Test | Show whether each selected rule is met, conflicts with the offer, or has insufficient evidence. Recompute when the user runs the test with a changed rule or source text. |

The product roadmap includes photo scanning, Butterfly Effect, Counter-Contract, and Resistance Network.

## Experience and design

- Use Bulgarian for the product interface. Start with **„Моите условия“**, place the ad and terms side by side on wide screens, and put the verdict and its evidence below. Stack the panels on small screens.
- Give the screen a cinematic 3D treatment with perspective, layered surfaces, and directional light. Keep editable text, controls, and evidence on front-facing surfaces with strong contrast.
- Keep motion brief and tied to the result. Selecting a finding highlights its supporting excerpt. Respect reduced-motion preferences and pair every verdict color with a readable label.
- Use visible keyboard focus and large type for projection.

## Acceptance

- The real Vivacom example conflicts with the rule against recurring charges. The real A1 Уча.се example meets it. Show the evidence and applicable offer for each.
- Compare supported monthly add-on prices to the user's euro cap. Changed inputs produce a freshly computed result. Missing, ambiguous, or mismatched evidence produces **„Недостатъчно данни“**.
- Verify keyboard operation, saved rules across a reload, and session-only handling of pasted offer text.
- Pass backend checks, frontend lint, production build, and a clean-clone laptop rehearsal. Reserve three hours for checks, fixes, and rehearsal before the Sunday submission deadline.

# Design

Punk-zine register: a hand-made, photocopied zine that is loud but caring. Three colours only, plus the alert colour for emergency resources and the pink of the logo mark.

```css
:root {
  --ink: #111111;      /* dominant background */
  --paper: #F3F2EC;    /* paper sections, cards */
  --signal: #C8FF1A;   /* text only on ink; on paper only as a fill behind ink text */
  --static: #F3F2ECB3; /* secondary text on ink */
  --alert: #FF4A3D;    /* emergency resources only, always with icon and text */
  --brand-pink: #FF2E93; /* logo mark only, matching the deck's title slide */
}
[data-register="loud"] { background: grain, var(--ink); color: var(--paper); }
[data-register="calm"] { background: grain, var(--paper); color: var(--ink); }
```

Semi-transparent versions of ink, paper and signal are allowed for grain, tape and secondary text. Never set signal text on paper.

## Logo

The header brand repeats the deck's title slide: MIND over CORE as eight tilted ransom tiles in mixed serif, sans and mono, with hard pink offset shadows and two tape strips. The link's accessible name is "Mind Core".

## Type

Self-hosted from `backend/static/fonts/` (SIL OFL 1.1, Cyrillic and Latin subsets):

- Dela Gothic One: heavy headlines (`--font-display`)
- Caveat: handwritten notes and scribbles (`--font-marker`)
- IBM Plex Mono: typewriter labels, navigation, homepage body (`--font-type`)
- Rubik Mono One: step numbers and stamps (`--font-stamp`)
- IBM Plex Sans (system fallback): body text in forms and workspaces

## Pieces

Dot grain on both registers, tape strips, hard offset shadows (no blur, no radius), torn clip-path edges, dashed borders, slight tilts that straighten on hover. The homepage alternates dark and light sections: hero, marquee band, about, how it works, notes, footer.

## Motion and accessibility

Motion is CSS-only: stop-motion jitter with `steps()`, slow spins, sways, self-drawing SVG strokes, the stamp slam and the marquee. `prefers-reduced-motion: reduce` turns every animation off and shows the resting state. Decorative collage pieces are `aria-hidden`. Touch targets are at least 44px and text contrast is at least 4.5:1.

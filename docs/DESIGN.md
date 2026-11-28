# Design

```css
:root {
  --ink: #0B0B0C;
  --paper: #F2EFE8;
  --signal: #C6FF3D;   /* dark backgrounds, or as a fill behind ink text */
  --static: #9A9A9A;   /* secondary text on ink */
  --alert: #FF4A3D;    /* emergency resources only, always with icon and text */
}
[data-register="loud"] { background: var(--ink); color: var(--paper); }
[data-register="calm"] { background: var(--paper); color: var(--ink); }
```

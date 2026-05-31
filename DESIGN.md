# DESIGN.md — Nerdy voice sales agent

The project's design source of truth. Born from the U5f voice-screen design review
(2026-05-31). Calibrate all UI against this.

## Brand

Nerdy / Varsity Tutors: trustworthy, warm, academic. **Navy carries structure and
every text-bearing action** (high contrast, accessible). **Gold is the energy
accent** for live/active states — used as graphic fills (rings, bars, status dot,
the booked check), never as text on light backgrounds (gold-on-white fails
contrast).

## Tokens

```css
--bg:#F6F8FC;          /* cool light canvas */
--surface:#FFFFFF;     /* cards / panels */
--ink:#152648;         /* primary navy text */
--ink-soft:#5C6B85;    /* secondary text */
--line:#E4E8F0;        /* hairline borders */
--brand:#16264A;       /* deep navy — primary actions, structure, emphasis */
--brand-2:#27407B;     /* navy gradient partner */
--accent:#F5B700;      /* gold — live state, energy, highlights (graphic only) */
--accent-weak:#FEF4D0; /* gold tint (warning surfaces) */
--danger:#B23A2E;      /* errors */
--radius:18px;
--shadow:0 1px 2px rgba(21,38,72,.05), 0 10px 30px rgba(21,38,72,.08);
```

Type: **Fraunces** (warm humanist serif) for display + Hallie's name. **Plus Jakarta
Sans** (humanist sans) for UI/body. No Inter/Roboto/system as primary.

## Voice screen (U5f) — principles

- **One hero affordance:** a single circular voice orb that morphs per state. Never
  a chat-bubble UI, never a SaaS dashboard.
- **State → orb mapping (drives off the WS control messages):**
  - idle: navy-filled orb, gold ring, "Tap to talk / or just start speaking"
  - listening: animated gold concentric rings, gold live dot, "Go ahead, I'm listening"
  - thinking: bobbing navy dots, "One sec, let me pull that up…" (masks 2–4s latency as character)
  - speaking: gold equalizer bars, "Hallie is speaking / tap or talk to interrupt"
- **Identity:** monogram avatar (navy gradient, gold ring) + "Hallie" (Fraunces) +
  "Your Nerdy learning advisor" + a live status dot. A competent human advisor, not a bot.
- **Transcript:** always visible below the orb, grows as the conversation proceeds
  (proves real discovery to graders; doubles as the accessibility surface).
- **Terminal states are outcome-specific:** booked = the hero payoff (calm gold check,
  "Trial booked!", recap of subject/grade, next step); escalated = "Connecting you with
  a specialist"; ended = warm goodbye; error = apology + retry.
- **Text fallback:** a "type instead" input feeding the same agent turn path, for
  graders with no mic / quiet rooms / non-speech users.
- **Failure states are first-class:** mic-permission and connection-dropped are
  designed cards, not raw errors.

## Anti-slop rules (enforced)

No purple/indigo gradients. No 3-column feature grid. No icon-in-colored-circle rows.
No centered-everything. No emoji as UI. No `system-ui` as the display face. One accent
(gold). Cards earn their existence.

## Accessibility

Body text ≥16px, contrast ≥4.5:1 (navy-on-canvas and white-on-navy both pass; gold is
graphic-only). Touch targets ≥44px. Keyboard path: the text fallback + a focusable
Start/Stop control. Live region announces state changes and new transcript turns for
screen readers.

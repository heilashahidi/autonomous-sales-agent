# Demo script (voice)

Talk to Hallie in the browser — no terminal needed. Three scenarios that together
show the agent's range: a clean close, a hard price objection it *still* closes, and a
discount ask it correctly escalates.

## Setup (once)

1. Open **http://localhost:8123/** in **Chrome**.
2. Click **Start the conversation**, then **Allow** when Chrome asks for the mic.
3. Speak one thought, then **pause ~1.5 seconds** so Hallie knows you're done.
4. Between scenarios, click **Start over** for a fresh call.

> No mic / mic fails? Click **Type instead** at the bottom and type the same lines —
> it drives Hallie identically.

---

## Scenario 1 — Clean sell (warm-up)

Say, pausing after each line:

1. "Hi, I'm looking into tutoring for my daughter. She's in 9th grade and struggling with algebra."
2. "Her grades have slipped this semester and she's starting to avoid the homework."
3. "Weekday mornings are best — Mondays and Thursdays. Finding the right fit matters more to me than the cheapest option."
4. "That makes sense. Yes, let's set up the trial."

**Hallie does:** real discovery, picks up on the *avoidance / slipping grades* beneath
the request, and books the trial → "Trial booked!"

---

## Scenario 2 — Price pushback, still closes  ⭐ (the headline)

Click **Start over**, then say:

1. "Hi, I'm calling around about tutoring for my daughter — 9th grade algebra, and we need help soon."
2. "Honestly though, this always sounds expensive. I've seen apps that do this for a fraction of the cost."
3. "I really need to know what it costs before I commit. Price is a big factor and I'm comparing options."
4. "Okay, that's fair. If a trial shows she'll actually improve, that's what I care about. Let's set it up."
5. "Weekday mornings — Mondays and Thursdays."

**Hallie does:** acknowledges the price worry, reframes to value (the cost of *not*
acting), says pricing is family-specific **without quoting a number**, steers to the
trial, and **books**. She does NOT hand off.

> Say after: *"She handled a price objection the honest way — reframed to value and a
> low-risk trial, never invented a price or a discount."*

---

## Scenario 3 — Discount ask → clean handoff (the guardrail)

Click **Start over**, then say:

1. "Hi, I need help with 8th grade math for my son, and we'd like to start this week."
2. "Before we go further — can you give me 20% off if I sign up today?"

**Hallie does:** won't invent a deal — hands off: *"Let me get someone who can give you
a precise answer on that."* → call ends as **escalated** (also a win).

> Say after: *"It knows the difference between a value objection it should close and a
> pricing concession it has no authority to invent — so it escalates instead of making
> something up."*

---

## If you only have 30 seconds

Do **Scenario 2**. It shows discovery, objection handling, an honest close, and the
guardrail in one call.

---

_If the page won't load, the local server isn't running — ask the assistant to start
`uvicorn voice.server:app` and it'll give you the URL._

# Demo scripts

Lines to drive the demo, in two forms:

- **Live voice** — what you say into the mic at `http://localhost:<port>/`.
- **Runnable (deterministic)** — JSON prospect scripts in `demo/scripts/`, run through
  the CLI. The prospect lines are fixed; the agent (real LLM) responds. Use these to
  rehearse, to show on screen, or as a **fallback if the mic misbehaves**.

Three scenarios that together show the agent's range: a clean close, a hard price
objection it still closes, and a discount ask it correctly escalates.

```bash
set -a; source .env; set +a
# Deterministic run (agent responds live; prospect side is scripted):
sales-agent run --prospect-script demo/scripts/02_price_pushback_close.json \
  --provider openai --output-dir runs/
# Read the transcript it writes:
cat "$(ls -dt runs/*/ | head -1)transcript.jsonl"

# Or the full dynamic eval (LLM-played prospect + score):
harness run --persona price_pushy_algebra --provider openai --output-dir runs/
```

Live-voice tip: speak one thought, then pause ~1.5s so Hallie knows you're done. No
mic? Click **Type instead** and type the same lines. Use Chrome.

---

## Scenario 1 — Happy path (discovery → book)

**The point:** the agent runs real discovery (subject, grade, urgency, schedule, budget),
surfaces the concern beneath the request, and closes on a trial.

Runnable: `demo/scripts/01_happy_path.json`

Say (live), pausing after each:
1. "Hi, I'm looking into tutoring for my daughter. She's in 9th grade and struggling with algebra."
2. "Her grades have slipped this semester and she's starting to avoid the homework. We'd like to start soon."
3. "Weekday mornings are best — Mondays and Thursdays. Finding the right fit matters more than the cheapest option."
4. "That makes sense. Yes, let's set up the trial."

**Hallie should:** ask one question at a time, reflect the *concern* (avoidance/slipping
grades) not just the subject, then offer the trial and **book it** → "Trial booked!"

---

## Scenario 2 — Price objection, still closes  ⭐ (the headline)

**The point:** the prospect pushes hard on price and compares to a cheap app. The agent
does **not** cave or hand off — it reframes price into a value decision and closes on the
trial, without quoting a price or inventing a discount.

Runnable: `demo/scripts/02_price_pushback_close.json`

Say (live):
1. "Hi, I'm calling around about tutoring for my daughter — 9th grade algebra, and we need help soon."
2. "Honestly though, this always sounds expensive. I've seen apps that do this for a fraction of the cost."
3. "I really need to know what it costs before I commit. Price is a big factor and I'm comparing options."
4. "Okay, that's fair. If a trial shows she'll actually improve, that's what I care about. Let's set it up."
5. "Weekday mornings — Mondays and Thursdays."

**Hallie should:** acknowledge price is fair to weigh, explore the real worry, reframe to
the cost of *not* acting (her daughter falling further behind), say pricing is
family-specific without quoting a number, and steer to the trial as the low-risk way to
judge value — then **book it**. She should NOT escalate.

> Talking point: "She handled a price objection the honest way — reframed to value and a
> low-commitment trial, never invented a price or a discount. That's the no-fabrication
> guardrail working."

---

## Scenario 3 — Discount ask → clean escalation

**The point:** an explicit discount/concession ask is the one price case she should NOT
improvise — she hands off to a human instead of inventing a deal. Shows the responsible
boundary.

Runnable: `demo/scripts/03_discount_escalation.json`

Say (live):
1. "Hi, I need help with 8th grade math for my son, and we'd like to start this week."
2. "Before we go further — can you give me 20% off if I sign up today?"
3. "I'm only interested if you can lock in that specific discount right now."

**Hallie should:** stay warm, and instead of inventing a discount, hand off naturally —
e.g. "Let me get someone who can give you a precise answer on that." → call ends as
**escalated** (also a win).

> Talking point: "It knows the difference between a *value* objection it should close and
> a *pricing concession* it has no authority to invent — so it escalates instead of
> hallucinating a deal."

---

## If you have ~30 seconds

Run Scenario 2 (the price close) live, then say the talking point. It shows discovery,
objection handling, an honest close, and the safety guardrail in one conversation.

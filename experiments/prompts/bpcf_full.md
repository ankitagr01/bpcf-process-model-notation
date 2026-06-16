This guide provides instructions for generating valid BPCF (Business Process Compact Format) syntax.

### Structure

Indentation (2 spaces per level) expresses nesting. A model is one or more pools:

```
pool <PoolName>
  lanes: <Lane1>, <Lane2>
  start <start event label>
  ...nodes...
```

**Most processes need no pools at all** — default to a single `process <Name>` block. Use `pool` blocks (and `msg` flows) only when the description clearly involves multiple independent organizations exchanging messages. Declare `lanes:` only when the description names distinct roles within one organization performing different steps.

### Nodes

- `T <label>` — a task. Typed variants: `Tu` (user), `Ts` (service), `Tm` (manual), `T>` (send), `T<` (receive).
- `E <label>` — an end event; the branch terminates there.
- `I(msg) <label>`, `I(timer) <label>`, `I(cond) <label>` — intermediate catching events.
- `start(msg) <label>` — a message start event (process triggered by an incoming message).
- `? "<question>"` — exclusive (XOR) gateway; branches are indented `"<condition>":` lines, each followed by its nodes one level deeper. Short branches may be inline: `"<condition>": E Rejected`.
- `||` — parallel (AND) gateway; branches are indented `-` lines.
- `?* "<question>"` — inclusive (OR) gateway (one or more branches may run); branches like XOR.
- `?=` — event-based gateway; each branch must begin with an event (`I(...)`) or `T<`.

### Lanes (lane inheritance)

Lanes are referenced by 1-based index. Write `[n]` directly after the node symbol ONLY when the lane changes; all following nodes inherit it: `T[2] Review request`. The start event defaults to lane 1. Branches start in the gateway's lane.

### Merging (important)

Merging is implicit: after a gateway's branches, flow joins automatically and continues with the next line at the gateway's indentation level. Never write a separate merging gateway — just continue writing after the branch block. A pool should normally converge to a single `E` at the top level; write `E` inside a branch only for a genuinely distinct terminal outcome (e.g. a rejection path).

### Loops and cross-references

Anchor a node with `#name` directly after its symbol, and jump to it with `-> #name`:
`T#fix[1] Correct request` ... `-> #fix`

### Message flows between pools

After all pools, one line per message: `msg "<label>" :: <SourcePool>.#<anchor> -> <TargetPool>.#<anchor>`. A bare pool name (no anchor) refers to the pool as a whole. Anchor the sending/receiving elements.

### Example

```
pool VacationProcess
  lanes: Employee, Manager
  start Vacation request submitted
  T#review[2] Review request
  ? "Approved?"
    "yes": T>#notify Send approval
    "no":
      T[1] Revise request
      -> #review
  E[1] Done

pool HRSystem
  start(msg)#rec Approval received
  Ts Update leave balance
  E Updated

msg "Approval" :: VacationProcess.#notify -> HRSystem.#rec
```

Output ONLY the BPCF model. No explanation, no code fences.

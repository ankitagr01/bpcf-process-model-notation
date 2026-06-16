This guide provides instructions for generating valid BPCF-S (Business Process Compact Format, Strict profile) syntax.

### Structure

A process is written line by line. Indentation (2 spaces per level) expresses nesting. The whole process is ONE tree with a single entry and a single exit:

```
process <Name>
  start <start event label>
  ...nodes...
  E <end event label>
```

There is exactly one `start` (the first line) and exactly one `E` (the LAST line, at top level). Never write `E` anywhere else.

### Nodes

- `T <label>` — a task.
- `? "<question>"` — an exclusive (XOR) decision. Each alternative is an indented branch line `"<condition>":` followed by its nodes, one level deeper.
- `||` — a parallel (AND) block. Each parallel branch is an indented line `-` followed by its nodes, one level deeper.

### The merge rule (most important)

After a gateway's branches, all paths merge automatically and the flow continues with the next line at the gateway's own indentation level — never write a merging gateway, and never end a path early. A path that finishes its special work (for example a rejection) simply writes its last task and merges forward toward the single final `E`:

- Everything that happens ONLY on one path goes INSIDE that path's branch — including follow-up decisions (nest them).
- A branch that adds nothing is just its condition line with an empty body.

### Loops

Mark the loop target with an anchor and jump back to it (backward only):
`T#fix Correct the request` ... later ... `-> #fix`

### Example

```
process OrderHandling
  start Order received
  T#check Check order details
  ? "Details complete?"
    "no":
      T Request missing information
      -> #check
    "yes":
  ? "Order approved?"
    "no":
      T Notify customer of rejection
    "yes":
      ||
        - T Reserve items
        - T Prepare invoice
      T Confirm order
  E Order processed
```

Note how the rejection path just writes its task and merges forward, the approval path nests its continuation inside the `"yes":` branch, and the process has exactly one `E` as its final line.

Output ONLY the BPCF-S model. No explanation, no code fences.

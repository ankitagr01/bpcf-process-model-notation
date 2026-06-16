This guide provides instructions for generating valid BPCF (Business Process Compact Format) syntax.

### Structure

A process is written line by line. Indentation (2 spaces per level) expresses nesting. Every model starts with:

```
process <Name>
  start <start event label>
  ...nodes...
```

### Nodes

- `T <label>` — a task.
- `E <label>` — an end event. A branch that reaches an end event terminates there.
- `? "<question>"` — an exclusive (XOR) gateway. Each alternative is an indented branch line `"<condition>":` followed by its nodes, indented one level deeper. A short branch may be written inline: `"<condition>": T <label>`.
- `||` — a parallel (AND) gateway. Each parallel branch is an indented line `-` followed by its nodes, indented one level deeper.

### Merging (important)

Merging is implicit: after a gateway's branches, the flow automatically joins and continues with the next line at the gateway's own indentation level. Never write a separate merging gateway — just continue writing after the branch block. The process should normally converge to a single `E` at the top level; write `E` inside a branch only for a genuinely distinct terminal outcome (e.g. a rejection path).

### Loops and cross-references

To jump back (a loop) or forward to an existing node, give that node an anchor and reference it:

- `T#fix Correct the request` — task carrying the anchor `#fix`
- `-> #fix` — jump to the anchored node.

### Example

```
process OrderHandling
  start Order received
  T#check Check order details
  ? "Order complete?"
    "no":
      T Request missing information
      -> #check
    "yes":
      ||
        - T Reserve items
        - T Prepare invoice
      T Confirm order
  E Order confirmed
```

(Note how the flow merges after the `?` block: the final `E` is back at the process level, so the surviving branch continues into it.)


### More examples

If-then (single branch, the "else" continues automatically) and a loop:

```
process InvoiceApproval
  start Invoice received
  T#entry Enter invoice data
  ? "Amount above limit?"
    "yes": Tu Get manager approval
  ? "Data correct?"
    "no":
      T Correct invoice data
      -> #entry
    "yes":
      T Post invoice
  E Invoice processed
```

Distinct terminal outcomes (a rejection path may end inside its branch):

```
process JobApplication
  start Application received
  T Screen application
  ? "Qualified?"
    "no": E Application rejected
    "yes":
      T Invite to interview
      ? "Hired?"
        "no": E Application rejected
        "yes": T Send offer
  E Candidate hired
```

Output ONLY the BPCF model. No explanation, no code fences.

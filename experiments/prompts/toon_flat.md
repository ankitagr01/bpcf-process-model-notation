This guide provides instructions for generating a process model in TOON (Token-Oriented Object Notation) tabular syntax.

### Structure

The model is two (optionally three) TOON tables. A table header is `name[count]{fields}:` and each row is an indented comma-separated line. Quote a cell with `"` only if it contains a comma or quote.

```
process: <Name>
elements[N]{id,type,name}:
  <id>,<type>,<name>
  ...
flows[M]{from,to,condition}:
  <from-id>,<to-id>,<condition or empty>
  ...
```

### Element rows

Give every element a short unique id (n1, n2, ...). Allowed types:
`start`, `end`, `task`, `xor`, `and` — and where needed: `user`, `service`, `manual`, `send`, `receive` (typed tasks), `start_msg`, `catch_msg`, `catch_timer`, `or`, `event_gw`.
The `name` is the label (for gateways: the decision question; for merging gateways leave it empty).

### Flow rows

One row per sequence flow, referencing element ids. Put branch conditions (e.g. `yes`, `no`) in the `condition` column of flows leaving an exclusive gateway; otherwise leave it empty. `[N]`/`[M]` must equal the number of rows.

If the model has pools/lanes, add a fourth element field `lane` (value `Pool/Lane`) and a `messages[K]{from,to,label}:` table for message flows.

### Example

```
process: Order Handling
elements[8]{id,type,name}:
  n1,start,Order received
  n2,task,Check order details
  n3,xor,Order complete?
  n4,task,Request missing information
  n5,and,
  n6,task,Reserve items
  n7,task,Prepare invoice
  n8,end,Order confirmed
flows[9]{from,to,condition}:
  n1,n2,
  n2,n3,
  n3,n4,no
  n4,n2,
  n3,n5,yes
  n5,n6,
  n5,n7,
  n6,n8,
  n7,n8,
```

Output ONLY the TOON model. No explanation, no code fences.

This guide provides instructions for generating a process model in TOON (Token-Oriented Object Notation) nested syntax.

### Structure

The model is a YAML-style nested document. Indentation is 2 spaces. The process is a list of steps executed in order:

```
process: <Name>
steps:
  - start: <start event label>
  - task: <task label>
  - ...
  - end: <end event label>
```

### Step types

- `- task: <label>` — a task. Typed variants use the same form: `- user:`, `- service:`, `- manual:`, `- send:`, `- receive:`.
- `- start: <label>` / `- end: <label>` — start and end events (`- start_msg:` for a message start).
- `- catch_msg: <label>`, `- catch_timer: <label>` — intermediate catching events.
- Exclusive gateway (XOR):

```
  - xor: <decision question>
    branches:
      - when: <condition 1>
        steps:
          - task: ...
      - when: <condition 2>
        steps:
          - end: ...
```

- Parallel gateway (AND): same shape with `- and:` and branches without `when`.
- Inclusive gateway (OR): `- or:` with `when` branches.

After a gateway's branches, flow merges automatically and continues with the next step in the parent list — do not add a merging step. A branch whose last step is an `end` terminates.

- Loop: `- goto: <id>` jumps to a step marked with `id`: 

```
  - task: Check order details
    id: check
  ...
          - goto: check
```

### Example

```
process: Order Handling
steps:
  - start: Order received
  - task: Check order details
    id: check
  - xor: Order complete?
    branches:
      - when: no
        steps:
          - task: Request missing information
          - goto: check
      - when: yes
        steps:
          - and:
            branches:
              - steps:
                  - task: Reserve items
              - steps:
                  - task: Prepare invoice
  - end: Order confirmed
```

Output ONLY the TOON model. No explanation, no code fences.

Your model should contain: one start event, one end event, the process tasks, and gateways that route the flow between them. A path from start to end represents one execution variant of the process.

### Tasks
Each unit of work in the process becomes one labeled task.

### Gateways
Gateways only control routing; they never perform work. There are two kinds:
- **Exclusive gateway (XOR):** placed where the process makes a decision and exactly one alternative continues. Each decision needs a splitting exclusive gateway, and the alternatives must later be reunited by a merging exclusive gateway.
- **Parallel gateway (AND):** placed where several tasks proceed simultaneously. All parallel paths must later synchronize at a merging parallel gateway before the process continues.

A split and its merge always come in matched pairs of the same gateway type.

### Events
Begin the model with a single start event (one outgoing flow, no incoming) and finish it with a single end event (one incoming flow, no outgoing).

### Do not
- create several start or end events;
- forget the merging gateway that closes a split;
- route branches straight into a task or event without merging them first.

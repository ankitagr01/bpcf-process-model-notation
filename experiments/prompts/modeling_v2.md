A process model consists of several tasks (units of work), gateways, exactly one start event, and one end event. Between the start and the end there are multiple tasks and alternative routes; each route through the model corresponds to one possible way the process can play out.

### Tasks

A task is a single unit of work carried out in the process. Every task carries a label.

### Gateways

Gateways steer how the work moves along the paths of the model. They are not work items themselves --- their only job is to split the flow or bring it back together. Two gateway types exist: exclusive and parallel.
Use a splitting exclusive gateway when a decision creates alternative paths after some task; exactly one of the outgoing paths will be taken. Afterwards, bring the flow back together with a merging exclusive gateway.
Use a splitting parallel gateway when several tasks should run at the same time after some task. Parallel work always ends in a synchronization point where all parallel paths must arrive before the process moves on; model it with a merging parallel gateway.
Every split must eventually be merged, and the merging gateway must be of the same type as the splitting one.

### Events

The start event marks where the process begins; it has exactly one outgoing flow and none incoming. The end event marks where the process finishes; it has exactly one incoming flow and none outgoing.

### Mistakes to Avoid

- Adding more than one start event or more than one end event.
- Leaving a split without its merging gateway.
- Merging branches directly into a task or event instead of a merging gateway.

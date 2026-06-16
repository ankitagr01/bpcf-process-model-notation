This guide provides instructions for generating valid PME (Process Model Elements) syntax.

### Basic Structure

PME documents should be structured as JSON with four main sections:

```json
{
    "tasks": [
        // Task elements go here
    ],
    "events": [
        // Event elements go here
    ],
    "gateways": [
        // Gateway elements go here
    ],
    "sequenceFlows": [
        // Sequence flow elements go here
    ]
}
```

### Process Elements

#### Tasks

```json
{
    "id": "Task_1",
    "name": "Record order in system",
    "type": "Task"
}
```

#### Events

##### Start Event

```json
{
    "id": "StartEvent_1",
    "name": "start",
    "type": "StartEvent"
}
```

##### End Event

```json
{
    "id": "EndEvent_1",
    "name": "end",
    "type": "EndEvent"
}
```

#### Gateways

##### Exclusive Gateway (XOR)

Used for decision points where only one path is chosen. Can be labeled with the decision name:

```json
{
    "id": "ExclusiveGateway_1",
    "name": "Decision?", 
    "type": "ExclusiveGateway"
}
```

##### Parallel Gateway (AND)

Used to create parallel paths or synchronize them:

```json
{
    "id": "ParallelGateway_1",
    "name": "",
    "type": "ParallelGateway"
}
```

#### Sequence Flows

Sequence flows connect elements and define the process flow:

```json
{
    "id": "SequenceFlow_1",
    "sourceRef": "StartEvent_1",
    "targetRef": "Task_1"
}
```

##### Conditional Sequence Flows

Sequence flows can include conditions for decision paths (typically after Exclusive gateways):

```json
{
    "id": "SequenceFlow_9",
    "sourceRef": "ExclusiveGateway_1",
    "targetRef": "Task_5",
    "condition": "rejected"
}
```

### Element IDs

Element IDs should follow these rules:
- Must start with the element type followed by an underscore (e.g., `Task_`, `StartEvent_`).
- Must use a unique counter based on the element type (e.g., `ExclusiveGateway_1`, `ExclusiveGateway_2`).

### Formatting Example

Here's a simple example of a PME process with a start event, tasks, exclusive gateways, and an end event:

```json
{
    "tasks": [
        {
            "id": "Task_1",
            "name": "Do something",
            "type": "Task"
        },
        {
            "id": "Task_2",
            "name": "Do task",
            "type": "Task"
        }
    ],
    "events": [
        {
            "id": "StartEvent_1",
            "name": "start",
            "type": "StartEvent"
        },
        {
            "id": "EndEvent_1",
            "name": "end",
            "type": "EndEvent"
        }
    ],
    "gateways": [
        {
            "id": "ExclusiveGateway_1",
            "name": "Decision?",
            "type": "ExclusiveGateway"
        },
        {
            "id": "ExclusiveGateway_2",
            "name": "",
            "type": "ExclusiveGateway"
        }
    ],
    "sequenceFlows": [
        {
            "id": "SequenceFlow_1",
            "sourceRef": "StartEvent_1",
            "targetRef": "Task_1"
        },
        {
            "id": "SequenceFlow_2",
            "sourceRef": "Task_1",
            "targetRef": "ExclusiveGateway_1"
        },
        {
            "id": "SequenceFlow_3",
            "sourceRef": "ExclusiveGateway_1",
            "targetRef": "Task_2",
            "condition": "Yes"
        },
        {
            "id": "SequenceFlow_4",
            "sourceRef": "ExclusiveGateway_1",
            "targetRef": "ExclusiveGateway_2",
            "condition": "No"
        },
        {
            "id": "SequenceFlow_5",
            "sourceRef": "Task_2",
            "targetRef": "ExclusiveGateway_2"
        },
        {
            "id": "SequenceFlow_6",
            "sourceRef": "ExclusiveGateway_2",
            "targetRef": "EndEvent_1"
        }
    ]
}
```

### Extended Elements (use only where the description requires them)

Typed tasks use the same structure with `type` set to `User`, `Service`, `Manual`, `Send`, or `Receive`. Typed events: `StartMessageEvent`, `IntermediateMessageEventCatching`, `IntermediateTimerEvent`. Additional gateways: `InclusiveGateway`, `EventBasedGateway`.

#### Pools and Lanes

If (and only if) the description clearly involves multiple independent organizations, add a `pools` section and reference each element in its pool or lane:

```json
"pools": [
    {
        "id": "Pool_1",
        "name": "Supplier",
        "lanes": [
            {"name": "Sales", "elemRefs": ["Task_1", "Task_2"]},
            {"name": "Warehouse", "elemRefs": ["Task_3"]}
        ],
        "elemRefs": []
    }
]
```

Pools without internal lanes list their elements directly in the pool's `elemRefs`.

#### Message Flows

Messages exchanged between pools go in a `messageFlows` section; endpoints are element ids (or a pool id for black-box pools):

```json
"messageFlows": [
    {"id": "MessageFlow_1", "sourceRef": "Task_2", "targetRef": "StartMessageEvent_2", "message": "Order"}
]
```

Most processes involve a single organization: in that case output `"pools": []` and `"messageFlows": []`.

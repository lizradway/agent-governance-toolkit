# Strands Agents with native ACS governance

This example shows the Strands Agents adapter consuming an `AgentControl` directly.
It exercises the same input mediation used by the Strands `InterventionHandler`
without requiring an LLM credential.

## Run

```bash
pip install -e "agent-governance-python/agt-policies"
pip install -e "agent-governance-python/agent-os"
pip install strands-agents
python examples/strands-governed/getting_started.py
```

Expected output includes one allowed request and one denied prompt-injection
request.

## Integration pattern

```python
from strands import Agent
from agent_control_specification import AgentControl
from agent_os.integrations.strands_adapter import StrandsKernel

runtime = AgentControl.from_path("policies/manifest.yaml")
kernel = StrandsKernel(runtime=runtime)
handler = kernel.as_intervention_handler()

agent = Agent(tools=[...], interventions=[handler])
result = agent("Search for documents")

runtime.close()
```

The manifest owns policy decisions, transforms, and approvals. The Strands
`InterventionHandler` maps AGT verdicts to `Proceed`/`Deny`/`Guide` actions
that the agent loop enforces before tool execution.

## Why Strands

Strands Agents has a first-class `InterventionHandler` interface with typed
action returns (`Proceed`, `Deny`, `Guide`). This maps 1:1 to AGT's policy
decisions without requiring hooks, monkey-patching, or middleware — enforcement
is structural and deterministic.

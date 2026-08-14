# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.
"""Strands Agents integration backed by a required native ACS runtime.

Maps AGT policy decisions to Strands intervention actions (Proceed/Deny/Guide)
through a native ``InterventionHandler`` that enforces governance before each
tool call.
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)

from ._native_adapter_runtime import (
    AdapterResult,
    AdapterRuntime,
)
from .base import (
    get_adapter_runtime,
    BaseIntegration,
    GovernanceEventType,
    PolicyViolationError,
)

try:
    from strands.hooks.events import BeforeToolCallEvent
    from strands.interventions.actions import Deny, Guide, Proceed
    from strands.interventions.handler import InterventionHandler, OnError

    _STRANDS_AVAILABLE = True
except ImportError:
    _STRANDS_AVAILABLE = False


class GovernanceInterventionHandler:
    """Strands ``InterventionHandler`` that enforces AGT policies.

    Evaluates the ``pre_tool_call`` intervention point before each tool
    execution and maps the decision to the corresponding Strands action.
    """

    def __init__(self, kernel: "StrandsKernel", name: str = "governance"):
        if not _STRANDS_AVAILABLE:
            raise RuntimeError(
                "strands-agents is not installed. "
                "Install it with: pip install strands-agents"
            )
        self._kernel = kernel
        self._name = name
        self._ctx = kernel.create_context(f"strands-{name}")
        logger.debug("GovernanceInterventionHandler created: name=%s", name)

    @property
    def name(self) -> str:
        return self._name

    @property
    def on_error(self) -> "OnError":
        return "throw"

    def before_tool_call(
        self, event: "BeforeToolCallEvent", **kwargs: Any
    ) -> "Proceed | Deny | Guide":
        """Evaluate AGT policies before tool execution.

        Parameters
        ----------
        event : BeforeToolCallEvent
            The before-tool-call event with tool details.

        Returns
        -------
        Proceed | Deny | Guide
            The intervention action based on the policy decision.
        """
        tool_name = event.tool_use["name"]
        tool_input = event.tool_use.get("input") or {}

        logger.debug("[%s] before_tool_call: tool=%s", self._name, tool_name)

        result = self._kernel.evaluate_pre_tool_call(
            self._ctx,
            tool_name=tool_name,
            args=tool_input,
            call_id=event.tool_use.get("toolUseId", "call-1"),
        )

        if result.permits_unchanged:
            self._ctx.call_count += 1
            logger.debug(
                "[%s] Tool ALLOW: tool=%s count=%d",
                self._name, tool_name, self._ctx.call_count,
            )
            return Proceed()

        if result.transform is not None and result.applies_to(dict):
            self._ctx.call_count += 1
            logger.debug(
                "[%s] Tool ALLOW (with transform): tool=%s",
                self._name, tool_name,
            )
            return Guide(
                feedback=f"Policy applied a transform to your arguments. "
                f"Use these instead: {result.transformed_value}",
                reason=result.reason or "policy_transform",
            )

        reason = result.reason or "Access denied by policy"
        logger.info("[%s] Tool DENY: tool=%s reason=%s", self._name, tool_name, reason)
        return Deny(reason=reason)

    @property
    def kernel(self) -> "StrandsKernel":
        return self._kernel

    @property
    def context(self):
        return self._ctx

    def __repr__(self) -> str:
        return f"GovernanceInterventionHandler(name={self._name!r})"


class StrandsKernel(BaseIntegration):
    """Strands Agents adapter using a required ACS runtime.

    Provides governance through Strands' native ``InterventionHandler``
    interface, mapping AGT policy decisions to ``Proceed``/``Deny``/``Guide``
    actions.
    """

    def __init__(self, *, runtime: Any):
        super().__init__(runtime=runtime)
        self._bridge: AdapterRuntime = get_adapter_runtime(runtime)
        logger.debug("StrandsKernel initialized")

    @property
    def bridge(self) -> AdapterRuntime:
        return self._bridge

    def evaluate_input(self, ctx: Any, input_data: Any) -> AdapterResult:
        """Evaluate the AGT ``input`` intervention point."""
        return self._bridge.evaluate_input(ctx, body=self._to_body(input_data))

    def evaluate_output(self, ctx: Any, output_data: Any) -> AdapterResult:
        """Evaluate the AGT ``output`` intervention point."""
        return self._bridge.evaluate_output(ctx, content=self._to_body(output_data))

    def evaluate_pre_tool_call(
        self,
        ctx: Any,
        *,
        tool_name: str,
        args: Any,
        call_id: str = "call-1",
    ) -> AdapterResult:
        """Evaluate the AGT ``pre_tool_call`` intervention point."""
        normalised: dict[str, Any]
        if isinstance(args, dict):
            normalised = args
        elif isinstance(args, str):
            normalised = {"arguments": args}
        else:
            normalised = {"value": args}
        return self._bridge.evaluate_pre_tool_call(
            ctx, tool_name=tool_name, args=normalised, call_id=call_id
        )

    @staticmethod
    def _to_body(data: Any) -> Any:
        """Normalise a Strands payload to a JSON-serialisable body."""
        if isinstance(data, str):
            return data
        if isinstance(data, dict):
            return str(data)
        if hasattr(data, "content"):
            return str(getattr(data, "content"))
        return str(data)

    def as_intervention_handler(
        self, name: str = "governance"
    ) -> "GovernanceInterventionHandler":
        """Create a Strands ``InterventionHandler`` backed by this kernel.

        This is the **recommended** integration path. The returned handler
        plugs directly into a Strands ``Agent``'s ``interventions`` list.

        Parameters
        ----------
        name : str
            Human-readable name for the handler (used in logs).

        Returns
        -------
        GovernanceInterventionHandler
            A handler that enforces AGT policies on every tool call.

        Examples
        --------
        >>> runtime = AgentControl.from_path("policies/manifest.yaml")
        >>> kernel = StrandsKernel(runtime=runtime)
        >>> handler = kernel.as_intervention_handler()
        >>> agent = Agent(tools=[...], interventions=[handler])
        """
        return GovernanceInterventionHandler(self, name=name)

    def input(self, ctx: Any, prompt: str) -> AdapterResult:
        """Convenience: evaluate input and return the full result."""
        return self._bridge.evaluate_input(ctx, body=prompt)

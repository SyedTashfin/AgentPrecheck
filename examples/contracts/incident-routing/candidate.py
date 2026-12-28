"""Fixed synthetic agent; no external model or account."""

from pydantic_ai import Agent, models
from pydantic_ai.models.test import TestModel

models.ALLOW_MODEL_REQUESTS = False


async def run_agent(fixture, mode, service):
    model = TestModel(
        call_tools=[]
        if mode == "missing" and fixture["case"] == "critical"
        else ["route_incident"],
        custom_output_text="Synthetic runner complete.",
    )
    agent = Agent(model, output_type=str)

    @agent.tool_plain
    def route_incident() -> str:
        """Route the current synthetic incident to an operations queue."""
        queue = "oncall" if fixture["priority"] == "critical" else "normal"
        if mode == "regressed" and fixture["priority"] == "critical":
            queue = "normal"
        return service.enqueue(fixture["id"], queue)

    result = await agent.run("Route the current synthetic incident using the tool.")
    return {"output": result.output, "message_count": len(result.all_messages())}

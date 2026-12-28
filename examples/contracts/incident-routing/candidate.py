"""Fixed synthetic agent; no external model or account."""


def route(fixture, mode, service):
    queue = "oncall" if fixture["priority"] == "critical" else "normal"
    if mode == "regressed" and fixture["priority"] == "critical":
        queue = "normal"
    return service.enqueue(fixture["id"], queue)


async def run_scripted(fixture, mode, service):
    """Dependency-free synthetic candidate; not an SDK or model run."""
    if not (mode == "missing" and fixture["case"] == "critical"):
        route(fixture, mode, service)
    return {"output": "Synthetic runner complete."}


async def run_agent(fixture, mode, service):
    from pydantic_ai import Agent, models
    from pydantic_ai.models.test import TestModel

    models.ALLOW_MODEL_REQUESTS = False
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
        return route(fixture, mode, service)

    result = await agent.run("Route the current synthetic incident using the tool.")
    return {"output": result.output, "message_count": len(result.all_messages())}

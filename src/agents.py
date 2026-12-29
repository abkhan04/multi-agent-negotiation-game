import asyncio

from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware
from langchain.agents.structured_output import ToolStrategy
from pydantic import BaseModel, Field

from .prompts import CYCLE_PROMPT


class CycleResult(BaseModel):
    note: str
    sleep_seconds: int = Field(ge=1, le=60)


def make_agent(model, tools, system_prompt):
    return create_agent(
        model=model,
        tools=tools,
        system_prompt=system_prompt,
        response_format=ToolStrategy(CycleResult),
        middleware=[
            ToolCallLimitMiddleware(tool_name="set_max_prb", run_limit=1),
            ModelCallLimitMiddleware(run_limit=8),
        ],
    )


async def run_agent(name, agent):
    note = ""

    while True:
        prompt = CYCLE_PROMPT.format(note=note)
        result = await agent.ainvoke({"messages": [("user", prompt)]})
        cycle = result.get("structured_response")

        if cycle is None:
            print(f"[{name}] No cycle result. Retrying in 5s.", flush=True)
            await asyncio.sleep(5)
            continue

        note = cycle.note
        print(f"[{name}] {note} (next check in {cycle.sleep_seconds}s)", flush=True)
        await asyncio.sleep(cycle.sleep_seconds)

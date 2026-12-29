import asyncio
import os
import sys

from dotenv import load_dotenv
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools

from .agents import make_agent, run_agent
from .prompts import ENERGY_PROMPT, THROUGHPUT_PROMPT

INITIAL_PRB = 50


async def initialise_prb(session):
    result = await session.call_tool("set_max_prb", {"percent": INITIAL_PRB})

    if result.isError:
        raise RuntimeError(f"Failed to initialise the PRB cap: {result.content[0].text}")

    if not result.structuredContent or result.structuredContent.get("current_max_prb") != INITIAL_PRB:
        raise RuntimeError(f"The gNB did not acknowledge a {INITIAL_PRB}% PRB cap.")

    print(f"Initial PRB cap set to {INITIAL_PRB}%.", flush=True)


async def main():
    load_dotenv()

    model = os.getenv("MODEL")

    if not model:
        raise SystemExit("Set MODEL in .env using .env.example as a guide.")

    client = MultiServerMCPClient({
        "mcp": {
            "transport": "stdio",
            "command": sys.executable,
            "args": ["-m", "src.mcp_client"],
        }
    })

    async with client.session("mcp") as session:
        tools = await load_mcp_tools(session)

        throughput_agent = make_agent(model, tools, THROUGHPUT_PROMPT.format(initial_prb=INITIAL_PRB))
        energy_agent = make_agent(model, tools, ENERGY_PROMPT.format(initial_prb=INITIAL_PRB))

        await initialise_prb(session)
        await asyncio.gather(
            run_agent("throughput", throughput_agent),
            run_agent("energy", energy_agent),
        )


if __name__ == "__main__":
    asyncio.run(main())

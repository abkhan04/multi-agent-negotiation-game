import asyncio
import json
import time

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from websockets.asyncio.client import connect

URL = "ws://127.0.0.1:8001"

mcp = MCPServer("multi-agent-negotiation-game")


async def json_receive(websocket, deadline):
    remaining = deadline - time.monotonic()

    if remaining <= 0:
        raise TimeoutError()

    raw = await asyncio.wait_for(websocket.recv(), timeout=remaining)
    message = json.loads(raw)

    if "error" in message:
        raise RuntimeError(f"Request rejected: {message['error']}")

    return message


async def json_request(websocket, message):
    await websocket.send(json.dumps(message))

    deadline = time.monotonic() + 10

    while True:
        response = await json_receive(websocket, deadline)

        if response.get("cmd") == message["cmd"]:
            return


@mcp.tool()
async def get_metrics():
    async with connect(URL) as websocket:
        message = {
            "cmd": "metrics_subscribe"
        }

        await json_request(websocket, message)

        deadline = time.monotonic() + 15

        while True:
            response = await json_receive(websocket, deadline)

            for cell in response.get("cells", []):
                for ue in cell.get("ue_list", []):
                    return {
                        "timestamp": response["timestamp"],
                        "dl_mbps": ue["dl_brate"] / 1_000_000
                    }


@mcp.tool()
async def set_max_prb(percent: int):
    async with connect(URL) as websocket:
        if not 1 <= percent <= 100:
            raise ToolError("The PRB percentage must be between 1 and 100.")

        message = {
            "cmd": "rrm_policy_ratio_set",
            "policies": {
                "resourceType": "PRB",
                "rRMPolicyMemberList": [{
                    "plmn": "00101",
                    "sst": 0
                }],
                "min_prb_policy_ratio": 0,
                "max_prb_policy_ratio": percent,
            },
        }

        await json_request(websocket, message)

        return {"current_max_prb": percent}


if __name__ == "__main__":
    mcp.run("streamable-http", host="127.0.0.1", port=8000)

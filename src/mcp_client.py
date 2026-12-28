import asyncio
import json
import time
from datetime import UTC, datetime
from os import SEEK_END
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import StrictInt
from websockets.asyncio.client import connect

URL = "ws://127.0.0.1:8001"
LOG_FILE = Path(__file__).resolve().parents[1] / "data/logs/gnb.log"

mcp = FastMCP("multi-agent-negotiation-game", host="127.0.0.1", port=8000, stateless_http=True)

current_max_prb = None
lock = asyncio.Lock()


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


async def get_cell_metrics():
    async with connect(URL) as websocket:
        message = {
            "cmd": "metrics_subscribe"
        }

        await json_request(websocket, message)

        deadline = time.monotonic() + 15

        while True:
            response = await json_receive(websocket, deadline)

            for cell in response.get("cells", []):
                if cell.get("ue_list"):
                    return response["timestamp"], cell


def read_counter(line, name):
    """Read a non-negative integer from a log field such as nof_prbs=52."""
    for field in line.split():
        key, _, value = field.partition("=")
        if key == name and value.isdecimal():
            return int(value)

    raise ToolError(f"Missing or invalid {name} in the scheduler log.")


async def read_log_line(log, deadline):
    """Wait for a complete line, even if OCUDU writes it in parts."""
    line = ""

    while time.monotonic() < deadline:
        line += log.readline()

        if line.endswith("\n"):
            return line

        await asyncio.sleep(0.1)

    raise ToolError("Timed out waiting for fresh scheduler logs for PCI 1 and RNTI 0x44.")


def timestamps_match(cell_line, ue_line, started):
    """OCUDU logs the cell first and the UE a few microseconds later."""
    try:
        cell_time = datetime.fromisoformat(cell_line.split()[0]).replace(tzinfo=UTC)
        ue_time = datetime.fromisoformat(ue_line.split()[0]).replace(tzinfo=UTC)
    except ValueError:
        return False

    gap = (ue_time - cell_time).total_seconds()

    return cell_time >= started and 0 <= gap < 0.1


async def get_logs():
    """Read the next matching scheduler report for the test cell and UE."""
    started = datetime.now(UTC)
    deadline = time.monotonic() + 15
    cell_line = None

    try:
        log = LOG_FILE.open(encoding="utf-8", errors="replace")
    except OSError as error:
        raise ToolError(f"Cannot read {LOG_FILE}. Check the gNB log mount.") from error

    with log:
        log.seek(0, SEEK_END)

        while True:
            line = await read_log_line(log, deadline)

            if "Scheduler cell " in line:
                cell_line = line if " pci=1 " in line else None
                continue

            if cell_line is None or "Scheduler UE " not in line:
                continue

            if " pci=1 " not in line or " rnti=0x44 " not in line:
                continue

            if not timestamps_match(cell_line, line, started):
                cell_line = None
                continue

            if read_counter(cell_line, "nof_ues") != 1:
                raise ToolError("Expected exactly one UE in the scheduler log.")

            return {
                "timestamp": cell_line.split()[0],
                "nof_prbs": read_counter(cell_line, "nof_prbs"),
                "nof_dl_slots": read_counter(cell_line, "nof_dl_slots"),
                "dl_nof_prbs": read_counter(line, "dl_nof_prbs"),
            }


@mcp.tool()
async def get_throughput_metrics():
    """Return the test UE's downlink throughput in Mbps and the scheduler report timestamp."""
    timestamp, cell = await get_cell_metrics()

    return {
        "timestamp": timestamp,
        "dl_mbps": cell["ue_list"][0]["dl_brate"] / 1_000_000
    }


@mcp.tool()
async def get_prb_utilisation():
    """Read the test UE's downlink PRB usage and last acknowledged cap as percentages."""
    metrics = await get_logs()

    capacity = metrics["nof_prbs"] * metrics["nof_dl_slots"]
    used = metrics["dl_nof_prbs"]

    if capacity <= 0 or used > capacity:
        raise ToolError("Invalid PRB capacity or usage in the scheduler log.")

    return {
        "timestamp": metrics["timestamp"],
        "max_prb": current_max_prb,
        "prb_utilisation": 100 * (used / capacity)
    }


@mcp.tool()
async def get_energy_metrics():
    """Estimate power in watts from downlink PRB usage using a simulated model."""
    sample = await get_prb_utilisation()

    utilisation = sample["prb_utilisation"] / 100

    power = 50 + 100 * utilisation

    return {
        **sample,
        "energy_usage_watts": power
    }


@mcp.tool()
async def set_max_prb(percent: StrictInt):
    """Set the maximum PRB allocation to an integer from 1 to 100 percent and return the acknowledged cap."""
    global current_max_prb

    if type(percent) is not int or not 1 <= percent <= 100:
        raise ToolError("The PRB percentage must be an integer between 1 and 100.")

    async with lock, connect(URL) as websocket:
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

        current_max_prb = percent

        return {"current_max_prb": percent}


if __name__ == "__main__":
    mcp.run("streamable-http")

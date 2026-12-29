# Multi-Agent Negotiation Game

Two AI agents control the same PRB cap on a simulated 5G base station.
One maximises downlink throughput (Mbps). The other minimises estimated power consumption (W).

## Prerequisites

- Python 3.12 and `uv`
- Docker with Compose and support for `linux/arm64` containers
- An OpenAI API key with available credits

## Setup

Run these commands from the repository root.

```sh
uv venv --python 3.12
uv pip install -r requirements.txt
mkdir -p data/logs
cp -n .env.example .env
```

Set `OPENAI_API_KEY` in `.env`. Both agents use the model specified by `MODEL`.

## Running the project

Open two terminals in the repository root.

**Terminal 1** — Start the base station and leave it running.

```sh
docker compose up
```

**Terminal 2** — Once the base station is ready, start both agents.

```sh
.venv/bin/python -m src.main
```

The launcher starts the MCP server and sets the initial PRB cap to 50%.
Both agents run continuously and use API credits.

To stop the project, press `Ctrl+C` in Terminal 2, then in Terminal 1.

## Architecture

Both agents run concurrently and share one MCP client.

```mermaid
flowchart LR
    T[Throughput agent] <--> C[MCP client]
    E[Energy agent] <--> C
    C <-->|stdio| S[FastMCP server]
    S <-->|WebSocket| G[OCUDU gNB]
    G -->|Writes| L[Scheduler logs]
    L -->|PRB usage| S
```

## Available tools

| Tool | Description |
|---|---|
| `set_max_prb` | Sets the PRB cap to a whole percentage from 1% to 100%. |
| `get_throughput_metrics` | Returns downlink throughput in Mbps. |
| `get_prb_utilisation` | Returns actual PRB usage and the last acknowledged cap as percentages. |
| `get_energy_metrics` | Estimates power in watts using a simulated model based on PRB usage. |

#!/usr/bin/env python3
"""
3D AI Studio MCP Server
Exposes Hunyuan Pro/Rapid and TRELLIS.2 as native Claude tools.

Requires: THREE_D_AI_STUDIO_API_KEY environment variable
Get key: https://www.3daistudio.com/Platform/API
"""

import asyncio
import base64
import json
import os
import sys
import time
import urllib.request
import urllib.error

import mcp.server.stdio
import mcp.types as types
from mcp.server import Server

# ── Config ────────────────────────────────────────────────────────────────────
API_KEY = os.environ.get("THREE_D_AI_STUDIO_API_KEY", "")
BASE_URL = "https://api.3daistudio.com"
HEADERS = {"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"}

if not API_KEY:
    print("Error: THREE_D_AI_STUDIO_API_KEY not set.", file=sys.stderr)
    sys.exit(1)

# ── Helpers ───────────────────────────────────────────────────────────────────
def api_post(path: str, data: dict) -> dict:
    body = json.dumps(data).encode()
    req = urllib.request.Request(BASE_URL + path, data=body, headers=HEADERS, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())

def api_get(path: str) -> dict:
    req = urllib.request.Request(BASE_URL + path, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())

def encode_image(path: str) -> str:
    ext = path.rsplit(".", 1)[-1].lower()
    mime = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}.get(ext, "image/png")
    with open(path, "rb") as f:
        return f"data:{mime};base64,{base64.b64encode(f.read()).decode()}"

def get_model_url(result: dict) -> str | None:
    results = result.get("results", [])
    preferred = next((r for r in results if r.get("asset_type") == "3D_MODEL"), None)
    entry = preferred or (results[0] if results else {})
    return entry.get("asset") or entry.get("asset_url")

def poll_until_done(task_id: str, timeout: int = 600) -> dict:
    start = time.time()
    while time.time() - start < timeout:
        result = api_get(f"/v1/generation-request/{task_id}/status/")
        status = result.get("status")
        if status == "FINISHED":
            return {"ok": True, "result": result}
        if status == "FAILED":
            return {"ok": False, "reason": result.get("failure_reason", "Unknown")}
        time.sleep(15)
    return {"ok": False, "reason": "Timeout"}

def download_url(url: str, output_path: str):
    urllib.request.urlretrieve(url, output_path)

# ── Server ────────────────────────────────────────────────────────────────────
server = Server("3daistudio")

@server.list_tools()
async def list_tools() -> list[types.Tool]:
    return [
        types.Tool(
            name="check_balance",
            description="Check your 3D AI Studio credit balance and API rate limit.",
            inputSchema={"type": "object", "properties": {}, "required": []},
        ),
        types.Tool(
            name="generate_trellis",
            description=(
                "Generate a 3D model from an image using TRELLIS.2 (fastest model, image-only). "
                "Takes 25 seconds to 4 minutes. Costs 15–55 credits depending on resolution and textures."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "image_path": {"type": "string", "description": "Path to local image file (PNG/JPG/WebP)"},
                    "resolution": {"type": "string", "enum": ["512", "1024", "1536"], "default": "1024", "description": "Model resolution"},
                    "textures": {"type": "boolean", "default": False, "description": "Enable PBR texture generation (+10 credits)"},
                    "texture_size": {"type": "string", "enum": ["1024", "2048", "4096"], "default": "2048"},
                    "output_path": {"type": "string", "description": "Path to save the output .glb file. If omitted, returns task_id only."},
                },
                "required": ["image_path"],
            },
        ),
        types.Tool(
            name="generate_rapid",
            description=(
                "Generate a 3D model from text or image using Hunyuan Rapid. "
                "Takes 2–3 minutes. Costs 35–55 credits. Supports both text prompts and images."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "prompt": {"type": "string", "description": "Text description of the 3D model to generate"},
                    "image_path": {"type": "string", "description": "Path to local image file (optional, overrides prompt)"},
                    "pbr": {"type": "boolean", "default": False, "description": "Enable PBR textures (+20 credits)"},
                    "output_path": {"type": "string", "description": "Path to save the output .glb file"},
                },
                "required": [],
            },
        ),
        types.Tool(
            name="generate_pro",
            description=(
                "Generate a high-quality 3D model using Hunyuan Pro 3.1 (best quality available). "
                "Takes 3–6 minutes. Costs 60–100 credits. Supports text, images, and style options. "
                "Use Geometry type for hard-surface models, LowPoly for game assets."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "prompt": {"type": "string", "description": "Text description of the 3D model"},
                    "image_path": {"type": "string", "description": "Path to local image file (optional)"},
                    "model": {"type": "string", "enum": ["3.0", "3.1"], "default": "3.1"},
                    "pbr": {"type": "boolean", "default": False, "description": "Enable PBR textures (+20 credits)"},
                    "generate_type": {
                        "type": "string",
                        "enum": ["Normal", "LowPoly", "Geometry", "Sketch"],
                        "default": "Normal",
                        "description": "Normal=default organic, LowPoly=game-ready, Geometry=hard surfaces/architecture, Sketch=stylized",
                    },
                    "output_path": {"type": "string", "description": "Path to save the output .glb file"},
                },
                "required": [],
            },
        ),
        types.Tool(
            name="check_status",
            description="Check the status and progress of a 3D generation task.",
            inputSchema={
                "type": "object",
                "properties": {
                    "task_id": {"type": "string", "description": "Task ID returned from a generate call"},
                },
                "required": ["task_id"],
            },
        ),
        types.Tool(
            name="download_model",
            description="Download a finished 3D model to a local .glb file.",
            inputSchema={
                "type": "object",
                "properties": {
                    "task_id": {"type": "string", "description": "Task ID of a FINISHED generation"},
                    "output_path": {"type": "string", "description": "Local path to save the .glb file"},
                },
                "required": ["task_id", "output_path"],
            },
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[types.TextContent]:
    try:
        # ── check_balance ──────────────────────────────────────────────────
        if name == "check_balance":
            result = api_get("/account/user/wallet/")
            return [types.TextContent(type="text", text=json.dumps(result, indent=2))]

        # ── generate_trellis ───────────────────────────────────────────────
        elif name == "generate_trellis":
            payload = {
                "image": encode_image(arguments["image_path"]),
                "mesh_simplify": 0.95,
                "generate_texture": arguments.get("textures", False),
                "texture_size": int(arguments.get("texture_size", 2048)),
                "resolution": arguments.get("resolution", "1024"),
                "generate_thumbnail": False,
            }
            r = api_post("/v1/3d-models/trellis2/generate/", payload)
            return _handle_generation(r, arguments.get("output_path"))

        # ── generate_rapid / generate_pro ─────────────────────────────────
        elif name in ("generate_rapid", "generate_pro"):
            endpoint = (
                "/v1/3d-models/tencent/generate/rapid/"
                if name == "generate_rapid"
                else "/v1/3d-models/tencent/generate/pro/"
            )
            payload: dict = {"generate_thumbnail": False}
            if arguments.get("prompt"):
                payload["prompt"] = arguments["prompt"]
            if arguments.get("image_path"):
                payload["image"] = encode_image(arguments["image_path"])
            if arguments.get("pbr"):
                payload["generate_pbr"] = True
            if name == "generate_pro":
                payload["hunyuan_model_version"] = arguments.get("model", "3.1")
                payload["generate_type"] = arguments.get("generate_type", "Normal")
            r = api_post(endpoint, payload)
            return _handle_generation(r, arguments.get("output_path"))

        # ── check_status ───────────────────────────────────────────────────
        elif name == "check_status":
            result = api_get(f"/v1/generation-request/{arguments['task_id']}/status/")
            return [types.TextContent(type="text", text=json.dumps(result, indent=2))]

        # ── download_model ─────────────────────────────────────────────────
        elif name == "download_model":
            result = api_get(f"/v1/generation-request/{arguments['task_id']}/status/")
            if result.get("status") != "FINISHED":
                return [types.TextContent(type="text", text=f"Not ready. Status: {result.get('status')} ({result.get('progress', 0)}%)")]
            url = get_model_url(result)
            if not url:
                return [types.TextContent(type="text", text="No download URL found.")]
            download_url(url, arguments["output_path"])
            return [types.TextContent(type="text", text=f"Saved to: {arguments['output_path']}")]

        else:
            return [types.TextContent(type="text", text=f"Unknown tool: {name}")]

    except Exception as e:
        return [types.TextContent(type="text", text=f"Error: {e}")]


def _handle_generation(r: dict, output_path: str | None) -> list[types.TextContent]:
    task_id = r.get("task_id")
    if not task_id:
        return [types.TextContent(type="text", text=f"Submission failed: {json.dumps(r)}")]
    if not output_path:
        return [types.TextContent(type="text", text=f"Submitted! Task ID: {task_id}\nUse check_status or download_model when ready.")]
    poll = poll_until_done(task_id)
    if not poll["ok"]:
        return [types.TextContent(type="text", text=f"Generation FAILED: {poll['reason']}\nCredits have been refunded.")]
    url = get_model_url(poll["result"])
    download_url(url, output_path)
    return [types.TextContent(type="text", text=f"Done! 3D model saved to: {output_path}\nTask ID: {task_id}")]


def main():
    asyncio.run(_main())

async def _main():
    async with mcp.server.stdio.stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())

if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
3D AI Studio — MCP Server (standalone version)
Exposes 3D generation as native Claude tools via Model Context Protocol.

Note: For the installable package version, see mcp-server-3daistudio/

Setup:
  pip install mcp
  export THREE_D_AI_STUDIO_API_KEY="your-key"

Add to Claude Desktop config (~/.claude/claude_desktop_config.json):
  {
    "mcpServers": {
      "3daistudio": {
        "command": "python",
        "args": ["/path/to/mcp_server.py"],
        "env": { "THREE_D_AI_STUDIO_API_KEY": "your-key-here" }
      }
    }
  }

Or for Claude Code (.mcp.json in project root):
  {
    "mcpServers": {
      "3daistudio": {
        "command": "python",
        "args": ["mcp_server.py"]
      }
    }
  }
"""

import os
import sys
import json
import time
import base64
import urllib.request
import urllib.error

try:
    import mcp.server.stdio
    import mcp.types as types
    from mcp.server import Server
except ImportError:
    print("Error: mcp package not installed. Run: pip install mcp", file=sys.stderr)
    sys.exit(1)

# ── Config ──────────────────────────────────────────────────────────────────
API_KEY = os.environ.get("THREE_D_AI_STUDIO_API_KEY", "")
BASE_URL = "https://api.3daistudio.com"

if not API_KEY:
    print("Error: THREE_D_AI_STUDIO_API_KEY not set.", file=sys.stderr)
    sys.exit(1)

HEADERS = {
    "Authorization": f"Bearer {API_KEY}",
    "Content-Type": "application/json",
}

# ── HTTP helpers ─────────────────────────────────────────────────────────────
def api_post(path, data):
    body = json.dumps(data).encode()
    req = urllib.request.Request(BASE_URL + path, data=body, headers=HEADERS, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())

def api_get(path):
    req = urllib.request.Request(BASE_URL + path, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())

def encode_image(path):
    with open(path, "rb") as f:
        data = f.read()
    ext = path.rsplit(".", 1)[-1].lower()
    mime = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}.get(ext, "image/png")
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"

def poll_until_done(task_id, timeout=600):
    """Poll task status until FINISHED or FAILED. Returns result dict."""
    start = time.time()
    while time.time() - start < timeout:
        result = api_get(f"/v1/generation-request/{task_id}/status/")
        status = result.get("status")
        if status == "FINISHED":
            return {"ok": True, "result": result}
        if status == "FAILED":
            return {"ok": False, "reason": result.get("failure_reason", "Unknown")}
        time.sleep(15)
    return {"ok": False, "reason": "Timeout after 10 minutes"}

def get_model_url(result):
    """Extract the 3D_MODEL asset URL from status result."""
    results = result.get("results", [])
    preferred = next((r for r in results if r.get("asset_type") == "3D_MODEL"), None)
    entry = preferred or (results[0] if results else {})
    return entry.get("asset") or entry.get("asset_url")

# ── MCP Server ───────────────────────────────────────────────────────────────
server = Server("3daistudio")

@server.list_tools()
async def list_tools():
    return [
        types.Tool(
            name="check_balance",
            description="Check your 3D AI Studio credit balance and rate limit.",
            inputSchema={"type": "object", "properties": {}, "required": []},
        ),
        types.Tool(
            name="generate_trellis",
            description=(
                "Generate a 3D model from an image using TRELLIS.2 (fastest, image-only, 15–55 credits). "
                "Returns task_id and optionally polls until done."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "image_path": {"type": "string", "description": "Local path to image file (PNG/JPG/WebP)"},
                    "resolution": {"type": "string", "enum": ["512", "1024", "1536"], "default": "1024"},
                    "textures": {"type": "boolean", "description": "Enable PBR textures", "default": False},
                    "texture_size": {"type": "string", "enum": ["1024", "2048", "4096"], "default": "2048"},
                    "output_path": {"type": "string", "description": "Local path to save .glb file (omit to just get task_id)"},
                },
                "required": ["image_path"],
            },
        ),
        types.Tool(
            name="generate_rapid",
            description=(
                "Generate a 3D model from text or image using Hunyuan Rapid (2–3 min, 35–55 credits). "
                "Supports text prompts and images."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "prompt": {"type": "string", "description": "Text description of the 3D model"},
                    "image_path": {"type": "string", "description": "Local path to image file (optional)"},
                    "pbr": {"type": "boolean", "description": "Enable PBR textures (+20 credits)", "default": False},
                    "output_path": {"type": "string", "description": "Local path to save .glb file"},
                },
                "required": [],
            },
        ),
        types.Tool(
            name="generate_pro",
            description=(
                "Generate a high-quality 3D model using Hunyuan Pro 3.1 (3–6 min, 60–100 credits). "
                "Best quality. Supports text prompts, images, and various generation styles."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "prompt": {"type": "string", "description": "Text description of the 3D model"},
                    "image_path": {"type": "string", "description": "Local path to image file (optional)"},
                    "model": {"type": "string", "enum": ["3.0", "3.1"], "default": "3.1"},
                    "pbr": {"type": "boolean", "description": "Enable PBR textures (+20 credits)", "default": False},
                    "generate_type": {
                        "type": "string",
                        "enum": ["Normal", "LowPoly", "Geometry", "Sketch"],
                        "default": "Normal",
                        "description": "Generation style: Normal=default, LowPoly=game-ready, Geometry=hard surfaces, Sketch=stylized"
                    },
                    "output_path": {"type": "string", "description": "Local path to save .glb file"},
                },
                "required": [],
            },
        ),
        types.Tool(
            name="check_status",
            description="Check the status of a 3D generation task by task ID.",
            inputSchema={
                "type": "object",
                "properties": {
                    "task_id": {"type": "string", "description": "Task ID from a previous generation call"},
                },
                "required": ["task_id"],
            },
        ),
        types.Tool(
            name="download_model",
            description="Download a finished 3D model by task ID to a local file.",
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
async def call_tool(name: str, arguments: dict):
    try:
        if name == "check_balance":
            result = api_get("/account/user/wallet/")
            return [types.TextContent(type="text", text=json.dumps(result, indent=2))]

        elif name == "generate_trellis":
            image_path = arguments["image_path"]
            payload = {
                "image": encode_image(image_path),
                "mesh_simplify": 0.95,
                "generate_texture": arguments.get("textures", False),
                "texture_size": int(arguments.get("texture_size", 2048)),
                "resolution": arguments.get("resolution", "1024"),
                "generate_thumbnail": False,
            }
            r = api_post("/v1/3d-models/trellis2/generate/", payload)
            task_id = r.get("task_id")
            if not task_id:
                return [types.TextContent(type="text", text=f"Error: {json.dumps(r)}")]

            output_path = arguments.get("output_path")
            if output_path:
                poll = poll_until_done(task_id)
                if not poll["ok"]:
                    return [types.TextContent(type="text", text=f"FAILED: {poll['reason']}. Credits refunded.")]
                url = get_model_url(poll["result"])
                urllib.request.urlretrieve(url, output_path)
                return [types.TextContent(type="text", text=f"Done! Saved to: {output_path}\nTask ID: {task_id}")]
            return [types.TextContent(type="text", text=f"Submitted. Task ID: {task_id}\nUse check_status or download_model when ready.")]

        elif name in ("generate_rapid", "generate_pro"):
            endpoint = (
                "/v1/3d-models/tencent/generate/rapid/"
                if name == "generate_rapid"
                else "/v1/3d-models/tencent/generate/pro/"
            )
            payload = {"generate_thumbnail": False}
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
            task_id = r.get("task_id")
            if not task_id:
                return [types.TextContent(type="text", text=f"Error: {json.dumps(r)}")]

            output_path = arguments.get("output_path")
            if output_path:
                poll = poll_until_done(task_id)
                if not poll["ok"]:
                    return [types.TextContent(type="text", text=f"FAILED: {poll['reason']}. Credits refunded.")]
                url = get_model_url(poll["result"])
                urllib.request.urlretrieve(url, output_path)
                return [types.TextContent(type="text", text=f"Done! Saved to: {output_path}\nTask ID: {task_id}")]
            return [types.TextContent(type="text", text=f"Submitted. Task ID: {task_id}\nUse check_status or download_model when ready.")]

        elif name == "check_status":
            result = api_get(f"/v1/generation-request/{arguments['task_id']}/status/")
            return [types.TextContent(type="text", text=json.dumps(result, indent=2))]

        elif name == "download_model":
            result = api_get(f"/v1/generation-request/{arguments['task_id']}/status/")
            if result.get("status") != "FINISHED":
                return [types.TextContent(type="text", text=f"Task not finished yet. Status: {result.get('status')}")]
            url = get_model_url(result)
            if not url:
                return [types.TextContent(type="text", text="No download URL found in results.")]
            urllib.request.urlretrieve(url, arguments["output_path"])
            return [types.TextContent(type="text", text=f"Saved to: {arguments['output_path']}")]

        else:
            return [types.TextContent(type="text", text=f"Unknown tool: {name}")]

    except Exception as e:
        return [types.TextContent(type="text", text=f"Error: {e}")]


async def main():
    async with mcp.server.stdio.stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())

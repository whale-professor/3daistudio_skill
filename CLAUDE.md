# 3D AI Studio — Claude Instructions

You have access to the 3D AI Studio API for generating 3D models from text prompts or images.

## Setup

The API key must be set as an environment variable:
```
THREE_D_AI_STUDIO_API_KEY=your-key-here
```
Get a key at: https://www.3daistudio.com/Platform/API

## How to Use (CLI)

Run `3daistudio.py` directly:

```bash
# Check credits
python 3daistudio.py balance

# Text to 3D (Hunyuan Pro — best quality, ~3-6 min, 60 credits)
python 3daistudio.py pro --prompt "a red sports car" --model 3.1 -o car.glb

# Text to 3D (Hunyuan Rapid — faster, ~2-3 min, 35 credits)
python 3daistudio.py rapid --prompt "a wooden chair" -o chair.glb

# Image to 3D (TRELLIS.2 — fastest, ~25s-4min, 20 credits)
python 3daistudio.py trellis --image photo.png -o model.glb

# Check task status
python 3daistudio.py status <task_id>

# Download finished task
python 3daistudio.py download <task_id> -o model.glb
```

The `--output` / `-o` flag auto-polls until done and downloads automatically.

## How to Use (MCP)

If the MCP server is configured, you have native tools available:
- `check_balance` — check credit balance
- `generate_trellis` — image to 3D (TRELLIS.2)
- `generate_rapid` — text/image to 3D (Hunyuan Rapid)
- `generate_pro` — text/image to 3D (Hunyuan Pro, highest quality)
- `check_status` — poll a task by ID
- `download_model` — download a finished model

## Credit Costs

| Model | Credits |
|-------|---------|
| TRELLIS.2 geo-only 1024 | 20 |
| TRELLIS.2 textured | 30–55 |
| Hunyuan Rapid | 35–55 |
| Hunyuan Pro | 60–100 |

## Important Notes

- All jobs are **async** — submit → poll → download
- Results expire after **24 hours** — download promptly
- Failed jobs are **automatically refunded**
- Rate limit: **3 requests/minute**
- Output is `.glb` format; convert to STL/OBJ with Blender or trimesh
- Copyright-protected characters (Mickey Mouse, Pikachu, etc.) are rejected by content moderation — describe them without brand names

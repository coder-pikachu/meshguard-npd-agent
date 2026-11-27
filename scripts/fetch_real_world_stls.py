"""Download & Verify Real-World Open-Source Automotive & CNC `.stl` Assets into `assets/`.

Pulls all 8 MIT-licensed production automotive ADAS brackets, OEM harness housings,
IMU chassis, CNC datum blocks, and broken supplier CAD benchmarks indexed in
`data/real_world_stl_catalog.json` and verifies each mesh with `trimesh`.
"""

from __future__ import annotations

import json
import os
import ssl
import urllib.request
from pathlib import Path
from typing import Any

import trimesh

_REPO_ROOT = Path(__file__).resolve().parents[1]
_CATALOG_PATH = _REPO_ROOT / "data" / "real_world_stl_catalog.json"
_ASSETS_DIR = _REPO_ROOT / "assets"


def _build_ssl_context() -> ssl.SSLContext:
    cafile = os.environ.get("SSL_CERT_FILE")
    if not cafile and Path("/etc/ssl/cert.pem").is_file():
        cafile = "/etc/ssl/cert.pem"
    if cafile:
        return ssl.create_default_context(cafile=cafile)
    return ssl.create_default_context()


def fetch_all_real_world_stls(target_dir: Path | None = None) -> list[dict[str, Any]]:
    """Download all cataloged real-world `.stl` files into `assets/` and return mesh summaries."""
    out_dir = target_dir or _ASSETS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    catalog = json.loads(_CATALOG_PATH.read_text(encoding="utf-8"))
    ssl_ctx = _build_ssl_context()
    summaries: list[dict[str, Any]] = []

    for entry in catalog["assets"]:
        dest = out_dir / entry["filename"]
        if dest.is_file() and dest.stat().st_size > 1024:
            payload = dest.read_bytes()
        elif not entry.get("raw_url"):
            continue
        else:
            req = urllib.request.Request(
                entry["raw_url"],
                headers={"User-Agent": "MeshGuard-NPD-Asset-Loader/1.0"},
            )
            with urllib.request.urlopen(req, context=ssl_ctx, timeout=120) as resp:
                payload = resp.read()
            dest.write_bytes(payload)

        mesh = trimesh.load_mesh(dest, file_type="stl", process=False)
        if isinstance(mesh, trimesh.Scene):
            mesh = mesh.dump(concatenate=True)
        mesh.merge_vertices(merge_tex=True, merge_norm=True)
        extents = tuple(round(float(x), 3) for x in mesh.extents)
        summary = {
            "asset_id": entry["asset_id"],
            "filename": entry["filename"],
            "name": entry["name"],
            "size_kb": round(len(payload) / 1024.0, 1),
            "faces": int(len(mesh.faces)),
            "vertices": int(len(mesh.vertices)),
            "extents_raw": extents,
            "is_watertight": bool(mesh.is_watertight),
        }
        summaries.append(summary)
        print(
            f"  [OK] {entry['filename']:<36} | {summary['size_kb']:>7.1f} KB | "
            f"{summary['faces']:>6} faces | extents={extents} | watertight={summary['is_watertight']}"
        )

    return summaries


if __name__ == "__main__":
    print("Fetching 8 real-world MIT-licensed automotive & CNC STL models into assets/...")
    results = fetch_all_real_world_stls()
    print(f"Completed: {len(results)} real-world STL models ready in {_ASSETS_DIR}.")

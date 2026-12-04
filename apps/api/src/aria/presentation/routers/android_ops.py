"""Wireless ADB pairing, connection, and device listing routes (no USB cable needed)."""

import asyncio
import re
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from aria.infrastructure.tools.android_tools import resolve_adb_cli

router = APIRouter(prefix="/api/android", tags=["Android Wireless"])
_HOST_PORT_RE = re.compile(r"^[A-Za-z0-9.\-]+:\d{1,5}$")
_CODE_RE = re.compile(r"^\d{6}$")


class WirelessPairRequest(BaseModel):
    host_port: str
    pairing_code: str


class WirelessConnectRequest(BaseModel):
    host_port: str


async def _run_adb(*args: str) -> tuple[int, str]:
    adb = resolve_adb_cli()
    if not adb:
        raise HTTPException(status_code=400, detail="adb CLI not found on this host.")
    proc = await asyncio.create_subprocess_exec(
        adb,
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    out, _ = await asyncio.wait_for(proc.communicate(), timeout=15.0)
    return int(proc.returncode or 0), out.decode(errors="ignore").strip()


@router.get("/devices")
async def list_android_devices() -> dict[str, Any]:
    adb = resolve_adb_cli()
    if not adb:
        return {"adb_available": False, "devices": []}
    code, raw = await _run_adb("devices", "-l")
    devices: list[dict[str, str]] = []
    if code == 0:
        for line in raw.splitlines()[1:]:
            s = line.strip()
            if not s:
                continue
            parts = s.split()
            devices.append(
                {
                    "id": parts[0],
                    "state": parts[1] if len(parts) > 1 else "unknown",
                    "transport": "wireless" if ":" in parts[0] else "usb_or_emulator",
                    "detail": " ".join(parts[2:]),
                }
            )
    return {"adb_available": True, "devices": devices}


@router.post("/wireless/pair")
async def pair_wireless_device(body: WirelessPairRequest) -> dict[str, Any]:
    hp = body.host_port.strip()
    code_str = body.pairing_code.strip()
    if not _HOST_PORT_RE.match(hp) or not _CODE_RE.match(code_str):
        raise HTTPException(status_code=400, detail="Use IP:PORT (e.g. 192.168.1.5:37123) and 6-digit code.")
    rc, out = await _run_adb("pair", hp, code_str)
    if rc != 0 or "failed" in out.lower():
        raise HTTPException(status_code=400, detail=out or "ADB wireless pairing failed.")
    return {"paired": True, "output": out}


@router.post("/wireless/connect")
async def connect_wireless_device(body: WirelessConnectRequest) -> dict[str, Any]:
    hp = body.host_port.strip()
    if not _HOST_PORT_RE.match(hp):
        raise HTTPException(status_code=400, detail="Use IP:PORT (e.g. 192.168.1.5:5555).")
    rc, out = await _run_adb("connect", hp)
    if rc != 0 or "unable" in out.lower() or "failed" in out.lower():
        raise HTTPException(status_code=400, detail=out or "ADB wireless connect failed.")
    return {"connected": True, "output": out}

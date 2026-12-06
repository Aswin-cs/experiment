"""FastAPI server serving the control dashboard and WebSocket telemetry/video stream."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import signal
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from backend.tracker import RECORDINGS_DIR, SCREENSHOTS_DIR, VirtualMouseTracker

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"


def request_shutdown() -> None:
    """Trigger a graceful server shutdown from a stop button or global hotkey."""
    os.kill(os.getpid(), signal.SIGINT)


tracker = VirtualMouseTracker(on_stop=request_shutdown)


@contextlib.asynccontextmanager
async def lifespan(_: FastAPI):
    """Start the computer-vision tracker on server startup and stop on shutdown."""
    tracker.start()
    try:
        yield
    finally:
        tracker.stop()


app = FastAPI(title="AI Virtual Mouse Dashboard", lifespan=lifespan)

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
async def index() -> FileResponse:
    """Serve the main dark-mode control dashboard."""
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/favicon.ico", include_in_schema=False)
async def favicon() -> Response:
    """Return an empty 204 response to prevent 404 logs for /favicon.ico."""
    return Response(status_code=204)


@app.get("/recordings/{filename}")
async def download_recording(filename: str) -> FileResponse:
    """Serve recorded skeleton .mp4 or .json files for animation/video export."""
    safe_name = Path(filename).name
    target = RECORDINGS_DIR / safe_name
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Recording not found")
    return FileResponse(target, filename=safe_name)


@app.get("/screenshots/{filename}")
async def download_screenshot(filename: str) -> FileResponse:
    """Serve captured peace-sign screenshot PNG files."""
    safe_name = Path(filename).name
    target = SCREENSHOTS_DIR / safe_name
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Screenshot not found")
    return FileResponse(target, filename=safe_name)


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    """Stream base64 JPEG preview frames + telemetry while receiving live config updates."""
    await websocket.accept()

    async def receive_updates() -> None:
        while True:
            raw = await websocket.receive_text()
            try:
                data = json.loads(raw)
                if isinstance(data, dict):
                    if data.get("action") == "stop":
                        tracker.stop()
                        request_shutdown()
                        break
                    if data.get("action") == "reset_eye_count":
                        tracker.reset_eye_closed_count()
                        continue
                    if data.get("action") == "toggle_skeleton_record":
                        tracker.toggle_skeleton_recording()
                        continue
                    tracker.update_config(data)
            except json.JSONDecodeError:
                continue

    async def send_telemetry() -> None:
        while True:
            payload = tracker.get_latest_payload()
            await websocket.send_json(payload)
            await asyncio.sleep(1 / 30)

    recv_task = asyncio.create_task(receive_updates())
    send_task = asyncio.create_task(send_telemetry())

    try:
        done, pending = await asyncio.wait(
            [recv_task, send_task],
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
        for task in done:
            exc = task.exception()
            if exc and not isinstance(exc, WebSocketDisconnect):
                raise exc
    except WebSocketDisconnect:
        pass
    finally:
        for task in (recv_task, send_task):
            if not task.done():
                task.cancel()

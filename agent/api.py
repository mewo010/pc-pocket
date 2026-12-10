"""FastAPI app: HTML page, JSON API and the screen websocket."""

from __future__ import annotations

import asyncio
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from . import apps as apps_mod
from . import icons as icons_mod
from . import inputs, power, shell
from .auth import require_token, ws_authorized
from .capture import ScreenCapturer
from .config import APP_NAME, VERSION, Config, Settings
from .shortcuts import DEFAULT_SHORTCUTS, DEFAULT_SITES, JsonStore

STATIC_DIR = Path(__file__).resolve().parent / "static"


def _parse_shortcut(body: dict) -> dict:
    name = str(body.get("name") or "").strip()
    target = str(body.get("target") or "").strip()
    args = body.get("args") or []
    if isinstance(args, str):
        args = args.split()
    if not name or not target:
        raise HTTPException(status_code=400, detail="name and target are required")
    if not isinstance(args, list):
        raise HTTPException(status_code=400, detail="args must be a list")
    return {"name": name[:60], "target": target[:500], "args": [str(a)[:200] for a in args][:20]}


def _parse_site(body: dict) -> dict:
    name = str(body.get("name") or "").strip()
    url = str(body.get("url") or "").strip()
    if not url:
        raise HTTPException(status_code=400, detail="url is required")
    if not url.lower().startswith(("http://", "https://")):
        url = "https://" + url
    if "." not in url.split("://", 1)[-1].split("/", 1)[0]:
        raise HTTPException(status_code=400, detail="That does not look like a web address")
    if not name:
        name = url.split("://", 1)[-1].split("/", 1)[0]
    return {"name": name[:60], "url": url[:500]}


def create_app(config: Config | None = None, settings: Settings | None = None) -> FastAPI:
    config = config or Config.from_env()
    settings = settings or Settings(config.data_dir)

    shortcuts = JsonStore(config.data_dir / "shortcuts.json", DEFAULT_SHORTCUTS)
    sites = JsonStore(config.data_dir / "sites.json", DEFAULT_SITES)
    capturer = ScreenCapturer()
    # mss keeps per-thread state, so all capture work runs on this one thread.
    capture_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pc-pocket-capture")

    app = FastAPI(title=APP_NAME, version=VERSION, docs_url=None, redoc_url=None)
    # The finder probes other addresses of this PC, so the API allows any origin.
    # The bearer token is still required for everything except /api/ping.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.state.config = config
    app.state.settings = settings
    app.state.capture_pool = capture_pool

    guard = Depends(require_token(config))

    def ensure_control_allowed() -> None:
        if settings.get()["control_blocked"]:
            raise HTTPException(status_code=423, detail="Control is stopped on the PC")

    # --- page and PWA files -------------------------------------------------

    @app.get("/", include_in_schema=False)
    def page() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", media_type="text/html")

    @app.get("/manifest.webmanifest", include_in_schema=False)
    def manifest() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "manifest.webmanifest", media_type="application/manifest+json"
        )

    @app.get("/sw.js", include_in_schema=False)
    def service_worker() -> FileResponse:
        return FileResponse(STATIC_DIR / "sw.js", media_type="text/javascript")

    # --- status and settings ------------------------------------------------

    @app.get("/api/ping")
    def ping() -> dict:
        """No token needed: the phone uses this to recognise the PC."""
        return {
            "app": "pc-pocket",
            "name": config.name,
            "version": VERSION,
            "port": config.port,
        }

    @app.get("/api/info")
    def info(_=guard) -> dict:
        current = settings.get()
        return {
            "name": config.name,
            "version": VERSION,
            "port": config.port,
            "platform": sys.platform,
            "control_blocked": current["control_blocked"],
            "screen": {"quality": current["quality"], "scale": current["scale"]},
            "power": {
                "lock": current["allow_screen_lock"],
                "sleep": current["allow_sleep"],
                "restart": current["allow_restart"],
            },
        }

    @app.get("/api/settings")
    def get_settings(_=guard) -> dict:
        return settings.get()

    @app.put("/api/settings")
    def put_settings(body: dict, _=guard) -> dict:
        allowed = {
            key: body[key]
            for key in ("quality", "scale", "allow_screen_lock", "allow_sleep", "allow_restart")
            if key in body
        }
        try:
            return settings.update(allowed)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Bad setting value")

    # --- control ------------------------------------------------------------

    @app.post("/api/control/stop")
    def set_control_blocked(body: dict, _=guard) -> dict:
        blocked = bool(body.get("blocked", True))
        settings.update({"control_blocked": blocked})
        return {"control_blocked": blocked}

    @app.post("/api/control/move")
    def control_move(body: dict, _=guard) -> dict:
        ensure_control_allowed()
        dx = int(body.get("dx", 0))
        dy = int(body.get("dy", 0))
        if abs(dx) > 4000 or abs(dy) > 4000:
            raise HTTPException(status_code=400, detail="Move too large")
        try:
            inputs.move_rel(dx, dy)
        except RuntimeError as exc:
            raise HTTPException(status_code=501, detail=str(exc))
        return {"ok": True}

    @app.post("/api/control/click")
    def control_click(body: dict, _=guard) -> dict:
        ensure_control_allowed()
        button = str(body.get("button", "left")).lower()
        try:
            inputs.click(button=button, double=bool(body.get("double", False)))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except RuntimeError as exc:
            raise HTTPException(status_code=501, detail=str(exc))
        return {"ok": True}

    @app.post("/api/control/scroll")
    def control_scroll(body: dict, _=guard) -> dict:
        ensure_control_allowed()
        dy = int(body.get("dy", 0))
        dy = max(-15, min(15, dy))
        try:
            inputs.scroll(dy)
        except RuntimeError as exc:
            raise HTTPException(status_code=501, detail=str(exc))
        return {"ok": True}

    @app.post("/api/control/type")
    def control_type(body: dict, _=guard) -> dict:
        ensure_control_allowed()
        text = str(body.get("text") or "")[:2000]
        if not text:
            raise HTTPException(status_code=400, detail="text is required")
        try:
            inputs.type_text(text)
        except RuntimeError as exc:
            raise HTTPException(status_code=501, detail=str(exc))
        return {"ok": True}

    @app.post("/api/control/key")
    def control_key(body: dict, _=guard) -> dict:
        ensure_control_allowed()
        combo = str(body.get("combo") or "")
        try:
            inputs.press_combo(combo)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except RuntimeError as exc:
            raise HTTPException(status_code=501, detail=str(exc))
        return {"ok": True}

    # --- screen stream ------------------------------------------------------

    @app.websocket("/ws/screen")
    async def screen_socket(websocket: WebSocket) -> None:
        if not ws_authorized(config, websocket.query_params.get("token")):
            await websocket.close(code=4401)
            return
        await websocket.accept()
        try:
            fps = float(websocket.query_params.get("fps") or 12)
        except ValueError:
            fps = 12.0
        fps = max(2.0, min(20.0, fps))
        loop = asyncio.get_running_loop()
        try:
            while True:
                started = loop.time()
                screen = settings.screen()
                try:
                    frame = await loop.run_in_executor(
                        capture_pool, capturer.capture_jpeg, screen["quality"], screen["scale"]
                    )
                except Exception as exc:  # no display, mss missing, monitor gone
                    await websocket.send_text(
                        json.dumps({"error": "Screen capture failed: %s" % exc})
                    )
                    break
                await websocket.send_bytes(frame)
                await asyncio.sleep(max(0.0, (1.0 / fps) - (loop.time() - started)))
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            try:
                await websocket.close()
            except Exception:
                pass

    # --- apps ---------------------------------------------------------------

    @app.get("/api/apps")
    def api_apps(refresh: bool = False, _=guard) -> dict:
        listed = apps_mod.list_apps(config.data_dir, force=refresh)
        return {"apps": apps_mod.mark_running(listed)}

    @app.post("/api/apps/{app_id}/open")
    def api_open_app(app_id: str, _=guard) -> dict:
        try:
            opened = apps_mod.open_app(config.data_dir, app_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="Unknown app")
        except (OSError, ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"opened": opened["name"]}

    @app.get("/api/apps/{app_id}/icon")
    def api_app_icon(app_id: str, _=guard) -> Response:
        for item in apps_mod.list_apps(config.data_dir):
            if item["id"] == app_id:
                data = icons_mod.icon_png(item.get("exe") or "", config.data_dir / "icons")
                if data:
                    return Response(
                        content=data,
                        media_type="image/png",
                        headers={"Cache-Control": "max-age=86400"},
                    )
                raise HTTPException(status_code=404, detail="No icon")
        raise HTTPException(status_code=404, detail="Unknown app")

    # --- shortcuts ----------------------------------------------------------

    @app.get("/api/shortcuts")
    def api_shortcuts(_=guard) -> dict:
        return {"shortcuts": shortcuts.all()}

    @app.post("/api/shortcuts")
    def api_add_shortcut(body: dict, _=guard) -> dict:
        return shortcuts.add(_parse_shortcut(body))

    @app.put("/api/shortcuts/{shortcut_id}")
    def api_edit_shortcut(shortcut_id: str, body: dict, _=guard) -> dict:
        updated = shortcuts.update(shortcut_id, _parse_shortcut(body))
        if not updated:
            raise HTTPException(status_code=404, detail="Unknown shortcut")
        return updated

    @app.delete("/api/shortcuts/{shortcut_id}")
    def api_delete_shortcut(shortcut_id: str, _=guard) -> dict:
        if not shortcuts.delete(shortcut_id):
            raise HTTPException(status_code=404, detail="Unknown shortcut")
        return {"ok": True}

    @app.post("/api/shortcuts/{shortcut_id}/run")
    def api_run_shortcut(shortcut_id: str, _=guard) -> dict:
        item = shortcuts.get(shortcut_id)
        if not item:
            raise HTTPException(status_code=404, detail="Unknown shortcut")
        try:
            shell.launch_target(item["target"], item.get("args") or [])
        except (OSError, ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"ran": item["name"]}

    # --- sites --------------------------------------------------------------

    @app.get("/api/sites")
    def api_sites(_=guard) -> dict:
        return {"sites": sites.all()}

    @app.post("/api/sites")
    def api_add_site(body: dict, _=guard) -> dict:
        return sites.add(_parse_site(body))

    @app.delete("/api/sites/{site_id}")
    def api_delete_site(site_id: str, _=guard) -> dict:
        if not sites.delete(site_id):
            raise HTTPException(status_code=404, detail="Unknown site")
        return {"ok": True}

    @app.post("/api/sites/{site_id}/open")
    def api_open_site(site_id: str, _=guard) -> dict:
        item = sites.get(site_id)
        if not item:
            raise HTTPException(status_code=404, detail="Unknown site")
        try:
            shell.open_url(item["url"])
        except (OSError, ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"opened": item["name"]}

    # --- power --------------------------------------------------------------

    @app.post("/api/power/{action}")
    def api_power(action: str, _=guard) -> dict:
        if action not in power.ACTIONS:
            raise HTTPException(status_code=404, detail="Unknown power action")
        if not settings.get()[power.FLAGS[action]]:
            raise HTTPException(
                status_code=403,
                detail="%s is turned off in data/settings.json" % action,
            )
        power.perform(action)
        return {"ok": True}

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    return app

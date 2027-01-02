#!/usr/bin/env python3
# Domains: [global, python, flask, security]
"""
flask_wrapper.py | Lightweight Flask REST + SSE wrapper exposing Modern_Agent engines via ModernAgentEngineService | 10110 | 2026-12-20 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | d83d8308-9d73-4a30-94e0-40fa55fc546d
"""
from __future__ import annotations

import argparse
import atexit
import hmac
import json
import threading
import logging
import os
import queue
import re
import sys
import time
import uuid
import weakref
from pathlib import Path
from typing import Any, Iterator, Optional, Sequence

if sys.version_info < (3, 10):
    sys.stderr.write("ERROR: Python 3.10+ is required.\n")
    sys.exit(20)

SCRIPT_PATH = Path(__file__).resolve().parent
if str(SCRIPT_PATH) not in sys.path:
    sys.path.insert(0, str(SCRIPT_PATH))

from agent_core.lib_bejson_modern_agent_errors import AgentError  # noqa: E402
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import bejson_safe_join  # noqa: E402
from agent_core.service.lib_bejson_modern_agent_engine_service import (  # noqa: E402
    ModernAgentEngineService,
)

PROJECT_VERSION = 10110
PACKAGE_VERSION = 165
VERSION = f"V{PROJECT_VERSION}-PKG{PACKAGE_VERSION}"
LOGGER = logging.getLogger("modern_agent.flask")
_SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_DEFAULT_CSP = "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'"
_MAX_REQUEST_BODY_BYTES = 1 * 1024 * 1024
_MAX_SSE_SUBSCRIBERS = 32
_MIN_TIMEOUT_SEC = 1.0
_MAX_TIMEOUT_SEC = 600.0

CONSOLE_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Modern_Agent Web Console</title>
<style>
  :root { --bg: #000000; --fg: #FFFFFF; --accent: #DE2626; --muted: #888888; --line: #222222; }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); color: var(--fg); font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
  header { border-bottom: 2px solid var(--accent); padding: 12px 16px; display: flex; justify-content: space-between; align-items: center; }
  header h1 { margin: 0; font-size: 16px; color: var(--accent); letter-spacing: 0.06em; }
  main { max-width: 960px; margin: 0 auto; padding: 16px; display: grid; gap: 16px; }
  .bar { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; border-bottom: 1px solid var(--line); padding-bottom: 12px; }
  button { background: var(--accent); color: var(--fg); border: 0; padding: 8px 14px; font-family: inherit; cursor: pointer; font-weight: 700; }
  button.secondary { background: #1a1a1a; border: 1px solid var(--line); }
  input, textarea { width: 100%; background: #0c0c0c; color: var(--fg); border: 1px solid var(--line); padding: 10px; font-family: inherit; }
  pre { background: #0a0a0a; border: 1px solid var(--line); padding: 12px; overflow-x: auto; white-space: pre-wrap; max-height: 360px; }
  .meta { color: var(--muted); font-size: 12px; }
</style>
</head>
<body>
<header>
  <h1>MODERN_AGENT FLASK WRAPPER</h1>
  <span class="meta" id="health">connecting...</span>
</header>
<main>
  <div class="bar">
    <button id="btnNew">New Session</button>
    <button class="secondary" id="btnEngines">List Engines</button>
    <span class="meta" id="sid">Session: none</span>
  </div>
  <textarea id="prompt" rows="3" placeholder="Enter prompt..."></textarea>
  <div class="bar">
    <button id="btnSend">Send Turn</button>
  </div>
  <pre id="out">Ready.</pre>
</main>
<script>
let sessionId = null;
const out = document.getElementById('out');
const sid = document.getElementById('sid');
const healthEl = document.getElementById('health');

async function api(path, opts) {
  const res = await fetch(path, Object.assign({ headers: { 'Content-Type': 'application/json' } }, opts || {}));
  return await res.json();
}
async function refreshHealth() {
  const h = await api('/api/health');
  healthEl.textContent = `${h.status} | ${h.version} | sessions=${h.active_sessions}`;
}
document.getElementById('btnNew').onclick = async () => {
  const s = await api('/api/sessions', { method: 'POST', body: '{}' });
  sessionId = s.session_uuid;
  sid.textContent = `Session: ${sessionId}`;
  out.textContent = JSON.stringify(s, null, 2);
  refreshHealth();
};
document.getElementById('btnEngines').onclick = async () => {
  const e = await api('/api/engines');
  out.textContent = JSON.stringify(e, null, 2);
};
document.getElementById('btnSend').onclick = async () => {
  if (!sessionId) {
    const s = await api('/api/sessions', { method: 'POST', body: '{}' });
    sessionId = s.session_uuid;
    sid.textContent = `Session: ${sessionId}`;
  }
  const prompt = document.getElementById('prompt').value;
  out.textContent = 'Running turn...';
  const r = await api(`/api/sessions/${sessionId}/turn`, { method: 'POST', body: JSON.stringify({ prompt }) });
  out.textContent = r.final_text || JSON.stringify(r, null, 2);
  refreshHealth();
};
refreshHealth();
</script>
</body>
</html>
"""


def create_app(
    service: Optional[ModernAgentEngineService] = None,
    *,
    api_token: Optional[str] = None,
    auto_start: bool = True,
    allow_unauthenticated: Optional[bool] = None,
) -> Any:
    """Create and configure a Flask application backed by ModernAgentEngineService."""
    try:
        from flask import Flask, Response, g, jsonify, request, stream_with_context
    except ImportError as exc:
        raise RuntimeError(
            "Flask is not installed. Install it with: pip install flask"
        ) from exc

    app = Flask("modern_agent_flask_wrapper")
    app.config["MAX_CONTENT_LENGTH"] = _MAX_REQUEST_BODY_BYTES
    from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import local_guard_install_flask_guard
    local_guard_install_flask_guard(
        app,
        request,
        jsonify,
        max_content_length=_MAX_REQUEST_BODY_BYTES,
        content_security_policy=_DEFAULT_CSP,
    )
    sse_lock = threading.Lock()
    active_sse = [0]
    engine_service = service if service is not None else ModernAgentEngineService(version_tag=VERSION)
    if auto_start and not engine_service.is_running:
        engine_service.start()
        svc_ref = weakref.ref(engine_service)

        def _stop_weak_service() -> None:
            inst = svc_ref()
            if inst is not None:
                inst.stop()

        atexit.register(_stop_weak_service)

    expected_token = (api_token or os.environ.get("MODERN_AGENT_API_TOKEN", "")).strip()
    if not expected_token:
        if allow_unauthenticated is False:
            raise ValueError(
                "Refusing to create unauthenticated Flask app: supply api_token or allow_unauthenticated=True."
            )
        logging.getLogger("modern_agent.flask_wrapper").warning("Flask app created without API token (unauthenticated mode active).")

    def _resolve_confined_workspace(raw_ws: Any) -> Optional[Path]:
        if not raw_ws:
            return None
        allowed_root = str(Path(getattr(engine_service, "_project_root", SCRIPT_PATH)).resolve())
        try:
            return Path(bejson_safe_join(allowed_root, str(raw_ws)))
        except ValueError as exc:
            raise ValueError(f"workspace_root escapes allowed project root ({exc})") from exc

    def _require_auth() -> Optional[Any]:
        if not expected_token:
            if allow_unauthenticated is True:
                return None
            if request.method == "GET" and request.path in ("/api/health", "/api/ready"):
                return None
            return jsonify({"error": "unauthorized: API token required (or explicitly enable allow_unauthenticated=True)"}), 401
        supplied = request.headers.get("X-Agent-Token", "").strip()
        if not supplied:
            auth_hdr = request.headers.get("Authorization", "")
            if auth_hdr.startswith("Bearer "):
                supplied = auth_hdr[7:].strip()
        if not hmac.compare_digest(supplied, expected_token):
            return jsonify({"error": "unauthorized"}), 401
        return None


    @app.before_request
    def _attach_request_context() -> None:
        raw_req_id = request.headers.get("X-Request-ID", "").strip()
        req_id = raw_req_id if _SAFE_REQUEST_ID_RE.match(raw_req_id) else uuid.uuid4().hex[:12]
        g.request_id = req_id
        g.request_start_mono = time.monotonic()

    @app.after_request
    def _log_and_tag_response(response: Any) -> Any:
        req_id = getattr(g, "request_id", "") or uuid.uuid4().hex[:12]
        start_mono = float(getattr(g, "request_start_mono", time.monotonic()))
        duration_ms = round(max(0.0, (time.monotonic() - start_mono) * 1000.0), 2)
        response.headers["X-Request-ID"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = _DEFAULT_CSP
        LOGGER.info(
            "http_request request_id=%s method=%s path=%s status=%s duration_ms=%.2f",
            req_id,
            request.method,
            request.path,
            response.status_code,
            duration_ms,
        )
        return response

    @app.get("/")
    def index() -> Any:
        return Response(CONSOLE_HTML, mimetype="text/html")

    @app.get("/api/health")
    def api_health() -> Any:
        auth_err = _require_auth()
        if auth_err is not None:
            return auth_err
        return jsonify(engine_service.health())


    @app.get("/api/ready")
    def api_ready() -> Any:
        auth_err = _require_auth()
        if auth_err is not None:
            return auth_err
        rep = engine_service.readiness()
        return jsonify(rep), (200 if rep["ready"] else 503)

    @app.get("/api/engines")
    def api_engines() -> Any:
        auth_err = _require_auth()
        if auth_err is not None:
            return auth_err
        engines = engine_service.list_engines()
        return jsonify({"count": len(engines), "engines": engines})

    @app.get("/api/sessions")
    def api_list_sessions() -> Any:
        auth_err = _require_auth()
        if auth_err is not None:
            return auth_err
        sessions = engine_service.list_sessions()
        return jsonify({"count": len(sessions), "sessions": sessions})

    @app.post("/api/sessions")
    def api_create_session() -> Any:
        auth_err = _require_auth()
        if auth_err is not None:
            return auth_err
        try:
            created = engine_service.create_session()
            return jsonify(created), 201
        except AgentError as err:
            return jsonify({"error": str(err), "error_code": err.code}), 400
        except Exception as exc:  # noqa: BLE001
            LOGGER.exception("api_create_session failed")
            return jsonify({"error": f"internal error ({type(exc).__name__})"}), 500

    @app.post("/api/sessions/<session_uuid>/turn")
    def api_run_turn(session_uuid: str) -> Any:
        auth_err = _require_auth()
        if auth_err is not None:
            return auth_err
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify({"error": "JSON object body required"}), 400
        prompt_text = str(body.get("prompt", "")).strip()
        if not prompt_text:
            return jsonify({"error": "field 'prompt' is required"}), 400
        try:
            timeout_sec = max(_MIN_TIMEOUT_SEC, min(_MAX_TIMEOUT_SEC, float(body.get("timeout_sec", 120.0))))
        except (TypeError, ValueError):
            return jsonify({"error": "field 'timeout_sec' must be a number"}), 400
        try:
            result = engine_service.run_turn(session_uuid, prompt_text, timeout_sec=timeout_sec)
            return jsonify(result), 200
        except ValueError as err:
            return jsonify({"error": str(err)}), 400
        except AgentError as err:
            return jsonify({"error": str(err), "error_code": err.code}), 400
        except Exception as exc:  # noqa: BLE001
            LOGGER.exception("api_run_turn failed for session %s", session_uuid)
            return jsonify({"error": f"internal error ({type(exc).__name__})"}), 500

    @app.get("/api/confirmations")
    def api_confirmations() -> Any:
        auth_err = _require_auth()
        if auth_err is not None:
            return auth_err
        pending = engine_service.list_pending_confirmations()
        return jsonify({"count": len(pending), "pending": pending})

    @app.post("/api/confirmations/<request_id>")
    def api_resolve_confirmation(request_id: str) -> Any:
        auth_err = _require_auth()
        if auth_err is not None:
            return auth_err
        body = request.get_json(silent=True) or {}
        approved = bool(body.get("approved", False))
        ok = engine_service.resolve_confirmation(request_id, approved=approved)
        if not ok:
            return jsonify({"error": "confirmation request not found"}), 404
        return jsonify({"request_id": request_id, "approved": approved, "resolved": True})


    @app.get("/api/heartbeat")
    def api_heartbeat() -> Any:
        auth_err = _require_auth()
        if auth_err is not None:
            return auth_err
        return jsonify(engine_service.heartbeat.read_state())

    @app.post("/api/heartbeat/killswitch")
    def api_heartbeat_killswitch() -> Any:
        auth_err = _require_auth()
        if auth_err is not None:
            return auth_err
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or "armed" not in body:
            return jsonify({"error": "JSON body with boolean 'armed' field is required"}), 400
        armed = bool(body.get("armed"))
        reason = str(body.get("reason", "")).strip()
        if armed:
            state = engine_service.heartbeat.arm_killswitch(
                reason=reason or "Halted via Flask API",
                updated_by="flask_api",
            )
        else:
            state = engine_service.heartbeat.disarm_killswitch(
                reason=reason or "Resumed via Flask API",
                updated_by="flask_api",
            )
        return jsonify(state), 200

    @app.post("/api/heartbeat/stop")
    def api_heartbeat_stop() -> Any:
        auth_err = _require_auth()
        if auth_err is not None:
            return auth_err
        engine_service.heartbeat.stop_goal()
        return jsonify({"stopped": True, "heartbeat": engine_service.heartbeat.read_state()}), 200

    @app.post("/api/sessions/<session_uuid>/goal")
    def api_run_goal(session_uuid: str) -> Any:
        auth_err = _require_auth()
        if auth_err is not None:
            return auth_err
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify({"error": "JSON object body required"}), 400
        goal_text = str(body.get("goal", "")).strip()
        if not goal_text:
            return jsonify({"error": "field 'goal' is required"}), 400
        max_turns = body.get("max_turns")
        try:
            max_turns_int = max(1, min(100, int(max_turns))) if max_turns is not None else None
            timeout_sec = max(_MIN_TIMEOUT_SEC, min(_MAX_TIMEOUT_SEC, float(body.get("timeout_sec", 120.0))))
        except (TypeError, ValueError):
            return jsonify({"error": "max_turns/timeout_sec must be valid numbers"}), 400
        background = bool(body.get("background", False))
        try:
            if background:
                started = engine_service.heartbeat.start_goal_async(
                    goal_text,
                    session_uuid=session_uuid,
                    max_turns=max_turns_int,
                    turn_timeout_sec=timeout_sec,
                )
                return jsonify(started), 202
            result = engine_service.heartbeat.run_goal(
                goal_text,
                session_uuid=session_uuid,
                max_turns=max_turns_int,
                turn_timeout_sec=timeout_sec,
            )
            return jsonify(result), 200
        except (ValueError, RuntimeError) as err:
            return jsonify({"error": str(err)}), 400
        except AgentError as err:
            return jsonify({"error": str(err), "error_code": err.code}), 400
        except Exception as exc:  # noqa: BLE001
            LOGGER.exception("api_run_goal failed for session %s", session_uuid)
            return jsonify({"error": f"internal error ({type(exc).__name__})"}), 500


    @app.post("/api/sessions/<session_uuid>/autonomous")
    def api_run_autonomous(session_uuid: str) -> Any:
        auth_err = _require_auth()
        if auth_err is not None:
            return auth_err
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify({"error": "JSON object body required"}), 400
        objective = str(body.get("objective", "")).strip()
        if not objective:
            return jsonify({"error": "field 'objective' is required"}), 400
        try:
            result = engine_service.run_autonomous_goal(
                objective,
                session_uuid=session_uuid,
                acceptance_criteria=list(body.get("acceptance_criteria") or []),
                check_commands=list(body.get("check_commands") or []),
                http_probes=list(body.get("http_probes") or []),
                workspace_root=_resolve_confined_workspace(body.get("workspace_root")),
                max_iterations=max(1, min(50, int(body.get("max_iterations", 8)))),
                max_wall_time_sec=max(10, min(3600, int(body.get("max_wall_time_sec", 600)))),
                stagnation_threshold=max(1, min(20, int(body.get("stagnation_threshold", 3)))),
                turn_timeout_sec=max(_MIN_TIMEOUT_SEC, min(_MAX_TIMEOUT_SEC, float(body.get("timeout_sec", 120.0)))),
            )
            return jsonify(result), 200
        except (ValueError, RuntimeError) as err:
            return jsonify({"error": str(err)}), 400
        except AgentError as err:
            return jsonify({"error": str(err), "error_code": err.code}), 400
        except Exception as exc:  # noqa: BLE001
            LOGGER.exception("api_run_autonomous failed for session %s", session_uuid)
            return jsonify({"error": f"internal error ({type(exc).__name__})"}), 500

    @app.get("/api/events")
    def api_events() -> Any:
        auth_err = _require_auth()
        if auth_err is not None:
            return auth_err
        raw_max_events = request.args.get("max_events", type=int)
        max_events = max(1, min(1000, raw_max_events)) if raw_max_events is not None else None
        with sse_lock:
            if active_sse[0] >= _MAX_SSE_SUBSCRIBERS:
                return jsonify({"error": "too many concurrent SSE subscribers"}), 429

        def _stream() -> Iterator[str]:
            with sse_lock:
                if active_sse[0] >= _MAX_SSE_SUBSCRIBERS:
                    yield f"data: {json.dumps({'event_type': 'ERROR', 'error': 'too many concurrent SSE subscribers'})}\n\n"
                    return
                active_sse[0] += 1
            sub_q = engine_service.subscribe_events()
            emitted = 0
            try:
                yield f"data: {json.dumps({'event_type': 'CONNECTED', 'version': VERSION})}\n\n"
                emitted += 1
                while max_events is None or emitted < max_events:
                    try:
                        evt = sub_q.get(timeout=15.0)
                        yield f"data: {json.dumps(evt)}\n\n"
                        emitted += 1
                        if evt.get("event_type") == "SERVICE_SHUTDOWN":
                            break
                    except queue.Empty:
                        yield ": keepalive\n\n"
            finally:
                engine_service.unsubscribe_events(sub_q)
                with sse_lock:
                    active_sse[0] = max(0, active_sse[0] - 1)

        return Response(stream_with_context(_stream()), mimetype="text/event-stream")

    app.config["MODERN_AGENT_SERVICE"] = engine_service
    return app


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    """Parse CLI arguments for the standalone Flask wrapper server."""
    parser = argparse.ArgumentParser(description="Modern_Agent Flask REST + SSE Wrapper")
    parser.add_argument("--version", action="store_true", help="Print version and exit")
    parser.add_argument("--about", action="store_true", help="Print metadata and exit")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=5050, help="Bind port (default: 5050)")
    parser.add_argument("--token", default="", help="[DEPRECATED: visible in ps] API token; prefer MODERN_AGENT_API_TOKEN or --token-file")
    parser.add_argument("--token-file", default="", help="Path to a file containing the API token (avoids exposing secret in argv/ps)")
    parser.add_argument("--allow-unauthenticated", action="store_true", help="Explicitly allow starting the HTTP server without an API token")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the Flask wrapper HTTP server."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        stream=sys.stderr,
    )
    args = parse_args(argv)
    if args.version:
        print(f"Modern_Agent_Design Flask Wrapper {VERSION}")
        return 0
    if args.about:
        print(f"Modern_Agent Flask Wrapper {VERSION} (BEJSON Release 320)")
        print("Endpoints: /api/health, /api/ready, /api/engines, /api/sessions, /api/sessions/<uuid>/turn, /api/sessions/<uuid>/goal, /api/sessions/<uuid>/autonomous, /api/heartbeat, /api/heartbeat/killswitch, /api/heartbeat/stop, /api/confirmations, /api/events")
        return 0

    file_token = ""
    if getattr(args, "token_file", ""):
        file_token = Path(args.token_file).read_text(encoding="utf-8").strip()
    if args.token:
        LOGGER.warning("Passing --token on CLI argv exposes the secret in process listings (ps); prefer MODERN_AGENT_API_TOKEN or --token-file.")
    effective_token = (file_token or args.token or os.environ.get("MODERN_AGENT_API_TOKEN", "")).strip()
    if not effective_token and not args.allow_unauthenticated:
        sys.stderr.write(
            "ERROR: Refusing to start unauthenticated Flask server. "
            "Pass --token, set MODERN_AGENT_API_TOKEN, or pass --allow-unauthenticated.\n"
        )
        return 2
    service = ModernAgentEngineService(version_tag=VERSION)
    app = create_app(service=service, api_token=effective_token or None, auto_start=True, allow_unauthenticated=bool(args.allow_unauthenticated))
    try:
        app.run(host=args.host, port=args.port, debug=False, threaded=True, use_reloader=False)
    except KeyboardInterrupt:
        LOGGER.info("Flask wrapper interrupted; shutting down.")
    finally:
        service.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())

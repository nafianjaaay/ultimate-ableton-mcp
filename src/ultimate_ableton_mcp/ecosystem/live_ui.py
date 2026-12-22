"""Loopback-only HTTP Companion Studio server (Dark Obsidian Studio Glass, stdlib only)."""

from __future__ import annotations

import json
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from ultimate_ableton_mcp.bridge import AbletonBridgeClient, run_doctor
from ultimate_ableton_mcp.config import Settings, get_settings
from ultimate_ableton_mcp.ecosystem.profiles import search_producer_kb
from ultimate_ableton_mcp.offline import list_shipped_plugin_maps

STUDIO_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Ultimate Ableton MCP Studio</title>
<style>
  :root{--bg:#05070b;--ink:#f5f7fa;--dim:#98a3b3;--amber:#ff9a4d;--cyan:#64d2ff;--green:#30d158;}
  *{box-sizing:border-box;margin:0;padding:0}
  body{min-height:100vh;background:radial-gradient(circle at 15% 15%,#131c2b 0%,#06080d 55%,#040508 100%);
    color:var(--ink);font-family:"Segoe UI",-apple-system,sans-serif;padding:24px}
  .shell{max-width:1040px;margin:0 auto;display:flex;flex-direction:column;gap:16px}
  .glass{border-radius:26px;padding:10px;background:linear-gradient(148deg,rgba(255,255,255,.11),rgba(14,19,28,.62) 40%,rgba(7,10,16,.76));
    border:1px solid rgba(255,255,255,.16);backdrop-filter:blur(22px);box-shadow:0 24px 52px rgba(0,0,0,.5)}
  .inner{border-radius:16px;padding:16px 18px;background:rgba(5,8,14,.52);border:1px solid rgba(255,255,255,.07)}
  .top{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
  h1{font-size:18px;font-weight:700;letter-spacing:-.02em}
  .pill{font-family:Consolas,monospace;font-size:11px;padding:4px 10px;border-radius:999px;border:1px solid rgba(100,210,255,.35);background:rgba(100,210,255,.12);color:var(--cyan)}
  .pill.ok{border-color:rgba(48,209,88,.4);background:rgba(48,209,88,.14);color:#6ee78f}
  .pill.off{border-color:rgba(255,154,77,.4);background:rgba(255,154,77,.14);color:#ffb982}
  .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}
  .card{border-radius:14px;padding:12px;background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.08)}
  .k{font-size:11px;color:var(--dim);margin-bottom:4px}.v{font-family:Consolas,monospace;font-size:16px;font-weight:700}
  input{width:100%;padding:10px 12px;border-radius:12px;background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.14);color:var(--ink);font-size:13px}
  .kb-item{padding:9px 11px;border-radius:10px;background:rgba(255,255,255,.035);border:1px solid rgba(255,255,255,.06);margin-top:8px;font-size:12px;line-height:1.35}
  .kb-id{font-family:Consolas,monospace;color:var(--amber);font-size:11px;margin-bottom:2px}
  pre{font-family:Consolas,monospace;font-size:11.5px;color:#d6deea;white-space:pre-wrap;word-break:break-word;margin-top:8px}
</style>
</head>
<body>
<div class="shell">
  <div class="glass"><div class="inner top">
    <h1>Ultimate Ableton MCP Studio</h1>
    <div style="display:flex;gap:8px;align-items:center">
      <span id="bridge-pill" class="pill off">Bridge: checking</span>
      <span id="maps-pill" class="pill">Maps: --</span>
    </div>
  </div></div>
  <div class="glass"><div class="inner">
    <div class="grid" id="metrics"></div>
  </div></div>
  <div class="glass"><div class="inner">
    <div style="font-size:13px;font-weight:600;margin-bottom:8px">Producer Knowledge Base (Local BM25)</div>
    <input id="q" placeholder="Search sidechain, house, roar, volume curve, vst3..." />
    <div id="kb"></div>
  </div></div>
  <div class="glass"><div class="inner">
    <div style="font-size:13px;font-weight:600">Live Session Snapshot</div>
    <pre id="session">Waiting for Ableton Live bridge on 127.0.0.1:9880...</pre>
  </div></div>
</div>
<script>
async function refresh(){
  const s = await fetch('/api/status').then(r=>r.json());
  const bp = document.getElementById('bridge-pill');
  bp.textContent = s.doctor.bridge_reachable ? 'Bridge: ONLINE' : 'Bridge: STANDBY';
  bp.className = 'pill ' + (s.doctor.bridge_reachable ? 'ok' : 'off');
  document.getElementById('maps-pill').textContent = `${s.maps.vst3_count} VST3 / ${s.maps.midi_cc_count} CC`;
  const m = [
    ['OS / Build', s.doctor.windows_build ? `Win Build ${s.doctor.windows_build}` : s.doctor.os],
    ['WASAPI Sidecar', s.doctor.wasapi_tap_binary.built ? 'Built' : 'Missing'],
    ['GPU', s.doctor.gpu.available ? `${s.doctor.gpu.name} (${s.doctor.gpu.vram_total_mb} MB)` : 'CPU only'],
    ['Cloud Audio', s.doctor.privacy.cloud_audio_enabled ? 'Opt-in ON' : 'Blocked (local)'],
    ['Script Hash', s.doctor.remote_script_source_hash],
    ['Bridge', s.doctor.bridge_endpoint],
  ];
  document.getElementById('metrics').innerHTML = m.map(([k,v])=>`<div class="card"><div class="k">${k}</div><div class="v">${v}</div></div>`).join('');
  if(s.doctor.bridge_reachable){
    const ses = await fetch('/api/session').then(r=>r.json());
    document.getElementById('session').textContent = JSON.stringify(ses, null, 2);
  }
}
async function runKb(){
  const q = encodeURIComponent(document.getElementById('q').value);
  const res = await fetch('/api/kb?q=' + q).then(r=>r.json());
  document.getElementById('kb').innerHTML = res.results.map(r=>`<div class="kb-item"><div class="kb-id">${r.id} (${r.kind})</div><div>${r.text}</div></div>`).join('');
}
document.getElementById('q').addEventListener('input', runKb);
refresh(); runKb();
</script>
</body>
</html>"""


def _make_handler(settings: Settings) -> type[BaseHTTPRequestHandler]:
    class StudioHandler(BaseHTTPRequestHandler):
        def log_message(self, _format: str, *_args: Any) -> None:
            return

        def _send_json(self, code: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/":
                body = STUDIO_HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Content-Security-Policy", "default-src 'self' 'unsafe-inline'")
                self.end_headers()
                self.wfile.write(body)
                return
            if parsed.path == "/api/status":
                maps = list_shipped_plugin_maps()
                self._send_json(200, {
                    "doctor": run_doctor(),
                    "maps": {"vst3_count": maps["vst3_count"], "midi_cc_count": maps["midi_cc_count"]},
                })
                return
            if parsed.path == "/api/kb":
                qs = urllib.parse.parse_qs(parsed.query)
                q = qs.get("q", [""])[0]
                self._send_json(200, {"results": search_producer_kb(q, top_k=8)})
                return
            if parsed.path == "/api/session":
                client = AbletonBridgeClient(settings)
                try:
                    client.connect()
                    ov = client.call("get_session_overview")
                    self._send_json(200, {"ok": True, "session": ov})
                except Exception as exc:
                    self._send_json(503, {"ok": False, "error": str(exc)})
                finally:
                    client.close()
                return
            self._send_json(404, {"error": "not_found"})

    return StudioHandler


def create_studio_server(host: str = "127.0.0.1", port: int = 8765, settings: Settings | None = None) -> ThreadingHTTPServer:
    """Create loopback-only HTTP Companion Studio server."""
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise PermissionError(f"Refusing non-loopback studio bind: {host}")
    cfg = settings or get_settings()
    return ThreadingHTTPServer((host, port), _make_handler(cfg))

"""A small local web page for trying mc-log-doctor without the command line.

Run it with ``mc-log-doctor --serve``. It only listens on 127.0.0.1, so the
log you paste never leaves your computer.
"""

from __future__ import annotations

import json
import sys
import webbrowser
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .analyzer import analyze

MAX_BYTES = 20 * 1024 * 1024
LOCAL_HOSTS = ("127.0.0.1", "localhost", "[::1]")

EXAMPLE_LOG = (
    "[12:00:01 INFO]: Starting minecraft server version 1.20.4\n"
    "[12:00:01 INFO]: This server is running Paper version git-Paper-496 (MC: 1.20.4)\n"
    "[12:00:05 ERROR]: [ModernPluginLoadingStrategy] Could not load 'plugins/BrokenPlugin-1.0.jar' in folder 'plugins'\n"
    "org.bukkit.plugin.UnknownDependencyException: Unknown dependency Vault. Please download and install Vault to run this plugin.\n"
    "\tat io.papermc.paper.plugin.provider.entrypoint.DependencyContextHolder.validateDependency(DependencyContextHolder.java:50) ~[paper-1.20.4.jar:git-Paper-496]\n"
    "[12:00:08 ERROR]: Error occurred while enabling Shopkeep v2.1.0 (Is it up to date?)\n"
    "java.lang.NullPointerException: Cannot invoke \"ConfigurationSection.getKeys(boolean)\" because \"section\" is null\n"
    "\tat com.example.shopkeep.ShopManager.load(ShopManager.java:42) ~[Shopkeep-2.1.0.jar:?]\n"
    "\tat com.example.shopkeep.Shopkeep.onEnable(Shopkeep.java:18) ~[Shopkeep-2.1.0.jar:?]\n"
    "[12:00:09 INFO]: Done (4.2s)! For help, type \"help\"\n"
    "[12:10:00 WARN]: Can't keep up! Is the server overloaded? Running 2500ms or 50 ticks behind\n"
    "[12:10:30 WARN]: Can't keep up! Is the server overloaded? Running 5123ms or 102 ticks behind\n"
    "[12:20:00 ERROR]: Could not pass event PlayerJoinEvent to ChatPlus v1.4\n"
    "java.lang.IllegalStateException: Cannot read database\n"
    "\tat com.chatplus.Db.read(Db.java:10) ~[ChatPlus-1.4.jar:?]\n"
    "Caused by: java.sql.SQLException: no such table: players\n"
    "\tat org.sqlite.core.DB.newSQLException(DB.java:1) ~[sqlite-jdbc.jar:?]\n"
    "[12:21:00 ERROR]: Could not pass event PlayerJoinEvent to ChatPlus v1.4\n"
    "java.lang.IllegalStateException: Cannot read database\n"
    "\tat com.chatplus.Db.read(Db.java:10) ~[ChatPlus-1.4.jar:?]\n"
    "Caused by: java.sql.SQLException: no such table: players\n"
    "\tat org.sqlite.core.DB.newSQLException(DB.java:1) ~[sqlite-jdbc.jar:?]\n"
)

PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>mc-log-doctor</title>
<link rel="icon" href="data:,">
<style>
  :root {
    --bg: #101214; --panel: #171a1d; --line: #2a2f34; --text: #d5dae0;
    --dim: #8b949e; --green: #6fcf7f; --red: #f0716b; --amber: #e0b04a; --blue: #6aa9e0;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; background: var(--bg); color: var(--text);
    font: 14px/1.5 ui-monospace, "Cascadia Mono", "SF Mono", Menlo, Consolas, monospace;
  }
  header { padding: 14px 20px; border-bottom: 1px solid var(--line); display: flex; gap: 16px; align-items: baseline; flex-wrap: wrap; }
  header h1 { margin: 0; font-size: 16px; font-weight: 600; color: var(--green); }
  header span { color: var(--dim); }
  main { display: grid; grid-template-columns: 1fr 1fr; gap: 0; min-height: calc(100vh - 92px); }
  @media (max-width: 820px) { main { grid-template-columns: 1fr; } }
  .col { padding: 16px 20px; min-width: 0; }
  .col + .col { border-left: 1px solid var(--line); }
  @media (max-width: 820px) { .col + .col { border-left: 0; border-top: 1px solid var(--line); } }
  .bar { display: flex; gap: 8px; margin-bottom: 10px; flex-wrap: wrap; }
  button, label.btn {
    font: inherit; color: var(--text); background: var(--panel); border: 1px solid var(--line);
    padding: 5px 12px; border-radius: 3px; cursor: pointer;
  }
  button:hover, label.btn:hover { border-color: var(--dim); }
  button.go { color: #0b130d; background: var(--green); border-color: var(--green); font-weight: 600; }
  textarea {
    width: 100%; height: calc(100vh - 190px); min-height: 260px; resize: vertical;
    background: var(--panel); color: var(--text); border: 1px solid var(--line); border-radius: 3px;
    padding: 10px; font: 12.5px/1.45 inherit; white-space: pre; overflow: auto;
  }
  textarea:focus { outline: 1px solid var(--green); }
  #sum { color: var(--dim); margin-bottom: 12px; }
  .card { border: 1px solid var(--line); border-left-width: 3px; background: var(--panel); border-radius: 3px; padding: 10px 12px; margin-bottom: 10px; }
  .card.error { border-left-color: var(--red); }
  .card.warning { border-left-color: var(--amber); }
  .card.info { border-left-color: var(--blue); }
  .head { display: flex; gap: 10px; align-items: baseline; }
  .tag { font-size: 11px; letter-spacing: .04em; }
  .error .tag { color: var(--red); } .warning .tag { color: var(--amber); } .info .tag { color: var(--blue); }
  .title { font-weight: 600; overflow-wrap: anywhere; }
  .meta { color: var(--dim); font-size: 12px; margin: 2px 0 6px; }
  .row { display: grid; grid-template-columns: 52px 1fr; gap: 8px; margin-top: 4px; }
  .row b { color: var(--dim); font-weight: 400; }
  .row span { overflow-wrap: anywhere; }
  .ok { color: var(--green); }
  footer { padding: 10px 20px; color: var(--dim); font-size: 12px; border-top: 1px solid var(--line); }
</style>
</head>
<body>
<header>
  <h1>mc-log-doctor</h1>
  <span>paste a server log, see what's wrong</span>
</header>
<main>
  <div class="col">
    <div class="bar">
      <button class="go" id="run">Analyze</button>
      <button id="example">Load example</button>
      <label class="btn">Open file<input id="file" type="file" hidden></label>
      <button id="clear">Clear</button>
    </div>
    <textarea id="log" spellcheck="false" placeholder="Paste latest.log here, or drop a file onto this box."></textarea>
  </div>
  <div class="col">
    <div id="sum">Nothing analyzed yet.</div>
    <div id="out"></div>
  </div>
</main>
<footer>Runs on your computer only (127.0.0.1). The log is not uploaded anywhere.</footer>
<script>
const EXAMPLE = __EXAMPLE__;
const $ = id => document.getElementById(id);
const log = $('log'), out = $('out'), sum = $('sum');

function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined) n.textContent = text;
  return n;
}
function row(label, text) {
  const r = el('div', 'row');
  r.append(el('b', '', label), el('span', '', text));
  return r;
}
function render(rep) {
  out.replaceChildren();
  const bits = [];
  if (rep.server) bits.push(rep.server);
  const lv = Object.entries(rep.levels || {}).map(([k, v]) => v + ' ' + k.toLowerCase());
  bits.push(rep.entries + ' entries' + (lv.length ? ' (' + lv.join(', ') + ')' : ''));
  sum.textContent = bits.join('  |  ');
  if (!rep.findings.length) {
    out.append(el('p', 'ok', 'Nothing known is wrong with this log.'));
    return;
  }
  for (const f of rep.findings) {
    const card = el('section', 'card ' + f.severity);
    const head = el('div', 'head');
    head.append(el('span', 'tag', f.severity.toUpperCase()), el('span', 'title', f.title));
    card.append(head);
    const meta = [];
    if (f.kind !== 'lag') {
      meta.push('seen ' + f.count + 'x');
      meta.push(f.first_line === f.last_line ? 'line ' + f.first_line : 'lines ' + f.first_line + '-' + f.last_line);
    }
    if (f.plugin) meta.push('plugin: ' + f.plugin);
    if (meta.length) card.append(el('div', 'meta', meta.join('  |  ')));
    if (f.detail) card.append(row('cause', f.detail));
    if (f.advice) card.append(row('fix', f.advice));
    out.append(card);
  }
}
async function run() {
  if (!log.value.trim()) { sum.textContent = 'Paste a log first.'; out.replaceChildren(); return; }
  sum.textContent = 'Reading...';
  try {
    const r = await fetch('/api/analyze', { method: 'POST', body: log.value });
    if (!r.ok) throw new Error('server said ' + r.status);
    render(await r.json());
  } catch (e) {
    sum.textContent = 'That did not work: ' + e.message;
  }
}
function load(file) {
  if (file) file.text().then(t => { log.value = t; run(); });
}
$('run').onclick = run;
$('example').onclick = () => { log.value = EXAMPLE; run(); };
$('clear').onclick = () => { log.value = ''; out.replaceChildren(); sum.textContent = 'Nothing analyzed yet.'; };
$('file').onchange = e => load(e.target.files[0]);
log.addEventListener('dragover', e => e.preventDefault());
log.addEventListener('drop', e => { e.preventDefault(); load(e.dataTransfer.files[0]); });
</script>
</body>
</html>
"""


def render_page() -> str:
    example = json.dumps(EXAMPLE_LOG).replace("</", "<\\/")
    return PAGE.replace("__EXAMPLE__", example)


def _host_is_local(header: str) -> bool:
    host = (header or "").strip().lower()
    name = host.split("]")[0] + "]" if host.startswith("[") else host.split(":")[0]
    return name in LOCAL_HOSTS


class Handler(BaseHTTPRequestHandler):
    server_version = "mc-log-doctor"

    def log_message(self, *args):  # keep the terminal quiet
        pass

    def _send(self, code: int, body, content_type: str) -> None:
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if not _host_is_local(self.headers.get("Host", "")):
            self._send(403, "forbidden", "text/plain; charset=utf-8")
        elif self.path in ("/", "/index.html"):
            self._send(200, render_page(), "text/html; charset=utf-8")
        else:
            self._send(404, "not found", "text/plain; charset=utf-8")

    def do_POST(self) -> None:
        if not _host_is_local(self.headers.get("Host", "")):
            return self._send(403, "forbidden", "text/plain; charset=utf-8")
        if self.path != "/api/analyze":
            return self._send(404, "not found", "text/plain; charset=utf-8")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BYTES:
            return self._send(413, "log too large", "text/plain; charset=utf-8")
        text = self.rfile.read(length).decode("utf-8", errors="replace")
        report = analyze(text.splitlines(keepends=True))
        self._send(200, json.dumps(asdict(report)), "application/json")


def make_server(port: int = 8765) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def serve(port: int = 8765, open_browser: bool = True) -> int:
    try:
        server = make_server(port)
    except OSError as exc:
        print("mc-log-doctor: could not start on port {}: {}".format(port, exc), file=sys.stderr)
        print("Try another one with --port.", file=sys.stderr)
        return 2
    url = "http://127.0.0.1:{}/".format(server.server_address[1])
    print("mc-log-doctor is running at " + url)
    print("Press Ctrl+C to stop.")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0

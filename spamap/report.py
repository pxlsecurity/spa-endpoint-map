"""Write what was found as Markdown, JSON, CSV, and as a request list for authz-matrix."""

import csv
import html
import io
import json
import re

from . import __version__

ORDER = {"GET": 0, "GET?": 0, "POST": 1, "POST?": 1, "PUT": 2, "PATCH": 3, "DELETE": 4, "HEAD": 5, "OPTIONS": 6, "WS": 7, "SSE": 8, "?": 9}


def _sorted(result, kinds):
    items = [e for e in result.endpoints.values() if e.kind in kinds]
    return sorted(items, key=lambda e: (e.path.replace("{base}", ""), ORDER.get(e.method, 9)))


def to_dict(result):
    return {
        "tool": "spamap", "version": __version__,
        "files_read": len(result.files),
        "source_maps": [{"file": f, "sources": n} for f, n in result.sourcemaps],
        "endpoints": [{"method": e.method, "path": e.path, "kind": e.kind, "confidence": e.confidence,
                       "params": e.params, "body_keys": e.body_keys, "seen": e.count, "files": sorted(e.files)}
                      for e in _sorted(result, ("api", "socket", "path"))],
        "routes": sorted(result.routes),
        "hosts": sorted(result.hosts),
        "graphql": [{"type": t, "name": n} for t, n in sorted(result.graphql)],
        "secrets_to_review": result.secrets,
    }


def to_json(result):
    return json.dumps(to_dict(result), indent=2)


def to_csv(result):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["method", "path", "kind", "confidence", "params", "body_keys", "seen", "files"])
    for e in _sorted(result, ("api", "socket", "path")):
        writer.writerow([e.method, e.path, e.kind, e.confidence, " ".join(e.params), " ".join(e.body_keys), e.count,
                         " ".join(sorted(e.files))])
    return buffer.getvalue()


def _table(items):
    out = ["| Method | Path | Parameters | Body fields | Seen in |", "|---|---|---|---|---|"]
    for e in items:
        files = sorted(e.files)
        where = files[0] + (f" (+{len(files) - 1})" if len(files) > 1 else "")
        out.append(f"| {e.method} | `{e.path}` | {', '.join(e.params) or '-'} | {', '.join(e.body_keys) or '-'} | {where} |")
    return out


def to_markdown(result):
    called = [e for e in _sorted(result, ("api",)) if e.confidence in ("called", "likely")]
    hinted = [e for e in _sorted(result, ("api",)) if e.confidence == "hinted"]
    sockets = _sorted(result, ("socket",))
    other = _sorted(result, ("path",))
    out = ["# Endpoint map", "",
           f"{len(result.files)} file(s) read" + (f", {sum(n for _, n in result.sourcemaps)} original source file(s) "
                                                   f"recovered from source maps" if result.sourcemaps else "") + ".",
           "",
           f"- **{len(called)}** API calls with a known method",
           f"- **{len(hinted)}** API paths found as plain strings (method unknown)",
           f"- **{len(sockets)}** WebSocket or event-stream addresses",
           f"- **{len(result.routes)}** client-side routes",
           f"- **{len(result.hosts)}** hosts",
           f"- **{len(result.graphql)}** GraphQL operations",
           f"- **{len(result.secrets)}** value(s) that look like secrets", ""]
    if called:
        out += ["## API calls", "", "`{name}` marks a value filled in at run time. `{base}` is the API base address.", ""]
        if any(e.confidence == "likely" for e in called):
            out += ["`GET?` and `POST?` are informed guesses: the path is handed to one of the application's own "
                    "functions (alone or with a condition: `GET?`; together with a data object: `POST?`), or is the "
                    "key of a data-fetching hook. Confirm the method before relying on it.", ""]
        out += _table(called) + [""]
    if hinted:
        out += ["## API paths with unknown method", "",
                "These strings look like API paths, but the code that calls them was not found next to them.", ""]
        out += _table(hinted) + [""]
    if sockets:
        out += ["## WebSocket and event streams", ""] + _table(sockets) + [""]
    if result.graphql:
        out += ["## GraphQL operations", ""] + [f"- {t} `{n}`" for t, n in sorted(result.graphql)] + [""]
    if result.routes:
        out += ["## Client-side routes", "", "Pages of the application. Useful for finding screens a role cannot reach "
                "through the menu.", ""] + [f"- `{r}`" for r in sorted(result.routes)] + [""]
    if result.hosts:
        out += ["## Hosts", ""] + [f"- `{h}`" for h in sorted(result.hosts)] + [""]
    if result.secrets:
        out += ["## Values to review", "", "Shown shortened. Many keys in front-end code are public by design "
                "(for example map keys); check what each one can do.", "",
                "| Type | Value | File |", "|---|---|---|"]
        out += [f"| {s['type']} | `{s['value']}` | {s['file']} |" for s in result.secrets] + [""]
    if other:
        out += ["## Other paths", ""] + _table(other) + [""]
    return "\n".join(out)


def to_authz_matrix(result, base_url, owner):
    """GET endpoints without run-time values, ready for authz-matrix."""
    base_url = base_url.rstrip("/")
    items = []
    for e in _sorted(result, ("api",)):
        path = e.path.replace("{base}", "")
        if e.method != "GET" or re.search(r"\{\w+\}", path):
            continue
        url = path if path.startswith("http") else base_url + (path if path.startswith("/") else "/" + path)
        items.append({"name": f"GET {path}", "method": "GET", "url": url, "owner": owner})
    return json.dumps(items, indent=2)


_CSS = """
:root{--bg:#fff;--fg:#16181d;--muted:#5d6470;--line:#d9dde3;--card:#f6f7f9;--get:#1f6f43;--post:#9a5b00;--put:#1f4f99;
--del:#a3261e;--other:#5d6470;--guess:#7a5ea8}
@media (prefers-color-scheme:dark){:root{--bg:#14161a;--fg:#e8eaee;--muted:#9aa2ae;--line:#2c313a;--card:#1c1f25;
--get:#5fc08a;--post:#e0a23a;--put:#6aa7e8;--del:#f2675d;--other:#9aa2ae;--guess:#b79be0}}
*{box-sizing:border-box}body{background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif;margin:0;
padding:24px 16px}main{max-width:1150px;margin:auto}h1{margin:0 0 4px}h2{margin:30px 0 10px}
p.sub{color:var(--muted);margin:0 0 18px}.counts{display:flex;flex-wrap:wrap;gap:10px;margin:0 0 18px}
.count{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:9px 14px;min-width:120px}
.count b{display:block;font-size:24px;line-height:1.15}.count span{color:var(--muted);font-size:13px}
input{width:100%;max-width:420px;padding:8px 10px;border:1px solid var(--line);border-radius:6px;background:var(--bg);
color:var(--fg);font:inherit;margin:0 0 10px}
.wrap{overflow-x:auto}table{border-collapse:collapse;width:100%}th,td{border-bottom:1px solid var(--line);
padding:6px 10px;text-align:left;vertical-align:top}th{color:var(--muted);font-size:13px}
td.m{font:700 13px ui-monospace,SFMono-Regular,Menlo,monospace;white-space:nowrap}
.GET{color:var(--get)}.POST{color:var(--post)}.PUT,.PATCH{color:var(--put)}.DELETE{color:var(--del)}
.WS,.SSE,.unknown{color:var(--other)}.guess{color:var(--guess)}
code{font:13px ui-monospace,SFMono-Regular,Menlo,monospace;overflow-wrap:anywhere}td.f{color:var(--muted);font-size:13px}
.note{color:var(--muted);font-size:14px}ul.cols{columns:3 260px;padding-left:18px;margin:6px 0}
"""

_FILTER_JS = """
const box=document.getElementById('q');box.addEventListener('input',()=>{const q=box.value.toLowerCase();
document.querySelectorAll('tbody tr').forEach(r=>{r.style.display=r.textContent.toLowerCase().includes(q)?'':'none'})});
"""


def _method_class(method):
    if method.endswith("?") and len(method) > 1:
        return "guess"
    return "unknown" if method == "?" else method.split("/")[0]


def _html_table(items):
    esc = html.escape
    rows = ["<div class='wrap'><table><thead><tr><th>Method</th><th>Path</th><th>Parameters</th><th>Body fields</th>"
            "<th>Seen in</th></tr></thead><tbody>"]
    for e in items:
        files = sorted(e.files)
        where = files[0] + (f" (+{len(files) - 1})" if len(files) > 1 else "")
        rows.append(f"<tr><td class='m {_method_class(e.method)}'>{esc(e.method)}</td><td><code>{esc(e.path)}</code></td>"
                    f"<td>{esc(', '.join(e.params)) or '-'}</td><td>{esc(', '.join(e.body_keys)) or '-'}</td>"
                    f"<td class='f'>{esc(where)}</td></tr>")
    rows.append("</tbody></table></div>")
    return "".join(rows)


def to_html(result):
    esc = html.escape
    called = [e for e in _sorted(result, ("api",)) if e.confidence in ("called", "likely")]
    hinted = [e for e in _sorted(result, ("api",)) if e.confidence == "hinted"]
    sockets = _sorted(result, ("socket",))
    other = _sorted(result, ("path",))
    known = sum(1 for e in called if e.confidence == "called")
    out = ["<!doctype html><html lang='en'><head><meta charset='utf-8'>",
           "<meta name='viewport' content='width=device-width,initial-scale=1'>",
           f"<title>Endpoint map</title><style>{_CSS}</style></head><body><main><h1>Endpoint map</h1>",
           f"<p class='sub'>{len(result.files)} file(s) read"
           + (f", {sum(n for _, n in result.sourcemaps)} original source file(s) recovered from source maps"
              if result.sourcemaps else "") + ". Nothing was sent to the application's API.</p><div class='counts'>"]
    for number, label in ((known, "API calls, method known"), (len(called) - known, "API calls, method likely"),
                          (len(hinted), "API paths, method unknown"), (len(sockets), "WebSocket / event streams"),
                          (len(result.routes), "client-side routes"), (len(result.hosts), "hosts"),
                          (len(result.graphql), "GraphQL operations"), (len(result.secrets), "values to review")):
        if number:
            out.append(f"<div class='count'><b>{number}</b><span>{label}</span></div>")
    out.append("</div><input id='q' type='search' placeholder='Filter: type part of a path, a method or a file name' "
               "aria-label='Filter the tables'>")
    if called:
        out.append("<h2>API calls</h2><p class='note'><code>{name}</code> marks a value filled in at run time; "
                   "<code>{base}</code> is the API base address. A method ending in <code>?</code> is an informed "
                   "guess: confirm it before relying on it.</p>" + _html_table(called))
    if hinted:
        out.append("<h2>API paths with unknown method</h2><p class='note'>These strings look like API paths, but the "
                   "code that calls them was not found.</p>" + _html_table(hinted))
    if sockets:
        out.append("<h2>WebSocket and event streams</h2>" + _html_table(sockets))
    if result.secrets:
        out.append("<h2>Values to review</h2><p class='note'>Shown shortened. Many keys in front-end code are public by "
                   "design; check what each one can do.</p><div class='wrap'><table><thead><tr><th>Type</th><th>Value"
                   "</th><th>File</th></tr></thead><tbody>"
                   + "".join(f"<tr><td>{esc(x['type'])}</td><td><code>{esc(x['value'])}</code></td><td class='f'>"
                             f"{esc(x['file'])}</td></tr>" for x in result.secrets) + "</tbody></table></div>")
    if result.graphql:
        out.append("<h2>GraphQL operations</h2><ul class='cols'>"
                   + "".join(f"<li>{esc(t)} <code>{esc(n)}</code></li>" for t, n in sorted(result.graphql)) + "</ul>")
    if result.hosts:
        out.append("<h2>Hosts</h2><ul class='cols'>" + "".join(f"<li><code>{esc(h)}</code></li>"
                                                              for h in sorted(result.hosts)) + "</ul>")
    if result.routes:
        out.append("<h2>Client-side routes</h2><p class='note'>Pages of the application. Useful for finding screens a "
                   "role cannot reach through the menu.</p><ul class='cols'>"
                   + "".join(f"<li><code>{esc(r)}</code></li>" for r in sorted(result.routes)) + "</ul>")
    if other:
        out.append("<h2>Other paths</h2>" + _html_table(other))
    out.append(f"<script>{_FILTER_JS}</script></main></body></html>")
    return "".join(out)

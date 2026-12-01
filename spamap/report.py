"""Write what was found as Markdown, JSON, CSV, and as a request list for authz-matrix."""

import csv
import io
import json
import re

from . import __version__

ORDER = {"GET": 0, "GET?": 0, "POST": 1, "PUT": 2, "PATCH": 3, "DELETE": 4, "HEAD": 5, "OPTIONS": 6, "WS": 7, "SSE": 8, "?": 9}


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
            out += ["`GET?` means the path is passed alone to one of the application's own request functions: almost "
                    "always a GET, but not proven by the code next to it.", ""]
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

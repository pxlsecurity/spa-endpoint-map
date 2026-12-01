"""Download a single-page application's static files (page, scripts, lazy chunks, source maps) for offline reading.

Only GET requests for static files are sent, to the page's own host and to hosts you allow.
"""

import os
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from .jslex import literals

_SCRIPT_NAME = re.compile(r"^[\w@./\-~]+\.(?:m?js)(?:\?[\w=.&-]*)?$")
_SOURCEMAP = re.compile(r"//[#@]\s*sourceMappingURL=([^\s'\"]+)\s*$")
# webpack: e => "static/js/" + ({1:"name"}[e] || e) + "." + {1:"hash"}[e] + ".chunk.js"
_WEBPACK_U = re.compile(r"\.u=(?:function\(\w+\)\{return|\w+=>)\s*\"([\w./\-]*)\"\s*\+\s*(?:\(?(?:\(?\{([^{}]*)\}\)?\[\w+\]"
                        r"\s*\|\|\s*\w+|\w+)\)?)\s*\+\s*\"([\w.\-]*)\"\s*(?:\+\s*\{([^{}]*)\}\[\w+\]\s*\+\s*\"([\w.\-]*)\")?")
_PAIR = re.compile(r"[\"']?([\w\-]+)[\"']?\s*:\s*\"([^\"]*)\"")
_PUBLIC_PATH = re.compile(r"\.p=\"([^\"]*)\"")


class _Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts, self.inline, self._in_script = [], [], False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script":
            if attrs.get("src"):
                self.scripts.append(attrs["src"])
            else:
                self._in_script = True
        elif tag == "link" and attrs.get("href") and (attrs.get("rel") or "") in ("modulepreload", "preload", "prefetch") \
                and re.search(r"\.m?js(\?|$)", attrs["href"]):
            self.scripts.append(attrs["href"])

    def handle_endtag(self, tag):
        if tag == "script":
            self._in_script = False

    def handle_data(self, data):
        if self._in_script and data.strip():
            self.inline.append(data)


def webpack_chunks(text):
    """Chunk file names from webpack's chunk-name function, when it has the usual shape."""
    names = []
    for match in _WEBPACK_U.finditer(text):
        prefix, name_map, middle, hash_map, suffix = match.groups()
        named = dict(_PAIR.findall(name_map or ""))
        if hash_map is None:
            continue
        for chunk_id, digest in _PAIR.findall(hash_map):
            names.append(f"{prefix}{named.get(chunk_id, chunk_id)}{middle}{digest}{suffix}")
    public = _PUBLIC_PATH.search(text)
    return names, (public.group(1) if public else None)


def local_name(url):
    parts = urlsplit(url)
    path = parts.path.lstrip("/") or "index.html"
    if path.endswith("/"):
        path += "index.html"
    safe = "/".join(re.sub(r"[^\w.\-@~]", "_", piece) for piece in path.split("/") if piece not in ("", ".", ".."))
    return os.path.join(parts.netloc.replace(":", "_"), safe)


def fetch(url, out_dir, client, allow_hosts=(), max_files=400, want_maps=True, log=None):
    log = log or (lambda text: None)
    start = urlsplit(url)
    allowed = {start.netloc.lower()} | {h.lower() for h in allow_hosts}
    queue, seen, saved, skipped_hosts = [(url, "page")], set(), [], set()

    def enqueue(candidate, base, kind):
        absolute = urljoin(base, candidate)
        absolute = absolute.split("#")[0]
        if absolute in seen or not absolute.startswith("http"):
            return
        if urlsplit(absolute).netloc.lower() not in allowed:
            skipped_hosts.add(urlsplit(absolute).netloc.lower())
            return
        seen.add(absolute)
        queue.append((absolute, kind))

    seen.add(url)
    while queue and len(saved) < max_files:
        current, kind = queue.pop(0)
        resp = client.send("GET", current, {"User-Agent": "Mozilla/5.0 (compatible; spamap/1.0)", "Accept": "*/*"})
        if resp.error or resp.status != 200:
            if kind in ("page", "script"):
                log(f"  skipped {current} ({resp.error or 'HTTP ' + str(resp.status)})")
            continue
        text = resp.text
        if kind != "page" and "html" in resp.content_type and text.lstrip()[:1] == "<":
            continue          # the server answered a missing file with its start page
        target = os.path.join(out_dir, local_name(current))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "wb") as handle:
            handle.write(resp.body)
        saved.append(target)
        log(f"  saved {current} ({len(resp.body)} bytes)")
        if kind == "map":
            continue
        if kind == "page":
            page = _Page()
            page.feed(text)
            for src in page.scripts:
                enqueue(src, current, "script")
            scripts_text = "\n".join(page.inline)
        else:
            scripts_text = text
            tail = _SOURCEMAP.search(text[-500:])
            if want_maps:
                enqueue(tail.group(1) if tail and not tail.group(1).startswith("data:") else current.split("?")[0] + ".map",
                        current, "map")
        chunks, public = webpack_chunks(scripts_text)
        root = f"{start.scheme}://{start.netloc}/"
        for name in chunks:
            enqueue(name, urljoin(root, public) if public else current, "chunk")
        for lit in literals(scripts_text) if len(scripts_text) < 30_000_000 else []:
            value = lit.value
            if 4 < len(value) < 200 and _SCRIPT_NAME.match(value) and not value.rsplit("/", 1)[-1].startswith("."):
                enqueue(value, current, "chunk")                       # relative to the script (Vite, esbuild)
                if not value.startswith(("/", ".")):
                    enqueue(value, root, "chunk")                      # or relative to the site root
    return saved, sorted(skipped_hosts - {""})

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
# webpack's chunk-name function, in any of its shapes:
#   r.u=e=>(592===e?"common":e)+".js"
#   s.u=e=>"static/chunks/"+(213===e?"51fb":e)+"."+({213:"1068",619:"2ef5"})[e]+".js"
#   o.u=function(e){return"js/"+({12:"about"}[e]||e)+"."+{12:"0a1b"}[e]+".js"}
_NAMER = re.compile(r"\.u=(?:function\(([\w$]+)\)\{return|\(?([\w$]+)\)?=>)")
_PAIR = re.compile(r"[\"']?([\w\-]+)[\"']?\s*:\s*\"([^\"]*)\"")
_PUBLIC_PATH = re.compile(r"\.p=\"([^\"]*)\"")
_CHUNK_CALL = re.compile(r"\.e\(\s*(?:\"([\w\-./@]{1,80})\"|(\d{1,7}))\s*\)")


def _split_top(text, separator):
    parts, depth, current, quote = [], 0, [], None
    for ch in text:
        if quote:
            current.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
        elif ch in "({[":
            depth += 1
        elif ch in ")}]":
            depth -= 1
        if ch == separator and depth == 0:
            parts.append("".join(current))
            current = []
        else:
            current.append(ch)
    parts.append("".join(current))
    return parts


def _strip_parens(text):
    text = text.strip()
    while text.startswith("(") and text.endswith(")"):
        depth, wraps = 0, True
        for index, ch in enumerate(text):
            depth += ch == "("
            depth -= ch == ")"
            if depth == 0 and index < len(text) - 1:
                wraps = False
                break
        if not wraps:
            break
        text = text[1:-1].strip()
    return text


def _evaluate(part, var, chunk_id):
    """Value of one piece of the chunk-name expression for a chunk id, or None when it has no value."""
    part = _strip_parens(part)
    if len(part) >= 2 and part[0] == part[-1] and part[0] in "\"'" and part.count(part[0]) == 2:
        return part[1:-1]
    if part == var:
        return str(chunk_id)
    ternary = re.match(r"^[\"']?([\w\-./@]+)[\"']?\s*===?\s*" + re.escape(var) + r"\s*\?(.*)$", part, re.S)
    if ternary:
        branches = _split_top(ternary.group(2), ":")
        if len(branches) >= 2:
            chosen = branches[0] if ternary.group(1) == str(chunk_id) else ":".join(branches[1:])
            return _evaluate(chosen, var, chunk_id)
    alternatives = _split_top(part.replace("||", "\x00"), "\x00")
    if len(alternatives) > 1:
        for alternative in alternatives:
            value = _evaluate(alternative, var, chunk_id)
            if value is not None:
                return value
        return None
    lookup = re.match(r"^\(?\s*\{(.*)\}\s*\)?\s*\[\s*" + re.escape(var) + r"\s*\]$", part, re.S)
    if lookup:
        return dict(_PAIR.findall(lookup.group(1))).get(str(chunk_id))
    return None


def chunk_namers(text):
    """The chunk-name functions in a script: list of (variable, expression pieces, ids named in the function)."""
    namers = []
    for match in _NAMER.finditer(text):
        var = match.group(1) or match.group(2)
        depth, end = 0, match.end()
        while end < len(text) and end - match.end() < 200000:
            ch = text[end]
            if ch in "({[":
                depth += 1
            elif ch in ")}]":
                if depth == 0:
                    break
                depth -= 1
            elif ch in ",;" and depth == 0:
                break
            end += 1
        body = text[match.end():end]
        if ".js" not in body and ".mjs" not in body:
            continue
        pieces = _split_top(body, "+")
        known = {key for piece in pieces for key, _ in _PAIR.findall(piece)} | \
                set(re.findall(r"[\"']?([\w\-./@]+)[\"']?\s*===?\s*" + re.escape(var), body))
        namers.append((var, pieces, known))
    return namers


def chunk_name(namer, chunk_id):
    var, pieces, _ = namer
    values = [_evaluate(piece, var, chunk_id) for piece in pieces]
    return None if any(value is None for value in values) else "".join(values)


def chunk_ids(text):
    """Chunk ids requested anywhere in a script:  r.e(103)  or  r.e("src_app_admin")."""
    return {a or b for a, b in _CHUNK_CALL.findall(text)}


def webpack_chunks(text):
    """Chunk file names a single script can name by itself, and its public path."""
    names = []
    for namer in chunk_namers(text):
        for chunk_id in sorted(namer[2] | chunk_ids(text)):
            name = chunk_name(namer, chunk_id)
            if name:
                names.append(name)
    public = _PUBLIC_PATH.search(text)
    return names, (public.group(1) if public else None)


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
    namers, ids, tried = [], set(), set()             # webpack chunk names depend on ids found in other scripts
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
        root = f"{start.scheme}://{start.netloc}/"
        public = _PUBLIC_PATH.search(scripts_text)
        for namer in chunk_namers(scripts_text):
            base = urljoin(root, public.group(1)) if public and public.group(1) else urljoin(current, ".")
            namers.append((namer, base))
            ids.update(namer[2])
        ids.update(chunk_ids(scripts_text))
        for index, (namer, base) in enumerate(namers):
            for chunk_id in sorted(ids):
                if (index, chunk_id) in tried:
                    continue
                tried.add((index, chunk_id))
                name = chunk_name(namer, chunk_id)
                if name:
                    enqueue(name, base, "chunk")
        for lit in literals(scripts_text) if len(scripts_text) < 30_000_000 else []:
            value = lit.value
            if 4 < len(value) < 200 and _SCRIPT_NAME.match(value) and not value.rsplit("/", 1)[-1].startswith("."):
                enqueue(value, current, "chunk")                       # relative to the script (Vite, esbuild)
                if not value.startswith(("/", ".")):
                    enqueue(value, root, "chunk")                      # or relative to the site root
    return saved, sorted(skipped_hosts - {""})

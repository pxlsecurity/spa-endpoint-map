"""Turn joined string literals into endpoints, routes, hosts, GraphQL operations and secrets to review."""

import json
import os
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from .jslex import joined

METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")
STATIC = re.compile(r"\.(js|mjs|cjs|css|map|png|jpe?g|gif|svg|ico|webp|avif|woff2?|ttf|eot|otf|mp[34]|webm|wasm|html?)"
                    r"(\?.*)?$", re.I)
PATH = re.compile(r"^/(?!/)[\w\-.~%{}:@!$'()*+,;=/]*(\?[\w\-.~%{}=&\[\],:+]*)?(#[\w\-{}]*)?$")
RELATIVE = re.compile(r"^(?:\{\w+\}|api|rest|graphql|odata|v\d+|services?|rpc)(?:/[\w\-.~%{}:@]+)+/?(\?[\w\-.~%{}=&\[\],]*)?$")
URL = re.compile(r"^(https?|wss?)://[\w\-.{}]+(:\d+)?(/[^\s\"'<>`]*)?$")
API_HINT = re.compile(r"(^|/)(api|apis|rest|graphql|gql|odata|rpc|v\d+|auth|oauth2?|token|login|logout|session|users?|"
                      r"account|admin|internal|private|upload|download|export|import|webhook|search|query)(/|$|\?|\.)", re.I)
LIBRARY_HOSTS = re.compile(r"(^|\.)(w3\.org|reactjs\.org|react\.dev|angular\.io|angular\.dev|vuejs\.org|github\.com|"
                           r"githubusercontent\.com|mozilla\.org|npmjs\.(com|org)|jquery\.com|fb\.me|momentjs\.com|"
                           r"lodash\.com|webpack\.js\.org|example\.(com|org)|schema\.org|json-schema\.org|purl\.org|"
                           r"xmlsoap\.org|openxmlformats\.org|apache\.org|opensource\.org|creativecommons\.org|"
                           r"jsdelivr\.net|unpkg\.com|mui\.com|radix-ui\.com|nextjs\.org|vitejs\.dev|redux\.js\.org|"
                           r"tanstack\.com|formatjs\.io|sentry\.io|localhost)$", re.I)

# What sits just before a URL literal tells us how it is called.
_CALL = re.compile(r"\.(get|post|put|patch|delete|head|options)\s*(?:<[^<>()]{0,80}>)?\(\s*$", re.I)
_FETCH = re.compile(r"(?:^|[^\w$.])(?:fetch|\$fetch|ofetch|ky|axios|request|\w*[fF]etch\w*)\(\s*$")
_OPEN = re.compile(r"\.open\(\s*[\"'](\w+)[\"']\s*,\s*$")
_REQUEST = re.compile(r"\.(?:request|ajax|send)\(\s*[\"'](GET|POST|PUT|PATCH|DELETE|HEAD)[\"']\s*,\s*$", re.I)
_URL_KEY = re.compile(r"[{,]\s*[\"']?(?:url|uri|endpoint|path|href)[\"']?\s*:\s*$")
_SOCKET = re.compile(r"new\s+(WebSocket|EventSource)\(\s*$")
_ROUTE_KEY = re.compile(r"[{,]\s*[\"']?path[\"']?\s*:\s*$")
_ROUTE_NEAR = re.compile(r"\b(component|loadChildren|loadComponent|element|redirectTo|children|canActivate|Component|lazy)\b")
_METHOD_NEAR = re.compile(r"[\"']?\b(?:method|type|verb)[\"']?\s*:\s*[\"'](GET|POST|PUT|PATCH|DELETE|HEAD)[\"']", re.I)
_GRAPHQL = re.compile(r"\b(query|mutation|subscription)\s+([A-Za-z_]\w*)\s*[({]")
_ANY_CALL = re.compile(r"[\w$\]\)]\(\s*$")
_OPTIONS_NEXT = re.compile(r"^\s*(?:\+[^,{}]{0,80})?,\s*\{")
_METHODS_IN = re.compile(r"[\"']?\b(?:method|type|verb)[\"']?\s*:\s*([^,}]{0,80})", re.I)
_METHOD_WORD = re.compile(r"[\"'](GET|POST|PUT|PATCH|DELETE|HEAD)[\"']", re.I)
_LINK = re.compile(r"(?:\b(?:href|src|action|downloadUrl)[\"']?\s*[:=]\s*|(?:window\.open|location\.(?:replace|assign))\(\s*|"
                   r"location(?:\.href)?\s*=\s*)$")
_NAVIGATION = re.compile(r"(?:[\"']routerLink[\"']\s*,\s*|\.navigate(?:ByUrl)?\(\s*\[?\s*|\brouter\.(?:push|replace)\(\s*|"
                         r"\bto\s*:\s*|\bredirect(?:To)?\s*[:(]\s*|\bpathname\s*:\s*)$")
_NOT_A_USE = re.compile(r"(?:[!=]==?\s*|\.(?:replace|replaceAll|split|indexOf|lastIndexOf|includes|startsWith|endsWith|"
                        r"match|test|search)\(\s*|\b(?:placeholder|title|label|alt|children|description|text|message|"
                        r"tooltip|helperText|example|hint)[\"']?\s*:\s*|\bcase\s+)$")
_XML_NAME = re.compile(r"^/[A-Za-z][\w\-]*:[A-Za-z][\w\-]*$")       # "/xdp:xdp": a name in a document, not a path
_COMPARED_AFTER = re.compile(r"^\s*[!=]==?")
_MEMBER_ASSIGN = re.compile(r"\bthis\.([A-Za-z_$][\w$]*)\s*=\s*(?:[\w$.]{1,60}\s*\+\s*)?$")
_MEMBER_CALL = re.compile(r"\.(get|post|put|patch|delete)\s*(?:<[^<>()]{0,80}>)?\(\s*this\.([A-Za-z_$][\w$]*)\s*[,)]", re.I)
_METHOD_ARG_NEXT = re.compile(r"^\s*,\s*[\"'](GET|POST|PUT|PATCH|DELETE)[\"']\s*[,)]", re.I)
_SOLE_ARGUMENT = re.compile(r"^\s*\)")
_NOT_A_REQUEST = re.compile(r"(?:\.(?:add|push|has|set|includes|append|navigate|replace|open|startsWith|endsWith|log|warn|"
                            r"error|info|debug|test|match|join|concat|indexOf|invalidateQueries|removeQueries|prefetch|"
                            r"revalidatePath|setItem|getItem|removeItem|emit|on|off|createElement|querySelector)|"
                            r"\b(?:require|import|Error|String|RegExp|URL|encodeURIComponent|t|i18n|translate|Symbol))\(\s*$")
_QUERY_KEY = re.compile(r"\b(?:queryKey|queryKeys?)\s*:\s*\[\s*$")
_LATER_METHOD = re.compile(r",\s*[\"'](GET|POST|PUT|PATCH|DELETE)[\"']\s*[,)]", re.I)
_REQUEST_OPTION = re.compile(r"\b(data|headers|dataType|params|responseType|baseURL|withCredentials|body|success)\b\s*:")
_INLINE_SCRIPT = re.compile(r"<script\b([^>]*)>(.*?)</script\s*>", re.S | re.I)
_NOT_CODE = re.compile(r"type\s*=\s*[\"']?(application/(ld\+)?json|text/(template|html|x-template)|importmap)", re.I)
_ASSIGN = re.compile(r"(?:^|[\s,;({])([A-Za-z_$][\w$]*)\s*=\s*$")
_KEYS = re.compile(r"(?:^|[{,])\s*[\"']?([A-Za-z_$][\w$]*)[\"']?\s*(?=[:,}])")

SECRETS = [
    ("AWS access key ID", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("Stripe secret key", re.compile(r"\b[sr]k_live_[0-9A-Za-z]{16,}\b")),
    ("Stripe publishable key", re.compile(r"\bpk_live_[0-9A-Za-z]{16,}\b")),
    ("Slack token", re.compile(r"\bxox[abprs]-[0-9A-Za-z-]{10,}\b")),
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr|github_pat)_[0-9A-Za-z_]{20,}\b")),
    ("JSON Web Token", re.compile(r"\beyJ[\w-]{8,}\.eyJ[\w-]{8,}\.[\w-]{8,}\b")),
    ("Private key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |)PRIVATE KEY-----")),
    ("SendGrid key", re.compile(r"\bSG\.[\w-]{16,}\.[\w-]{16,}\b")),
    ("Mapbox secret token", re.compile(r"\bsk\.eyJ[\w-]{20,}\.[\w-]{10,}\b")),
]
_SECRET_NAME = re.compile(r"[\"']?\b(\w*(?:secret|passw(?:or)?d|api_?key|apikey|access_?token|auth_?token|client_?secret|"
                          r"private_?key)\w*)[\"']?\s*[:=]\s*$", re.I)


@dataclass
class Endpoint:
    method: str
    path: str
    kind: str                      # api | socket | path
    confidence: str                # called | hinted
    params: list = field(default_factory=list)
    body_keys: list = field(default_factory=list)
    files: set = field(default_factory=set)
    count: int = 0


@dataclass
class Result:
    endpoints: dict = field(default_factory=dict)
    routes: dict = field(default_factory=dict)
    hosts: dict = field(default_factory=dict)
    graphql: dict = field(default_factory=dict)
    secrets: list = field(default_factory=list)
    files: list = field(default_factory=list)
    sourcemaps: list = field(default_factory=list)


def mask(value):
    return value if len(value) <= 12 else f"{value[:6]}...{value[-4:]} ({len(value)} characters)"


def _object_keys(text, pos):
    """Top-level keys of an object literal that starts at or just after pos (the request body)."""
    match = re.match(r"\s*,\s*\{", text[pos:pos + 12])
    if not match:
        return []
    start = pos + match.end() - 1
    depth, i = 0, start
    while i < len(text) and i - start < 500:
        if text[i] in "{[(":
            depth += 1
        elif text[i] in "}])":
            depth -= 1
            if depth == 0:
                break
        i += 1
    else:
        return []
    inner, flat, depth = text[start:i + 1], [], 0
    for ch in inner:          # blank out nested values so only depth-1 keys remain
        if ch in "{[(":
            depth += 1
            flat.append(ch if depth == 1 else " ")
        elif ch in "}])":
            flat.append(ch if depth == 1 else " ")
            depth -= 1
        else:
            flat.append(ch if depth == 1 else " ")
    keys = [k for k in _KEYS.findall("".join(flat)) if k not in ("headers", "params", "withCredentials", "responseType",
                                                                 "signal", "observe", "reportProgress")]
    return keys[:20]


def _call_span(text, lit):
    """The text of the call or object literal that encloses the literal: where its method lives."""
    depth, i, floor = 0, lit.start - 1, max(0, lit.start - 300)
    while i >= floor:
        if text[i] in ")}]":
            depth += 1
        elif text[i] in "({[":
            if depth == 0:
                break
            depth -= 1
        i -= 1
    start = max(i, floor)
    depth, j, ceiling = 0, lit.end, min(len(text), lit.end + 500)
    while j < ceiling:
        if text[j] in "({[":
            depth += 1
        elif text[j] in ")}]":
            if depth == 0:
                break
            depth -= 1
        j += 1
    return text[start:j]


def _how_called(text, lit):
    """(method, confidence, style) from the code around the literal."""
    before = text[max(0, lit.start - 140):lit.start]
    # a base variable in front of the literal: look before the variable instead
    stripped = re.sub(r"[\w$.?\[\]]{1,80}\s*\+\s*$", "", before)
    for chunk in (before, stripped):
        match = _CALL.search(chunk)
        if match:
            return match.group(1).upper(), "called", "client"
        match = _OPEN.search(chunk) or _REQUEST.search(chunk)
        if match:
            return match.group(1).upper(), "called", "open"
        match = _SOCKET.search(chunk)
        if match:
            return ("WS" if match.group(1) == "WebSocket" else "SSE"), "called", "socket"
        is_fetch = _FETCH.search(chunk)
        if is_fetch or _URL_KEY.search(chunk):
            span = _call_span(text, lit)
            near = _METHOD_NEAR.search(span)
            if not is_fetch and not near and not _REQUEST_OPTION.search(span):
                continue          # a plain {url: "..."} object, for example structured data: not a call
            return (near.group(1).upper() if near else "GET"), "called", "fetch"
    # the application's own request helper:  api("/team/users", {method: "POST", ...})
    if _ANY_CALL.search(before) and _OPTIONS_NEXT.match(text[lit.end:lit.end + 100]):
        named = _METHODS_IN.search(_call_span(text, lit))
        words = sorted({w.upper() for w in _METHOD_WORD.findall(named.group(1))}) if named else []
        if words:
            return "/".join(words), "called", "fetch"
    if _NAVIGATION.search(before):
        return "GET", "called", "route"
    if _LINK.search(before):
        return "GET", "called", "link"
    if _QUERY_KEY.search(before):
        return "GET?", "likely", "helper"            # queryKey: ["/api/x"]: the key of a data-fetching hook
    if _ANY_CALL.search(before) and not _NOT_A_REQUEST.search(before):
        # The path is the first argument of one of the application's own functions.
        rest = text[lit.end:lit.end + 400]
        depth, stop = 0, len(rest)
        for index, ch in enumerate(rest):
            if ch in "({[":
                depth += 1
            elif ch in ")}]":
                if depth == 0:
                    stop = index + 1
                    break
                depth -= 1
        rest = rest[:stop]
        named = _LATER_METHOD.search(rest)
        if named:
            return named.group(1).upper(), "called", "fetch"      # helper(path, body, "PUT")
        if _SOLE_ARGUMENT.match(rest):
            return "GET?", "likely", "helper"                    # helper(path)
        if re.match(r"^\s*,\s*\{", rest):
            return "POST?", "likely", "helper"                   # helper(path, {body})
        if re.match(r"^\s*,", rest):
            return "GET?", "likely", "helper"                    # helper(path, something)
    return "?", "hinted", ""


class _Span:
    def __init__(self, start, end):
        self.start, self.end = start, end


def _follow_variable(text, name, position, reach=900):
    """How the variable that holds a path is used in the code that follows its assignment."""
    window = text[position:position + reach]
    again = re.search(r"(?<![\w$.])" + re.escape(name) + r"\s*=[^=]", window)
    if again:
        window = window[:again.start()]
    best = ("?", "hinted", "")
    for use in list(re.finditer(r"(?<![\w$.\"'])" + re.escape(name) + r"(?![\w$:\"'])", window))[:4]:
        result = _how_called(text, _Span(position + use.start(), position + use.end()))
        if result[1] == "called":
            return result
        if result[1] == "likely" and best[1] == "hinted":
            best = result
    return best


def _clean_path(value):
    value = value.strip()
    value = re.sub(r"^\{(?:\w*(?:base|api|host|url|origin|root|prefix|endpoint|server)\w*)\}(?=/)", "{base}", value, flags=re.I)
    if re.match(r"^\{param\}/", value) and API_HINT.search(value[7:]):
        value = "{base}" + value[7:]
    return value


def _params(path):
    names = re.findall(r"\{(\w+)\}", path)
    query = re.findall(r"[?&]([\w\[\].-]+)=", path)
    seen, out = set(), []
    for name in names + query:
        if name not in seen and name != "base":
            seen.add(name)
            out.append(name)
    return out


def scan_text(text, name, result):
    for match in _GRAPHQL.finditer(text):
        result.graphql.setdefault((match.group(1), match.group(2)), set()).add(name)
    for label, pattern in SECRETS:
        for match in pattern.finditer(text):
            result.secrets.append({"type": label, "value": mask(match.group(0)), "file": name})
    lits = joined(text)
    # Constants that hold a path or address, so {K}/items can be completed:
    #   const K = "/api/research"      this.host = this.hostServer + "/api/Cards"
    constants, members = {}, {}
    for lit in lits:
        if 2 <= len(lit.value) <= 200 and (lit.value.startswith(("/", "{")) or URL.match(lit.value)) \
                and " " not in lit.value and text[lit.end:lit.end + 1] in (",", ";", "\n", "}", ")", ""):
            window = text[max(0, lit.start - 90):lit.start]
            member = _MEMBER_ASSIGN.search(window)
            if member and "/" in lit.value:
                members.setdefault(member.group(1), []).append((lit.start, _clean_path(lit.value).rstrip("/")))
                continue
            assigned = _ASSIGN.search(window[-40:])
            if assigned and lit.value.startswith(("/", "h")):
                constants.setdefault(assigned.group(1), set()).add(lit.value.rstrip("/"))

    bases = {value for entries in members.values() for _, value in entries}

    def member_value(name, position):
        """The nearest earlier  this.<name> = ...  in the same stretch of code (the same class)."""
        best = None
        for start, value in members.get(name, ()):
            if start < position and position - start < 12000:
                best = value
        return best

    for match in _MEMBER_CALL.finditer(text):       # this.http.get(this.host)
        value = member_value(match.group(2), match.start())
        if value and (PATH.match(value) or RELATIVE.match(value)) and not _XML_NAME.match(value):
            _add(result, match.group(1).upper(), value, "api", "called", [], name)

    for lit in lits:
        value = lit.value
        lead = re.match(r"^\{([\w$]+)\}(?=[/?]|$)", value)
        if lead:
            resolved = member_value(lead.group(1), lit.start)
            if resolved is None and len(constants.get(lead.group(1), ())) == 1:
                resolved = next(iter(constants[lead.group(1)]))
            if resolved is not None and resolved != value:
                value = resolved + value[lead.end():]
        before = text[max(0, lit.start - 60):lit.start]
        if _ROUTE_KEY.search(before) and len(value) <= 200 and re.match(r"^/?[\w\-/:*{}.]*$", value) \
                and _ROUTE_NEAR.search(text[lit.end:lit.end + 260]):
            result.routes.setdefault(value or "/", set()).add(name)
            continue
        if not (3 <= len(value) <= 400) or "\n" in value or " " in value:
            continue
        named = _SECRET_NAME.search(before)
        if named and 8 <= len(value) <= 200 and not value.startswith(("/", "http", "{")) \
                and re.search(r"\d", value) and re.search(r"[A-Za-z]", value):
            result.secrets.append({"type": f"value assigned to '{named.group(1)}'", "value": mask(value), "file": name})
            continue
        if URL.match(value):
            parts = urlsplit(value)
            host = parts.hostname or ""
            if "{" in host or LIBRARY_HOSTS.search(host):
                continue
            result.hosts.setdefault(parts.scheme + "://" + parts.netloc, set()).add(name)
            method, confidence, style = _how_called(text, lit)
            if parts.scheme.startswith("ws"):
                method, confidence, style = "WS", "called", "socket"
            if STATIC.search(parts.path) and style != "socket":
                continue
            if style in ("route", "link"):
                continue
            if confidence == "called":
                _add(result, method, value, "socket" if style == "socket" else "api", confidence,
                     _object_keys(text, lit.end) if style == "client" and method in ("POST", "PUT", "PATCH") else [], name)
            continue
        path = _clean_path(value)
        if not (PATH.match(path) or RELATIVE.match(path)) or STATIC.search(path) or _XML_NAME.match(path):
            continue
        if not re.search(r"[A-Za-z]{2}", re.sub(r"\{\w+\}", "", path)):
            continue                                  # nothing but run-time values, such as /{id}
        method, confidence, style = _how_called(text, lit)
        if confidence == "hinted":
            # const u = "/api/x/" + id;  ...  fetch(u, {method: "POST"})  : judge by where the variable is used
            holder = _ASSIGN.search(text[max(0, lit.start - 40):lit.start])
            if holder and text[lit.end:lit.end + 1] in (",", ";", "\n", ")", "}"):
                method, confidence, style = _follow_variable(text, holder.group(1), lit.end)
        if style == "route" or (style == "link" and not API_HINT.search(path)):
            result.routes.setdefault(path, set()).add(name)
            continue
        if confidence == "hinted" and (_NOT_A_USE.search(text[max(0, lit.start - 40):lit.start])
                                       or _COMPARED_AFTER.match(text[lit.end:lit.end + 6])):
            continue
        if confidence == "likely" and not (API_HINT.search(path) or path.startswith("{base}")):
            confidence, method = "hinted", "?"
        if path in bases and confidence != "called":
            continue                                  # the base address of a service, not an endpoint by itself
        if confidence == "called":
            keys = _object_keys(text, lit.end) if style == "client" and method in ("POST", "PUT", "PATCH") else []
            _add(result, method, path, "socket" if style == "socket" else "api", "called", keys, name)
        elif confidence == "likely":
            _add(result, method, path, "api", "likely", [], name)
        elif API_HINT.search(path) or path.startswith("{base}"):
            _add(result, "?", path, "api", "hinted", [], name)
        elif lit.joined or path.count("/") >= 2:
            _add(result, "?", path, "path", "hinted", [], name)


def _add(result, method, path, kind, confidence, body_keys, name):
    key = (method, re.sub(r"\{\w+\}", "{}", path))
    endpoint = result.endpoints.get(key)
    if endpoint is None:
        endpoint = result.endpoints[key] = Endpoint(method, path, kind, confidence, _params(path))
    endpoint.count += 1
    endpoint.files.add(name)
    for item in body_keys:
        if item not in endpoint.body_keys:
            endpoint.body_keys.append(item)


def unpack_sourcemap(path):
    """Yield (source name, source text) from a .map file that embeds its sources."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return
    for index, content in enumerate(data.get("sourcesContent") or []):
        if not content:
            continue
        sources = data.get("sources") or []
        source = sources[index] if index < len(sources) else f"source-{index}"
        if "node_modules" in source:
            continue
        yield re.sub(r"^(?:webpack://[^/]*/|\.\./|\./)+", "", source), content


def scan_paths(paths, use_sourcemaps=True):
    result = Result()
    files, shown = [], {}
    for path in paths:
        if os.path.isdir(path):
            for folder, _, names in os.walk(path):
                for found in sorted(names):
                    full = os.path.join(folder, found)
                    files.append(full)
                    shown[full] = os.path.relpath(full, path)      # names in the report are relative to the scanned folder
        else:
            files.append(path)
            shown[path] = os.path.basename(path)
    for path in files:
        lower = path.lower()
        if lower.endswith(".map") and use_sourcemaps:
            count = 0
            for source, content in unpack_sourcemap(path):
                scan_text(content, f"{os.path.basename(path)}:{source}", result)
                count += 1
            if count:
                result.sourcemaps.append((path, count))
            continue
        if not lower.endswith((".js", ".mjs", ".cjs", ".html", ".htm", ".ts", ".tsx", ".jsx", ".vue", ".txt")):
            continue
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError:
            continue
        result.files.append(path)
        if lower.endswith((".html", ".htm")):
            # only the code inside <script> blocks: links and structured data in the page are not API calls
            text = "\n;\n".join(body for attrs, body in _INLINE_SCRIPT.findall(text) if not _NOT_CODE.search(attrs))
        scan_text(text, shown[path], result)
    seen, unique = set(), []
    for item in result.secrets:
        key = (item["type"], item["value"])
        if key not in seen:
            seen.add(key)
            unique.append(item)
    result.secrets = unique
    # A guess is dropped only when a real call confirms it: same path and a matching method. A GET call does not
    # confirm a POST? guess on that path; both stay (report, 19 Dec 2026). A bare "?" goes once anything is known.
    confirms = {"GET?": {"GET", "HEAD"}, "POST?": {"POST", "PUT", "PATCH"}}
    called = {}
    for (method, path), e in result.endpoints.items():
        if e.confidence == "called":
            called.setdefault(path, set()).add(method)
    known = set(called) | {key[1] for key, e in result.endpoints.items() if e.confidence == "likely"}
    for key in [k for k, e in result.endpoints.items()
                if (e.confidence == "likely" and called.get(k[1], set()) & confirms.get(k[0], set()))
                or (e.confidence == "hinted" and k[1] in known)]:
        del result.endpoints[key]
    return result

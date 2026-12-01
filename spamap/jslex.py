"""Pull string literals out of JavaScript and put split-up URLs back together.

This is not a JavaScript parser. It walks the text once, skips comments, reads '...', "..." and `...` literals,
and then joins neighbours such as  "/api/users/" + id + "/roles"  into  /api/users/{id}/roles.
"""

import re
from dataclasses import dataclass


@dataclass
class Literal:
    start: int
    end: int       # position just after the closing quote (or after the joined expression)
    value: str
    joined: bool = False


_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "/": "/", "\\": "\\", "'": "'", '"': '"', "`": "`", "0": "\0"}
_WRAPPERS = re.compile(r"^(?:encodeURIComponent|encodeURI|String|escape|parseInt|Number)\((.*)\)$", re.S)
_EXPR = r"[A-Za-z_$][\w$]*(?:\??\.[A-Za-z_$][\w$]*|\[[\w$'\".]{1,30}\])*(?:\([\w$.,\s]{0,60}\))?"
_GAP_EXPR = re.compile(r"^\s*\+\s*\(?\s*(" + _EXPR + r")\s*\)?\s*\+\s*$")
_GAP_PLUS = re.compile(r"^\s*\+\s*$")
_TAIL_EXPR = re.compile(r"^\s*\+\s*\(?\s*(?:\d+\s*\*\s*)?(" + _EXPR + r")\s*\)?(?!\s*[\w$(\[.])")
_HEAD_EXPR = re.compile(r"(" + _EXPR + r")\s*\+\s*$")


def placeholder(expression):
    """this.apiBase -> {apiBase};  encodeURIComponent(e.id) -> {id};  t -> {t}"""
    expression = expression.strip()
    while True:
        match = _WRAPPERS.match(expression)
        if not match:
            break
        expression = match.group(1).strip()
    expression = re.sub(r"\(.*\)$", "", expression, flags=re.S)
    names = re.findall(r"[A-Za-z_$][\w$]*", expression)
    names = [n for n in names if n not in ("this", "props", "state", "params", "value", "toString")]
    return "{" + (names[-1] if names else "param") + "}"


def _read_quoted(text, i, quote):
    out, n = [], len(text)
    j = i + 1
    while j < n:
        ch = text[j]
        if ch == "\\" and j + 1 < n:
            nxt = text[j + 1]
            if nxt == "u" and re.match(r"[0-9a-fA-F]{4}", text[j + 2:j + 6] or ""):
                out.append(chr(int(text[j + 2:j + 6], 16)))
                j += 6
                continue
            if nxt == "x" and re.match(r"[0-9a-fA-F]{2}", text[j + 2:j + 4] or ""):
                out.append(chr(int(text[j + 2:j + 4], 16)))
                j += 4
                continue
            out.append(_ESCAPES.get(nxt, nxt))
            j += 2
            continue
        if ch == quote:
            return "".join(out), j + 1
        if ch == "\n":            # an unterminated ' or " : most likely a regex or an apostrophe, give up on it
            return None, i + 1
        out.append(ch)
        j += 1
    return None, i + 1


def _read_template(text, i):
    out, n = [], len(text)
    j = i + 1
    while j < n:
        ch = text[j]
        if ch == "\\" and j + 1 < n:
            out.append(_ESCAPES.get(text[j + 1], text[j + 1]))
            j += 2
            continue
        if ch == "`":
            return "".join(out), j + 1
        if ch == "$" and text[j + 1:j + 2] == "{":
            depth, k = 1, j + 2
            while k < n and depth:
                if text[k] == "{":
                    depth += 1
                elif text[k] == "}":
                    depth -= 1
                elif text[k] in "'\"`":   # a string inside the expression: jump over it
                    _, k = (_read_template(text, k) if text[k] == "`" else _read_quoted(text, k, text[k]))
                    continue
                k += 1
            out.append(placeholder(text[j + 2:k - 1]))
            j = k
            continue
        out.append(ch)
        j += 1
        if j - i > 20000:
            break
    return None, i + 1


_REGEX_AFTER = set("(,=:[!&|?{};+-*%<>~^")
_REGEX_AFTER_WORD = {"return", "typeof", "case", "in", "of", "do", "else", "void", "delete", "throw", "new", "yield",
                     "await"}


def _regex_end(text, i):
    """If the slash at i opens a regular expression literal, return the position after it; otherwise None.

    A quote inside a regular expression such as /["']/ must not be read as the start of a string.
    """
    j = i - 1
    while j >= 0 and text[j] in " \t\r\n":
        j -= 1
    if j >= 0:
        prev = text[j]
        if prev.isalnum() or prev in "_$":
            k = j
            while k >= 0 and (text[k].isalnum() or text[k] in "_$"):
                k -= 1
            if text[k + 1:j + 1] not in _REGEX_AFTER_WORD:
                return None                      # a value came before: this slash divides
        elif prev not in _REGEX_AFTER:
            return None
    n, j, in_class = len(text), i + 1, False
    while j < n and j - i < 3000:
        ch = text[j]
        if ch == "\\":
            j += 2
            continue
        if ch == "\n":
            return None
        if ch == "[":
            in_class = True
        elif ch == "]":
            in_class = False
        elif ch == "/" and not in_class:
            j += 1
            while j < n and text[j].isalpha():
                j += 1
            return j
        j += 1
    return None


def literals(text):
    """Every string literal, in order of appearance."""
    found, i, n = [], 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "/" and i + 1 < n:
            if text[i + 1] == "/" and (i == 0 or text[i - 1] != ":"):
                end = text.find("\n", i)
                i = n if end == -1 else end
                continue
            if text[i + 1] == "*":
                end = text.find("*/", i + 2)
                i = n if end == -1 else end + 2
                continue
            end = _regex_end(text, i)
            if end:
                i = end
                continue
        if ch in "'\"":
            value, end = _read_quoted(text, i, ch)
            if value is not None:
                found.append(Literal(i, end, value))
            i = end
            continue
        if ch == "`":
            value, end = _read_template(text, i)
            if value is not None:
                found.append(Literal(i, end, value))
            i = end
            continue
        i += 1
    return found


def _concat_call(text, pos):
    """ "/a/".concat(e, "/b")  ->  ("{e}/b", end position)"""
    if not text.startswith(".concat(", pos):
        return None
    i, depth, parts, current = pos + 8, 1, [], []
    while i < len(text) and i - pos < 600:
        ch = text[i]
        if ch in "'\"`":
            value, end = (_read_template(text, i) if ch == "`" else _read_quoted(text, i, ch))
            if value is None:
                return None
            current.append(("s", value))
            i = end
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                parts.append(current)
                break
        if ch == "," and depth == 1:
            parts.append(current)
            current = []
        else:
            current.append(("x", ch))
        i += 1
    else:
        return None
    pieces = []
    for part in parts:
        strings = [v for kind, v in part if kind == "s"]
        code = "".join(v for kind, v in part if kind == "x").strip()
        pieces.append(strings[0] if strings and not code else placeholder(code or "param"))
    return "".join(pieces), i + 1


def joined(text):
    """Literals with concatenations folded in. Each result keeps the position of its first piece."""
    lits = literals(text)
    out, i = [], 0
    while i < len(lits):
        first = lits[i]
        value, end, was_joined = first.value, first.end, False
        while True:
            call = _concat_call(text, end)
            if call:
                value, end, was_joined = value + call[0], call[1], True
                while i + 1 < len(lits) and lits[i + 1].start < end:
                    i += 1
                continue
            if i + 1 < len(lits):
                gap = text[end:lits[i + 1].start]
                if len(gap) <= 120:
                    match = _GAP_EXPR.match(gap)
                    if match or _GAP_PLUS.match(gap):
                        value += (placeholder(match.group(1)) if match else "") + lits[i + 1].value
                        end, was_joined = lits[i + 1].end, True
                        i += 1
                        continue
            break
        if value.endswith(("/", "=")) or (was_joined and value.startswith("/")):
            tail = _TAIL_EXPR.match(text[end:end + 120])
            if tail:
                value, end, was_joined = value + placeholder(tail.group(1)), end + tail.end(), True
        if value.startswith("/") and not value.startswith("//"):
            head = _HEAD_EXPR.search(text[max(0, first.start - 90):first.start])
            if head and not re.search(r"(?:return|typeof|case|in|of|new|void|delete)$", head.group(1)):
                value, was_joined = placeholder(head.group(1)) + value, True
        out.append(Literal(first.start, end, value, was_joined))
        i += 1
    return out

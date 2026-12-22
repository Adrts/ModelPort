"""Shared helpers with JavaScript-compatible semantics where it matters for output parity."""
from __future__ import annotations

import json
import math
import os
import random
import re
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

JS_WHITESPACE = (
    "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006"
    "\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
)
_JS_WS_CLASS = "\\t\\n\\v\\f\\r \\u00a0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000\\ufeff"
_JS_WS_RE = re.compile("[" + _JS_WS_CLASS + "]")


class UserError(Exception):
    def __init__(self, message, *, status=400, code="bad_request", details=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.details = details


class OrderedSet:
    """Insertion-ordered set mirroring JS Set semantics."""

    def __init__(self, items=None):
        self._items = {}
        for item in items or []:
            self._items[item] = None

    def add(self, item):
        self._items[item] = None

    def __contains__(self, item):
        return item in self._items

    def __iter__(self):
        return iter(self._items.keys())

    def __len__(self):
        return len(self._items)

    def list(self):
        return list(self._items.keys())


def now_iso() -> str:
    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"


def js_trim(value) -> str:
    return js_str(value).strip(JS_WHITESPACE)


def js_truthy(value) -> bool:
    if value is None or value is False:
        return False
    if value is True:
        return True
    if isinstance(value, (int, float)):
        return value != 0 and not (isinstance(value, float) and math.isnan(value))
    if isinstance(value, str):
        return len(value) > 0
    return True


def js_number_to_string(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        if abs(value) < 10**21:
            return str(value)
        try:
            value = float(value)
        except OverflowError:
            return "Infinity" if value > 0 else "-Infinity"
    if isinstance(value, float):
        if math.isnan(value):
            return "NaN"
        if math.isinf(value):
            return "Infinity" if value > 0 else "-Infinity"
        if value == 0:
            return "0"
        abs_value = abs(value)
        if 1e-6 <= abs_value < 1e21:
            text = format(_decimal_from_repr(value), "f")
            if "." in text:
                text = text.rstrip("0").rstrip(".")
            return text
        text = repr(value)
        if "e" in text or "E" in text:
            mantissa, exponent = re.split("[eE]", text)
            exp = int(exponent)
            sign = "+" if exp > 0 else "-"
            return f"{mantissa}e{sign}{abs(exp)}"
        return text
    return str(value)


def _decimal_from_repr(value: float):
    from decimal import Decimal

    return Decimal(repr(value))


def js_str(value) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return js_number_to_string(value)
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return ",".join("" if item is None else js_str(item) for item in value)
    return "[object Object]"


def js_number(value):
    """Number(value) for the JSON-like values used in this project."""
    if value is None:
        return 0
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        text = value.strip(JS_WHITESPACE)
        if text == "":
            return 0
        if text in ("Infinity", "+Infinity"):
            return math.inf
        if text == "-Infinity":
            return -math.inf
        if re.fullmatch(r"[+-]?0[xX][0-9a-fA-F]+", text) and not text.startswith(("+", "-")):
            return int(text, 16)
        if re.fullmatch(r"0[oO][0-7]+", text):
            return int(text, 8)
        if re.fullmatch(r"0[bB][01]+", text):
            return int(text, 2)
        if re.fullmatch(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", text):
            try:
                number = float(text)
            except ValueError:
                return math.nan
            if number.is_integer() and abs(number) < 1e21:
                return int(number)
            return number
        return math.nan
    return math.nan


def is_finite_number(value) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if isinstance(value, int):
        return abs(value) <= 1.7976931348623157e308
    return math.isfinite(value)


def is_js_integer(value) -> bool:
    if not is_finite_number(value):
        return False
    if isinstance(value, int):
        return True
    return float(value).is_integer()


def js_round(value) -> int:
    if isinstance(value, int):
        return value
    return int(math.floor(value + 0.5))


def js_keys(value: dict) -> list:
    """Property enumeration order used by JS objects: array-index keys first, ascending."""
    if not isinstance(value, dict):
        return []
    index_keys = []
    other_keys = []
    for key in value.keys():
        if _is_array_index_key(key):
            index_keys.append(key)
        else:
            other_keys.append(key)
    index_keys.sort(key=int)
    return index_keys + other_keys


def _is_array_index_key(key) -> bool:
    if not isinstance(key, str) or not key:
        return False
    if key == "0":
        return True
    if key[0] == "0" or not key.isascii() or not key.isdigit():
        return False
    try:
        number = int(key)
    except ValueError:
        return False
    return 0 <= number < 4294967295


def js_items(value: dict):
    for key in js_keys(value):
        yield key, value[key]


def js_values(value: dict):
    for key in js_keys(value):
        yield value[key]


def js_json_string(value: str) -> str:
    out = ['"']
    for ch in value:
        code = ord(ch)
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif ch == "\b":
            out.append("\\b")
        elif ch == "\f":
            out.append("\\f")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif code < 0x20 or 0xD800 <= code <= 0xDFFF:
            out.append(f"\\u{code:04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def js_json_dumps(value, indent: int | None = None) -> str:
    """Serialize like JSON.stringify(value, null, indent)."""
    if indent is None:
        return _dump_compact(value)
    return _dump_pretty(value, indent, 0)


def _dump_compact(value) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, str):
        return js_json_string(value)
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return "null"
        text = js_number_to_string(value)
        return "null" if text in ("Infinity", "-Infinity", "NaN") else text
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(_dump_compact(item) for item in value) + "]"
    if isinstance(value, dict):
        parts = []
        for key, item in js_items(value):
            parts.append(js_json_string(str(key)) + ":" + _dump_compact(item))
        return "{" + ",".join(parts) + "}"
    return js_json_string(str(value))


def _dump_pretty(value, indent: int, level: int) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, str):
        return js_json_string(value)
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return "null"
        text = js_number_to_string(value)
        return "null" if text in ("Infinity", "-Infinity", "NaN") else text
    pad = " " * (indent * (level + 1))
    close_pad = " " * (indent * level)
    if isinstance(value, (list, tuple)):
        if not value:
            return "[]"
        items = ",\n".join(pad + _dump_pretty(item, indent, level + 1) for item in value)
        return "[\n" + items + "\n" + close_pad + "]"
    if isinstance(value, dict):
        entries = [(key, item) for key, item in js_items(value)]
        if not entries:
            return "{}"
        parts = []
        for key, item in entries:
            parts.append(pad + js_json_string(str(key)) + ": " + _dump_pretty(item, indent, level + 1))
        return "{\n" + ",\n".join(parts) + "\n" + close_pad + "}"
    return js_json_string(str(value))


def slugify(value, fallback: str = "provider") -> str:
    text = js_str("" if value is None else value)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not ("\u0300" <= ch <= "\u036f"))
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "-", text, flags=re.ASCII)
    text = re.sub(r"^-+|-+$", "", text)
    text = re.sub(r"-+$", "", text[:48])
    return text or fallback


def dedupe_slug(base: str, taken) -> str:
    """Return ``base`` or ``base-N`` that is not in ``taken``, never exceeding 48 chars."""
    candidate = base
    n = 2
    while candidate in taken:
        suffix = f"-{n}"
        stem = base[: 48 - len(suffix)].rstrip("-") or "provider"
        candidate = f"{stem}{suffix}"
        n += 1
    return candidate


def key_hint(key) -> str:
    if not key:
        return ""
    if len(key) <= 9:
        return "•" * min(len(key), 8)
    prefix = 6 if len(key) > 24 else 4
    return f"{key[:prefix]}…{key[-4:]}"


def mask_secret_text(text, secrets=None) -> str:
    out = js_str("" if text is None else text)
    for secret in secrets or []:
        if not secret or len(secret) < 6:
            continue
        out = out.replace(secret, "••••••••••••")
    placeholder = re.compile(r"^(?:\{env:[A-Za-z_][A-Za-z0-9_]*\}|\$\{?[A-Za-z_][A-Za-z0-9_]*\}?|)$")
    out = re.sub(r"\bsk-[A-Za-z0-9_-]{12,}\b", "sk-••••••••••••", out, flags=re.ASCII)
    out = re.sub(
        r"\b(?:Bearer|token)\s+[A-Za-z0-9._-]{16,}\b",
        lambda match: re.sub(r"[A-Za-z0-9._-]{16,}$", "••••••••••••", match.group(0)),
        out,
        flags=re.ASCII | re.IGNORECASE,
    )
    out = re.sub(
        r'("(?:apiKey|api_key|authToken|accessToken|token|ANTHROPIC_AUTH_TOKEN|ANTHROPIC_API_KEY|x-api-key|authorization)"\s*:\s*")([^"]*)(")',
        lambda match: match.group(0)
        if placeholder.match(match.group(2))
        else f"{match.group(1)}••••••••••••{match.group(3)}",
        out,
        flags=re.ASCII | re.IGNORECASE,
    )
    out = re.sub(
        r'(experimental_bearer_token\s*=\s*")[^"]*(")',
        r"\1••••••••••••\2",
        out,
        flags=re.ASCII | re.IGNORECASE,
    )
    return out


def strip_json_comments(input_text):
    src = js_str("" if input_text is None else input_text)
    out = []
    in_string = False
    escaped = False
    had_comments = False
    i = 0
    length = len(src)
    while i < length:
        ch = src[i]
        nxt = src[i + 1] if i + 1 < length else ""
        if in_string:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and nxt == "/":
            had_comments = True
            out.append("  ")
            i += 2
            while i < length and src[i] != "\n":
                out.append(" ")
                i += 1
            if i < length:
                out.append("\n")
                i += 1
            continue
        if ch == "/" and nxt == "*":
            had_comments = True
            out.append("  ")
            i += 2
            while i < length and not (src[i] == "*" and i + 1 < length and src[i + 1] == "/"):
                out.append("\n" if src[i] == "\n" else " ")
                i += 1
            out.append("  ")
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out), had_comments


def strip_trailing_commas(input_text) -> str:
    src = js_str("" if input_text is None else input_text)
    out = []
    in_string = False
    escaped = False
    length = len(src)
    for i in range(length):
        ch = src[i]
        if in_string:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
            continue
        if ch == ",":
            j = i + 1
            while j < length and _JS_WS_RE.match(src[j]):
                j += 1
            if j < length and src[j] in "}]":
                continue
        out.append(ch)
    return "".join(out)


def _reject_constant(_value):
    raise ValueError("Invalid constant in JSON")


def parse_jsonc(text, *, label: str = "JSON"):
    source = js_str("" if text is None else text)
    if source.startswith("\ufeff"):
        source = source[1:]
    without_comments, had_comments = strip_json_comments(source)
    cleaned = strip_trailing_commas(without_comments)
    try:
        value = json.loads(cleaned, parse_constant=_reject_constant)
    except json.JSONDecodeError as error:
        pos = error.pos
        before = cleaned[:pos]
        line = before.count("\n") + 1
        last_newline = before.rfind("\n")
        column = pos - last_newline if last_newline >= 0 else pos + 1
        hint = f"（第 {line} 行第 {column} 列）"
        raise UserError(f"{label} 解析失败{hint}：{error.msg}", code="invalid_json") from None
    except ValueError as error:
        raise UserError(f"{label} 解析失败：{error}", code="invalid_json") from None
    except RecursionError:
        raise UserError(f"{label} 解析失败：嵌套层级过深", code="invalid_json") from None
    if not _json_within_depth(value, 256):
        raise UserError(f"{label} 解析失败：嵌套层级过深", code="invalid_json")
    return {"value": value, "hadComments": had_comments}


def _json_within_depth(value, limit: int) -> bool:
    stack = [(value, 0)]
    while stack:
        current, depth = stack.pop()
        if depth > limit:
            return False
        if isinstance(current, dict):
            stack.extend((item, depth + 1) for item in current.values())
        elif isinstance(current, list):
            stack.extend((item, depth + 1) for item in current)
    return True


def read_text(path) -> str:
    """Read UTF-8 text without newline translation (like Node readFileSync utf8)."""
    data = Path(path).read_bytes()
    return data.decode("utf-8", errors="replace")


def read_text_or_none(path):
    try:
        return read_text(path)
    except OSError:
        return None


def write_file_atomic(file_path, content: str, *, mode: int = 0o644) -> str:
    file_path = str(file_path)
    parent = os.path.dirname(file_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = f"{file_path}.tmp-{os.getpid()}-{int(time.time() * 1000)}-{random.randrange(36**6):06x}"
    payload = content.encode("utf-8")
    binary_flag = getattr(os, "O_BINARY", 0)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | binary_flag, mode)
    try:
        os.write(fd, payload)
    finally:
        os.close(fd)
    try:
        os.replace(tmp, file_path)
    except OSError as error:
        try:
            fd = os.open(file_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | binary_flag, mode)
            try:
                os.write(fd, payload)
            finally:
                os.close(fd)
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        if getattr(error, "errno", None) not in (
            17,  # EEXIST
            13,  # EACCES
            1,  # EPERM
        ):
            raise
    try:
        os.chmod(file_path, mode)
    except OSError:
        pass
    return file_path


def normalize_base_url(input_value) -> str:
    raw = js_trim("" if input_value is None else input_value)
    if not raw:
        return ""
    if not re.match(r"^https?://", raw, flags=re.IGNORECASE):
        authority_like = raw.split("/")[0]
        if authority_like.startswith("["):
            bracket_end = authority_like.find("]")
            host = (
                authority_like[: bracket_end + 1].lower()
                if bracket_end != -1
                else authority_like.lower()
            )
        else:
            host = authority_like.split(":")[0].lower()
        local = (
            host in ("localhost", "0.0.0.0", "[::1]", "::1")
            or bool(re.match(r"^127\.", host))
            or bool(re.match(r"^10\.", host))
            or bool(re.match(r"^192\.168\.", host))
            or bool(re.match(r"^172\.(1[6-9]|2[0-9]|3[01])\.", host))
        )
        raw = f"{'http' if local else 'https'}://{raw}"
    scheme, sep, rest = raw.partition("://")
    scheme = scheme.lower()
    if not sep or scheme not in ("http", "https"):
        raise UserError(f"提供商地址不是合法 URL：{input_value}", code="invalid_url")
    # Split authority from path/query/fragment.
    authority_end = len(rest)
    for mark in ("/", "?", "#"):
        idx = rest.find(mark)
        if idx != -1 and idx < authority_end:
            authority_end = idx
    authority = rest[:authority_end]
    remainder = rest[authority_end:]
    if not authority or any(ch.isspace() for ch in authority):
        raise UserError(f"提供商地址不是合法 URL：{input_value}", code="invalid_url")
    userinfo = ""
    hostport = authority
    if "@" in authority:
        userinfo, hostport = authority.rsplit("@", 1)
        userinfo += "@"
    if hostport.startswith("["):
        end = hostport.find("]")
        if end == -1:
            raise UserError(f"提供商地址不是合法 URL：{input_value}", code="invalid_url")
        host = hostport[: end + 1].lower()
        port_part = hostport[end + 1 :]
        if port_part and not port_part.startswith(":"):
            raise UserError(f"提供商地址不是合法 URL：{input_value}", code="invalid_url")
        port = port_part[1:] if port_part.startswith(":") else ""
    else:
        host, _, port = hostport.partition(":")
        host = host.lower()
    if not host:
        raise UserError(f"提供商地址不是合法 URL：{input_value}", code="invalid_url")
    if port:
        if len(port) > 5 or not port.isdigit():
            raise UserError(f"提供商地址不是合法 URL：{input_value}", code="invalid_url")
        port_num = int(port)
        if port_num < 1 or port_num > 65535:
            raise UserError(f"提供商地址不是合法 URL：{input_value}", code="invalid_url")
        if (scheme == "http" and port_num == 80) or (scheme == "https" and port_num == 443):
            port = ""
        else:
            port = str(port_num)
    path_part = remainder
    for mark in ("?", "#"):
        idx = path_part.find(mark)
        if idx != -1:
            path_part = path_part[:idx]
    path_part = re.sub(r"/+$", "", path_part)
    path_part = re.sub(r"/(?:chat/completions|completions|responses|messages|models)$", "", path_part, flags=re.IGNORECASE)
    path_part = re.sub(r"/+$", "", path_part)
    if not path_part:
        path_part = "/"
    rendered = f"{scheme}://{userinfo}{host}{':' + port if port else ''}{path_part}"
    if rendered.endswith("/"):
        rendered = rendered[:-1]
    return rendered


def strip_version_suffix(base, versions=None) -> str:
    versions = versions if versions is not None else ["v1", "v1beta"]
    out = re.sub(r"/+$", "", js_str("" if base is None else base))
    for version in versions:
        if out.lower().endswith("/" + version):
            out = out[: -(len(version) + 1)]
            break
    return re.sub(r"/+$", "", out)


def ensure_openai_base(base) -> str:
    clean = re.sub(r"/+$", "", js_str("" if base is None else base))
    scheme, sep, rest = clean.partition("://")
    if sep and scheme.lower() in ("http", "https") and rest:
        path_start = rest.find("/")
        path = rest[path_start:] if path_start != -1 else ""
        if not path or path == "/":
            return f"{clean}/v1"
        return clean
    return clean


def discovery_url(protocol: str, base, custom_path) -> str:
    clean = re.sub(r"/+$", "", js_str("" if base is None else base))
    if custom_path:
        if re.match(r"^https?://", custom_path, flags=re.IGNORECASE):
            return custom_path
        return f"{clean}{'' if custom_path.startswith('/') else '/'}{custom_path}"
    if protocol == "anthropic":
        root = strip_version_suffix(clean, ["v1"])
        return f"{root}/v1/models"
    if clean.endswith("/models"):
        return clean
    scheme, sep, rest = clean.partition("://")
    if sep and scheme.lower() in ("http", "https") and rest:
        path_start = rest.find("/")
        path = rest[path_start:] if path_start != -1 else ""
        if not path or path == "/":
            return f"{clean}/v1/models"
        if re.search(r"/v\d+(?:beta|alpha)?$", path, flags=re.IGNORECASE):
            return f"{clean}/models"
    return f"{clean}/models"


def clamp_int(value, *, min_value=1, max_value=100_000_000, fallback=None):
    if value is None or value == "":
        return fallback
    number = js_number(value)
    if not is_finite_number(number):
        return fallback
    return min(max_value, max(min_value, js_round(number)))


def iso_from_epoch_ms(ms) -> str:
    seconds = ms / 1000.0
    dt = datetime.fromtimestamp(seconds, tz=timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def parse_js_date(value):
    """Parse a JS Date-parseable value; return ISO string or None."""
    if is_finite_number(value):
        ms = value if value > 1e12 else value * 1000
        if abs(ms) > 8.64e15:
            return None
        try:
            return iso_from_epoch_ms(ms)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        candidate = text
        if candidate.endswith("Z"):
            candidate = candidate[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(candidate)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return iso_from_epoch_ms(dt.timestamp() * 1000)
        except (ValueError, OverflowError, OSError):
            pass
        try:
            from email.utils import parsedate_to_datetime

            dt = parsedate_to_datetime(text)
            if dt is None:
                return None
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return iso_from_epoch_ms(dt.timestamp() * 1000)
        except (ValueError, TypeError, OverflowError, OSError):
            return None
    return None

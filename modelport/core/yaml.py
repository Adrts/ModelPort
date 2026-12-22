"""Minimal YAML parser / serializer for Oh My Pi's models.yml (ported from yaml.mjs)."""
from __future__ import annotations

import re

from .util import UserError, is_finite_number, js_items, js_json_string, js_number, js_number_to_string, js_str


def _yaml_error(label, line_no, message):
    where = f"（第 {line_no} 行）" if line_no else ""
    return UserError(f"{label} 解析失败{where}：{message}", code="invalid_yaml")


def _strip_yaml_comment(input_text):
    quote = None
    i = 0
    length = len(input_text)
    while i < length:
        ch = input_text[i]
        if quote == "'":
            if ch == "'":
                if i + 1 < length and input_text[i + 1] == "'":
                    i += 1
                else:
                    quote = None
            i += 1
            continue
        if quote == '"':
            if ch == "\\":
                i += 1
            elif ch == '"':
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            before = input_text[i - 1] if i > 0 else ""
            if before == "" or before.isspace() or before in "[{,":
                quote = ch
            i += 1
            continue
        if ch == "#" and (i == 0 or input_text[i - 1].isspace()):
            return input_text[:i].rstrip(), True
        i += 1
    return input_text.rstrip(), False


def _scan_lines(source, label):
    normalized = js_str("" if source is None else source)
    if normalized.startswith("\ufeff"):
        normalized = normalized[1:]
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    raw_lines = normalized.split("\n")
    had_comments = False
    lines = []
    for index, raw in enumerate(raw_lines):
        indent_match = re.match(r"^ *", raw)
        indent = len(indent_match.group(0)) if indent_match else 0
        tab_indent = indent < len(raw) and raw[indent] == "\t"
        rest = raw[indent:]
        stripped, had_comment = _strip_yaml_comment(rest)
        if had_comment:
            had_comments = True
        text = stripped.rstrip()
        lines.append(
            {
                "raw": raw,
                "indent": indent,
                "tabIndent": tab_indent,
                "text": text,
                "lineNo": index + 1,
                "blank": text.strip() == "",
            }
        )
    return {"lines": lines, "hadComments": had_comments, "label": label}


def _is_sequence_item(text):
    return text == "-" or re.match(r"^-[ \t]", text) is not None


def _find_mapping_colon(text):
    quote = None
    depth = 0
    i = 0
    length = len(text)
    while i < length:
        ch = text[i]
        if quote == "'":
            if ch == "'":
                if i + 1 < length and text[i + 1] == "'":
                    i += 1
                else:
                    quote = None
            i += 1
            continue
        if quote == '"':
            if ch == "\\":
                i += 1
            elif ch == '"':
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            before = text[i - 1] if i > 0 else ""
            if before == "" or before.isspace() or before in "[{,":
                quote = ch
            i += 1
            continue
        if ch in "[{":
            depth += 1
            i += 1
            continue
        if ch in "]}":
            depth = max(0, depth - 1)
            i += 1
            continue
        if depth == 0 and ch == ":" and (i + 1 == length or text[i + 1].isspace()):
            return i
        i += 1
    return -1


_DOUBLE_QUOTED_SIMPLE = {
    "0": "\0",
    "a": "\x07",
    "b": "\b",
    "t": "\t",
    "\t": "\t",
    "n": "\n",
    "v": "\v",
    "f": "\f",
    "r": "\r",
    "e": "\x1b",
    " ": " ",
    '"': '"',
    "/": "/",
    "\\": "\\",
    "N": "\u0085",
    "_": "\u00a0",
    "L": "\u2028",
    "P": "\u2029",
}


def _decode_double_quoted(text, pos_ref, ctx):
    ch = text[pos_ref[0]]
    pos_ref[0] += 1
    if ch in _DOUBLE_QUOTED_SIMPLE:
        return _DOUBLE_QUOTED_SIMPLE[ch]
    count = 2 if ch == "x" else 4 if ch == "u" else 8 if ch == "U" else 0
    if not count:
        raise _yaml_error(ctx["label"], ctx["lineNo"], f"不支持的转义序列 \\{ch}")
    hex_text = text[pos_ref[0] : pos_ref[0] + count]
    if not re.fullmatch(rf"[0-9a-fA-F]{{{count}}}", hex_text):
        raise _yaml_error(ctx["label"], ctx["lineNo"], "无效的 Unicode 转义")
    pos_ref[0] += count
    try:
        return chr(int(hex_text, 16))
    except ValueError:
        raise _yaml_error(ctx["label"], ctx["lineNo"], "无效的 Unicode 转义") from None


def _read_quoted_at(text, start, ctx):
    quote = text[start]
    pos_ref = [start + 1]
    out = []
    if quote == "'":
        while pos_ref[0] < len(text):
            ch = text[pos_ref[0]]
            pos_ref[0] += 1
            if ch == "'":
                if pos_ref[0] < len(text) and text[pos_ref[0]] == "'":
                    out.append("'")
                    pos_ref[0] += 1
                else:
                    return "".join(out), pos_ref[0]
            else:
                out.append(ch)
    else:
        while pos_ref[0] < len(text):
            ch = text[pos_ref[0]]
            pos_ref[0] += 1
            if ch == '"':
                return "".join(out), pos_ref[0]
            if ch == "\\":
                out.append(_decode_double_quoted(text, pos_ref, ctx))
            else:
                out.append(ch)
    raise _yaml_error(ctx["label"], ctx["lineNo"], "引号未闭合")


def _parse_plain_scalar(raw):
    text = raw.strip()
    if text in ("", "~", "null", "Null", "NULL"):
        return None
    if text in ("true", "True", "TRUE"):
        return True
    if text in ("false", "False", "FALSE"):
        return False
    if re.fullmatch(r"[-+]?(?:0|[1-9][0-9_]*)(?:\.[0-9_]*)?(?:[eE][-+]?[0-9]+)?", text, flags=re.ASCII):
        value = js_number(text.replace("_", ""))
        if is_finite_number(value):
            return value
    if re.fullmatch(r"[-+]?0x[0-9a-fA-F_]+", text, flags=re.ASCII):
        sign = -1 if text.startswith("-") else 1
        digits = re.sub(r"^[-+]?0x", "", text).replace("_", "")
        return sign * int(digits, 16)
    return text


def _parse_flow(text, ctx):
    pos = [0]
    length = len(text)

    def skip_ws():
        while pos[0] < length and text[pos[0]].isspace():
            pos[0] += 1

    def fail(message):
        raise _yaml_error(ctx["label"], ctx["lineNo"], message)

    def read_quoted():
        value, end = _read_quoted_at(text, pos[0], ctx)
        pos[0] = end
        return value

    def parse_value():
        skip_ws()
        ch = text[pos[0]] if pos[0] < length else ""
        if ch == "[":
            return parse_seq()
        if ch == "{":
            return parse_map()
        if ch in ("'", '"'):
            return read_quoted()
        start = pos[0]
        while pos[0] < length and text[pos[0]] not in ",]}":
            pos[0] += 1
        raw = text[start : pos[0]].strip()
        if raw == "":
            fail("流式集合中存在空值")
        if raw[0] in "&*!":
            fail("暂不支持锚点、别名或标签")
        return _parse_plain_scalar(raw)

    def parse_seq():
        nonlocal pos
        pos[0] += 1
        skip_ws()
        arr = []
        if pos[0] < length and text[pos[0]] == "]":
            pos[0] += 1
            return arr
        while True:
            arr.append(parse_value())
            skip_ws()
            ch = text[pos[0]] if pos[0] < length else ""
            if ch == ",":
                pos[0] += 1
                skip_ws()
                if pos[0] < length and text[pos[0]] == "]":
                    pos[0] += 1
                    return arr
                continue
            if ch == "]":
                pos[0] += 1
                return arr
            fail("流式序列缺少 , 或 ]")

    def parse_map():
        nonlocal pos
        pos[0] += 1
        skip_ws()
        obj = {}
        if pos[0] < length and text[pos[0]] == "}":
            pos[0] += 1
            return obj
        while True:
            skip_ws()
            if pos[0] < length and text[pos[0]] in ("'", '"'):
                key = read_quoted()
            else:
                start = pos[0]
                while pos[0] < length and text[pos[0]] not in ":},":
                    pos[0] += 1
                key = text[start : pos[0]].strip()
                if not key:
                    fail("流式映射缺少键名")
                if key[0] in "&*!":
                    fail("暂不支持锚点、别名或标签")
            skip_ws()
            if pos[0] >= length or text[pos[0]] != ":":
                fail("流式映射缺少 :")
            pos[0] += 1
            skip_ws()
            ch = text[pos[0]] if pos[0] < length else ""
            value = None if ch in (",", "}") else parse_value()
            obj[js_str(key)] = value
            skip_ws()
            ch = text[pos[0]] if pos[0] < length else ""
            if ch == ",":
                pos[0] += 1
                skip_ws()
                if pos[0] < length and text[pos[0]] == "}":
                    pos[0] += 1
                    return obj
                continue
            if ch == "}":
                pos[0] += 1
                return obj
            fail("流式映射缺少 , 或 }")

    value = parse_value()
    skip_ws()
    if pos[0] != length:
        fail("存在多余的字符")
    return value


def _parse_inline(text, ctx):
    trimmed = text.strip()
    if trimmed.startswith("[") or trimmed.startswith("{"):
        return _parse_flow(trimmed, ctx)
    if trimmed.startswith('"') or trimmed.startswith("'"):
        value, end = _read_quoted_at(trimmed, 0, ctx)
        if trimmed[end:].strip() != "":
            raise _yaml_error(ctx["label"], ctx["lineNo"], "引号字符串后存在多余内容")
        return value
    if trimmed and trimmed[0] in "&*!":
        raise _yaml_error(ctx["label"], ctx["lineNo"], "暂不支持锚点、别名或标签")
    return _parse_plain_scalar(trimmed)


class _YamlParser:
    def __init__(self, scanned):
        self.lines = scanned["lines"]
        self.had_comments = scanned["hadComments"]
        self.label = scanned["label"]
        self.idx = 0
        self.seen_value = False

    def error(self, line, message):
        raise _yaml_error(self.label, line["lineNo"] if line else 0, message)

    def ensure_structure_line(self, line):
        if line["tabIndent"]:
            self.error(line, "缩进不能使用制表符")

    def skip_ignorable(self):
        while self.idx < len(self.lines):
            line = self.lines[self.idx]
            if line["blank"]:
                self.idx += 1
                continue
            if line["indent"] == 0 and line["text"] == "..." and not line["tabIndent"]:
                self.idx = len(self.lines)
                break
            if line["indent"] == 0 and line["text"] == "---" and not line["tabIndent"] and not self.seen_value:
                self.idx += 1
                continue
            break

    def parse_document(self):
        self.skip_ignorable()
        if self.idx >= len(self.lines):
            return None
        line = self.lines[self.idx]
        self.ensure_structure_line(line)
        if _is_sequence_item(line["text"]):
            value = self.parse_sequence(line["indent"])
        elif _find_mapping_colon(line["text"]) != -1:
            value = self.parse_mapping(line["indent"])
        else:
            self.idx += 1
            value = _parse_inline(line["text"], {"label": self.label, "lineNo": line["lineNo"]})
        self.seen_value = True
        self.skip_ignorable()
        if self.idx < len(self.lines):
            self.error(self.lines[self.idx], "文档末尾存在无法解析的内容（不支持多文档或额外缩进）")
        return value

    def split_key(self, text, line):
        colon = _find_mapping_colon(text)
        if colon == -1:
            self.error(line, "缺少键值分隔符 :")
        raw_key = text[:colon].strip()
        if not raw_key:
            self.error(line, "键名不能为空")
        rest = text[colon + 1 :]
        if raw_key.startswith('"') or raw_key.startswith("'"):
            value, end = _read_quoted_at(raw_key, 0, {"label": self.label, "lineNo": line["lineNo"]})
            if raw_key[end:].strip() != "":
                self.error(line, "键名引号后存在多余内容")
            return js_str(value), rest
        if raw_key[0] in "&*!":
            self.error(line, "暂不支持锚点、别名或标签")
        return raw_key, rest

    def parse_value_after_key(self, rest, indent, line):
        trimmed = rest.strip()
        if trimmed == "":
            self.skip_ignorable()
            nxt = self.lines[self.idx] if self.idx < len(self.lines) else None
            if not nxt:
                return None
            self.ensure_structure_line(nxt)
            if nxt["indent"] > indent:
                return self.parse_block(nxt["indent"])
            if nxt["indent"] == indent and _is_sequence_item(nxt["text"]):
                return self.parse_sequence(indent)
            return None
        if trimmed[0] in "|>":
            if not re.fullmatch(r"[|>](?:[+-]?\d+|\d+[+-]?|[+-])?", trimmed):
                self.error(line, "不支持的块标量写法")
            return self.parse_block_scalar(trimmed, indent)
        if trimmed[0] in "&*!":
            self.error(line, "暂不支持锚点、别名或标签")
        return _parse_inline(trimmed, {"label": self.label, "lineNo": line["lineNo"]})

    def parse_block(self, min_indent):
        self.skip_ignorable()
        line = self.lines[self.idx] if self.idx < len(self.lines) else None
        if not line:
            return None
        if line["indent"] < min_indent:
            return None
        self.ensure_structure_line(line)
        if _is_sequence_item(line["text"]):
            return self.parse_sequence(line["indent"])
        if _find_mapping_colon(line["text"]) != -1:
            return self.parse_mapping(line["indent"])
        self.error(line, "嵌套内容必须是映射或序列")

    def parse_mapping(self, indent):
        obj = {}
        while True:
            self.skip_ignorable()
            line = self.lines[self.idx] if self.idx < len(self.lines) else None
            if not line:
                break
            if line["indent"] < indent:
                break
            self.ensure_structure_line(line)
            if line["indent"] > indent:
                self.error(line, "缩进不一致")
            if _is_sequence_item(line["text"]):
                break
            key, rest = self.split_key(line["text"], line)
            self.idx += 1
            obj[key] = self.parse_value_after_key(rest, indent, line)
        return obj

    def parse_sequence(self, indent):
        arr = []
        while True:
            self.skip_ignorable()
            line = self.lines[self.idx] if self.idx < len(self.lines) else None
            if not line:
                break
            if line["indent"] < indent:
                break
            self.ensure_structure_line(line)
            if line["indent"] > indent:
                self.error(line, "缩进不一致")
            if not _is_sequence_item(line["text"]):
                break
            after_dash = line["text"][1:]
            spaces_match = re.match(r"^[ \t]*", after_dash)
            spaces = spaces_match.group(0) if spaces_match else ""
            if "\t" in spaces:
                self.error(line, "序列项缩进不能使用制表符")
            content = after_dash[len(spaces) :]
            content_indent = indent + 1 + len(spaces)
            self.idx += 1
            if content == "":
                self.skip_ignorable()
                nxt = self.lines[self.idx] if self.idx < len(self.lines) else None
                if nxt and nxt["indent"] > indent:
                    arr.append(self.parse_block(nxt["indent"]))
                else:
                    arr.append(None)
                continue
            if _is_sequence_item(content):
                self.error(line, "暂不支持连续嵌套的行内序列（- - ...）")
            if _find_mapping_colon(content) != -1:
                obj = {}
                key, rest = self.split_key(content, line)
                obj[key] = self.parse_value_after_key(rest, content_indent, line)
                continuation = self.parse_mapping(content_indent)
                for k, v in continuation.items():
                    obj[k] = v
                arr.append(obj)
                continue
            arr.append(_parse_inline(content, {"label": self.label, "lineNo": line["lineNo"]}))
        return arr

    def parse_block_scalar(self, header, parent_indent):
        style = header[0]
        modifier = header[1:]
        digit_match = re.search(r"\d+", modifier)
        chomp = "strip" if "-" in modifier else "keep" if "+" in modifier else "clip"
        content_indent = parent_indent + int(digit_match.group(0)) if digit_match else None
        if content_indent is None:
            probe = self.idx
            while probe < len(self.lines) and self.lines[probe]["raw"].strip() == "":
                probe += 1
            if probe >= len(self.lines):
                return ""
            first = self.lines[probe]
            if first["indent"] <= parent_indent:
                return ""
            content_indent = first["indent"]
        collected = []
        while self.idx < len(self.lines):
            current = self.lines[self.idx]
            if current["raw"].strip() == "":
                collected.append("")
                self.idx += 1
                continue
            if current["indent"] < content_indent:
                break
            collected.append(current["raw"][content_indent:])
            self.idx += 1
        while collected and collected[-1] == "":
            collected.pop()
        if not collected:
            return ""
        if style == "|":
            body = "\n".join(collected)
        else:
            parts = []
            for i, item in enumerate(collected):
                nxt = collected[i + 1] if i + 1 < len(collected) else None
                if item == "":
                    parts.append("\n")
                elif nxt is None:
                    parts.append(item)
                    parts.append("\n")
                elif nxt == "":
                    parts.append(item)
                else:
                    parts.append(item + " ")
            body = "".join(parts).replace(" \n", "\n")
        if chomp == "strip":
            return re.sub(r"\n+$", "", body)
        if chomp == "keep":
            return body + "\n"
        return re.sub(r"\n+$", "", body) + "\n"


def parse_yaml(text, *, label="YAML"):
    scanned = _scan_lines(text, label)
    parser = _YamlParser(scanned)
    try:
        value = parser.parse_document()
    except RecursionError:
        raise UserError(f"{label} 解析失败：嵌套层级过深", code="invalid_yaml") from None
    return {"value": value, "hadComments": scanned["hadComments"]}


def _is_plain_safe(text):
    if not text:
        return False
    if not re.fullmatch(r"[A-Za-z0-9_./+][A-Za-z0-9_./@+:-]*", text):
        return False
    if text.endswith(":") or text in ("---", "..."):
        return False
    if re.fullmatch(r"(?:true|false|null|yes|no|on|off|y|n|~)", text, flags=re.IGNORECASE):
        return False
    if re.fullmatch(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?", text, flags=re.IGNORECASE | re.ASCII):
        return False
    if re.fullmatch(r"[-+]?\.(?:inf|nan)", text, flags=re.IGNORECASE):
        return False
    if re.match(r"^0[xob]", text, flags=re.IGNORECASE):
        return False
    return True


def _quote_yaml_string(text):
    value = str(text)
    if value == "":
        return '""'
    return value if _is_plain_safe(value) else js_json_string(value)


def _render_scalar(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return js_number_to_string(value) if is_finite_number(value) else "null"
    return _quote_yaml_string(value)


def _is_primitive(value):
    return value is None or not isinstance(value, (list, dict))


def _render_inline_array(arr):
    return "[" + ", ".join(_render_scalar(item) for item in arr) + "]"


def _emit_mapping(obj, indent, lines):
    pad = " " * indent
    for raw_key, value in js_items(obj):
        key = _quote_yaml_string(js_str(raw_key))
        if _is_primitive(value):
            lines.append(f"{pad}{key}: {_render_scalar(value)}")
        elif isinstance(value, list):
            if not value:
                lines.append(f"{pad}{key}: []")
            elif all(_is_primitive(item) for item in value):
                lines.append(f"{pad}{key}: {_render_inline_array(value)}")
            else:
                lines.append(f"{pad}{key}:")
                _emit_sequence(value, indent + 2, lines)
        else:
            entries = [(k, v) for k, v in js_items(value)]
            if not entries:
                lines.append(f"{pad}{key}: {{}}")
            else:
                lines.append(f"{pad}{key}:")
                _emit_mapping(value, indent + 2, lines)


def _emit_sequence(arr, indent, lines):
    pad = " " * indent
    for item in arr:
        if _is_primitive(item):
            lines.append(f"{pad}- {_render_scalar(item)}")
        elif isinstance(item, list):
            if not item:
                lines.append(f"{pad}- []")
            elif all(_is_primitive(sub) for sub in item):
                lines.append(f"{pad}- {_render_inline_array(item)}")
            else:
                lines.append(f"{pad}-")
                _emit_sequence(item, indent + 2, lines)
        else:
            entries = [(k, v) for k, v in js_items(item)]
            if not entries:
                lines.append(f"{pad}- {{}}")
                continue
            sub = []
            _emit_mapping(item, indent + 2, sub)
            sub[0] = f"{pad}- {sub[0][indent + 2:]}"
            lines.extend(sub)


def stringify_yaml(value):
    if value is None:
        return "null\n"
    if _is_primitive(value):
        return f"{_render_scalar(value)}\n"
    lines = []
    if isinstance(value, list):
        if not value:
            return "[]\n"
        if all(_is_primitive(item) for item in value):
            return f"{_render_inline_array(value)}\n"
        _emit_sequence(value, 0, lines)
    else:
        if not value:
            return "{}\n"
        _emit_mapping(value, 0, lines)
    return "\n".join(lines) + "\n"

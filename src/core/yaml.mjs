/**
 * Minimal YAML parser / serializer for Oh My Pi's models.yml.
 *
 * ModelPort has zero npm dependencies, so this module implements the YAML
 * subset used by OMP configuration files: block mappings and sequences, flow
 * mappings/sequences, quoted and plain scalars, block scalars (`|` / `>`),
 * comments, and document markers. Anchors, aliases and tags are rejected with
 * a clear error instead of being silently rewritten.
 *
 * The serializer emits plain keys/scalars when safe and JSON-quoted strings
 * otherwise (JSON double-quoted strings are valid YAML). Comments and original
 * formatting are not preserved; callers should warn the user when hadComments
 * is true.
 */
import { UserError } from "./util.mjs";

function yamlError(label, lineNo, message) {
  const where = lineNo ? `（第 ${lineNo} 行）` : "";
  return new UserError(`${label} 解析失败${where}：${message}`, { code: "invalid_yaml" });
}

function stripYamlComment(input) {
  let quote = null;
  for (let i = 0; i < input.length; i += 1) {
    const ch = input[i];
    if (quote === "'") {
      if (ch === "'") {
        if (input[i + 1] === "'") i += 1;
        else quote = null;
      }
      continue;
    }
    if (quote === '"') {
      if (ch === "\\") i += 1;
      else if (ch === '"') quote = null;
      continue;
    }
    if (ch === "'" || ch === '"') {
      const before = i === 0 ? "" : input[i - 1];
      if (before === "" || /[\s[{,]/.test(before)) quote = ch;
      continue;
    }
    if (ch === "#" && (i === 0 || /\s/.test(input[i - 1]))) {
      return { text: input.slice(0, i).trimEnd(), hadComment: true };
    }
  }
  return { text: input.trimEnd(), hadComment: false };
}

function scanLines(source, label) {
  const normalized = String(source ?? "").replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n");
  const rawLines = normalized.split("\n");
  let hadComments = false;
  const lines = rawLines.map((raw, index) => {
    const indent = /^ */.exec(raw)[0].length;
    const tabIndent = raw[indent] === "\t";
    const rest = raw.slice(indent);
    const { text: stripped, hadComment } = stripYamlComment(rest);
    if (hadComment) hadComments = true;
    const text = stripped.trimEnd();
    return { raw, indent, tabIndent, text, lineNo: index + 1, blank: text.trim() === "" };
  });
  return { lines, hadComments, label };
}

function isSequenceItem(text) {
  return text === "-" || /^-[ \t]/.test(text);
}

function findMappingColon(text) {
  let quote = null;
  let depth = 0;
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (quote === "'") {
      if (ch === "'") {
        if (text[i + 1] === "'") i += 1;
        else quote = null;
      }
      continue;
    }
    if (quote === '"') {
      if (ch === "\\") i += 1;
      else if (ch === '"') quote = null;
      continue;
    }
    if (ch === "'" || ch === '"') {
      const before = i === 0 ? "" : text[i - 1];
      if (before === "" || /[\s[{,]/.test(before)) quote = ch;
      continue;
    }
    if (ch === "[" || ch === "{") {
      depth += 1;
      continue;
    }
    if (ch === "]" || ch === "}") {
      depth = Math.max(0, depth - 1);
      continue;
    }
    if (depth === 0 && ch === ":" && (i + 1 === text.length || /\s/.test(text[i + 1]))) return i;
  }
  return -1;
}

function decodeDoubleQuoted(text, posRef, ctx) {
  const ch = text[posRef.pos];
  posRef.pos += 1;
  const simple = {
    0: "\0",
    a: "\x07",
    b: "\b",
    t: "\t",
    "\t": "\t",
    n: "\n",
    v: "\v",
    f: "\f",
    r: "\r",
    e: "\x1b",
    " ": " ",
    '"': '"',
    "/": "/",
    "\\": "\\",
    N: "\u0085",
    _: "\u00a0",
    L: "\u2028",
    P: "\u2029",
  };
  if (Object.prototype.hasOwnProperty.call(simple, ch)) return simple[ch];
  const count = ch === "x" ? 2 : ch === "u" ? 4 : ch === "U" ? 8 : 0;
  if (!count) throw yamlError(ctx.label, ctx.lineNo, `不支持的转义序列 \\${ch}`);
  const hex = text.slice(posRef.pos, posRef.pos + count);
  if (!new RegExp(`^[0-9a-fA-F]{${count}}$`).test(hex)) {
    throw yamlError(ctx.label, ctx.lineNo, "无效的 Unicode 转义");
  }
  posRef.pos += count;
  return String.fromCodePoint(parseInt(hex, 16));
}

function readQuotedAt(text, start, ctx) {
  const quote = text[start];
  const posRef = { pos: start + 1 };
  let out = "";
  if (quote === "'") {
    while (posRef.pos < text.length) {
      const ch = text[posRef.pos];
      posRef.pos += 1;
      if (ch === "'") {
        if (text[posRef.pos] === "'") {
          out += "'";
          posRef.pos += 1;
        } else {
          return { value: out, end: posRef.pos };
        }
      } else {
        out += ch;
      }
    }
  } else {
    while (posRef.pos < text.length) {
      const ch = text[posRef.pos];
      posRef.pos += 1;
      if (ch === '"') return { value: out, end: posRef.pos };
      if (ch === "\\") out += decodeDoubleQuoted(text, posRef, ctx);
      else out += ch;
    }
  }
  throw yamlError(ctx.label, ctx.lineNo, "引号未闭合");
}

function parsePlainScalar(raw) {
  const text = raw.trim();
  if (text === "" || text === "~" || text === "null" || text === "Null" || text === "NULL") return null;
  if (text === "true" || text === "True" || text === "TRUE") return true;
  if (text === "false" || text === "False" || text === "FALSE") return false;
  if (/^[-+]?(?:0|[1-9][0-9_]*)(?:\.[0-9_]*)?(?:[eE][-+]?[0-9]+)?$/.test(text)) {
    const value = Number(text.replace(/_/g, ""));
    if (Number.isFinite(value)) return value;
  }
  if (/^[-+]?0x[0-9a-fA-F_]+$/.test(text)) {
    const sign = text.startsWith("-") ? -1 : 1;
    const digits = text.replace(/^[-+]?0x/, "").replace(/_/g, "");
    return sign * parseInt(digits, 16);
  }
  return text;
}

function parseFlow(text, ctx) {
  let pos = 0;
  const skipWs = () => {
    while (pos < text.length && /\s/.test(text[pos])) pos += 1;
  };
  const fail = (message) => {
    throw yamlError(ctx.label, ctx.lineNo, message);
  };
  const readQuoted = () => {
    const res = readQuotedAt(text, pos, ctx);
    pos = res.end;
    return res.value;
  };
  const parseValue = () => {
    skipWs();
    const ch = text[pos];
    if (ch === "[") return parseSeq();
    if (ch === "{") return parseMap();
    if (ch === "'" || ch === '"') return readQuoted();
    const start = pos;
    while (pos < text.length && !",]}".includes(text[pos])) pos += 1;
    const raw = text.slice(start, pos).trim();
    if (raw === "") fail("流式集合中存在空值");
    if (/^[&*!]/.test(raw)) fail("暂不支持锚点、别名或标签");
    return parsePlainScalar(raw);
  };
  const parseSeq = () => {
    pos += 1; // [
    skipWs();
    const arr = [];
    if (text[pos] === "]") {
      pos += 1;
      return arr;
    }
    for (;;) {
      arr.push(parseValue());
      skipWs();
      if (text[pos] === ",") {
        pos += 1;
        skipWs();
        if (text[pos] === "]") {
          pos += 1;
          return arr;
        }
        continue;
      }
      if (text[pos] === "]") {
        pos += 1;
        return arr;
      }
      fail("流式序列缺少 , 或 ]");
    }
  };
  const parseMap = () => {
    pos += 1; // {
    skipWs();
    const obj = {};
    if (text[pos] === "}") {
      pos += 1;
      return obj;
    }
    for (;;) {
      skipWs();
      let key;
      if (text[pos] === "'" || text[pos] === '"') {
        key = readQuoted();
      } else {
        const start = pos;
        while (pos < text.length && text[pos] !== ":" && text[pos] !== "}" && text[pos] !== ",") pos += 1;
        key = text.slice(start, pos).trim();
        if (!key) fail("流式映射缺少键名");
        if (/^[&*!]/.test(key)) fail("暂不支持锚点、别名或标签");
      }
      skipWs();
      if (text[pos] !== ":") fail("流式映射缺少 :");
      pos += 1;
      skipWs();
      const value = text[pos] === "," || text[pos] === "}" ? null : parseValue();
      obj[String(key)] = value;
      skipWs();
      if (text[pos] === ",") {
        pos += 1;
        skipWs();
        if (text[pos] === "}") {
          pos += 1;
          return obj;
        }
        continue;
      }
      if (text[pos] === "}") {
        pos += 1;
        return obj;
      }
      fail("流式映射缺少 , 或 }");
    }
  };
  const value = parseValue();
  skipWs();
  if (pos !== text.length) fail("存在多余的字符");
  return value;
}

function parseInline(text, ctx) {
  const trimmed = text.trim();
  if (trimmed.startsWith("[") || trimmed.startsWith("{")) return parseFlow(trimmed, ctx);
  if (trimmed.startsWith('"') || trimmed.startsWith("'")) {
    const { value, end } = readQuotedAt(trimmed, 0, ctx);
    if (trimmed.slice(end).trim() !== "") {
      throw yamlError(ctx.label, ctx.lineNo, "引号字符串后存在多余内容");
    }
    return value;
  }
  if (/^[&*!]/.test(trimmed)) {
    throw yamlError(ctx.label, ctx.lineNo, "暂不支持锚点、别名或标签");
  }
  return parsePlainScalar(trimmed);
}

class YamlParser {
  constructor({ lines, hadComments, label }) {
    this.lines = lines;
    this.hadComments = hadComments;
    this.label = label;
    this.idx = 0;
    this.seenValue = false;
  }

  error(line, message) {
    throw yamlError(this.label, line?.lineNo || 0, message);
  }

  ensureStructureLine(line) {
    if (line.tabIndent) this.error(line, "缩进不能使用制表符");
  }

  skipIgnorable() {
    while (this.idx < this.lines.length) {
      const line = this.lines[this.idx];
      if (line.blank) {
        this.idx += 1;
        continue;
      }
      if (line.indent === 0 && line.text === "..." && !line.tabIndent) {
        this.idx = this.lines.length;
        break;
      }
      if (line.indent === 0 && line.text === "---" && !line.tabIndent && !this.seenValue) {
        this.idx += 1;
        continue;
      }
      break;
    }
  }

  parseDocument() {
    this.skipIgnorable();
    if (this.idx >= this.lines.length) return null;
    const line = this.lines[this.idx];
    this.ensureStructureLine(line);
    let value;
    if (isSequenceItem(line.text)) value = this.parseSequence(line.indent);
    else if (findMappingColon(line.text) !== -1) value = this.parseMapping(line.indent);
    else {
      this.idx += 1;
      value = parseInline(line.text, { label: this.label, lineNo: line.lineNo });
    }
    this.seenValue = true;
    this.skipIgnorable();
    if (this.idx < this.lines.length) {
      this.error(this.lines[this.idx], "文档末尾存在无法解析的内容（不支持多文档或额外缩进）");
    }
    return value;
  }

  splitKey(text, line) {
    const colon = findMappingColon(text);
    if (colon === -1) this.error(line, "缺少键值分隔符 :");
    const rawKey = text.slice(0, colon).trim();
    if (!rawKey) this.error(line, "键名不能为空");
    const rest = text.slice(colon + 1);
    if (rawKey.startsWith('"') || rawKey.startsWith("'")) {
      const { value, end } = readQuotedAt(rawKey, 0, { label: this.label, lineNo: line.lineNo });
      if (rawKey.slice(end).trim() !== "") this.error(line, "键名引号后存在多余内容");
      return { key: String(value), rest };
    }
    if (/^[&*!]/.test(rawKey)) this.error(line, "暂不支持锚点、别名或标签");
    return { key: rawKey, rest };
  }

  parseValueAfterKey(rest, indent, line) {
    const trimmed = rest.trim();
    if (trimmed === "") {
      this.skipIgnorable();
      const next = this.lines[this.idx];
      if (!next) return null;
      this.ensureStructureLine(next);
      if (next.indent > indent) return this.parseBlock(next.indent);
      if (next.indent === indent && isSequenceItem(next.text)) return this.parseSequence(indent);
      return null;
    }
    if (/^[|>]/.test(trimmed)) {
      if (!/^[|>](?:[+-]?\d+|\d+[+-]?|[+-])?$/.test(trimmed)) {
        this.error(line, "不支持的块标量写法");
      }
      return this.parseBlockScalar(trimmed, indent, line);
    }
    if (/^[&*!]/.test(trimmed)) this.error(line, "暂不支持锚点、别名或标签");
    return parseInline(trimmed, { label: this.label, lineNo: line.lineNo });
  }

  parseBlock(minIndent) {
    this.skipIgnorable();
    const line = this.lines[this.idx];
    if (!line) return null;
    if (line.indent < minIndent) return null;
    this.ensureStructureLine(line);
    if (isSequenceItem(line.text)) return this.parseSequence(line.indent);
    if (findMappingColon(line.text) !== -1) return this.parseMapping(line.indent);
    this.error(line, "嵌套内容必须是映射或序列");
  }

  parseMapping(indent) {
    const obj = {};
    for (;;) {
      this.skipIgnorable();
      const line = this.lines[this.idx];
      if (!line) break;
      if (line.indent < indent) break;
      this.ensureStructureLine(line);
      if (line.indent > indent) this.error(line, "缩进不一致");
      if (isSequenceItem(line.text)) break;
      const { key, rest } = this.splitKey(line.text, line);
      this.idx += 1;
      obj[key] = this.parseValueAfterKey(rest, indent, line);
    }
    return obj;
  }

  parseSequence(indent) {
    const arr = [];
    for (;;) {
      this.skipIgnorable();
      const line = this.lines[this.idx];
      if (!line) break;
      if (line.indent < indent) break;
      this.ensureStructureLine(line);
      if (line.indent > indent) this.error(line, "缩进不一致");
      if (!isSequenceItem(line.text)) break;
      const afterDash = line.text.slice(1);
      const spaces = /^[ \t]*/.exec(afterDash)[0];
      if (spaces.includes("\t")) this.error(line, "序列项缩进不能使用制表符");
      const content = afterDash.slice(spaces.length);
      const contentIndent = indent + 1 + spaces.length;
      this.idx += 1;
      if (content === "") {
        this.skipIgnorable();
        const next = this.lines[this.idx];
        if (next && next.indent > indent) arr.push(this.parseBlock(next.indent));
        else arr.push(null);
        continue;
      }
      if (isSequenceItem(content)) {
        this.error(line, "暂不支持连续嵌套的行内序列（- - ...）");
      }
      if (findMappingColon(content) !== -1) {
        const obj = {};
        const { key, rest } = this.splitKey(content, line);
        obj[key] = this.parseValueAfterKey(rest, contentIndent, line);
        const continuation = this.parseMapping(contentIndent);
        for (const [k, v] of Object.entries(continuation)) obj[k] = v;
        arr.push(obj);
        continue;
      }
      arr.push(parseInline(content, { label: this.label, lineNo: line.lineNo }));
    }
    return arr;
  }

  parseBlockScalar(header, parentIndent, line) {
    const style = header[0];
    const modifier = header.slice(1);
    const digitMatch = /\d+/.exec(modifier);
    const chomp = modifier.includes("-") ? "strip" : modifier.includes("+") ? "keep" : "clip";
    let contentIndent = digitMatch ? parentIndent + Number(digitMatch[0]) : null;
    if (contentIndent === null) {
      let probe = this.idx;
      while (probe < this.lines.length && this.lines[probe].raw.trim() === "") probe += 1;
      if (probe >= this.lines.length) return "";
      const first = this.lines[probe];
      if (first.indent <= parentIndent) return "";
      contentIndent = first.indent;
    }
    const collected = [];
    while (this.idx < this.lines.length) {
      const current = this.lines[this.idx];
      if (current.raw.trim() === "") {
        collected.push("");
        this.idx += 1;
        continue;
      }
      if (current.indent < contentIndent) break;
      collected.push(current.raw.slice(contentIndent));
      this.idx += 1;
    }
    while (collected.length && collected[collected.length - 1] === "") collected.pop();
    if (!collected.length) return "";
    let body;
    if (style === "|") {
      body = collected.join("\n");
    } else {
      const parts = [];
      for (let i = 0; i < collected.length; i += 1) {
        const item = collected[i];
        const next = collected[i + 1];
        if (item === "") {
          parts.push("\n");
        } else if (next === "" || next === undefined) {
          parts.push(item);
          if (next === undefined) parts.push("\n");
        } else if (next === "") {
          parts.push(item);
        } else {
          parts.push(`${item} `);
        }
      }
      body = parts.join("").replace(/ \n/g, "\n");
    }
    if (chomp === "strip") return body.replace(/\n+$/, "");
    if (chomp === "keep") return `${body}\n`;
    return `${body.replace(/\n+$/, "")}\n`;
  }
}

export function parseYaml(text, { label = "YAML" } = {}) {
  const scanned = scanLines(text, label);
  const parser = new YamlParser(scanned);
  const value = parser.parseDocument();
  return { value, hadComments: scanned.hadComments };
}

function isPlainSafe(text) {
  if (!text) return false;
  if (!/^[A-Za-z0-9_./+][A-Za-z0-9_./@+:-]*$/.test(text)) return false;
  if (text.endsWith(":") || text === "---" || text === "...") return false;
  if (/^(?:true|false|null|yes|no|on|off|y|n|~)$/i.test(text)) return false;
  if (/^[-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?$/i.test(text)) return false;
  if (/^[-+]?\.(?:inf|nan)$/i.test(text)) return false;
  if (/^0[xob]/i.test(text)) return false;
  return true;
}

function quoteYamlString(text) {
  const value = String(text);
  if (value === "") return '""';
  return isPlainSafe(value) ? value : JSON.stringify(value);
}

function renderScalar(value) {
  if (value === null || value === undefined) return "null";
  if (typeof value === "number") return Number.isFinite(value) ? String(value) : "null";
  if (typeof value === "boolean") return value ? "true" : "false";
  return quoteYamlString(value);
}

function isPrimitive(value) {
  return value === null || value === undefined || typeof value !== "object";
}

function renderInlineArray(arr) {
  return `[${arr.map(renderScalar).join(", ")}]`;
}

function emitMapping(obj, indent, lines) {
  const pad = " ".repeat(indent);
  for (const [rawKey, value] of Object.entries(obj)) {
    if (value === undefined) continue;
    const key = quoteYamlString(String(rawKey));
    if (isPrimitive(value)) {
      lines.push(`${pad}${key}: ${renderScalar(value)}`);
    } else if (Array.isArray(value)) {
      if (!value.length) lines.push(`${pad}${key}: []`);
      else if (value.every(isPrimitive)) lines.push(`${pad}${key}: ${renderInlineArray(value)}`);
      else {
        lines.push(`${pad}${key}:`);
        emitSequence(value, indent + 2, lines);
      }
    } else {
      const entries = Object.entries(value).filter(([, v]) => v !== undefined);
      if (!entries.length) lines.push(`${pad}${key}: {}`);
      else {
        lines.push(`${pad}${key}:`);
        emitMapping(value, indent + 2, lines);
      }
    }
  }
}

function emitSequence(arr, indent, lines) {
  const pad = " ".repeat(indent);
  for (const item of arr) {
    if (isPrimitive(item)) {
      lines.push(`${pad}- ${renderScalar(item)}`);
    } else if (Array.isArray(item)) {
      if (!item.length) lines.push(`${pad}- []`);
      else if (item.every(isPrimitive)) lines.push(`${pad}- ${renderInlineArray(item)}`);
      else {
        lines.push(`${pad}-`);
        emitSequence(item, indent + 2, lines);
      }
    } else {
      const entries = Object.entries(item).filter(([, v]) => v !== undefined);
      if (!entries.length) {
        lines.push(`${pad}- {}`);
        continue;
      }
      const sub = [];
      emitMapping(item, indent + 2, sub);
      sub[0] = `${pad}- ${sub[0].slice(indent + 2)}`;
      lines.push(...sub);
    }
  }
}

export function stringifyYaml(value) {
  if (value === null || value === undefined) return "null\n";
  if (isPrimitive(value)) return `${renderScalar(value)}\n`;
  const lines = [];
  if (Array.isArray(value)) {
    if (!value.length) return "[]\n";
    if (value.every(isPrimitive)) return `${renderInlineArray(value)}\n`;
    emitSequence(value, 0, lines);
  } else {
    if (!Object.keys(value).length) return "{}\n";
    emitMapping(value, 0, lines);
  }
  return `${lines.join("\n")}\n`;
}

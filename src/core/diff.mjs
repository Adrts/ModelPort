/**
 * Line diff (LCS based) for config previews. Inputs are small text files, so
 * the quadratic table is intentional and easy to reason about.
 */
const MAX_TABLE_CELLS = 4_000_000;

export function unifiedDiff(oldText, newText, { context = 3, oldLabel = "现有", newLabel = "生成" } = {}) {
  const a = splitLines(oldText ?? "");
  const b = splitLines(newText ?? "");
  if (a.length === 0 && b.length === 0) return "";
  const ops = diffOps(a, b);
  const hunks = buildHunks(ops, context);
  if (hunks.length === 0) return "";
  const lines = [`--- ${oldLabel}`, `+++ ${newLabel}`];
  for (const hunk of hunks) {
    lines.push(`@@ -${hunk.oldStart},${hunk.oldCount} +${hunk.newStart},${hunk.newCount} @@`);
    for (const op of hunk.ops) {
      if (op.type === "equal") lines.push(` ${op.line}`);
      else if (op.type === "delete") lines.push(`-${op.line}`);
      else lines.push(`+${op.line}`);
    }
  }
  return lines.join("\n");
}

export function splitLines(text) {
  if (!text) return [];
  return String(text).replace(/\r\n/g, "\n").split("\n");
}

function diffOps(a, b) {
  const n = a.length;
  const m = b.length;
  // Trim shared prefix/suffix to keep the table small for minor edits.
  let start = 0;
  while (start < n && start < m && a[start] === b[start]) start += 1;
  let endA = n;
  let endB = m;
  while (endA > start && endB > start && a[endA - 1] === b[endB - 1]) {
    endA -= 1;
    endB -= 1;
  }
  const midA = a.slice(start, endA);
  const midB = b.slice(start, endB);
  const rows = midA.length + 1;
  const cols = midB.length + 1;
  const ops = [];
  if (rows * cols > MAX_TABLE_CELLS) {
    // 大文件不建 LCS 表，避免 rows×cols 的内存爆炸；退化为整体替换。
    for (const line of midA) ops.push({ type: "delete", line });
    for (const line of midB) ops.push({ type: "insert", line });
    const fallback = [];
    for (let k = 0; k < start; k += 1) fallback.push({ type: "equal", line: a[k] });
    fallback.push(...ops);
    for (let k = endA; k < n; k += 1) fallback.push({ type: "equal", line: a[k] });
    return fallback;
  }
  const table = Array.from({ length: rows }, () => new Uint32Array(cols));
  for (let i = 1; i < rows; i += 1) {
    for (let j = 1; j < cols; j += 1) {
      table[i][j] = midA[i - 1] === midB[j - 1] ? table[i - 1][j - 1] + 1 : Math.max(table[i - 1][j], table[i][j - 1]);
    }
  }
  const mid = [];
  let i = midA.length;
  let j = midB.length;
  while (i > 0 || j > 0) {
    if (i > 0 && j > 0 && midA[i - 1] === midB[j - 1]) {
      mid.push({ type: "equal", line: midA[i - 1] });
      i -= 1;
      j -= 1;
    } else if (j > 0 && (i === 0 || table[i][j - 1] >= table[i - 1][j])) {
      mid.push({ type: "insert", line: midB[j - 1] });
      j -= 1;
    } else {
      mid.push({ type: "delete", line: midA[i - 1] });
      i -= 1;
    }
  }
  mid.reverse();
  for (let k = 0; k < start; k += 1) ops.push({ type: "equal", line: a[k] });
  ops.push(...mid);
  for (let k = endA; k < n; k += 1) ops.push({ type: "equal", line: a[k] });
  return ops;
}

function buildHunks(ops, context) {
  const changed = [];
  for (let i = 0; i < ops.length; i += 1) {
    if (ops[i].type !== "equal") changed.push(i);
  }
  if (changed.length === 0) return [];
  const ranges = [];
  for (const idx of changed) {
    const start = Math.max(0, idx - context);
    const end = Math.min(ops.length - 1, idx + context);
    const last = ranges[ranges.length - 1];
    if (last && start <= last.end + 1) last.end = Math.max(last.end, end);
    else ranges.push({ start, end });
  }
  let oldLine = 1;
  let newLine = 1;
  const lineNumbers = [];
  let o = 1;
  let n = 1;
  for (const op of ops) {
    lineNumbers.push({ oldLine: o, newLine: n });
    if (op.type === "equal") {
      o += 1;
      n += 1;
    } else if (op.type === "delete") o += 1;
    else n += 1;
  }
  lineNumbers.push({ oldLine: o, newLine: n });
  const hunks = [];
  for (const range of ranges) {
    const slice = ops.slice(range.start, range.end + 1);
    const counts = {
      oldCount: slice.filter((x) => x.type !== "insert").length,
      newCount: slice.filter((x) => x.type !== "delete").length,
    };
    hunks.push({
      oldStart: lineNumbers[range.start].oldLine,
      newStart: lineNumbers[range.start].newLine,
      ...counts,
      ops: slice,
    });
  }
  return hunks;
}

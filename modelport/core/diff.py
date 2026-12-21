"""Line diff (LCS based) for config previews."""
from __future__ import annotations

MAX_TABLE_CELLS = 4_000_000


def unified_diff(old_text, new_text, *, context=3, old_label="现有", new_label="生成") -> str:
    a = _split_lines(old_text if old_text is not None else "")
    b = _split_lines(new_text if new_text is not None else "")
    if len(a) == 0 and len(b) == 0:
        return ""
    ops = _diff_ops(a, b)
    hunks = _build_hunks(ops, context)
    if len(hunks) == 0:
        return ""
    lines = [f"--- {old_label}", f"+++ {new_label}"]
    for hunk in hunks:
        lines.append(f"@@ -{hunk['oldStart']},{hunk['oldCount']} +{hunk['newStart']},{hunk['newCount']} @@")
        for op in hunk["ops"]:
            if op["type"] == "equal":
                lines.append(f" {op['line']}")
            elif op["type"] == "delete":
                lines.append(f"-{op['line']}")
            else:
                lines.append(f"+{op['line']}")
    return "\n".join(lines)


def _split_lines(text):
    if not text:
        return []
    return str(text).replace("\r\n", "\n").split("\n")


def _diff_ops(a, b):
    n = len(a)
    m = len(b)
    start = 0
    while start < n and start < m and a[start] == b[start]:
        start += 1
    end_a = n
    end_b = m
    while end_a > start and end_b > start and a[end_a - 1] == b[end_b - 1]:
        end_a -= 1
        end_b -= 1
    mid_a = a[start:end_a]
    mid_b = b[start:end_b]
    rows = len(mid_a) + 1
    cols = len(mid_b) + 1
    ops = []
    if rows * cols > MAX_TABLE_CELLS:
        for line in mid_a:
            ops.append({"type": "delete", "line": line})
        for line in mid_b:
            ops.append({"type": "insert", "line": line})
        fallback = [{"type": "equal", "line": a[k]} for k in range(start)]
        fallback.extend(ops)
        fallback.extend({"type": "equal", "line": a[k]} for k in range(end_a, n))
        return fallback
    table = [[0] * cols for _ in range(rows)]
    for i in range(1, rows):
        row = table[i]
        prev_row = table[i - 1]
        left_value = mid_a[i - 1]
        for j in range(1, cols):
            if left_value == mid_b[j - 1]:
                row[j] = prev_row[j - 1] + 1
            else:
                row[j] = max(prev_row[j], row[j - 1])
    mid = []
    i = len(mid_a)
    j = len(mid_b)
    while i > 0 or j > 0:
        if i > 0 and j > 0 and mid_a[i - 1] == mid_b[j - 1]:
            mid.append({"type": "equal", "line": mid_a[i - 1]})
            i -= 1
            j -= 1
        elif j > 0 and (i == 0 or table[i][j - 1] >= table[i - 1][j]):
            mid.append({"type": "insert", "line": mid_b[j - 1]})
            j -= 1
        else:
            mid.append({"type": "delete", "line": mid_a[i - 1]})
            i -= 1
    mid.reverse()
    for k in range(start):
        ops.append({"type": "equal", "line": a[k]})
    ops.extend(mid)
    for k in range(end_a, n):
        ops.append({"type": "equal", "line": a[k]})
    return ops


def _build_hunks(ops, context):
    changed = [i for i, op in enumerate(ops) if op["type"] != "equal"]
    if not changed:
        return []
    ranges = []
    for idx in changed:
        start = max(0, idx - context)
        end = min(len(ops) - 1, idx + context)
        if ranges and start <= ranges[-1]["end"] + 1:
            ranges[-1]["end"] = max(ranges[-1]["end"], end)
        else:
            ranges.append({"start": start, "end": end})
    line_numbers = []
    old_line = 1
    new_line = 1
    for op in ops:
        line_numbers.append({"oldLine": old_line, "newLine": new_line})
        if op["type"] == "equal":
            old_line += 1
            new_line += 1
        elif op["type"] == "delete":
            old_line += 1
        else:
            new_line += 1
    line_numbers.append({"oldLine": old_line, "newLine": new_line})
    hunks = []
    for rng in ranges:
        sliced = ops[rng["start"] : rng["end"] + 1]
        old_count = sum(1 for item in sliced if item["type"] != "insert")
        new_count = sum(1 for item in sliced if item["type"] != "delete")
        hunks.append(
            {
                "oldStart": line_numbers[rng["start"]]["oldLine"],
                "newStart": line_numbers[rng["start"]]["newLine"],
                "oldCount": old_count,
                "newCount": new_count,
                "ops": sliced,
            }
        )
    return hunks

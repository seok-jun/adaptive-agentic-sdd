"""Normalize selected workflow observations and render a reproducible report."""
import argparse
import hashlib
import html
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

KEYS = {"id", "task", "source", "revision", "stage", "scope", "result"}
ALIAS = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]{0,79}")
COUNTERS = {"elapsed_ms", "total_tokens"}
RESULTS = {"passed", "failed", "unconfirmed"}

def unique_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate JSON field")
        obj[key] = value
    return obj


def collect(paths):
    events = {}
    for path in paths:
        raw = sys.stdin.buffer.read() if path == "-" else Path(path).read_bytes()
        rows = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_keys)
        if not isinstance(rows, list):
            raise ValueError("expected a JSON array")
        for number, row in enumerate(rows, 1):
            if not isinstance(row, dict) or not KEYS <= row.keys() <= KEYS | COUNTERS | {"findings"}:
                raise ValueError(f"row {number}: missing or unexpected field")
            for key in KEYS:
                if not isinstance(row[key], str) or not ALIAS.fullmatch(row[key]):
                    raise ValueError(f"row {number}: invalid {key} alias")
            if row["scope"] not in {"ordinary", "partial", "replay", "synthetic"}:
                raise ValueError(f"row {number}: unknown scope")
            if row["result"] not in RESULTS:
                raise ValueError(f"row {number}: unknown result")
            for key in COUNTERS & row.keys():
                if type(row[key]) is not int or row[key] < 0:
                    raise ValueError(f"row {number}: invalid {key}")
            if "findings" in row:
                findings = row["findings"]
                if not isinstance(findings, list):
                    raise ValueError(f"row {number}: findings must be an array")
                for finding in findings:
                    if (not isinstance(finding, dict)
                            or not {"problem"} <= finding.keys() <= {"problem", "origin", "basis"}
                            or ("origin" in finding) != ("basis" in finding)
                            or not all(isinstance(v, str) and ALIAS.fullmatch(v) for v in finding.values())):
                        raise ValueError(f"row {number}: invalid finding or missing origin basis")
            previous = events.setdefault(row["id"], row)
            if previous != row:
                raise ValueError(f"row {number}: conflicting attempt ID")
    return [events[key] for key in sorted(events)]


def snapshot(events):
    return json.dumps(events, indent=2, sort_keys=True) + "\n"


def metric(rows, key):
    values = [row[key] for row in rows if key in row]
    total = str(sum(values)) if values else "—"
    return f"{total} ({len(values)}/{len(rows)})"


def table(headers, rows, fmt):
    if fmt == "markdown":
        def line(cells):
            return "| " + " | ".join(map(str, cells)) + " |"
        return "\n".join([line(headers), line(["---"] * len(headers))] + [line(row) for row in rows])
    def cells(tag, values):
        return "<tr>" + "".join(f"<{tag}>{html.escape(str(value))}</{tag}>" for value in values) + "</tr>"
    return "<table><thead>" + cells("th", headers) + "</thead><tbody>" + "".join(cells("td", row) for row in rows) + "</tbody></table>"


def findings_panel(events, fmt, words):
    groups = {}
    for row in events:
        for item in row.get("findings", []):
            key = row["scope"], row["revision"], row["task"], item["problem"]
            stages, origins, sources = groups.setdefault(key, (set(), defaultdict(set), set()))
            stages.add(row["stage"])
            sources.add(row["source"])
            if "origin" in item:
                origins[item["origin"]].add(item["basis"])
    if not groups:
        return ""
    headers = [words[k] for k in ("kind", "rev", "task", "problem", "detected", "origin", "sources", "bases")]
    rows = []
    for key, (stages, origins, sources) in sorted(groups.items()):
        origin = ", ".join(sorted(origins)) or words["unknown"]
        if len(origins) > 1:
            origin = words["conflict"] + ": " + origin
        evidence = [f"{phase} ({', '.join(sorted(origins[phase]))})" for phase in sorted(origins)]
        rows.append([*key, ", ".join(sorted(stages)), origin, ", ".join(sorted(sources)), ", ".join(evidence) or "—"])
    title = words["problems"]
    body = table(headers, rows, fmt)
    return f"\n## {title}\n\n{body}\n" if fmt == "markdown" else f"<h2>{title}</h2><section>{body}</section>"


def report(events, fmt, words):
    digest = hashlib.sha256(snapshot(events).encode()).hexdigest()
    groups = defaultdict(list)
    for row in events:
        groups[row["scope"], row["revision"], row["stage"]].append(row)
    matrix = []
    for (kind, revision, phase), rows in sorted(groups.items()):
        counts = [sum(row["result"] == state for row in rows) for state in ("passed", "failed", "unconfirmed")]
        matrix.append([kind, revision, phase, len(rows), *counts, metric(rows, "elapsed_ms"), metric(rows, "total_tokens")])
    headers = [words[key] for key in ("kind", "rev", "stage", "attempts", "passed", "failed", "unknown")]
    headers.extend(f"{words[key]} ({words['coverage']})" for key in ("ms", "tokens"))
    summary = table(headers, matrix, fmt)
    refs = table([words[key] for key in ("attempt", "task", "source", "kind", "rev", "stage", "result")],
                 [[row[k] for k in ("id", "task", "source", "scope", "revision", "stage", "result")] for row in events], fmt)
    problems = findings_panel(events, fmt, words)
    scope = f"{words['attempts']}: {len(events)} · {words['tasks']}: {len({row['task'] for row in events})}"
    if fmt == "markdown":
        return f"# {words['title']}\n\n{scope}\n\n{words['digest_label']}: `{digest}`\n\n{words['note']}\n\n{summary}\n\n## {words['index']}\n\n{refs}\n{problems}"
    return f"""<!doctype html>
<html lang="{words['lang']}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{words['title']}</title><style>
body{{font:1rem/1.5 system-ui;color:#162e35;max-width:80rem;margin:2rem auto;padding:0 1rem}}
section{{overflow:auto}}table{{border-collapse:collapse;width:100%}}td,th{{text-align:left;padding:.55rem;border-bottom:1px solid #ccc}}
th{{background:#e4f1ed}}code{{overflow-wrap:anywhere}}</style><main>
<h1>{words['title']}</h1><p>{scope}</p><p>{words['digest_label']}: <code>{digest}</code></p><p>{words['note']}</p>
<section>{summary}</section><h2>{words['index']}</h2><section>{refs}</section>{problems}</main></html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("collect", "report"):
        sub = commands.add_parser(name)
        sub.add_argument("inputs", nargs="+" if name == "collect" else 1, help="UTF-8 JSON array, or - for stdin")
        sub.add_argument("--output", type=Path, help="new file (default: UTF-8 stdout)")
        if name == "report":
            sub.add_argument("--format", choices=("markdown", "html"), required=True)
    args = parser.parse_args()
    try:
        rows = collect(args.inputs)
        if args.command == "collect":
            output = snapshot(rows)
        else:
            words = json.loads(Path(__file__).with_name("labels.json").read_text(encoding="utf-8"))
            output = report(rows, args.format, words)
        if args.output:
            with args.output.open("xb") as stream:
                stream.write(output.encode("utf-8"))
        else:
            sys.stdout.buffer.write(output.encode("utf-8"))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()

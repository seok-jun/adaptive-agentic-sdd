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
COUNTERS = {"elapsed_ms", "total_tokens", "cost_microusd", "input_tokens", "output_tokens",
            "cache_read_tokens", "cache_write_tokens", "reasoning_tokens"}
OPTIONAL = {"retry_of", "case_id", "request_type", "support", "model", "change_ref", "rework_of", "retry_reason", "support_result"}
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
            if not isinstance(row, dict) or not KEYS <= row.keys() <= KEYS | COUNTERS | OPTIONAL | {"findings", "resolves"}:
                raise ValueError(f"row {number}: missing or unexpected field")
            for key in KEYS | (OPTIONAL & row.keys()):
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
                            or not {"problem"} <= finding.keys() <= {"problem", "origin", "basis", "pattern"}
                            or ("origin" in finding) != ("basis" in finding)
                            or not all(isinstance(v, str) and ALIAS.fullmatch(v) for v in finding.values())):
                        raise ValueError(f"row {number}: invalid finding or missing origin basis")
            if "support_result" in row and "support" not in row:
                raise ValueError(f"row {number}: support_result requires a selected support")
            if "retry_reason" in row and not ("retry_of" in row or "rework_of" in row):
                raise ValueError(f"row {number}: reason requires a retry or rework reference")
            if "resolves" in row:
                links = row["resolves"]
                if not isinstance(links, list) or any(
                    not isinstance(link, dict) or link.keys() != {"attempt", "problem"}
                    or not all(isinstance(v, str) and ALIAS.fullmatch(v) for v in link.values())
                    for link in links
                ):
                    raise ValueError(f"row {number}: invalid resolution reference")
            previous = events.setdefault(row["id"], row)
            if previous != row:
                raise ValueError(f"row {number}: conflicting attempt ID")
    for row in events.values():
        for link in row.get("resolves", []):
            target = events.get(link["attempt"])
            if target and (row["scope"] != target["scope"] or row["task"] != target["task"]
                           or link["problem"] not in {f["problem"] for f in target.get("findings", [])}):
                raise ValueError("resolution target does not match finding")
        for relation in ("retry_of", "rework_of"):
            target = events.get(row.get(relation))
            if target and (target["task"] != row["task"] or target["scope"] != row["scope"] or target is row):
                raise ValueError(f"invalid {relation} link")
    # A retry and a rework link both point backwards, including when combined.
    checked = set()
    for start in events:
        visiting = set()
        pending = [(start, False)]
        while pending:
            key, leaving = pending.pop()
            if key in checked:
                continue
            if leaving:
                visiting.remove(key)
                checked.add(key)
                continue
            if key in visiting:
                raise ValueError("cyclic predecessor link")
            visiting.add(key)
            pending.append((key, True))
            for link in ("retry_of", "rework_of"):
                parent = events[key].get(link)
                if parent in events:
                    pending.append((parent, False))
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
    template = Path(__file__).with_name("dashboard.html").read_text(encoding="utf-8")
    # Encode counters as decimal strings so JavaScript preserves integer precision.
    dashboard_rows = [dict(row, **{k: str(row[k]) for k in COUNTERS & row.keys()}) for row in events]
    payload = json.dumps({"events": dashboard_rows, "words": words}, ensure_ascii=False).replace("<", "\\u003c")
    values = {"LANG": words["lang"], "TITLE": html.escape(words["title"]),
              "DIGEST_LABEL": html.escape(words["digest_label"]), "DIGEST": digest,
              "STATIC": summary + refs + problems, "PAYLOAD": payload}
    return re.sub(r"@@([A-Z_]+)@@", lambda match: values[match[1]], template)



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

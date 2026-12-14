"""Command-line entry point."""
import argparse
import json
import os
from pathlib import Path

from .gate import check


def parser():
    cli = argparse.ArgumentParser(prog="before-you-file", allow_abbrev=False,
                                  description="Check a new GitHub bug draft without submitting it.")
    cli.add_argument("--repo", required=True, metavar="OWNER/NAME")
    cli.add_argument("--draft", required=True, type=Path, help="UTF-8 Markdown file")
    cli.add_argument("--tested-sha", required=True, help="full 40-hex commit ID")
    cli.add_argument("--title", help="override the draft title")
    cli.add_argument("--evidence", action="append", default=[], type=Path, help="local file (repeatable)")
    cli.add_argument("--path", action="append", default=[],
                     help="repository file (repeatable, replaces inferred paths, required if none inferred)")
    cli.add_argument("--symbol", action="append", default=[], help="case-sensitive symbol (repeatable)")
    cli.add_argument("--error-text", action="append", default=[], help="exact error substring (repeatable)")
    cli.add_argument("--json", action="store_true", help="print the receipt as JSON")
    return cli


def candidate_lines(candidate):
    state = "merged" if candidate["merged"] else candidate["state"]
    label = "Duplicate" if candidate["duplicate"] else "Candidate"
    yield f'{label} #{candidate["number"]} {candidate["url"]} [{state}] {candidate["title"]}'
    yield "  " + " | ".join(candidate["reasons"])


def human(r):
    u, d = r["upstream"], r["draft"]
    yield f'{r["verdict"]}  {r["repo"]}  {d["title"]}'
    for c in r["candidates"]:
        if c["duplicate"]:
            yield from candidate_lines(c)
    yield r["notice"]
    verified = "verified" if u["tested_exists"] else "unverified"
    yield f'Tested {u["tested_sha"]} ({verified})'
    if u["head_sha"]:
        relation = u["comparison"] or "comparison unavailable"
        yield f'HEAD   {u["head_sha"]} on {u["default_branch"]} ({relation} relative to tested)'
    else:
        yield "HEAD   unverified"
    if u["changed_claims"]:
        yield "Changed since test: " + ", ".join(u["changed_claims"])
    yield "Draft sections present: " + (", ".join(k for k, v in d["sections"].items() if v) or "none")
    for e in d["evidence"]:
        yield f'Evidence: {e["path"]} ({e["bytes"]} bytes)'
    for c in r["claims"]:
        where = " in " + ", ".join(c["matches"]) if c["kind"] != "path" and c["matches"] else ""
        yield f'{c["kind"]} {c["value"]}: {c["status"]}{where}'
    yield "Policy files: " + (", ".join(r["policy"]["files"]) or "none read")
    for q in r["policy"]["quotes"]:
        yield f'{q["status"]} {q["path"]}:{q["line"]}  {q["text"]}'
    for q in r["queries"]:
        yield f'Search {q["q"]}  total={q["total"]} complete={q["complete"]}'
    for c in r["candidates"]:
        if not c["duplicate"]:
            yield from candidate_lines(c)
    for key, label in (("needs_evidence", "Needed"), ("unchecked", "Unchecked"), ("sources", "GET")):
        for value in r[key]:
            yield f"{label}  {value}"


def main(argv=None, client=None):
    args = parser().parse_args(argv)
    report = check(args, client)
    if args.json:
        output = json.dumps(report, indent=2)
    else:
        output = "\n".join("".join(c if c.isprintable() else repr(c)[1:-1] for c in line)
                           for line in human(report))
    token = os.environ.get("GITHUB_TOKEN")
    print(output.replace(token, "[redacted]") if token else output)
    return report["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())

"""Command-line entry point."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import threading

from .draft import REPO
from .gate import check
from .plugins import apply_plugins


def command(value):
    try:
        argv = shlex.split(value)
    except ValueError:
        raise argparse.ArgumentTypeError("use balanced shell-style quotes") from None
    if not argv or not argv[0] or "\0" in value:
        raise argparse.ArgumentTypeError("supply an executable and optional arguments")
    return argv


def timeout(value):
    seconds = float(value)
    if not 0 < seconds <= threading.TIMEOUT_MAX:
        raise argparse.ArgumentTypeError("supply a finite positive timeout in seconds")
    return seconds


def parser():
    cli = argparse.ArgumentParser(prog="before-you-file", allow_abbrev=False,
                                  description="Check a GitHub bug draft. By default, only GitHub GETs, "
                                              "no LLM and no execution of draft or repository code.")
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
    local = cli.add_argument_group("Optional local reproduction", "Requires checkout, command and explicit "
                                   "consent. Only run trusted code. No sandbox or network isolation.")
    local.add_argument("--repro-checkout", metavar="DIR", help="local Git checkout root (never fetched)")
    local.add_argument("--repro-command", type=command, metavar="CMD",
                       help="quoted command, split with shlex, no shell. Nonzero means reproduced")
    local.add_argument("--allow-local-code-execution", action="store_true",
                       help="allow running CMD in temporary exports of tested and upstream HEAD")
    local.add_argument("--expect-failure", metavar="TEXT", help="require TEXT in combined failure output")
    local.add_argument("--repro-timeout", type=timeout, metavar="SECONDS", help="per run (default 30)")
    adapter = cli.add_argument_group("Optional Greenlight check", "Runs a third-party executable outside "
                                     "the GET-only guarantee. No automatic install or token forwarding.")
    adapter.add_argument("--greenlight-issue", metavar="URL",
                         help="existing https://github.com/OWNER/NAME/issues/N in --repo")
    adapter.add_argument("--greenlight-command", type=command, metavar="CMD",
                         help="command prefix before check URL (default greenlight on PATH, no shell)")
    adapter.add_argument("--greenlight-timeout", type=timeout, metavar="SECONDS", help="default 30")
    return cli


def validate_plugins(cli, args):
    if (args.allow_local_code_execution or args.repro_checkout is not None or args.repro_command
            or args.expect_failure is not None or args.repro_timeout is not None):
        if not (args.allow_local_code_execution and args.repro_checkout and args.repro_command):
            cli.error("reproduction requires --repro-checkout, --repro-command and --allow-local-code-execution")
        if args.expect_failure is not None and not args.expect_failure.strip():
            cli.error("--expect-failure must contain text")
        args.repro_checkout = Path(args.repro_checkout)
        args.repro_timeout = args.repro_timeout or 30
    if args.greenlight_issue is not None:
        match = re.fullmatch(rf"https://github\.com/({REPO.pattern})/issues/[1-9][0-9]*/?", args.greenlight_issue)
        if not match or match[1].casefold() != args.repo.casefold():
            cli.error("--greenlight-issue must be an HTTPS github.com issue URL for --repo")
        args.greenlight_issue = args.greenlight_issue.removesuffix("/")
        args.greenlight_command = args.greenlight_command or ["greenlight"]
        args.greenlight_timeout = args.greenlight_timeout or 30
    elif args.greenlight_command or args.greenlight_timeout:
        cli.error("Greenlight options require --greenlight-issue")


def plugin_lines(plugin):
    yield f'Plugin {plugin["name"]}  {plugin["status"]}  (timeout {plugin["timeout_seconds"]:g}s)'
    yield f'  {plugin["reason"]}'
    if "issue_url" in plugin:
        yield f'  {plugin["issue_url"]}'
    for run in plugin["runs"]:
        label = "check"
        if "revision" in run:
            label = f'{run["revision"]} {run["sha"]} {run["outcome"]}'
        yield f'  {label}  exit={run["exit_code"]}  timed_out={run["timed_out"]}'
        if run["output"]:
            note = " (truncated)" if run["truncated"] else ""
            yield f'    Output{note}  {run["output"]}'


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
    if "plugins" in r:
        yield f'Core verdict  {r["core_verdict"]}'
        for plugin in r["plugins"]:
            yield from plugin_lines(plugin)
    for key, label in (("needs_evidence", "Needed"), ("unchecked", "Unchecked"), ("sources", "GET")):
        for value in r[key]:
            yield f"{label}  {value}"


def main(argv=None, client=None):
    cli = parser()
    args = cli.parse_args(argv)
    validate_plugins(cli, args)
    report = check(args, client)
    apply_plugins(args, report)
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

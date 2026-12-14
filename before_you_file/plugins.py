"""Optional checks applied after the core has made its own decision."""
import re

from .commands import redact, run_command
from .gate import CODES
from .repro import reproduce

GREENLIGHT_STATUS = re.compile(r"\b(?:GO|RISKY|TAKEN|GATED|STALE)\b")


def parse_greenlight(output, url):
    """Accept a single clear verdict, never a word buried in prose."""
    text = re.sub(r"\x1b\[[0-9;]*m", "", output).strip()
    lines = text.splitlines()
    statuses = GREENLIGHT_STATUS.findall(text)
    if len(statuses) != 1 or any(re.match(r"(?i)\s*verdict\s*[:=]", line) for line in lines[1:]):
        return None
    status, = statuses
    first = lines[0].strip()
    target = url.removeprefix("https://github.com/").replace("/issues/", "#")
    if first in (status, f"[{status}]") or re.fullmatch(r"(?i:verdict):\s*" + status, first):
        return status
    if first.casefold() == f"[{status}] {target}".casefold():
        return status
    return None


def greenlight(args, skip):
    url = args.greenlight_issue
    receipt = dict(name="greenlight", issue_url=url, timeout_seconds=args.greenlight_timeout, runs=[])
    if skip:
        return dict(receipt, status="SKIPPED", reason=skip)
    run = run_command([*args.greenlight_command, "check", url], args.greenlight_timeout)
    receipt["runs"].append(run)
    if run["error"] or run["exit_code"]:
        reason = run["error"] or "Greenlight check exited unsuccessfully"
    elif run["truncated"]:
        reason = "Truncated Greenlight output cannot establish a unique verdict"
    else:
        status = parse_greenlight(run["output"], url)
        if status:
            return dict(receipt, status=status, reason=f"Greenlight returned {status} for the existing issue")
        reason = "No unambiguous Greenlight verdict for this issue"
    return dict(receipt, status="UNCLEAR", reason=reason)


def apply_plugins(args, report):
    core = report["verdict"]
    skip = None
    if not report["sources"]:
        skip = "Local preflight stopped the core before GitHub checks"
    elif core in ("GATED", "DUPLICATE"):
        skip = f"Decisive core verdict {core}"

    receipts = []
    decision = core
    if args.repro_command:
        local = reproduce(args, report["upstream"], skip)
        receipts.append(local)
        if decision == "GO" and local["status"] != "SUPPORTS_FILING":
            decision = local["status"]
    if args.greenlight_issue:
        external = greenlight(args, skip)
        receipts.append(external)
        if decision == "GO" and external["status"] != "GO":
            decision = "UNCLEAR"
    if receipts:
        # Parse the original output, then redact before attaching anything to the report.
        for plugin in receipts:
            for run in plugin["runs"]:
                run["output"] = redact(run["output"])
        report.update(core_verdict=core, plugins=receipts, verdict=decision, exit_code=CODES[decision])

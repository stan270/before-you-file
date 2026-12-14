"""Generate a deterministic Markdown table from 30 constructed CLI cases."""
from before_you_file.github import Unavailable
from .fixtures import (BASE, DRAFT, ERROR, FLAGS, NO_CLAIM, OLD, PATH, SOURCE, SYMBOL, TITLE,
                       changed, issue, pr, run)

PATH_FLAG = ["--path", PATH]
CODES = {"GO": 0, "DUPLICATE": 10, "STALE": 11, "NEEDS_EVIDENCE": 12, "GATED": 13, "UNCLEAR": 14}


def cases():
    yield "Clean", [
        ("Inferred path matches at HEAD", "GO", {}),
        ("All three explicit claims match", "GO", dict(text=NO_CLAIM, flags=FLAGS)),
        ("Older test, unrelated change", "GO", dict(sha=OLD, flags=PATH_FLAG,
            diff={"status": "ahead", "files": [changed("docs/help.md")]})),
        ("Only generic title word shared", "GO", dict(items=[issue("Error exporting")],
            flags=["--title", "Cobalt tumbler error", *PATH_FLAG])),
        ("PR changes unrelated file", "GO", dict(items=[pr(body=None)],
            changes=[changed("other.py")], flags=PATH_FLAG)),
    ]
    yield "Duplicate", [
        ("Open issue with path", "DUPLICATE", dict(items=[issue()], flags=PATH_FLAG)),
        ("Closed issue with symbol", "DUPLICATE", dict(items=[issue(body=SYMBOL, state="closed")], flags=FLAGS)),
        ("Issue with error text", "DUPLICATE", dict(items=[issue(body=ERROR)], flags=FLAGS)),
        ("Merged PR via changed file", "DUPLICATE", dict(items=[pr(body=None, state="closed")], flags=PATH_FLAG)),
        ("Identical distinctive title", "DUPLICATE", dict(items=[issue(TITLE, None)])),
    ]
    yield "Code", [
        ("Changed claimed file", "STALE", dict(flags=PATH_FLAG, sha=OLD,
            diff={"status": "ahead", "files": [changed()]})),
        ("Renamed claimed file", "STALE", dict(flags=PATH_FLAG, sha=OLD, files={},
            diff={"status": "ahead", "files": [{"status": "renamed", "filename": "new.py",
                                                "previous_filename": PATH}]})),
        ("Missing path", "NEEDS_EVIDENCE", dict(flags=PATH_FLAG, files={})),
        ("Missing symbol", "NEEDS_EVIDENCE", dict(flags=FLAGS, files={PATH: ERROR})),
        ("Missing exact text", "NEEDS_EVIDENCE", dict(flags=FLAGS, files={PATH: SYMBOL})),
    ]
    yield "Draft", [
        ("Complete draft at HEAD with no claims", "NEEDS_EVIDENCE", dict(text=NO_CLAIM)),
        ("Missing steps", "NEEDS_EVIDENCE", dict(text=DRAFT.replace("## Steps to reproduce", "## Notes"))),
        ("Missing expected", "NEEDS_EVIDENCE", dict(text=DRAFT.replace("## Expected behavior", "## Notes"))),
        ("Missing actual", "NEEDS_EVIDENCE", dict(text=DRAFT.replace("## Actual behavior", "## Notes"))),
        ("Missing environment", "NEEDS_EVIDENCE", dict(text=DRAFT.split("## Environment")[0])),
    ]
    yield "Policy", [
        ("Explicit issue ban", "GATED", dict(files={PATH: SOURCE, "CONTRIBUTING.md": "No AI-generated issues."})),
        ("Explicit agent ban", "GATED", dict(files={PATH: SOURCE, "AGENTS.md": "AI agents must not file issues."})),
        ("Explicit contribution ban", "GATED", dict(files={PATH: SOURCE,
            "README.md": "AI-generated contributions are prohibited."})),
        ("Conditional issue ban", "UNCLEAR", dict(files={PATH: SOURCE,
            "docs/CONTRIBUTING": "No AI-generated issues without review."})),
        ("Template disclosure rule", "UNCLEAR", dict(files={PATH: SOURCE,
            ".github/ISSUE_TEMPLATE/bug.yml": "Disclose AI use."})),
    ]
    yield "Coverage", [
        ("Rate limit", "UNCLEAR", dict(fail={"/search/issues": Unavailable("HTTP 429: rate limit")})),
        ("Search timed out", "UNCLEAR", dict(page={"incomplete_results": True})),
        ("Truncated results", "UNCLEAR", dict(page={"total_count": 20})),
        ("PR files unavailable", "UNCLEAR", dict(items=[pr(body=None)],
            fail={BASE + "/pulls/1/files": Unavailable("HTTP 502")})),
        ("Diverged history", "UNCLEAR", dict(sha=OLD, diff={"status": "diverged"})),
    ]


def rows():
    for group, examples in cases():
        for name, expected, inputs in examples:
            code, report = run(**inputs)
            yield group, name, expected, report["verdict"], code


def main():
    results = list(rows())
    print("# Constructed offline fixtures\n")
    print("These cases check specific decisions. They do not measure real-world accuracy.\n")
    print("| # | Group | Case | Expected | Actual | Exit |")
    print("|--:|---|---|---|---|--:|")
    for i, row in enumerate(results, 1):
        print("|", i, "|", " | ".join(map(str, row)), "|")
    passed = sum(e == a and CODES[e] == c for _, _, e, a, c in results)
    non_go = sum(e != "GO" for _, _, e, _, _ in results)
    false_go = sum(e != "GO" and a == "GO" for _, _, e, a, _ in results)
    print(f"\n{passed}/{len(results)} verdicts and exit codes matched. "
          f"{false_go} false GO among {non_go} expected non-GO cases.")
    return int(passed != 30 or len(results) != 30)


if __name__ == "__main__":
    raise SystemExit(main())

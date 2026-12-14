"""Assemble receipts and apply one conservative verdict."""
from urllib.parse import quote

from . import draft, duplicates, policy
from .github import GitHub, Missing, Repository, Unavailable, changed_names, file_text, require

CODES = {"GO": 0, "DUPLICATE": 10, "STALE": 11, "NEEDS_EVIDENCE": 12, "GATED": 13, "UNCLEAR": 14}
NOTICE = "GO means the bounded checks passed. It does not prove the bug is real."


def upstream(repo, report):
    info = report["upstream"]
    metadata = repo.get()
    require(metadata["full_name"].casefold() == report["repo"].casefold())
    if metadata.get("archived") or metadata.get("has_issues") is False:
        report["unchecked"].append("Repository archived or issues disabled")
    branch = metadata["default_branch"]
    require(isinstance(branch, str) and branch and branch not in {".", ".."})
    info["default_branch"] = branch
    head = repo.get("/branches/" + quote(branch, safe=""))["commit"]["sha"]
    require(draft.SHA.fullmatch(head))
    info["head_sha"] = head
    tested = info["tested_sha"]
    if tested == head:
        info.update(tested_exists=True, comparison="identical")
        return
    commit = repo.get(f"/git/commits/{tested}")
    require(commit["sha"] == tested, "Tested commit could not be verified")
    info["tested_exists"] = True
    diff = repo.get(f"/compare/{tested}...{head}", per_page=1)
    info["comparison"] = diff["status"]
    # GitHub describes the second commit relative to the first.
    if diff["status"] != "ahead":
        report["unchecked"].append("Tested commit is not a verified ancestor of HEAD")
        return
    paths = {c["value"] for c in report["claims"] if c["kind"] == "path"}
    info["changed_claims"] = sorted(paths & changed_names(diff["files"]))
    info["compared_files"] = len(diff["files"])
    if not paths:
        report["unchecked"].append("Different SHA and no claimed files to establish freshness")
    if len(diff["files"]) >= 300:
        report["unchecked"].append("Comparison may be truncated at 300 files")


def check_claims(repo, report):
    claims = report["claims"]
    literals = [c for c in claims if c["kind"] != "path"]
    texts = {}
    missing = unreadable = False
    for claim in claims:
        if claim["kind"] != "path":
            continue
        path = claim["value"]
        claim["status"] = "incomplete"
        try:
            item = repo.contents(path)
        except Missing:
            item = []
        if isinstance(item, list) or item["type"] == "dir":
            claim["status"] = "not_found"
            report["needs_evidence"].append(f"Claimed file not found at HEAD: {path}")
            missing = True
            continue
        require(item["type"] == "file" and item["path"] == path and not item.get("submodule_git_url"),
                f"Unsupported or mismatched file at HEAD: {path}")
        claim.update(status="matched", matches=[path])
        if literals:
            text = file_text(item)
            if text is None:
                report["unchecked"].append(f"Unreadable or incomplete file contents: {path}")
                unreadable = True
            else:
                texts[path] = text
    for claim in literals:
        kind, value = claim["kind"], claim["value"]
        hits = [path for path, text in texts.items() if duplicates.contains(kind, value, text)]
        if hits:
            claim.update(status="matched", matches=hits)
        elif missing or unreadable:
            claim["status"] = "incomplete" if texts or unreadable else "not_checked"
        else:
            claim["status"] = "not_found"
            report["needs_evidence"].append(f"Missing {kind} at HEAD: {value}")


def verdict(report):
    if any(q["status"] == "prohibited" for q in report["policy"]["quotes"]):
        return "GATED"
    if report["upstream"]["changed_claims"]:
        return "STALE"
    if report["unchecked"]:
        return "UNCLEAR"
    if report["needs_evidence"]:
        return "NEEDS_EVIDENCE"
    if any(c["duplicate"] for c in report["candidates"]):
        return "DUPLICATE"
    return "GO"


def check(args, client=None):
    needs = []
    parsed, claims = draft.preflight(args, needs)
    if len(duplicates.terms(parsed["title"])) < 2:
        needs.append("Use at least two informative title terms")
    report = {
        "repo": args.repo, "draft": parsed, "claims": claims, "needs_evidence": needs,
        "upstream": {"tested_sha": args.tested_sha.lower(), "tested_exists": None,
                     "default_branch": None, "head_sha": None, "comparison": None, "changed_claims": []},
        "policy": {"files": [], "quotes": []}, "queries": [], "candidates": [],
        "sources": [], "unchecked": [], "notice": NOTICE,
    }
    if needs:
        report["unchecked"].append("Local preflight failed. All GitHub checks skipped")
        decision = "NEEDS_EVIDENCE"
    elif len(claims) > 5:
        report["unchecked"].append("More than five claims. All GitHub checks skipped")
        decision = "UNCLEAR"
    else:
        repo = Repository(client if client is not None else GitHub(), report)
        stages = [upstream, check_claims, policy.inspect_policy, duplicates.search]
        for index, stage in enumerate(stages):
            try:
                stage(repo, report)
            except (Unavailable, OSError, KeyError, TypeError, AttributeError, ValueError) as exc:
                message = str(exc) if isinstance(exc, Unavailable) else f"API failure ({type(exc).__name__})"
                remaining = ", ".join(s.__name__ for s in stages[index:])
                report["unchecked"].append(f"{message}. Incomplete checks: {remaining}")
                break
        decision = verdict(report)
    report.update(verdict=decision, exit_code=CODES[decision])
    return report

"""Bounded policy discovery. Only complete, narrow prohibitions can gate."""
import re

from .github import file_text, require

AI = r"(?:ai(?: agents?)?|agents?|llms?|artificial intelligence|chatgpt|copilot)"
WORK = r"(?:issues?|bug reports?|contributions?)(?: (?:or|and) (?:issues?|contributions?|prs?|pull requests?))?"
VERB = r"(?:generated|written|authored|created|filed)"
GENERATED = rf"(?:{AI}[ -]{VERB} {WORK}|{WORK} {VERB} by (?:an? )?{AI})"
BAN = re.compile(
    rf"(?:no {GENERATED}(?: (?:are )?(?:allowed|accepted|permitted))?"
    rf"|{GENERATED} (?:is |are )?(?:strictly )?(?:prohibited|banned|forbidden|disallowed|(?:will )?not (?:be )?(?:allowed|accepted|permitted))"
    rf"|we (?:do not|don't) (?:accept|allow|permit) {GENERATED}"
    rf"|(?:please )?(?:do not|don't|never) (?:open|submit|create|file) {GENERATED}"
    rf"|(?:please )?(?:do not|don't|never) use {AI} to (?:open|submit|create|write|file) {WORK}"
    rf"|{AI} (?:must not|may not|cannot) (?:open|submit|create|write|file) {WORK})[.!]?", re.I)
MENTION = re.compile(rf"\b{AI}\b|\b(?:generative|automated|machine[ -]generated|bot[s]?)\b", re.I)
ISSUE = re.compile(r"\b(?:issues?|bugs?|reproduc\w*|contributions?)\b", re.I)
RESTRICT = re.compile(r"\b(?:no|must|only|never|require[ds]?|mandatory|prohibited|should|avoid|"
                      r"forbidden|instead|before|don't|not|disallowed|human|approval|template)\b", re.I)
FIELD = re.compile(r"^(?:name|title|labels?|id|options|placeholder|required|blank_issues_enabled)\s*:", re.I)
SUBMISSION = re.compile(r"\b(?:issues?|bug reports?|filing|submitting|submissions?)\b", re.I)
OBLIGATION = re.compile(
    r"\b(?:must|shall|mandatory|require[ds]?|only (?:if|when|with|after|accept|allow)|"
    r"(?:do not|don't|never|cannot|may not) (?:open|file|submit|create|include|use|accept|allow)|"
    r"(?:accepted|allowed|permitted) (?:unless|if|with|after)|not (?:be )?(?:accepted|allowed|permitted)|"
    r"(?<!not )(?:prohibited|forbidden|banned|disallowed)|without (?:a |an )?(?:repro\w*|review|approval))\b", re.I)
ISSUE_INSTRUCTION = re.compile(
    r"\b(?:(?:open|file|submit|create) (?:an? |new )?(?:issue|bug report) with|"
    r"(?:before|when) (?:opening|filing|submitting) (?:an? |new )?(?:issue|bug report)|"
    r"use (?:the |our )?(?:issue|bug report) template)\b|"
    r"^(?:please )?(?:include|attach|provide|list)\b.*\b(?:in|when reporting|with) .*?\b(?:issues?|bug reports?)\b", re.I)
AI_INSTRUCTION = re.compile(
    r"\b(?:disclos\w*|human (?:review|approval)|(?:reviewed|approved) by a human|"
    r"(?:declare|acknowledge|document) (?:any |your )?(?:use of )?ai)\b", re.I)
CONTRIBUTION = re.compile(r"\b(?:contributions?|contributors?|pull requests?|prs?|ai use|agent use)\b", re.I)


def requires_review(sentence, template):
    if ISSUE_INSTRUCTION.search(sentence):
        return True
    if template and re.search(r"\b(?:must|please) (?:include|provide|attach) (?:a |an )?(?:repro\w*|logs?)\b",
                              sentence, re.I):
        return True
    ai = MENTION.search(sentence)
    if ai and AI_INSTRUCTION.search(sentence):
        return True
    if SUBMISSION.search(sentence) or (ai and CONTRIBUTION.search(sentence)):
        return bool(OBLIGATION.search(sentence) or (ai and sentence.lower().startswith("no ")))
    return False


def classify(line, template=False):
    clean = " ".join(line.strip(" \t#*-_").replace("**", "").split())
    # Quote relevant form settings, but read prose in descriptions and Markdown blocks.
    if template and FIELD.match(clean):
        return "info"
    if template:
        clean = re.sub(r"^(?:value|description):\s*", "", clean, flags=re.I).strip("\"'")
    if BAN.fullmatch(clean):
        return "review" if line.startswith(("    ", "\t")) else "prohibited"
    if any(requires_review(s, template) for s in re.split(r"(?<=[.!?])\s+", clean)):
        return "review"
    if MENTION.search(clean) or ISSUE.search(clean) or (template and RESTRICT.search(clean)) or "blank_issues_enabled" in clean:
        return "info"
    return None


def discover(repo):
    """List known locations before reading any policy documents."""
    docs, fallback = [], []

    def listing(path):
        entries = repo.contents(path)
        require(isinstance(entries, list) and len(entries) < 1000,
                f"Missing or possibly truncated policy directory: {path or '/'}")
        for item in entries:
            name = item["name"]
            require(isinstance(name, str) and name not in ("", ".", "..") and "/" not in name)
            full = f"{path}/{name}" if path else name
            kind = item["type"]
            lower = name.lower()
            if full in (".github", "docs", ".github/ISSUE_TEMPLATE") and kind == "dir":
                listing(full)
            elif (path == ".github/ISSUE_TEMPLATE" or lower.startswith("contributing")
                  or lower in ("agents.md", "issue_template") or lower.startswith("issue_template.")):
                require(kind == "file", f"Unsupported policy entry: {full}")
                docs.append(full)
            elif full in (".github", "docs"):
                require(kind == "file", f"Unsupported policy entry: {full}")
            elif not path and (lower == "readme" or lower.startswith("readme.")) and kind == "file":
                fallback.append(full)

    listing("")
    if not any(p.split("/")[-1].lower().startswith("contributing") for p in docs):
        docs.extend(fallback)
    return sorted(docs)


def inspect_policy(repo, report):
    policy = report["policy"]
    paths = discover(repo)
    if len(paths) > 12:
        report["unchecked"].append("More than 12 policy files: " + ", ".join(paths[12:]))
    for path in paths[:12]:
        item = repo.contents(path)
        require(item["type"] == "file" and item["path"] == path)
        text = file_text(item)
        if text is None:
            report["unchecked"].append(f"Unreadable or partial policy: {path}")
            continue
        policy["files"].append(path)
        lines = text.splitlines()
        fence = None
        for number, line in enumerate(lines, 1):
            marker = re.match(r"^\s*(~{3,}|`{3,})", line)
            if marker:
                fence = None if fence and marker[1].startswith(fence) else marker[1]
            status = classify(line, "issue_template" in path.lower())
            if not status:
                continue
            if status == "prohibited":
                # A fenced example or a sentence continued on the next line needs a reader.
                continued = number < len(lines) and lines[number].strip() and not line.rstrip().endswith((".", "!"))
                if fence or continued:
                    status = "review"
            if len(policy["quotes"]) >= 60 or len(line) > 1000:
                report["unchecked"].append(f"Policy quote limit reached at {path}:{number}")
                break
            policy["quotes"].append({"path": path, "line": number, "text": line.strip(), "status": status})
            if status == "review":
                report["unchecked"].append(f"Human policy review needed: {path}:{number}")

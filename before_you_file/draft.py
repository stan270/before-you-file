"""Small, deterministic Markdown subset for local preflight."""
import re

from .duplicates import terms

SECTIONS = {
    "steps": {"steps", "reproduction", "repro", "steps to reproduce", "how to reproduce",
              "reproduction steps", "reproducer", "minimal reproduction", "to reproduce",
              "repro steps", "steps to repro", "steps to reproduce the issue",
              "steps to reproduce the bug", "steps to reproduce the behavior"},
    "expected": {"expected", "expected behavior", "expected result", "expected output"},
    "actual": {"actual", "actual behavior", "actual result", "actual output", "observed behavior"},
    "environment": {"environment", "version", "versions", "commit", "tested commit",
                    "system information", "version/environment", "version and environment",
                    "operating system", "os"},
}
TITLE_FIELD = re.compile(r" {0,3}(?:title:|\*\*title:\*\*|\*\*title\*\*:)\s*(.*)", re.I)
WRAPPER = re.compile(r"(?:(?:bug report|issue) draft|draft(?: (?:issue|bug report))?)"
                     r"(?:\s*(?:[:|—–-]|for\b).*)?", re.I)
EXPECTED = re.compile(r"(?:(?:I|we) expect(?:ed)?|expected(?: behaviou?r| result| output)?)\b\s*:?\s*", re.I)
SYSTEM = r"linux|windows|macos|android|ios|freebsd"
TESTED = re.compile(rf"Tested (?:with|on|against)\s+.*\b(?:{SYSTEM}|[a-f0-9]{{7,40}}|v?\d+\.\d+)\b", re.I)
EXTENSIONS = set("""
c cc cpp cs css go h hpp html java js jsx json kt lua md php py rb rs sh sql
swift toml ts tsx txt vue xml yaml yml zig
""".split())
PLACEHOLDER = re.compile(r"(?i)^(?:todo|tbd|n/?a|none|unknown|fill (?:this )?in|placeholder|\.\.\.)[.!]?$")
SHA = re.compile(r"[0-9a-f]{40}")
REPO = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9-]*/[a-zA-Z0-9_.-]+")


def valid_path(path):
    return (all(part not in {"", ".", ".."} for part in path.split("/"))
            and "\\" not in path and path.isprintable())


def inferred_paths(line):
    for value in re.findall(r"(?<!`)`([^`\n]+)`(?!`)", line):
        if (re.fullmatch(r"[\w./-]+\.[A-Za-z]+", value) and valid_path(value)
                and value.rsplit(".", 1)[1].lower() in EXTENSIONS):
            yield value


def section(label):
    key = " ".join(label.lower().split()).rstrip(":?").replace("behaviour", "behavior")
    key = re.sub(r"\s*/\s*", "/", key)
    if key == "title":
        return "title"
    if key.replace(",", "") in {"what happened", "what happened and what you expected"}:
        return "joint"
    if key == "the output, and the command or tool that produced it":
        return "commands"
    if re.fullmatch(r"(?:operating system and )?[\w.+-]+ version", key):
        return "environment"
    return next((k for k, names in SECTIONS.items() if key in names), None)


def content(line):
    value = re.sub(r"^\s*(?:[-*+]|\d+[.)])(?:\s+|$)", "", line).strip(" *_`\t")
    return value if re.search(r"\w", value) and not PLACEHOLDER.fullmatch(value) else ""


def joint_evidence(line, sections):
    # The prompt itself and words in a log cannot establish an expectation.
    for part in re.split(r"(?<=[.!?])\s+|,\s+but\s+", line, flags=re.I):
        expected = EXPECTED.match(part)
        if expected:
            part = part[expected.end():]
        else:
            part = re.sub(r"^(?:actual|observed)(?: result| behavior| output)?\s*:", "", part, flags=re.I)
        value = content(part)
        if value:
            sections["expected" if expected else "actual"].append(value)


def parse(text, title=None):
    """Ignore fenced headings/paths. Keep fenced content as possible evidence."""
    titles, fields, paths = [], [], []
    sections = {key: [] for key in SECTIONS}
    active = fence = None
    shell = False
    for line in re.sub(r"<!--.*?(?:-->|\Z)", "", text, flags=re.S).splitlines():
        if fence:
            if re.fullmatch(r" {0,3}" + fence[0] + "{" + str(len(fence)) + r",}\s*", line):
                fence = None
                continue
        else:
            marker = re.match(r" {0,3}(`{3,}|~{3,})", line)
            if marker:
                fence = marker[1]
                shell = line[marker.end():].strip().lower() in {"sh", "bash", "shell", "zsh"}
                continue
            paths.extend(inferred_paths(line))
            field = TITLE_FIELD.fullmatch(line)
            if field:
                fields.append(field[1].strip())
                active = None if fields[-1] else "title"
                continue
            heading = re.match(r"^ {0,3}(#{1,6})(?:\s+(.*)|$)", line)
            bold = re.fullmatch(r" {0,3}\*\*(.+?)\*\*:?\s*", line)
            if heading or bold:
                label = re.sub(r"\s+#+\s*$", "", heading[2] or "").strip() if heading else bold[1]
                if heading and len(heading[1]) == 1:
                    titles.append(label)
                    active = None
                else:
                    active = section(label)
                    if active == "title":
                        fields.append("")
                continue
            if active == "title" and line.strip():
                fields[-1] = line.strip()
                active = None
                continue
            if TESTED.match(line):
                sections["environment"].append(line)
                continue
        value = content(line)
        if not value:
            continue
        if active == "joint" and not fence:
            joint_evidence(value, sections)
        elif active == "commands" and fence and shell and not value.startswith("#"):
            sections["steps"].append(value)
        elif active in sections:
            sections[active].append(value)

    chosen = titles[0] if titles else ""
    if WRAPPER.fullmatch(chosen) or len(terms(chosen)) < 2:
        chosen = fields[0] if len(fields) == 1 else ""
    if title is not None:
        chosen = title.strip()
    present = {key: bool(lines) for key, lines in sections.items()}
    present["environment"] = any(
        re.search(rf"\d|\b(?:[a-f]{{7,40}}|{SYSTEM})\b", line, re.I)
        for line in sections["environment"])
    return {"title": chosen, "h1_count": len(titles), "title_fields": len(fields), "sections": present,
            "inferred_paths": list(dict.fromkeys(paths))}


def preflight(args, needs):
    try:
        if not args.draft.is_file():
            raise OSError
        text = args.draft.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        needs.append("Supply a readable UTF-8 draft file")
        text = ""
    draft = parse(text, args.title)
    if not REPO.fullmatch(args.repo) or args.repo.split("/")[-1] in {".", ".."}:
        needs.append("Supply owner/name")
    if not SHA.fullmatch(args.tested_sha.lower()):
        needs.append("Supply a full 40-hex tested commit SHA")
    if (draft["h1_count"] > 1 or draft["title_fields"] > 1
            or not draft["title"] or not draft["title"].isprintable()):
        needs.append("Supply one clear title (at most one H1 and one title field)")
    if len(terms(draft["title"])) < 2:
        needs.append("Use at least two informative title terms")
    for key, present in draft["sections"].items():
        if not present:
            needs.append(f"Missing or empty section: {key}")

    draft["evidence"] = []
    for path in args.evidence:
        try:
            size = path.stat().st_size if path.is_file() else 0
        except OSError:
            size = 0
        draft["evidence"].append({"path": str(path), "bytes": size})
        if not size:
            needs.append(f"Evidence missing, empty or inaccessible: {path}")

    draft["path_source"] = "explicit" if args.path else "inline"
    paths = args.path or draft["inferred_paths"]
    if not paths:
        needs.append("Supply at least one repository file path with --path or in backticks, e.g. `src/file.py`")
    elif any(not valid_path(p) for p in paths):
        needs.append("Use repository-relative file paths without dot segments")
    claims = []
    for kind, values in (("path", paths), ("symbol", args.symbol), ("error", args.error_text)):
        for value in dict.fromkeys(values):
            if not value.strip() or not value.isprintable():
                needs.append(f"Supply nonempty, single-line {kind} claims")
            claims.append({"kind": kind, "value": value, "status": "not_checked", "matches": []})
    return draft, claims

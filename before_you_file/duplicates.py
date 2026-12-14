"""Bounded issue and PR searches with explainable, deterministic matches."""
import re

from .github import changed_names, require

COMMON = set("""
the and for with without when while after before from into this that are not does
cannot can using fails failed failure error issue bug crash crashes crashing fix
broken wrong unexpected problem report request support regression test tests
""".split())
GENERIC = {"main", "index", "readme", "utils", "setup", "test", "config", "common",
           "init", "open", "close", "parse", "print", "start", "error", "run"}
CONTEXT = set("""
all any code file function level line log method module number one out report
show some three two use value view
""".split())


def terms(text):
    return {word for word in re.findall(r"\w{3,}", text.casefold())
            if word not in COMMON and not word.isdecimal()}


def symptom_terms(text):
    """Fold simple plurals for overlap only. Keep search and exact titles literal."""
    words = set()
    for word in terms(text):
        if word.endswith(("ches", "shes", "sses", "xes", "zes")):
            word = word[:-2]
        elif len(word) > 3 and not word.endswith(("ss", "us", "is")):
            word = word.removesuffix("s")
        words.add(word)
    return words - CONTEXT


def queries(report):
    words = sorted(terms(report["draft"]["title"]), key=lambda w: (-len(w), w))
    prefix = f'repo:{report["repo"]} in:title,body '
    phrases = [words[:2]]
    for claim in report["claims"]:
        # Keep user input inside phrase quotes. Split embedded quotes/backslashes.
        phrases.append([p.strip() for p in re.split(r'["\\]+', claim["value"]) if p.strip()])
    for phrase in phrases:
        query = prefix + " ".join(f'"{part}"' for part in phrase)
        if not phrase or len(query) > 256:
            report["unchecked"].append("Empty or overlong search phrase: " + " ".join(phrase))
        else:
            yield query


def contains(kind, value, text):
    if kind == "error":
        return value in text
    if kind == "path":
        return bool(re.search(rf"(?<![\w/.-]){re.escape(value)}(?![\w/-]|\.\w)", text))
    return bool(re.search(rf"(?<!\w){re.escape(value)}(?!\w)", text))


def distinctive(kind, value):
    if kind == "error":
        return len(value.strip()) >= 8 and bool(terms(value))
    if kind == "path" and "/" in value:
        return True
    stem = value.split(".")[0].strip("_").casefold() if kind == "path" else value.casefold()
    return len(stem) >= 4 and stem not in GENERIC


def score(candidate, body, report, *, complete=True):
    title = report["draft"]["title"]
    text = candidate["title"] + "\n" + body
    same = title.strip().casefold() == candidate["title"].strip().casefold() and len(terms(title)) >= 3
    reasons = []
    if same:
        reasons.append("Same title with at least three informative terms")
    locations = set()
    shared_location = False
    errors = []
    for claim in report["claims"]:
        kind, value = claim["kind"], claim["value"]
        if kind != "error":
            locations.update(symptom_terms(value))
        changed = kind == "path" and value in candidate["changed_files"]
        if not changed and not contains(kind, value, text):
            continue
        strong = distinctive(kind, value)
        if strong and kind == "error":
            errors.append(symptom_terms(value))
        elif strong:
            shared_location = True
        source = "PR changed file" if changed else kind
        reasons.append(f"Shared {source}: {value}" + ("" if strong else " (weak)"))

    draft_words = symptom_terms(title) - locations
    candidate_words = symptom_terms(candidate["title"]) - locations
    titles = draft_words & candidate_words
    overlap = titles | (draft_words & symptom_terms(body))
    shorter = min(len(draft_words), len(candidate_words))
    reasons.append(f"Symptom terms in both titles ({len(titles)} of {shorter} in shorter title): "
                   + (", ".join(sorted(titles)) or "none"))
    reasons.append(f"Draft terms in title or body ({len(overlap)} of {len(draft_words)}): "
                   + (", ".join(sorted(overlap)) or "none"))
    # Without location evidence, demand complete coverage of a detailed symptom.
    full_match = len(draft_words) >= 6 and overlap == draft_words
    location_match = shared_location and (
        3 * len(titles) >= 2 * shorter or 4 * len(overlap) >= 3 * len(draft_words))
    symptom_match = len(titles) >= 2 and (full_match or location_match)
    error_match = len(overlap) >= 2 and any(overlap - words for words in errors)
    duplicate = same or symptom_match or error_match
    if not duplicate:
        reasons.append("Insufficient matching evidence" if complete else "Inspection incomplete")
    candidate.update(reasons=reasons, shared_terms=sorted(overlap),
                     duplicate=duplicate if complete or duplicate else None)


def inspect_candidate(report, item):
    number = item["number"]
    pr = "pull_request" in item
    require(not pr or isinstance(item["pull_request"], dict))
    require(isinstance(item["title"], str) and item["title"].strip()
            and item["state"] in ("open", "closed")
            and (item["body"] is None or isinstance(item["body"], str)))
    link = "pull" if pr else "issues"
    result = {"number": number, "kind": "pr" if pr else "issue", "state": item["state"],
              "title": item["title"], "url": f'https://github.com/{report["repo"]}/{link}/{number}',
              "merged": None, "changed_files": [], "duplicate": None, "reasons": ["Inspection incomplete"]}
    report["candidates"].append(result)
    score(result, item["body"] or "", report, complete=not pr)
    return result


def inspect_pr(repo, report, result, body):
    number = result["number"]
    route = f"/pulls/{number}"
    detail = repo.get(route)
    require(type(detail["merged"]) is bool and type(detail["changed_files"]) is int)
    result["merged"] = detail["merged"]
    files = repo.get(route + "/files", per_page=100)
    result["changed_files"] = sorted(changed_names(files))
    complete = len(files) == detail["changed_files"] and len(files) <= 100
    if not complete:
        report["unchecked"].append(f"Incomplete changed files for PR #{number}")
    score(result, body, report, complete=complete)


def search(repo, report):
    seen = set()
    for query in dict.fromkeys(queries(report)):
        receipt = {"q": query, "total": None, "numbers": [], "complete": False}
        report["queries"].append(receipt)
        page = repo.get("/search/issues", q=query, per_page=10)
        total, items = page["total_count"], page["items"]
        require(type(total) is int and total >= 0 and isinstance(items, list))
        numbers = [item["number"] for item in items]
        require(all(type(n) is int and n > 0 for n in numbers))
        complete = (page["incomplete_results"] is False
                    and len(set(numbers)) == len(items) == total <= 10)
        receipt.update(total=total, numbers=numbers, complete=complete)
        if not complete:
            report["unchecked"].append(f"Incomplete or truncated search: {query}")
        # Score the whole page first so a failed PR lookup cannot bury a known match.
        pulls = []
        for item in items[:10]:
            number = item["number"]
            if number in seen:
                continue
            if len(seen) >= 12:
                report["unchecked"].append("More than 12 candidates. Remaining inspections skipped")
                break
            seen.add(number)
            result = inspect_candidate(report, item)
            if result["kind"] == "pr":
                pulls.append((result, item["body"] or ""))
        for result, body in pulls:
            inspect_pr(repo, report, result, body)

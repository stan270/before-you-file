# Before You File

Check a **new GitHub bug issue** before a human or agent submits it. The CLI compares the tested commit with the current default branch, checks code claims, quotes repository rules and looks for related issues and pull requests. It returns a verdict and receipts. It never files anything.

**GO only means the bounded checks passed. It does not prove the bug is real.** The reporter still needs to reproduce the behavior, read the receipts and decide whether to file.

## One minute from a checkout

Use Python 3.10 or newer. The CLI uses only the standard library and runs without installation.

```sh
python3 -m before_you_file --help
python3 -m before_you_file --repo owner/project --draft examples/draft.md --tested-sha 0123456
python3 -m tests.replay
```

The short SHA deliberately returns `NEEDS_EVIDENCE` (exit 12) before any network request. The replay exercises all verdicts with offline responses. [See the 30 constructed cases](tests/replay.md). They measure agreement with the fixture expectations only.

For a real check, use your own repository, draft and full tested commit SHA. **Claim at least one repository file** with `--path` or an inline path as in [the example](examples/draft.md). Symbols, error text and local evidence files are optional.

```sh
python3 -m before_you_file \
  --repo owner/project --draft draft.md \
  --tested-sha 0123456789abcdef0123456789abcdef01234567 \
  --path src/palette.py --symbol write_swatches \
  --error-text 'CSV row capacity exceeded' --evidence output.log --json
```

Omit `--json` for a human-readable receipt. A complete local input starts read-only requests to GitHub. Set `GITHUB_TOKEN` in the environment if needed for rate limits or repository access. Use a token with read access only.

## Draft and evidence

Use [the example](examples/draft.md) as a starting point. Supply a UTF-8 Markdown file with one `# Title` and four populated sections. Headings use English ATX syntax (hashes followed by a space). The body runs to the next heading.

| Section | Local check |
|---|---|
| `## Steps to reproduce` | A non-placeholder line of prose, list content or fenced example. `Reproduction` and `Steps` also work. |
| `## Expected behavior` | A non-placeholder line describing the intended result. |
| `## Actual behavior` | A non-placeholder line describing the observation. |
| `## Environment` | Include a version, commit or system detail. The check looks for a digit, 7–40 hex letters or a recognized OS name. `Version` and `Commit` also work. |

HTML comments, empty list markers and common placeholders such as `TODO` and `TBD` do not count. Fenced headings and paths are ignored. `--title` supplies or replaces the title. Multiple H1s fail even with an override. A title needs two distinct informative words. [The parser](before_you_file/draft.py) defines accepted labels and file extensions.

Without an explicit or inferred file path, the CLI returns `NEEDS_EVIDENCE` (exit 12) before any network request. This applies even with a complete draft, the current HEAD SHA and a nonempty evidence file.

- `--evidence FILE` checks that a regular local file exists and has a positive byte count. Only the path and size enter the receipt. Contents and relevance are unverified.
- `--path PATH` names an exact, repository-relative file. Providing any explicit path replaces **all** inferred paths. Otherwise the parser accepts single-backtick spans such as `` `src/palette.py` `` with a known extension and only word characters, dots, slashes and hyphens. It ignores absolute paths, dot segments, line numbers, URLs, commands, spaces and unrecognized extensions. Use explicit paths for unusual names.
- `--symbol NAME` checks a case-sensitive literal bounded by non-word characters or file ends. `--error-text TEXT` checks a case-sensitive literal substring. Each must occur in at least one selected file. Text in comments and strings counts. There is no parsing of definitions, data flow or runtime behavior.

Repeat these four flags as needed. More than five distinct code claims in total returns `UNCLEAR` before contacting GitHub. The SHA must be 40 hexadecimal characters. No attempt is made to tie a log or draft to the supplied commit.

## Decisions and receipts

| Verdict | Exit | What to do |
|---|---:|---|
| `GO` | 0 | Review the receipts and independently verify the bug. |
| `DUPLICATE` | 10 | Inspect the linked issue or PR and its matching evidence. |
| `STALE` | 11 | A claimed path changed between the older test and HEAD. Retest. |
| `NEEDS_EVIDENCE` | 12 | Complete the draft or correct a missing file, symbol or error claim. |
| `GATED` | 13 | Read the quoted explicit prohibition on AI or agent submissions before proceeding. |
| `UNCLEAR` | 14 | Resolve a coverage gap, verify freshness or get human policy review. |

Invalid CLI syntax exits 2. Local preflight failures return `NEEDS_EVIDENCE` and skip remote checks. After preflight, the first applicable verdict wins in this order.

`GATED` → `STALE` → `UNCLEAR` → `NEEDS_EVIDENCE` → `DUPLICATE` → `GO`

A confirmed prohibition or changed path can still be reported when a later check fails. Read `unchecked` even on a decisive verdict. JSON includes `repo`, `draft`, `upstream`, `claims`, `policy`, `queries`, `candidates`, `sources`, `needs_evidence`, `unchecked`, `verdict`, `exit_code` and `notice`. Sources are REST routes relative to `https://api.github.com`. Claims distinguish `matched`, `not_found` after a negative lookup, `not_checked` when skipped and `incomplete` for partial coverage.

## What gets checked

**Upstream.** The default branch lookup establishes HEAD. All content reads use that SHA. A different tested commit must resolve and [the comparison](https://docs.github.com/en/rest/commits/commits#compare-two-commits) must show HEAD ahead of it. The net diff includes previous names for renames. Diverged history or a potentially capped list of 300 files prevents GO. Unchanged paths do not rule out changes in dependencies or reverted edits. A pinned file 404 counts as missing. A missing commit or inaccessible policy listing leaves coverage uncertain. Literal checks require complete UTF-8 file contents.

**Rules.** The scanner lists the root, `.github` and `docs` for `CONTRIBUTING*`, `AGENTS.md` and issue templates. It checks files in `.github/ISSUE_TEMPLATE` and falls back to root README files when no contributing guide is present. It reads up to 12 documents and records up to 60 matching lines of at most 1,000 characters with path and line number. A [directory listing](https://docs.github.com/en/rest/repos/contents#get-repository-content) of 1,000 entries, an exceeded limit or an unreadable selected document prevents GO.

Only narrow English prohibitions such as “Do not file AI-generated issues” can gate. Other detected AI or agent mentions, conditional rules, required template fields and restrictive issue language need review. Informational lines are quoted too. These line patterns can miss context, other languages, inherited organization policies and rules elsewhere. Read the repository's full guidelines.

**Duplicates.** Each [issue search](https://docs.github.com/en/rest/search/search#search-issues-and-pull-requests) uses `repo:owner/project in:title,body` with no state or type filter. One query quotes the two longest informative title words, breaking ties alphabetically. Words have at least three characters, excluding numbers and a [fixed list of common words](before_you_file/duplicates.py). Each selected path, symbol and error adds a quoted query. Embedded quotes and backslashes split phrases. The receipt shows every attempted query.

A candidate qualifies by either rule.

1. The case-insensitive titles match exactly after trimming and have at least three informative terms.
2. At least two informative draft title words occur in the candidate title or body, and a distinctive claim matches. At least one shared word must be outside that claim. A PR can supply the path through its [changed files](https://docs.github.com/en/rest/pulls/pulls#list-pull-requests-files), including old names. Closed and merged candidates count.

A path with a directory qualifies as distinctive. Root file stems and symbols need at least four characters and must pass the generic-name filter. An error needs eight characters and an informative term. Scores are deterministic rules, with shared terms and reasons in the receipt. Search can miss paraphrases, unindexed reports and PRs discoverable only through their diff. Comments are outside scope.

The limits are six queries of up to 256 characters, ten results per query, twelve unique candidates and 100 files per PR. PR metadata supplies merge status and the expected file count. Incomplete results, excess counts, failed inspections, rate limits and network errors block GO. The client uses GET only, a 10-second socket timeout and a 4 MB response cap. It follows no redirects and performs no retries.

## Safety and development

Selected title words and claim strings **go to GitHub in search queries**. Redact secrets first. Draft bodies and local evidence files are never uploaded. The optional token is used for authorization and never logged or saved. Receipts may contain private paths, error strings and repository quotes. Handle them accordingly.

The tool never runs draft commands or repository code. It uses no LLM, AI-text detection, reporter scoring or maintainer automation. All output is local.

```sh
python3 -m unittest discover -v
python3 -m tests.replay
```

The tests inject an in-memory REST client and mock the HTTP transport. The replay prints expected and actual verdicts, exit codes and the number of false GO results among expected non-GO cases. [MIT licensed](LICENSE).

# Before You File

Check a **new GitHub bug issue** before a human or agent submits it. The CLI compares the tested commit with the current default branch, checks code claims, quotes repository rules and looks for related issues and pull requests. It returns a verdict and receipts without filing an issue.

**By default, Before You File uses only the Python standard library, makes only GitHub GET requests, uses no LLM and never executes draft or repository code.** Version 0.3.0 adds two [optional plugins](#optional-plugins) to the same CLI. Local reproduction requires explicit permission to run trusted code. Greenlight runs a separate, third-party executable.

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

Use [the example](examples/draft.md) as a starting point. Supply one UTF-8 Markdown draft with a title and four kinds of evidence.

The CLI uses `--title` first, then a usable Markdown H1. If the H1 is missing, too short or a wrapper such as `# Issue draft — owner/project`, use `Title: …`, `**Title:** …` or a `## Title` heading followed by the title on its own line. A title needs two distinct informative words. Multiple H1s or repeated title fields fail even with an override. Split combined drafts before checking them.

Use English Markdown headings (`##` through `######`) or standalone bold prompts such as `**Expected**`. Labels ignore case, trailing colons and question marks, and accept both spellings of “behavior”.

| Section | Local check |
|---|---|
| `## Steps to reproduce` | A line of prose, a list item or a fenced example. Alternatives include `Minimal reproduction`, `Reproduction steps`, `Steps to repro`, `How to reproduce`, `Steps to reproduce the issue` and `Steps`. |
| `## Expected behavior` | Describe the intended result. `Expected`, `Expected result` and `Expected output` also work. |
| `## Actual behavior` | Describe the observation. `Actual`, `Actual result`, `Actual output` and `Observed behavior` also work. |
| `## Environment` | Include a digit, 7–40 hex letters or a recognized OS name. Alternatives include `Version / environment`, `Version`, `Commit`, `OS` and a single product name followed by `version`. |

For `What happened?` or `What happened, and what you expected`, include an observation and a separate explicit expectation in the body. For example, “Only two rows appeared. I expected three.” The parser recognizes sentences starting with `I expect`, `I expected`, `We expected` or `Expected:`. The question alone supplies no evidence. Fenced logs cannot fill the joint prompt.

A line starting with `Tested with`, `Tested on` or `Tested against` can supply the environment if it names a dotted version, a 7–40 character hexadecimal commit or a recognized OS. Under `The output, and the command or tool that produced it`, a fenced shell example tagged `sh`, `bash`, `shell` or `zsh` with a non-comment line can supply steps.

HTML comments, empty list markers and common placeholders such as `TODO` and `TBD` do not count. Fenced headings, titles and paths are ignored. [The parser](before_you_file/draft.py) defines accepted labels and file extensions.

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
| `STALE` | 11 | A claimed path changed or the optional reproduction stopped failing at HEAD. Retest. |
| `NEEDS_EVIDENCE` | 12 | Complete the draft, correct a missing claim or check the reproduction at the tested commit. |
| `GATED` | 13 | Read the quoted explicit prohibition on AI or agent submissions before proceeding. |
| `UNCLEAR` | 14 | Resolve a coverage gap, verify freshness or get human policy review. |

Invalid CLI syntax exits 2. Local preflight failures return `NEEDS_EVIDENCE` and skip remote checks. After preflight, the first applicable core verdict wins in this order.

`GATED` → `DUPLICATE` → `STALE` → `UNCLEAR` → `NEEDS_EVIDENCE` → `GO`

A strong match takes priority over a stale or divergent test and incomplete checks. Human receipts show each duplicate's number, URL and reasons directly under the verdict, even for `GATED`. Read `unchecked`, `needs_evidence` and changed paths even on a decisive verdict. JSON includes `repo`, `draft`, `upstream`, `claims`, `policy`, `queries`, `candidates`, `sources`, `needs_evidence`, `unchecked`, `verdict`, `exit_code` and `notice`. Sources are REST routes relative to `https://api.github.com`. Claims distinguish `matched`, `not_found` after a negative lookup, `not_checked` when skipped and `incomplete` for partial coverage.

## What gets checked

**Upstream.** The default branch lookup establishes HEAD. All content reads use that SHA. A different tested commit must resolve and [the comparison](https://docs.github.com/en/rest/commits/commits#compare-two-commits) must show HEAD ahead of it. The net diff includes previous names for renames. Diverged history or a potentially capped list of 300 files prevents GO. Unchanged paths do not rule out changes in dependencies or reverted edits. A pinned file 404 counts as missing. A missing commit or inaccessible policy listing leaves coverage uncertain. Literal checks require complete UTF-8 file contents.

**Rules.** The scanner lists the root, `.github` and `docs` for `CONTRIBUTING*`, `AGENTS.md` and issue templates. It checks files in `.github/ISSUE_TEMPLATE` and falls back to root README files when no contributing guide is present. It reads up to 12 documents and records up to 60 matching lines of at most 1,000 characters with path and line number. A [directory listing](https://docs.github.com/en/rest/repos/contents#get-repository-content) of 1,000 entries, an exceeded limit or an unreadable selected document prevents GO.

Only explicit English prohibitions such as “Do not file AI-generated issues” can gate. Conditional rules on AI contributions, disclosure or approval, and submission instructions such as “Issues must include a log” need human review. Fenced or continued prohibitions also need review. Template settings (including required fields and disabled blank issues), agent and version labels, and product descriptions are informational quotes. The scanner reads instructions in template prose too. These line patterns can miss context, other languages, inherited organization policies and rules elsewhere. Read the repository's full guidelines.

**Duplicates.** Each [issue search](https://docs.github.com/en/rest/search/search#search-issues-and-pull-requests) uses `repo:owner/project in:title,body` with no state or type filter. One query quotes the two longest informative title words, breaking ties alphabetically. Words have at least three characters, excluding numbers and a [fixed list of common words](before_you_file/duplicates.py). Each selected path, symbol and error adds a quoted query. Embedded quotes and backslashes split phrases. The receipt shows every attempted query.

A candidate qualifies under any of three rules. Counts use distinct words.

1. **Exact title.** The trimmed, case-insensitive titles match and contain at least three informative words.
2. **Shared symptoms.** At least two symptom terms occur in both titles. With a distinctive shared path or symbol, those terms must cover at least two thirds of the shorter title, or the candidate title and body together must cover at least 75% of the draft title. Without location evidence, the draft title must have at least six symptom terms and all must occur in the candidate title or body.
3. **Exact error.** A distinctive error string matches literally and at least two draft symptom terms occur in the candidate title or body. At least one of those terms must be outside the error string.

For the last two rules, the CLI folds simple plurals and excludes words from claimed paths and symbols and [generic context words](before_you_file/duplicates.py) such as “line”, “log”, “level”, “two” and “view”. Coverage uses the remaining terms. A shared function alone can appear in the reasons without establishing a duplicate.

A path with a directory qualifies as distinctive. Root file stems and symbols need at least four characters and must pass the generic-name filter. An error needs eight characters and an informative term. A PR can supply a path through its [changed files](https://docs.github.com/en/rest/pulls/pulls#list-pull-requests-files), including old names. Closed and merged candidates count. The receipt shows overlap counts and matching claims. Search can miss paraphrases, unindexed reports and PRs discoverable only through their diff. Comments are outside scope.

The limits are six queries of up to 256 characters, ten results per query, twelve unique candidates and 100 files per PR. PR metadata supplies merge status and the expected file count. Incomplete results, excess counts, failed inspections, rate limits and network errors block GO. The client uses GET only, a 10-second socket timeout and a 4 MB response cap. It follows no redirects and performs no retries.

## Optional plugins

Add either or both sets of flags to the usual draft check. Only requested plugins appear in the JSON `plugins` list and human receipt, alongside the original `core_verdict`. Each entry gives a status, a reason and a `runs` list. Runs include exit codes, timeouts and up to the first 4,096 bytes of combined stdout and stderr, with truncation marked. Reproduction also records both SHAs.

If local preflight stops the check (including the claim limit), or the core returns `GATED` or `DUPLICATE`, each requested plugin records `SKIPPED` and the reason. Otherwise the requested checks can add evidence. **Every core non-GO stands.** On a core `GO`, the CLI applies the local result first. Greenlight can change a remaining `GO` to `UNCLEAR` only.

### Reproduce in a local checkout

**Run only a trusted command on trusted revisions. This is not a sandbox.** The command can access the network, read files and modify anything your account can, including your original checkout. Review both commits first.

```sh
python3 -m before_you_file \
  --repo owner/project --draft draft.md --tested-sha "$TESTED_SHA" \
  --repro-checkout /path/to/project \
  --repro-command 'python3 -m unittest tests.test_palette' \
  --allow-local-code-execution --expect-failure 'AssertionError' --repro-timeout 60
```

Supply all three of `--repro-checkout`, `--repro-command` and `--allow-local-code-execution`. The command comes only from the CLI. Provide Git on PATH and a Python maintenance release with `tarfile.data_filter` for safe extraction.

The plugin checks that the tested SHA and the **upstream default-branch HEAD established by the core** are local commits. It reads local objects through a temporary bare repository with no remotes. It never fetches or switches branches. It uses `git archive` to export both commits to separate temporary directories before running the command, even for identical SHAs. Local edits, untracked files, Git metadata and submodule contents are absent from the exports. Archive attributes apply.

A normal nonzero exit means reproduced. Use the optional, case-sensitive `--expect-failure TEXT` to distinguish the expected failure from setup errors. The plugin searches the entire combined stream, including text beyond the receipt excerpt. A zero exit always means the bug did not reproduce.

| Tested commit | Upstream HEAD | Reproduction status |
|---|---|---|
| Reproduced | Reproduced | `SUPPORTS_FILING` keeps core `GO` |
| Reproduced | Zero exit | `STALE` |
| Zero exit | Run skipped | `NEEDS_EVIDENCE` |

The plugin stops with `UNCLEAR` if a revision is unavailable, an export or launch fails, a command times out or dies by signal, or a nonzero exit lacks the required text.

### Check an existing issue with Greenlight

[Greenlight](https://github.com/CloudCorpRecords/greenlight) is optional third-party software. Review it and its configuration first. Its network activity and any writes are outside the core's GET-only guarantee. Before You File neither bundles nor installs Greenlight.

```sh
python3 -m before_you_file \
  --repo owner/project --draft draft.md --tested-sha "$TESTED_SHA" \
  --greenlight-issue https://github.com/owner/project/issues/42
```

Supply an existing issue in the same repository. The CLI validates the HTTPS URL and positive issue number, rejecting PR links, query strings and fragments. Greenlight handles the lookup. The adapter runs only `greenlight check URL` using the installed executable on PATH. Set `--greenlight-command '/path/to/greenlight'` for an explicit command prefix. There is no automatic `npx` fallback.

The adapter looks for a single verdict at the start of successful output, such as `[GO] owner/project#42`, `Verdict: GO` or `GO`. A bracketed issue reference must match the requested issue. `RISKY`, `TAKEN`, `GATED` and `STALE` are Greenlight findings about that issue. Each blocks an otherwise passing draft with `UNCLEAR`. Missing executables, failures, timeouts, truncated output, conflicting verdicts and unknown formats give plugin status `UNCLEAR`.

### Command handling

Both plugins split command strings with `shlex` and run argument lists without a shell or interactive input. Each command has a 30-second timeout by default. Set `--repro-timeout` per test run and `--greenlight-timeout` per issue check. Git operations each have a 30-second limit.

Child processes inherit only basic path, home, locale and OS settings. **Neither plugin receives `GITHUB_TOKEN`, `GH_TOKEN` or other credential variables.** If Greenlight needs authentication, configure it separately. Programs can still read configuration and credentials from disk. Keep secrets out of commands and logs. Receipts omit command arguments and redact known credential values from excerpts, but arbitrary output can still contain sensitive data.

See [separate maintainer tools and related projects](docs/integrations.md).

## Safety and development

Selected title words and claim strings **go to GitHub in search queries**. Redact secrets first. The core never uploads draft bodies or local evidence files. It uses the optional token for authorization only. Receipts may contain private paths, error strings and repository quotes. Handle them accordingly.

The core uses no AI-text detection, reporter scoring or maintainer automation. No mode extracts commands from the draft for execution.

```sh
python3 -m unittest discover -v
python3 -m tests.replay
```

The offline tests inject an in-memory REST client, mock the HTTP transport and use temporary Git repositories and fake executables. The replay prints expected and actual verdicts, exit codes and the number of false GO results among expected non-GO cases. [MIT licensed](LICENSE).

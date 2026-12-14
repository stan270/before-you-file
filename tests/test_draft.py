import io
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory

from before_you_file.__main__ import parser
from before_you_file.draft import parse
from .fixtures import DRAFT, HEAD, NO_CLAIM, OLD, PATH, TITLE, Fake, run


class DraftTests(unittest.TestCase):
    def test_cli_requires_inputs_and_preserves_repeatable_claims(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as usage:
            parser().parse_args(["--repo", "owner/project"])
        self.assertEqual(usage.exception.code, 2)
        args = parser().parse_args(["--repo", "owner/project", "--draft", "issue.md",
                                    "--tested-sha", HEAD, "--symbol", "one", "--symbol", "two",
                                    "--error-text", "bad row", "--error-text", "bad field", "--json"])
        self.assertEqual(args.draft, Path("issue.md"))
        self.assertEqual(args.symbol, ["one", "two"])
        self.assertEqual(args.error_text, ["bad row", "bad field"])
        self.assertTrue(args.json)

    def test_example_and_heading_variants(self):
        parsed = parse(DRAFT.replace("behavior", "behaviour:").replace("## Environment", "### Version"))
        self.assertEqual(parsed["title"], TITLE)
        self.assertEqual(parsed["h1_count"], 1)
        self.assertEqual(parsed["sections"], dict(steps=True, expected=True, actual=True, environment=True))

    def test_title_fields_and_short_heading_variants(self):
        for prompt in ("Minimal reproduction", "Steps to repro:", "Steps to reproduce the behaviour",
                       "To reproduce", "Repro steps", "How to reproduce?"):
            with self.subTest(prompt=prompt):
                text = f"""<!-- Draft only -->
Title: {TITLE}
## Version / environment
Example 1.2
## {prompt}
Export a cobalt palette in `{PATH}`.
## Expected
Three swatches.
## Actual
Only two."""
                code, report = run(text=text)
                self.assertEqual((code, report["draft"]["title"]), (0, TITLE))

    def test_title_precedence_and_ambiguous_inputs(self):
        for wrapper in ("", "# Issue draft — owner/project\n", "# Draft issue\n", "# Bug report\n"):
            with self.subTest(wrapper=wrapper):
                text = wrapper + DRAFT.replace("# " + TITLE, "**Title:** " + TITLE)
                self.assertEqual(run(text=text)[1]["draft"]["title"], TITLE)
                self.assertEqual(parse(text, "An override")["title"], "An override")
                code, r = run(text=text + "\nTitle: A second draft")
                self.assertEqual((code, r["sources"]), (12, []))
        self.assertEqual(parse("Title: Another subject\n" + DRAFT)["title"], TITLE)
        for line in ("~~~\nTitle: Hidden topic\n~~~", "<!-- **Title:** Hidden topic -->", ""):
            text = DRAFT.replace("# " + TITLE, "# Issue draft — owner/project\n" + line)
            self.assertEqual(run(text=text)[0], 12)

    def test_joint_prompt_and_explicit_command_and_build(self):
        excerpt = f"""**Title:** {TITLE}
**What happened, and what you expected**
The tool drops swatches in `{PATH}`.
I expected the last swatch to stay visible."""
        code, r = run(text=excerpt)
        self.assertEqual((code, r["sources"]), (12, []))
        self.assertEqual(r["draft"]["sections"], dict(steps=False, expected=True, actual=True, environment=False))
        text = excerpt + """
Tested with the editor 0.1.8 on Linux.
**The output, and the command or tool that produced it**
~~~sh
export-palette --all
~~~"""
        self.assertEqual(run(text=text)[0], 0)
        self.assertEqual(run(text=text.replace("~~~sh", "~~~text"))[0], 12)
        self.assertEqual(run(text=text.replace("the editor 0.1.8 on Linux", "3 rows"))[0], 12)

    def test_joint_prompt_needs_observation_and_explicit_expectation(self):
        draft = f"""# Issue draft — owner/project
## Title
{TITLE}
## What happened?
{{observation}}
## Steps to reproduce
Export the palette in `{PATH}`.
## Editor version
0.5.3"""
        for observation in ("Only two rows. I expected three.",
                            "I expected three, but only two appear.",
                            "Observed: two rows.\nExpected: three rows."):
            code, r = run(text=draft.format(observation=observation))
            self.assertEqual((code, r["draft"]["title"]), (0, TITLE))
        for observation in ("I expected three.", "Unexpected failure.", "Only two appear as expected.",
                            "Only two.\nExpected: TODO", "Only two.\n~~~\nI expected three.\n~~~",
                            "Only two.\n## Notes\nI expected three.", "Actual: TBD\nI expected three."):
            with self.subTest(observation=observation):
                code, r = run(text=draft.format(observation=observation))
                self.assertEqual((code, r["sources"]), (12, []))

    def test_fenced_headings_comments_and_safe_paths(self):
        md = DRAFT + """
<!-- # Hidden `comment.py` -->
~~~sh
# Ignore this
`fenced.py`
~~~
`src/palette.py` `./local.py` `../secret.py` `/root.py` `https://host/file.py`
`foo.bar` `run tool.py` `script.py:123` `test.js` `src/palette.py`
"""
        result = parse(md)
        self.assertEqual(result["h1_count"], 1)
        self.assertEqual(result["inferred_paths"], [PATH, "test.js"])

    def test_fenced_reproduction_counts_as_content(self):
        text = DRAFT[:DRAFT.index("1.")] + "```sh\n# test\nrun\n```\n" + DRAFT[DRAFT.index("## Expected"):]
        self.assertEqual(run(text=text)[0], 0)

    def test_empty_or_placeholder_sections_skip_network(self):
        for value in ["", "   ", "TODO", "<!-- Add actual result -->", "1. **TBD**", "1."]:
            with self.subTest(value=value):
                client = Fake()
                md = DRAFT.split("## Actual")[0] + f"## Actual\n{value}\n## Environment\nLinux"
                code, report = run(text=md, client=client)
                self.assertEqual((code, client.calls), (12, []))
                self.assertFalse(report["draft"]["sections"]["actual"])

    def test_title_override_and_explicit_paths(self):
        text = DRAFT[len(TITLE) + 2:] + "\n`wrong.py`"
        self.assertEqual(run(text=text)[0], 12)
        code, report = run(text=text, flags=["--title", TITLE, "--path", PATH])
        self.assertEqual(code, 0)
        self.assertEqual(report["draft"]["path_source"], "explicit")
        self.assertEqual([c["value"] for c in report["claims"]], [PATH])
        self.assertEqual(run(text=DRAFT + "\n#" + " " + TITLE, flags=["--title", TITLE])[0], 12)

    def test_inline_path_is_checked(self):
        code, report = run(text=DRAFT.replace(PATH, "missing.py"))
        self.assertEqual((code, report["claims"][0]["status"]), (12, "not_found"))

    def test_single_path_is_verified_at_head(self):
        for source, text, flags in (("inline", DRAFT, []), ("explicit", NO_CLAIM, ["--path", PATH])):
            with self.subTest(source=source):
                code, r = run(text=text, flags=flags)
                self.assertEqual((code, r["verdict"]), (0, "GO"))
                self.assertEqual(r["draft"]["path_source"], source)
                self.assertEqual(r["claims"], [
                    dict(kind="path", value=PATH, status="matched", matches=[PATH])])

    def test_complete_draft_without_path_stays_local(self):
        for sha in (HEAD, OLD):
            for flags in ([], ["--symbol", "encode"], ["--error-text", "missing"],
                          ["--evidence", __file__]):
                with self.subTest(sha=sha, flags=flags):
                    client = Fake()
                    code, r = run(text=NO_CLAIM, sha=sha, flags=flags, client=client)
                    self.assertEqual((code, r["verdict"]), (12, "NEEDS_EVIDENCE"))
                    self.assertTrue(all(r["draft"]["sections"].values()))
                    self.assertEqual(len(r["needs_evidence"]), 1)
                    self.assertIn("--path", r["needs_evidence"][0])
                    self.assertEqual(client.calls, [])
                    self.assertEqual(r["sources"], [])
                    self.assertTrue(all(c["status"] == "not_checked" for c in r["claims"]))

    def test_local_evidence_and_draft_are_inert(self):
        with TemporaryDirectory() as folder:
            target = Path(folder) / "marker"
            evidence = Path(folder) / "output.log"
            text = DRAFT + f"\n```sh\ntouch {target}\n```"
            flags = ["--evidence", str(evidence)]
            self.assertEqual(run(text=text, flags=flags)[0], 12)
            evidence.touch()
            self.assertEqual(run(text=text, flags=flags)[0], 12)
            evidence.write_bytes(b"data")
            code, report = run(text=text, flags=flags * 2)
            self.assertEqual(code, 0)
            self.assertEqual([e["bytes"] for e in report["draft"]["evidence"]], [4, 4])
            self.assertNotIn("data", str(report["draft"]["evidence"]))
            self.assertFalse(target.exists())

    def test_invalid_inputs_stay_local(self):
        for options in (dict(sha=HEAD[:7]), dict(sha="main"), dict(flags=["--path", "../private"]),
                        dict(flags=["--repo", "owner/project/jobs"]), dict(flags=["--title", "Bug error"])):
            with self.subTest(options=options):
                code, report = run(**options)
                self.assertEqual((code, report["sources"]), (12, []))
                for claim in report["claims"]:
                    self.assertEqual(claim["status"], "not_checked")

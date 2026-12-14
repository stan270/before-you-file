import unittest
from collections import Counter

from .fixtures import (BASE, ERROR, FLAGS, HEAD, OLD, PATH, SOURCE, SYMBOL, Fake,
                       changed, issue, pr, run)
from .replay import CODES, rows
from before_you_file.github import Missing, Unavailable


class GateTests(unittest.TestCase):
    def test_replay_verdicts_and_codes(self):
        results = list(rows())
        self.assertEqual(len(results), 30)
        self.assertEqual(sorted(Counter(r[0] for r in results).values()), [5] * 6)
        for _, name, expected, actual, code in results:
            with self.subTest(case=name):
                self.assertEqual((actual, code), (expected, CODES[expected]))

    def test_json_receipts_and_pinned_files(self):
        fake = Fake()
        code, r = run(client=fake, flags=FLAGS)
        self.assertEqual(code, r["exit_code"])
        self.assertEqual(r["upstream"]["head_sha"], HEAD)
        self.assertTrue(r["upstream"]["tested_exists"])
        self.assertEqual([c["matches"] for c in r["claims"]], [[PATH]] * 3)
        for key in ("draft", "policy", "upstream"):
            self.assertIsInstance(r[key], dict)
        for key in ("unchecked", "sources", "candidates", "claims", "queries", "needs_evidence"):
            self.assertIsInstance(r[key], list)
        self.assertIn("does not prove", r["notice"])
        self.assertIn(f"{BASE}/contents/{PATH}?ref={HEAD}", r["sources"])
        queries = [q["q"] for q in r["queries"]]
        self.assertEqual(len(queries), 4)
        for text in ("exporting", PATH, SYMBOL, ERROR):
            self.assertTrue(any(f'"{text}"' in q for q in queries))
        self.assertFalse(any("is:" in q or "state:" in q for q in queries))

    def test_human_receipt_for_merged_pr(self):
        code, out = run(human=True, flags=FLAGS, items=[pr(state="closed", body=None)])
        self.assertEqual(code, 10)
        for value in ("DUPLICATE", "[merged]", "/pull/1", "Shared PR changed file", HEAD, PATH):
            self.assertIn(value, out)

    def test_renamed_pr_and_deduplication(self):
        renamed = {"filename": "src/new.py", "previous_filename": PATH, "status": "renamed"}
        code, report = run(flags=FLAGS, items=[pr(state="closed", body=None)], changes=[renamed])
        self.assertEqual(code, 10)
        self.assertEqual(len(report["candidates"]), 1)
        self.assertTrue(report["candidates"][0]["merged"])
        self.assertIn(PATH, report["candidates"][0]["changed_files"])
        self.assertEqual(report["sources"].count(BASE + "/pulls/1"), 1)
        self.assertEqual([q["total"] for q in report["queries"]], [1, 0, 0, 0])

    def test_weak_candidates_do_not_trigger_duplicate(self):
        for title, body in (("Cobalt error", SYMBOL), ("Cobalt swatch", SYMBOL + "_other"),
                            ("Cobalt swatch", "other/" + PATH), ("Palette error", PATH)):
            with self.subTest(title=title, body=body):
                code, r = run(flags=FLAGS, items=[issue(title, body)])
                self.assertEqual(code, 0)
                self.assertFalse(r["candidates"][0]["duplicate"])
                self.assertTrue(r["candidates"][0]["reasons"])

    def test_literal_boundaries_case_and_union_of_files(self):
        files = {PATH: SYMBOL + "_extra " + ERROR.lower()}
        code, r = run(flags=FLAGS, files=files)
        self.assertEqual(code, 12)
        self.assertEqual([c["status"] for c in r["claims"]], ["matched", "not_found", "not_found"])
        files.update({PATH: SYMBOL, "more.py": ERROR, "next.py": "other_symbol"})
        code, r = run(flags=FLAGS + ["--path", "more.py", "--path", "next.py"], files=files)
        self.assertEqual(code, 0)
        self.assertEqual(r["claims"][-1]["matches"], ["more.py"])

    def test_incomplete_and_unchecked_differ_from_negative(self):
        for content in (b"\x00binary", b"\xff", {"type": "file", "path": PATH, "encoding": "none"},
                        {"type": "file", "path": PATH, "encoding": "base64", "content": "YQ==", "size": 9}):
            code, r = run(flags=FLAGS, files={PATH: content})
            self.assertEqual((code, r["claims"][1]["status"]), (14, "incomplete"))
            self.assertTrue(r["unchecked"])
        code, r = run(flags=FLAGS, files={})
        self.assertEqual((code, r["claims"][1]["status"]), (12, "not_checked"))

    def test_commit_not_verified_and_diverged(self):
        for failure in [Missing("404"), TimeoutError()]:
            code, r = run(sha=OLD, flags=FLAGS, fail={BASE + "/git/commits/" + OLD: failure})
            self.assertEqual(code, 14)
            self.assertIsNone(r["upstream"]["tested_exists"])
        for diff in ({"status": "diverged"}, {"status": "behind"}, {"status": "ahead"},
                     {"status": "ahead", "files": [{"status": "renamed", "filename": "b"}]},
                     {"status": "ahead", "files": [changed(str(i)) for i in range(300)]}):
            with self.subTest(diff_type=diff["status"]):
                self.assertEqual(run(sha=OLD, flags=FLAGS, diff=diff)[0], 14)

    def test_verdict_precedence(self):
        opts = dict(flags=FLAGS, sha=OLD, files={"AGENTS.md": "No AI-generated issues."},
                    diff={"status": "ahead", "files": [changed()]},
                    items=[issue()], page={"incomplete_results": True})
        self.assertEqual(run(**opts)[0], 13)  # explicit gate beats stale
        opts["files"] = {}
        self.assertEqual(run(**opts)[0], 11)  # stale beats incomplete
        del opts["sha"]
        self.assertEqual(run(**opts)[0], 14)  # incomplete beats missing and duplicate
        del opts["page"]
        self.assertEqual(run(**opts)[0], 12)  # missing beats duplicate
        opts["files"] = {PATH: SOURCE}
        self.assertEqual(run(**opts)[0], 10)

    def test_partial_search_and_inspection_fail_closed(self):
        cases = [dict(page={"items": None}), dict(page={"total_count": None}),
                 dict(page={"incomplete_results": None}), dict(items=[issue(), issue()]),
                 dict(items=[{"number": 1, "title": "Exporting palette"}]),
                 dict(items=[issue("Exporting palette") | {"body": 7}]),
                 dict(items=[pr()], changes=[changed(str(i)) for i in range(101)]),
                 dict(items=[pr()], fail={BASE + "/pulls/1": Missing("404")}),
                 dict(fail={BASE + "/contents": Unavailable("HTTP 403")})]
        for inputs in cases:
            with self.subTest(keys=list(inputs)):
                code, r = run(flags=FLAGS, **inputs)
                self.assertEqual(code, 14)
                self.assertTrue(r["unchecked"])

    def test_query_and_claim_budgets(self):
        code, r = run(flags=["--path", PATH, "--error-text", "a" * 260])
        self.assertEqual(code, 14)
        self.assertTrue(any("overlong" in why for why in r["unchecked"]))
        flags = sum((["--path", str(i)] for i in range(6)), [])
        self.assertEqual(run(flags=flags)[0], 14)

    def test_candidate_budget_across_complete_pages(self):
        first = [issue("Exporting palette", None, number=i) for i in range(1, 9)]
        second = [issue("A separate report", PATH, number=i) for i in range(9, 15)]
        code, r = run(flags=["--path", PATH], items=first + second)
        self.assertEqual(code, 14)
        self.assertTrue(all(q["complete"] for q in r["queries"]))
        self.assertEqual(len(r["candidates"]), 12)
        self.assertTrue(any("12 candidates" in note for note in r["unchecked"]))

    def test_generic_path_does_not_confirm_duplicate(self):
        code, r = run(flags=["--path", "main.py"], files={"main.py": SOURCE},
                      items=[issue(body="See main.py.")])
        self.assertEqual(code, 0)
        self.assertIn("weak", str(r["candidates"][0]["reasons"]))

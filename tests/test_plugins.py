import io
import os
from pathlib import Path
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from contextlib import redirect_stderr
from unittest.mock import patch

from before_you_file.commands import OUTPUT_LIMIT
from .fixtures import BASE, DRAFT, HEAD, NO_CLAIM, OLD, Fake, changed, issue, run

ISSUE = "https://github.com/owner/project/issues/42"
ALLOW = "--allow-local-code-execution"
LOCAL = ["--repro-checkout", ".", "--repro-command", "never-run", ALLOW]
GREEN = ["--greenlight-issue", ISSUE]
SECRETS = dict(GITHUB_TOKEN="test-read-token", GH_TOKEN="other-auth-token",
               AWS_SECRET_ACCESS_KEY="cloud-secret", OPENAI_API_KEY="model-key",
               SSH_AUTH_SOCK="agent-socket", UNRELATED="private-setting")


def python(script, *args):
    return shlex.join([sys.executable, "-c", script, *args])


def adapter(script, *args):
    return [*GREEN, "--greenlight-command", python(script, *args)]


class PluginOptionsTests(unittest.TestCase):
    def test_default_has_no_plugin_receipts_or_subprocesses(self):
        with patch("subprocess.Popen", side_effect=AssertionError("unexpected command")):
            code, receipt = run(text=DRAFT + "\n```sh\nnever-run\n```")
        self.assertEqual(code, 0)
        self.assertNotIn("plugins", receipt)
        self.assertNotIn("core_verdict", receipt)

    def assert_usage_error(self, flags):
        fake = Fake()
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            run(client=fake, flags=flags)
        self.assertEqual(error.exception.code, 2)
        self.assertFalse(fake.calls)

    def test_partial_or_malformed_options_rejected_before_core(self):
        for flags in (LOCAL[:-1], LOCAL[2:], [*LOCAL[:2], ALLOW], [ALLOW],
                      ["--expect-failure", "text"], [*LOCAL, "--expect-failure", ""],
                      ["--repro-timeout", "1"], ["--greenlight-command", "never"],
                      ["--greenlight-timeout", "1"]):
            with self.subTest(flags=flags):
                self.assert_usage_error(flags)
        for name, flags in (("repro", LOCAL), ("greenlight", GREEN)):
            for invalid in ("0", "-1", "nan", "inf"):
                self.assert_usage_error([*flags, f"--{name}-timeout", invalid])
            for invalid in (" ", "''", "bad 'quote"):
                self.assert_usage_error([*flags, f"--{name}-command", invalid])

    def test_only_same_repository_https_issue_urls(self):
        for url in ("", ISSUE.replace("https:", "http:"), ISSUE.replace("github.com", "github.com.example"),
                    ISSUE.replace("github.com", "user@github.com"), ISSUE.replace("owner", "elsewhere"),
                    ISSUE.replace("project", "other"), ISSUE.replace("issues", "pull"),
                    ISSUE.replace("42", "0"), ISSUE.replace("42", "-1"), ISSUE + "/edit",
                    ISSUE + "?token=private", ISSUE + "#comment", ISSUE + "\n", ISSUE + ";command"):
            with self.subTest(url=url):
                self.assert_usage_error(["--greenlight-issue", url])

    def test_plugins_skip_on_preflight_claim_budget_and_decisive_results(self):
        excess = sum((["--path", str(i)] for i in range(6)), [])
        for expected, options, extra in (
                (12, dict(text=NO_CLAIM), []), (14, {}, excess), (12, dict(sha="short"), []),
                (10, dict(items=[issue()]), []),
                (13, dict(files={"AGENTS.md": "No AI-generated issues."}, items=[issue()]), [])):
            with self.subTest(expected=expected), patch("subprocess.Popen") as launch:
                code, r = run(flags=LOCAL + GREEN + extra, **options)
                launch.assert_not_called()
                self.assertEqual(code, expected)
                self.assertEqual(r["verdict"], r["core_verdict"])
                self.assertEqual([p["status"] for p in r["plugins"]], ["SKIPPED", "SKIPPED"])
                for plugin in r["plugins"]:
                    self.assertIn(r["verdict"] if r["sources"] else "preflight", plugin["reason"])


class GreenlightTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix", "executable fixture uses a shebang")
    def test_installed_executable_and_exact_arguments(self):
        with TemporaryDirectory() as directory:
            fake = Path(directory) / "greenlight"
            fake.write_text(f"#!{sys.executable}\nimport sys\n"
                            f"assert sys.argv[1:] == ['check', '{ISSUE}']\n"
                            "print('[GO] owner/project#42')\nprint('additional evidence')\n")
            fake.chmod(0o755)
            with patch.dict(os.environ, PATH=directory):
                code, r = run(flags=GREEN)
        self.assertEqual(code, 0)
        plugin, = r["plugins"]
        self.assertEqual((plugin["name"], plugin["status"], plugin["issue_url"]), ("greenlight", "GO", ISSUE))
        self.assertEqual(plugin["runs"][0]["exit_code"], 0)
        self.assertIn("additional evidence", plugin["runs"][0]["output"])

    def test_prefix_quoted_arguments_no_shell_and_scrubbed_environment(self):
        script = f"""import os, sys
assert sys.argv[1:] == ['two words', '$HOME', ';', 'check', '{ISSUE}']
assert not set({list(SECRETS)!r}).intersection(os.environ)
print('Verdict: GO')
print('test-read-token other-auth-token cloud-secret model-key')
"""
        flags = [*GREEN, "--greenlight-command", python(script, "two words") + " $HOME ;"]
        with patch.dict(os.environ, SECRETS):
            for human in (True, False):
                code, receipt = run(flags=flags, human=human)
                self.assertEqual(code, 0)
                self.assertIn("greenlight", str(receipt))
                self.assertIn("[redacted]", str(receipt))
                for value in SECRETS.values():
                    self.assertNotIn(value, str(receipt))

    def test_missing_executable_no_installer(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, PATH=directory):
            with patch("subprocess.Popen", wraps=subprocess.Popen) as launch:
                code, r = run(flags=GREEN)
        launch.assert_called_once()
        self.assertEqual(launch.call_args.args[0], ["greenlight", "check", ISSUE])
        self.assertIs(launch.call_args.kwargs["shell"], False)
        plugin, = r["plugins"]
        self.assertEqual((code, plugin["status"]), (14, "UNCLEAR"))
        self.assertIsNone(plugin["runs"][0]["exit_code"])
        self.assertIn("launch", plugin["reason"])

    def test_all_documented_verdicts(self):
        for status in ("GO", "GATED", "STALE", "RISKY", "TAKEN"):
            with self.subTest(status=status):
                code, r = run(flags=adapter(f"print('Verdict: {status}')"))
                plugin, = r["plugins"]
                self.assertEqual(plugin["status"], status)
                self.assertIn(status, plugin["reason"])
                self.assertEqual(r["core_verdict"], "GO")
                self.assertEqual((code, r["verdict"]), (0, "GO") if status == "GO" else (14, "UNCLEAR"))

    def test_unclear_output_or_failed_command_cannot_pass(self):
        for output in ("", "NO-GO", "GOING", "I would GO", "Verdict: UNKNOWN",
                       "GO\nSTALE", "GO\nNO-GO", "GO\nVerdict: UNKNOWN",
                       "[GO] owner/other#42", "[GO] owner/project#41",
                       "Verdict: GO\nVerdict: RISKY"):
            with self.subTest(output=output):
                code, r = run(flags=adapter(f"print({output!r})"))
                self.assertEqual((code, r["plugins"][0]["status"]), (14, "UNCLEAR"))
        code, r = run(flags=adapter("print('GO'); raise SystemExit(7)"))
        plugin, = r["plugins"]
        self.assertEqual((code, plugin["status"], plugin["runs"][0]["exit_code"]), (14, "UNCLEAR", 7))
        self.assertIn("GO", plugin["runs"][0]["output"])

    def test_timeout_and_truncation(self):
        code, r = run(flags=adapter("import time; time.sleep(10)") + ["--greenlight-timeout", "0.2"])
        self.assertEqual(code, 14)
        self.assertTrue(r["plugins"][0]["runs"][0]["timed_out"])
        code, r = run(flags=adapter("print('GO'); print('x'*1000000); print('GATED')"))
        output = r["plugins"][0]["runs"][0]
        self.assertEqual(code, 14)
        self.assertTrue(output["truncated"])
        self.assertEqual(len(output["output"]), OUTPUT_LIMIT)

    def test_redaction_cannot_hide_a_conflicting_verdict_from_the_parser(self):
        flags = adapter("print('GO'); print('password=hidden-value RISKY')")
        code, r = run(flags=flags)
        self.assertEqual(code, 14)
        plugin, = r["plugins"]
        self.assertEqual(plugin["status"], "UNCLEAR")
        self.assertNotIn("hidden-value", str(plugin))
        self.assertIn("[redacted]", plugin["runs"][0]["output"])

    def test_non_go_core_cannot_be_reversed(self):
        for options, expected in ((dict(files={}), 12), (dict(page={"incomplete_results": True}), 14),
                                  (dict(sha=OLD, diff=dict(status="ahead", files=[changed()])), 11)):
            for status in ("GO", "GATED"):
                code, r = run(flags=adapter(f"print('{status}')"), **options)
                self.assertEqual(code, expected)
                self.assertEqual(r["verdict"], r["core_verdict"])
                self.assertEqual(r["plugins"][0]["status"], status)


class ReproductionTests(unittest.TestCase):
    """A real Git object store with a third, dirty revision checked out."""

    @classmethod
    def git(cls, *args, data=""):
        env = dict(PATH=os.environ["PATH"], GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        return subprocess.check_output(
            ["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.org", *args],
            cwd=cls.checkout, env=env, input=data, text=True).strip()

    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.checkout = Path(temp.name) / "dirty checkout"
        cls.checkout.mkdir()
        cls.git("init", "-q", "--template=", "-b", "main")
        (cls.checkout / "probe.py").write_text("""import sys
from pathlib import Path
revision = Path("revision").read_text()
print(revision, Path.cwd())
assert not Path("untracked").exists()
Path("created").touch(exist_ok=False)
raise SystemExit(int(sys.argv[1 if revision == "tested" else 2]))
""")
        parent = []
        commits = []
        for revision in ("tested", "HEAD", "different"):
            (cls.checkout / "revision").write_text(revision)
            cls.git("add", "probe.py", "revision")
            sha = cls.git("commit-tree", cls.git("write-tree"), *parent, "-m", revision)
            commits.append(sha)
            parent = ["-p", sha]
        cls.tested, cls.head, cls.other = commits
        cls.git("update-ref", "HEAD", cls.other)
        (cls.checkout / "revision").write_text("dirty")
        (cls.checkout / "untracked").write_text("kept")

    def check(self, tested=1, head=1, *, command=None, flags=(), old_sha=None, head_sha=None, **kwargs):
        old_sha, head_sha = old_sha or self.tested, head_sha or self.head
        command = command or shlex.join([sys.executable, "probe.py", str(tested), str(head)])
        options = ["--repro-checkout", str(self.checkout), "--repro-command", command, ALLOW, *flags]
        with patch("tests.fixtures.OLD", old_sha), patch("tests.fixtures.HEAD", head_sha):
            return run(sha=old_sha, flags=options, **kwargs)

    def test_matrix_and_receipts(self):
        for old, head, status, code in ((1, 2, "SUPPORTS_FILING", 0), (1, 0, "STALE", 11),
                                        (0, 0, "NEEDS_EVIDENCE", 12), (0, 1, "NEEDS_EVIDENCE", 12)):
            with self.subTest(tested=old, head=head):
                actual, r = self.check(old, head)
                plugin, = r["plugins"]
                self.assertEqual((actual, r["exit_code"], r["core_verdict"]), (code, code, "GO"))
                self.assertEqual((plugin["name"], plugin["status"]), ("repro", status))
                self.assertEqual((plugin["tested_sha"], plugin["head_sha"]), (self.tested, self.head))
                self.assertEqual([t["exit_code"] for t in plugin["runs"]], [old, head] if old else [old])
                self.assertTrue(plugin["reason"])
                self.assertFalse(any(t["timed_out"] for t in plugin["runs"]))

    def test_separate_clean_snapshots_upstream_head_and_checkout_untouched(self):
        before = self.git("status", "--porcelain")
        code, r = self.check()
        self.assertEqual(code, 0)
        runs = r["plugins"][0]["runs"]
        self.assertEqual([t["sha"] for t in runs], [self.tested, self.head])
        directories = []
        for label, result in zip(("tested", "HEAD"), runs):
            revision, cwd = result["output"].strip().split(" ", 1)
            self.assertEqual(revision, label)
            directories.append(Path(cwd))
            self.assertNotEqual(Path(cwd), self.checkout)
            self.assertFalse(Path(cwd).exists())
        self.assertNotEqual(*directories)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.other)
        self.assertEqual(self.git("status", "--porcelain"), before)
        self.assertEqual((self.checkout / "revision").read_text(), "dirty")
        self.assertEqual((self.checkout / "untracked").read_text(), "kept")
        self.assertFalse((self.checkout / "created").exists())

    def test_identical_sha_still_has_two_exports_and_human_receipts(self):
        code, output = self.check(old_sha=self.head, human=True, flags=["--repro-timeout", "5"])
        self.assertEqual(code, 0)
        for value in ("Plugin repro", "SUPPORTS_FILING", self.head, "timeout 5s", "Reproduced at tested"):
            self.assertIn(value, output)
        self.assertEqual(output.count("exit=1  timed_out=False"), 2)
        self.assertNotIn("FileExistsError", output)

    def test_expected_failure_must_match_each_nonzero_run(self):
        for expected, count in (("missing", 1), ("tested", 2)):
            code, r = self.check(flags=["--expect-failure", expected])
            plugin, = r["plugins"]
            self.assertEqual((code, plugin["status"], len(plugin["runs"])), (14, "UNCLEAR", count))
            self.assertEqual(plugin["runs"][-1]["outcome"], "inconclusive")
            self.assertIn("expected failure", plugin["reason"])
        self.assertEqual(self.check(0, 1, flags=["--expect-failure", "missing"])[0], 12)

    def test_match_stderr_beyond_truncation_limit(self):
        script = "import sys; print('a'*1000000, flush=True); sys.stderr.write('real failure'); sys.exit(2)"
        code, r = self.check(command=python(script), flags=["--expect-failure", "real failure"])
        self.assertEqual(code, 0)
        for result in r["plugins"][0]["runs"]:
            self.assertTrue(result["truncated"])
            self.assertEqual(result["output"], "a" * OUTPUT_LIMIT)
            self.assertTrue(result["expected_found"])

    def test_environment_argv_and_draft_are_inert(self):
        with TemporaryDirectory() as directory:
            marker = Path(directory) / "never"
            draft = DRAFT + f"\n```sh\ntouch {marker}\n```"
            script = f"""import os, sys
if sys.argv[1:] != ['two words', '$HOME', ';', 'touch', {str(marker)!r}]:
    sys.exit(0)
if set({list(SECRETS)!r}).intersection(os.environ):
    sys.exit(0)
print('test-read-token cloud-secret ghp_fakestring')
sys.exit(3)
"""
            command = python(script, "two words") + " $HOME ; touch " + shlex.quote(str(marker))
            with patch.dict(os.environ, SECRETS, GIT_DIR=str(marker)):
                code, r = self.check(command=command, text=draft)
            self.assertEqual(code, 0)
            self.assertFalse(marker.exists())
            for value in [*SECRETS.values(), "ghp_fakestring", str(marker)]:
                self.assertNotIn(value, str(r))
            self.assertIn("[redacted]", str(r))

    def test_unverified_or_nonlocal_commits_and_non_commit_object(self):
        blob = self.git("rev-parse", "HEAD:revision")
        for options in (dict(old_sha=OLD), dict(head_sha=HEAD), dict(head_sha=blob),
                        dict(fail={BASE + "/branches/main": TimeoutError()})):
            with self.subTest(options=options), patch("before_you_file.repro.trial") as trial:
                code, r = self.check(**options)
                trial.assert_not_called()
                plugin, = r["plugins"]
                self.assertEqual((code, plugin["status"], plugin["runs"]), (14, "UNCLEAR", []))

    def test_failed_second_export_never_starts_command(self):
        with patch("before_you_file.repro.export", side_effect=[None, "Git archive failed"]), \
                patch("before_you_file.repro.trial") as trial:
            code, r = self.check()
        trial.assert_not_called()
        self.assertEqual(code, 14)
        self.assertIn("export HEAD", r["plugins"][0]["reason"])

    def test_archive_link_outside_snapshot_stops_before_execution(self):
        blob = self.git("hash-object", "-w", "--stdin", data="../outside")
        tree = self.git("mktree", data=f"120000 blob {blob}\tescape\n")
        unsafe = self.git("commit-tree", tree, "-p", self.tested, "-m", "outside link")
        with patch("before_you_file.repro.trial") as trial:
            code, r = self.check(head_sha=unsafe)
        trial.assert_not_called()
        self.assertEqual((code, r["plugins"][0]["status"]), (14, "UNCLEAR"))
        self.assertIn("LinkOutsideDestinationError", r["plugins"][0]["reason"])

    def test_missing_checkout_launch_error_and_timeout(self):
        with TemporaryDirectory() as empty:
            code, r = self.check(flags=["--repro-checkout", empty])
        self.assertEqual(code, 14)
        self.assertIn("checkout", r["plugins"][0]["reason"])
        code, r = self.check(command="no-such-before-you-file-executable")
        self.assertEqual(code, 14)
        self.assertIsNone(r["plugins"][0]["runs"][0]["exit_code"])
        code, r = self.check(command=python("import time; time.sleep(10)"), flags=["--repro-timeout", "0.2"])
        self.assertEqual(code, 14)
        plugin, = r["plugins"]
        self.assertEqual((plugin["timeout_seconds"], plugin["status"]), (0.2, "UNCLEAR"))
        self.assertTrue(plugin["runs"][0]["timed_out"])

    def test_precedence_with_core_and_greenlight(self):
        for options, expected in ((dict(files={}), 12), (dict(page={"incomplete_results": True}), 14),
                                  (dict(diff=dict(status="ahead", files=[changed()])), 11)):
            code, r = self.check(**options)
            self.assertEqual(code, expected)
            self.assertEqual(r["verdict"], r["core_verdict"])
            self.assertEqual(r["plugins"][0]["status"], "SUPPORTS_FILING")
        for old, head, expected in ((0, 1, 12), (1, 0, 11), (1, 1, 14)):
            code, r = self.check(old, head, flags=adapter("print('TAKEN')"))
            self.assertEqual(code, expected)
            self.assertEqual(r["plugins"][1]["status"], "TAKEN")

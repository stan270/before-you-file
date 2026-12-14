"""Run only the reporter's explicit command against two committed snapshots."""
import os
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory

from .commands import run_command
from .draft import SHA


def git(directory, *args):
    # Disable transports as well as lazy object fetching for partial clones.
    env = dict(GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0",
               GIT_NO_REPLACE_OBJECTS="1", GIT_OPTIONAL_LOCKS="0",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    return run_command(["git", *args], 30, cwd=directory, extra_env=env)


def prepare(checkout, store, revisions):
    """Give Git access to local objects without the checkout's remotes or filters."""
    if not (checkout / ".git").exists():
        return "Supply the root of a local Git checkout"
    result = git(checkout, "--git-dir=.git", "rev-parse", "--git-path", "objects")
    path = result["output"].removesuffix("\n")
    if result["error"] or result["exit_code"] or result["truncated"] or not path or "\n" in path:
        return result["error"] or "Could not locate the checkout's Git object directory"
    objects = (checkout / path).resolve()
    if not objects.is_dir() or "\n" in str(objects):
        return "Invalid Git object directory"

    # A disposable bare repository with an alternate object directory also
    # avoids lazy fetches on older Git versions that ignore GIT_NO_LAZY_FETCH.
    result = git(store.parent, "init", "--quiet", "--bare", "--template=", str(store))
    if result["error"] or result["exit_code"]:
        return result["error"] or "Could not initialize temporary Git repository"
    (store / "objects/info/alternates").write_bytes(os.fsencode(objects) + b"\n")
    for label, sha in revisions.items():
        result = git(store, "cat-file", "-t", sha)
        if result["error"]:
            return f"Checking {label} with Git failed. " + result["error"]
        if result["exit_code"] or result["output"].strip() != "commit":
            return f"{label} is not an available local commit. No fetch attempted"
    return None


def export(store, sha, destination):
    archive = destination.with_suffix(".tar")
    result = git(store, "archive", "--format=tar", f"--output={archive}", sha)
    if result["error"] or result["exit_code"]:
        return result["error"] or "Git archive failed"
    destination.mkdir()
    # The data filter rejects escaping paths, unsafe links and special files.
    if not hasattr(tarfile, "data_filter"):
        return "Safe export needs a Python maintenance release with tarfile.data_filter"
    try:
        with tarfile.open(archive, "r:") as source:
            source.extractall(destination, filter="data")
    except tarfile.TarError as exc:
        return f"Archive rejected ({type(exc).__name__})"
    archive.unlink()
    return None


def trial(command, timeout, expected, directory, label, sha):
    run = run_command(command, timeout, cwd=directory, expected=expected)
    if run["error"]:
        outcome = "inconclusive"
    elif run["exit_code"] == 0:
        outcome = "not_reproduced"
    elif expected and not run.get("expected_found"):
        outcome = "inconclusive"
        run["error"] = "Nonzero exit without the expected failure text"
    else:
        outcome = "reproduced"
    return dict(run, revision=label, sha=sha, outcome=outcome)


def reproduce(args, upstream, skip):
    revisions = {"tested": upstream["tested_sha"], "HEAD": upstream["head_sha"]}
    runs = []
    receipt = dict(name="repro", timeout_seconds=args.repro_timeout, runs=runs,
                   tested_sha=revisions["tested"], head_sha=revisions["HEAD"])

    def finish(status, reason):
        return dict(receipt, status=status, reason=reason)

    if skip:
        return finish("SKIPPED", skip)
    if not upstream["tested_exists"] or not all(SHA.fullmatch(s or "") for s in revisions.values()):
        return finish("UNCLEAR", "Core could not verify both commit IDs")
    try:
        with TemporaryDirectory(prefix="before-you-file-") as temp:
            root = Path(temp)
            store = root / "objects.git"
            error = prepare(args.repro_checkout, store, revisions)
            if error:
                return finish("UNCLEAR", error)
            # Finish both exports before giving the command a chance to run.
            for label, sha in revisions.items():
                error = export(store, sha, root / label)
                if error:
                    return finish("UNCLEAR", f"Cannot export {label}. {error}")
            for label, sha in revisions.items():
                run = trial(args.repro_command, args.repro_timeout, args.expect_failure,
                            root / label, label, sha)
                runs.append(run)
                if run["error"]:
                    return finish("UNCLEAR", f'{label} inconclusive. {run["error"]}')
                if run["outcome"] == "not_reproduced":
                    if label == "tested":
                        return finish("NEEDS_EVIDENCE", "Not reproduced at tested commit. HEAD run skipped")
                    return finish("STALE", "Reproduced at tested commit but not at HEAD")
    except (OSError, ValueError) as exc:
        return finish("UNCLEAR", f"Temporary snapshot failed ({type(exc).__name__})")
    return finish("SUPPORTS_FILING", "Reproduced at tested commit and HEAD")

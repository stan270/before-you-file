"""In-memory REST responses. No network or repository checkout is needed."""
import base64
import io
import json
import re
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from before_you_file.__main__ import main
from before_you_file.github import Missing

REPO = "owner/project"
BASE = "/repos/" + REPO
HEAD, OLD = "a" * 40, "b" * 40
PATH = "src/palette.py"
SYMBOL = "write_swatches"
ERROR = "CSV row capacity exceeded"
SOURCE = f'def {SYMBOL}():\n    raise ValueError("{ERROR}")'
DRAFT = (Path(__file__).resolve().parents[1] / "examples/draft.md").read_text(encoding="utf-8")
NO_CLAIM = DRAFT.replace(f"`{PATH}`", "the palette module")
TITLE = DRAFT.splitlines()[0][2:]
FLAGS = ["--path", PATH, "--symbol", SYMBOL, "--error-text", ERROR]


def issue(title="Cobalt swatch missing", body=PATH, state="open", number=1):
    return dict(title=title, body=body, state=state, number=number)


def pr(**kwargs):
    kwargs.setdefault("title", "Exporting palette omits swatches")
    return dict(issue(**kwargs), pull_request={})


def changed(name=PATH):
    return {"filename": name, "status": "modified"}


class Fake:
    def __init__(self, *, files=None, items=(), diff=None, changes=None, fail=None, page=None):
        self.files = {PATH: SOURCE} if files is None else files
        self.items = list(items)
        self.diff = diff if diff is not None else {"status": "ahead", "files": []}
        self.changes = changes if changes is not None else [changed()]
        self.fail = fail or {}
        self.page = page or {}
        self.calls = []

    def get(self, endpoint, **params):
        self.calls.append((endpoint, params))
        if endpoint in self.fail:
            raise self.fail[endpoint]
        if endpoint == "/search/issues":
            assert params["q"].startswith(f"repo:{REPO} in:title,body ")
            assert params["per_page"] == 10
            # Approximate literal phrase matching, never search the PR file list.
            phrases = re.findall(r'"([^"]+)"', params["q"].casefold())
            hits = []
            for item in self.items:
                text = f'{item.get("title", "")} {item.get("body") or ""}'.casefold()
                if all(p in text for p in phrases):
                    hits.append(item)
            return dict(total_count=len(hits), items=hits[:10], incomplete_results=False) | self.page
        assert endpoint.startswith(BASE)
        route = endpoint[len(BASE):]
        if not route:
            return {"full_name": REPO, "default_branch": "main"}
        if route == "/branches/main":
            return {"commit": {"sha": HEAD}}
        if route == f"/git/commits/{OLD}":
            return {"sha": OLD}
        if route == f"/compare/{OLD}...{HEAD}":
            assert params == {"per_page": 1}
            return self.diff
        if route == "/pulls/1":
            return {"merged": self.items[0]["state"] == "closed", "changed_files": len(self.changes)}
        if route == "/pulls/1/files":
            assert params == {"per_page": 100}
            return self.changes[:100]
        if route.startswith("/contents"):
            assert params == {"ref": HEAD}
            path = route[len("/contents"):].lstrip("/")
            if path in self.files:
                data = self.files[path]
                if isinstance(data, dict):
                    return data
                raw = data.encode() if isinstance(data, str) else data
                return {"type": "file", "path": path, "encoding": "base64", "size": len(raw),
                        "content": base64.b64encode(raw).decode()}
            prefix = path + "/" if path else ""
            children = {}
            for name in self.files:
                if name.startswith(prefix):
                    part = name[len(prefix):]
                    children[part.split("/")[0]] = "dir" if "/" in part else "file"
            if not children and path:
                raise Missing("HTTP 404")
            return [{"name": n, "type": t} for n, t in children.items()]
        raise AssertionError(f"Unexpected API call: {endpoint}")


def run(*, text=DRAFT, sha=HEAD, flags=(), human=False, client=None, **options):
    fake = client or Fake(**options)
    with TemporaryDirectory() as directory:
        draft = Path(directory) / "draft.md"
        draft.write_text(text, encoding="utf-8")
        args = ["--repo", REPO, "--draft", str(draft), "--tested-sha", sha, *flags]
        output = io.StringIO()
        with redirect_stdout(output), patch("urllib.request.OpenerDirector.open",
                                             side_effect=AssertionError("Network disabled")):
            code = main(args if human else [*args, "--json"], fake)
        return code, output.getvalue() if human else json.loads(output.getvalue())

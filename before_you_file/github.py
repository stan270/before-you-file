"""One bounded, read-only HTTP transport and the shared GitHub response checks."""
import base64
import binascii
import json
import os
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener


class Unavailable(Exception):
    """Coverage cannot be established."""


class Missing(Unavailable):
    """404. Only a pinned file lookup may interpret this as a missing path."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class GitHub:
    def __init__(self):
        self.opener = build_opener(NoRedirect())

    def get(self, endpoint, **params):
        require(endpoint.startswith(("/repos/", "/search/issues")), "Unexpected API route")
        url = "https://api.github.com" + endpoint
        if params:
            url += "?" + urlencode(params)
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "before-you-file"}
        token = os.environ.get("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = "Bearer " + token
        try:
            request = Request(url, headers=headers, method="GET")
            with self.opener.open(request, timeout=10) as response:
                if response.status != 200:
                    raise Unavailable(f"Unexpected HTTP {response.status}")
                data = response.read(4_000_001)
                if len(data) > 4_000_000:
                    raise Unavailable("API response exceeds 4 MB")
                return json.loads(data)
        except HTTPError as exc:
            exc.close()
            if exc.code == 404:
                raise Missing("HTTP 404 (missing or inaccessible)") from None
            if exc.code in (403, 429):
                raise Unavailable(f"HTTP {exc.code}: rate limit or access denied. Check permissions or try later") from None
            raise Unavailable(f"GitHub HTTP {exc.code}") from None
        except (OSError, HTTPException, ValueError, RecursionError) as exc:
            raise Unavailable(f"Network or invalid response ({type(exc).__name__})") from None


def require(condition, message="Malformed or incomplete GitHub response"):
    if not condition:
        raise Unavailable(message)


class Repository:
    """Record the requests even when a check stops midway."""
    def __init__(self, client, report):
        self.client = client
        self.report = report

    def get(self, path="", **params):
        endpoint = path if path == "/search/issues" else "/repos/" + self.report["repo"] + path
        self.report["sources"].append(endpoint + ("?" + urlencode(params) if params else ""))
        return self.client.get(endpoint, **params)

    def contents(self, path=""):
        route = "/contents" + ("/" + quote(path) if path else "")
        return self.get(route, ref=self.report["upstream"]["head_sha"])


def file_text(item):
    """Return None for binary, unsupported, malformed or partial file contents."""
    if item.get("encoding") != "base64" or not isinstance(item.get("content"), str):
        return None
    try:
        raw = base64.b64decode("".join(item["content"].split()), validate=True)
        if len(raw) != item.get("size") or b"\x00" in raw:
            return None
        return raw.decode("utf-8-sig")
    except (ValueError, binascii.Error):
        return None


def changed_names(files):
    require(isinstance(files, list))
    names = set()
    current = set()
    for file in files:
        require(isinstance(file["filename"], str) and file["filename"] and file["filename"] not in current)
        require(isinstance(file["status"], str) and file["status"])
        current.add(file["filename"])
        names.add(file["filename"])
        if file["status"] == "renamed" or "previous_filename" in file:
            require(isinstance(file["previous_filename"], str) and file["previous_filename"])
            names.add(file["previous_filename"])
    return names

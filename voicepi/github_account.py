"""Local GitHub credentials and explicit commits of generated files."""
from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.parse import quote, urlencode

from .extract import InputError
from .gmail_oauth import private_json
from .hermes import Interrupted


LOGIN = r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,38})"
REPO_NAME = r"[a-zA-Z0-9_.-]{1,100}"
REPOSITORY = rf"{LOGIN}/{REPO_NAME}"
TOKEN = re.compile(r"github_pat_[A-Za-z0-9_]{20,400}")
COMMIT = re.compile(r"[a-f0-9]{40}")
PUBLISH_SITE = re.compile(
    r"(?:^|[.!?;,]|\band\s+then\b)\s*(?:then\s+)?(?:please\s+)?"
    r"(?:post|publish|push|upload|commit)\b[^.!?]*\b(?:github|git hub)\b",
    re.I,
)
GITHUB_WRITE_NEGATION = re.compile(r"\b(?:do not|don['’]t|never|no need to)\s+(?:create|post|publish|push|upload|commit)\b", re.I)
EXPLICIT_SITE = re.compile(r"\b(?:website|web site|menu|html|site|page)\b", re.I)
GITHUB_LOCATION = r"(?:in|on|under)\s+(?:my\s+)?(?:github|git\ hub)"
CREATE_REPOSITORY = re.compile(
    rf"""(?:^|[.!?;,]|\band\s+then\s+)\s*(?:then\s+)?(?:please\s+)?
    create\s+(?:(?:a|the|new|private|personal|github)\s+){{0,6}}
    (?:repository|repo)[\s.,]+(?:{GITHUB_LOCATION}[\s.,]+)?
    (?:(?:named|called|entitled)\s+)?["'“‘]?(?P<name>(?:{LOGIN}/)?{REPO_NAME})["'”’]?
    (?:\s+{GITHUB_LOCATION})?
    (?:[.,;]?\s+(?P<upload>(?:and(?:\s+then)?|then)\s+(?:push|publish|upload)\s+
    (?:the|this|my)\s+(?:website|web\ site|site|menu)(?:\s+you\s+(?:just\s+)?(?:created|built|made))?
    (?:\s+(?:to\ it|there))?))?[.!?]*\s*$""",
    re.I | re.X,
)
INFOGRAPHIC_REPOSITORY = re.compile(
    rf"\bcreate\s+(?:(?:a|the|new|private|github)\s+){{0,5}}(?:repository|repo)[\s.,]+"
    rf"(?:{GITHUB_LOCATION}[\s.,]+)?"
    rf"(?:named|called|entitled)\s+[\"'“‘]?(?P<name>(?:{LOGIN}/)?{REPO_NAME})",
    re.I,
)
CREATE_INFOGRAPHIC = re.compile(r"\b(?:generate|create|make|build|design)\s+"
                                r"(?:(?:an?|the|new)\s+)*infographic\b", re.I)
NAMED_DESTINATION = re.compile(
    rf"\b(?:repository|repo)\s+(?:(?:name\s+)?is\s+(?:(?:called|named|entitled)\s+)?|(?:named|called|entitled)\s+)?"
    rf"[\"'“‘]?(?P<name>{REPO_NAME})(?=[\"'”’.,!?]|\s|$)", re.I)
DESTINATION_REPLY = re.compile(
    rf"^(?:(?:call it|use|the (?:repository|repo)(?: name)? is(?: called| named| entitled)?)\s+)"
    rf"[\"'“‘]?(?P<name>(?:{LOGIN}/)?{REPO_NAME}(?: \d+)?)[\"'”’]?[.?!]*$", re.I)
SAME_REPOSITORY = re.compile(r"\b(?:same|that|existing)\s+(?:github\s+)?(?:repository|repo)\b", re.I)
NEW_REPOSITORY = re.compile(r"\bcreate\s+(?:(?:a|the|new|private|github)\s+){0,5}(?:repository|repo)\b", re.I)
DELEGATE_NAME = re.compile(r"\b(?:name (?:it|the (?:repository|repo))|choose (?:a|the|its) name)\b"
                           r".{0,45}\b(?:you (?:want|like|prefer|choose)|your choice)\b", re.I)
ARTIFACT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _.-]{0,100}")
ARTIFACT_UPLOAD = re.compile(r"(?:^|[.!?;,]\s*|\band(?: then)?\s+|\bthen\s+)"
                             r"(?:(?:and|then|please)\s+)*(?:push|commit|upload|publish|post)\s+(.+)", re.I)
GITHUB_ACCOUNT = rf"{GITHUB_LOCATION}(?:\s+account)?"
ARTIFACT_CREATE = re.compile(rf"\bcreate\s+(?:(?:a|the|new|private|github)\s+){{0,5}}(?:repository|repo)"
                             rf"\b(?:\s+{GITHUB_ACCOUNT})?(?P<label>[,\s]+(?:named|called|entitled)\b)?", re.I)
ARTIFACT_SLUG = re.compile(rf"\busing\s+[\"'“‘]?(?P<name>{REPO_NAME})[\"'”’]?\s+as\s+(?:the\s+)?"
                           r"(?:(?:github|git hub)\s+)?(?:repository|repo)\s+name\b", re.I)
ARTIFACT_TARGET = re.compile(r"\b(?:to|into|in)\s+(?:my\s+)?(?:(?:github|git hub)\s+)?(?:repository|repo)"
                             r"\s+(?:(?:named|called|entitled)\s+)?(.+)", re.I)
ARTIFACT_REFERENCE = re.compile(r"^(?:(?:the|this|that)\s+)?(?:pdf|file|artifact|syllabus|it|this|that)"
                                r"(?:\s+you\s+(?:just\s+)?(?:created|generated|made))?(?:\s+there)?[.!?]*$", re.I)


def repository_slug(value):
    name = re.sub(r"\s+", "-", value.strip().strip("\"'“”‘’ .!?;,"))
    valid = re.fullmatch(REPOSITORY if "/" in name else REPO_NAME, name)
    return name if valid and name.rsplit("/", 1)[-1] not in {".", ".."} else ""


def artifact_publication(question, *, pending=False):
    if GITHUB_WRITE_NEGATION.search(question):
        return None
    if re.match(r"\s*(?:how|what|why|when|where|which|can (?:i|you explain)|show me how)\b", question, re.I):
        return None
    upload = ARTIFACT_UPLOAD.search(question)
    if not upload:
        return None
    creation = ARTIFACT_CREATE.search(question)
    if not re.search(r"\b(?:github|git hub)\b", question, re.I) and not (pending and creation):
        return None
    reference = re.split(r"\s+(?:to|into|in|on)\s+(?:my\s+)?(?:github|git hub|(?:the|that)\s+repo(?:sitory)?)\b",
                         upload[1], maxsplit=1, flags=re.I)[0].strip(" .!?")
    if re.search(r"\b(?:infographic|website|web site|menu site)\b", reference, re.I):
        return None
    created_name = ""
    if creation:
        stop = upload.start() if upload.start() >= creation.end() else len(question)
        clause = re.split(r"[.!?;](?=\s|$)", question[creation.end():stop], maxsplit=1)[0]
        alias = ARTIFACT_SLUG.search(clause)
        raw_name = re.split(rf"\s+{GITHUB_ACCOUNT}\b|,|\s+using\s+", clause, maxsplit=1, flags=re.I)[0]
        if alias:
            created_name = repository_slug(alias["name"])
        elif creation["label"] or not re.match(r"\s*(?:and|for|to|with|then)\b", raw_name, re.I):
            created_name = repository_slug(raw_name)
    target = ARTIFACT_TARGET.search(upload[1])
    named_target = repository_slug(target[1]) if target else ""
    return {"reference": reference, "create": bool(creation), "name": created_name,
            "target": destination(question) or named_target}


def infographic_publication(question, *, pending=False):
    if GITHUB_WRITE_NEGATION.search(question):
        return None
    names = {match["name"].rstrip(".") for match in INFOGRAPHIC_REPOSITORY.finditer(question)}
    fresh = CREATE_INFOGRAPHIC.search(question)
    push = re.search(r"\b(?:push|publish|upload|commit|post)\s+"
                     r"(?:it\b|(?:the|this|that|my|your)\s+(?:(?:new|findings|results|comparison)\s+)*infographic\b)",
                     question, re.I)
    connected = re.search(r"\b(?:github|git hub)\b", question, re.I)
    target = {match["name"].rstrip(".") for match in NAMED_DESTINATION.finditer(question)
              if match["name"].casefold().rstrip(".") not in {"in", "on", "is", "called", "named", "entitled", "to", "there",
                                                               "name", "according", "for", "and", "then", "with"}
              and not destination(question)}
    reply = DESTINATION_REPLY.fullmatch(question.strip()) if pending else None
    if reply:
        target.add(re.sub(r" (?=\d+$)", "", reply["name"].rstrip(".")))
    name_delegated = bool(DELEGATE_NAME.search(question))
    same = bool(SAME_REPOSITORY.search(question) or (push and connected and name_delegated))
    delegated = bool(push and not names and not target and not destination(question)
                     and NEW_REPOSITORY.search(question) and name_delegated)
    continuation = pending and (names or target or same or destination(question) or re.fullmatch(
        r"(?:use\s+)?(?:my\s+)?(?:github|git hub)(?:\s+repository)?[.?!]*", question, re.I))
    if not (delegated or continuation or push and (connected or same) and (fresh or not push[0].lower().endswith(" it"))):
        return None
    creation = {"name": next(iter(names)), "upload": True} if len(names) == 1 else None
    if delegated:
        creation = {"name": "", "upload": True}
    return {"creation": creation,
            "target": next(iter(target)) if len(target) == 1 else "", "same": same,
            "ambiguous": len(names) > 1 or len(target) > 1, "generate": bool(fresh)}


class GitHubHTTPError(InputError):
    def __init__(self, status, detail):
        self.status = status
        super().__init__(f"GitHub returned HTTP {status}. {detail}")


def infographic_slug(filename, digest):
    stem = re.sub(r"[^a-z0-9]+", "-", Path(filename).stem.casefold()).strip("-")[:72].rstrip("-")
    return f"{stem or 'infographic'}-{digest[:12]}"


def destination(question):
    candidates = {
        match[1].rstrip(".").removesuffix(".git").lower()
        for match in re.finditer(rf"(?<![\w./-])(?:https://github\.com/)?({REPOSITORY})(?![\w./-])", question, re.I)
    }
    return next(iter(candidates)) if len(candidates) == 1 else ""


def github_json(path, token, *, payload=None, absent=False, method=None):
    connection = http.client.HTTPSConnection("api.github.com", timeout=12)
    headers = {"Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}",
               "User-Agent": "VoicePi", "X-GitHub-Api-Version": "2022-11-28"}
    if payload is not None:
        headers["Content-Type"] = "application/json"
    try:
        connection.request(method or ("PUT" if payload is not None else "GET"), path,
                           body=json.dumps(payload).encode() if payload is not None else None, headers=headers)
        response = connection.getresponse()
        if absent and response.status == 404:
            return None
        if response.status not in {200, 201}:
            detail = {
                401: "Check or reconnect the VoicePi GitHub token.",
                403: "Check repository access, Contents write permission, or branch rules.",
                404: "Check the repository name and the repositories allowed by the token.",
                409: "Check the repository’s default branch or retry after concurrent changes.",
                422: "GitHub did not accept the file change.",
            }.get(response.status, "Try the request again after checking GitHub.")
            raise GitHubHTTPError(response.status, detail)
        raw = response.read(2_000_001)
        if len(raw) > 2_000_000:
            raise InputError("GitHub returned an oversized response.")
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise InputError("GitHub returned an unexpected response.")
        return value
    except (OSError, http.client.HTTPException, json.JSONDecodeError, UnicodeError):
        raise InputError("GitHub did not return a readable reply. Check the repository before retrying a write.") from None
    finally:
        connection.close()


class GitHubAccount:
    def __init__(self, directory: Path):
        self.directory = directory

    def saved(self):
        value = private_json(self.directory / "token.json", service="GitHub")
        if value and (not TOKEN.fullmatch(str(value.get("token", "")))
                      or not re.fullmatch(LOGIN, str(value.get("login", "")))):
            raise InputError("The saved GitHub connection needs to be replaced.")
        return value

    def login(self):
        try:
            return self.saved().get("login", "")
        except InputError:
            return ""

    def connect(self, token):
        if not TOKEN.fullmatch(token):
            raise InputError("Enter a GitHub fine-grained personal access token.")
        identity = github_json("/user", token)
        login = identity.get("login", "")
        if not isinstance(login, str) or not re.fullmatch(LOGIN, login):
            raise InputError("GitHub did not identify the connected account.")
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.directory.resolve() != self.directory:
            raise InputError("The GitHub credential directory is redirected.")
        temporary = None
        try:
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.directory, delete=False) as file:
                temporary = Path(file.name)
                json.dump({"login": login, "token": token}, file)
            os.replace(temporary, self.directory / "token.json")
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)
        return login

    def _owned_repository(self, repository):
        credentials = self.saved()
        if not credentials:
            raise InputError("Connect GitHub in VoicePi settings first.")
        if not re.fullmatch(REPOSITORY, repository) or repository.rsplit("/", 1)[-1] in {".", ".."}:
            raise InputError("Include the GitHub destination as owner/repository.")
        if repository.split("/", 1)[0].casefold() != credentials["login"].casefold():
            raise InputError("Choose a repository owned by the connected GitHub account.")
        return credentials["token"]

    def create_repository(self, repository, stop):
        token = self._owned_repository(repository)
        info = github_json("/repos/" + repository, token, absent=True)
        created = info is None
        if created:
            if stop.is_set():
                raise Interrupted("Request was stopped")
            name = repository.split("/", 1)[1]
            try:
                info = github_json("/user/repos", token, method="POST",
                                   payload={"name":name,"private":True,"auto_init":True})
            except GitHubHTTPError as exc:
                if exc.status in {403, 404}:
                    raise InputError("GitHub refused repository creation. Give the token Repository creation write access "
                                     "or Administration write access, then reconnect in VoicePi.") from None
                if exc.status == 422:
                    raise InputError("GitHub rejected the repository name. Check whether it is already in use.") from None
                raise
        canonical = info.get("full_name", "")
        if (not isinstance(canonical, str) or canonical.casefold() != repository.casefold()
                or info.get("private") is not True):
            raise InputError("GitHub did not confirm a private repository at that destination. Check it before retrying.")
        return {"repository":canonical,"private":True,"created":created,"url":f"https://github.com/{canonical}"}

    def publish_site(self, repository, raw, stop, *, replace_existing=False, require_private=False, filename="index.html"):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,95}\.html", filename):
            raise InputError("The generated HTML filename is invalid.")
        return self._commit_file(repository, raw, stop, filename, "Add website generated by VoicePi",
                                 replace_existing=replace_existing, require_private=require_private)

    def publish_file(self, repository, filename, raw, stop, *, require_private=False):
        if not ARTIFACT_NAME.fullmatch(filename) or len(raw) > 5 * 1024 * 1024:
            raise InputError("The generated file has an unsupported name or exceeds the commit size limit.")
        return self._commit_file(repository, raw, stop, filename, f"Add {filename} generated by VoicePi",
                                 require_private=require_private)

    def _commit_file(self, repository, raw, stop, filename, message, *, replace_existing=False, require_private=False):
        token = self._owned_repository(repository)
        root = "/repos/" + repository
        try:
            info = github_json(root, token)
        except GitHubHTTPError as exc:
            if exc.status == 404:
                raise InputError("GitHub couldn’t find a repository this token can access. If it’s new, explicitly ask to create it.") from None
            raise
        canonical = info.get("full_name", "")
        if not isinstance(canonical, str) or canonical.casefold() != repository.casefold():
            raise InputError("Choose a repository owned by the connected GitHub account.")
        if require_private and info.get("private") is not True:
            raise InputError("GitHub did not confirm that the repository is private.")
        branch = info.get("default_branch", "")
        if not isinstance(branch, str) or not branch or len(branch) > 250:
            raise InputError("Initialize the repository with a README so GitHub has a default branch.")
        escaped = quote(filename, safe="")
        path = root + "/contents/" + escaped
        blob = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()
        old = github_json(path + "?" + urlencode({"ref": branch}), token, absent=True)
        previous = {}
        if old is not None:
            if old.get("type") == "file" and old.get("sha") == blob:
                return {"repository":canonical,"branch":branch,"path":filename,"existing":True,"verified":True,
                        "url":f"https://github.com/{canonical}/blob/{quote(branch, safe='')}/{escaped}"}
            old_sha = old.get("sha", "")
            if old.get("type") != "file" or not isinstance(old_sha, str) or not COMMIT.fullmatch(old_sha):
                raise InputError(f"The repository’s {filename} does not identify a replaceable file.")
            if not replace_existing:
                if filename == "index.html":
                    raise InputError("That repository already has a different index.html. Say “replace index.html” if that is what you want.")
                raise InputError(f"That repository already has a different {filename}.")
            previous["sha"] = old_sha
        if stop.is_set():
            raise Interrupted("Request was stopped")
        created = github_json(path, token, payload={"message":message,
                                                    "branch":branch,"content":base64.b64encode(raw).decode("ascii"), **previous})
        commit = created.get("commit") or {}
        revision = commit.get("sha", "")
        if not isinstance(revision, str) or not COMMIT.fullmatch(revision):
            raise InputError("GitHub accepted the request but returned no verifiable commit. Check the repository before retrying.")
        # Verify the immutable committed bytes so a subsequent branch change cannot affect the receipt.
        committed_sha256 = ""
        try:
            saved = github_json(path + "?" + urlencode({"ref": revision}), token)
            data = base64.b64decode(saved["content"]) if saved.get("encoding") == "base64" else None
            verified = saved.get("sha") == blob and data == raw
            if verified:
                committed_sha256 = hashlib.sha256(data).hexdigest()
        except (InputError, KeyError, ValueError, TypeError):
            verified = False
        return {"repository":canonical,"branch":branch,"path":filename,"commit":revision,
                "existing":False,"verified":verified,"committed_sha256":committed_sha256,
                "url":f"https://github.com/{canonical}/blob/{revision}/{escaped}"}

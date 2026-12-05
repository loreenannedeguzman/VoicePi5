"""Discovery and bounded extraction of public ZIP evidence."""
from __future__ import annotations

import io
import hashlib
import json
import os
import re
import shutil
import tempfile
import time
import zipfile
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path, PurePosixPath
from urllib.parse import quote, unquote, urlsplit

from .answer import focused_text, supplied_record
from .capabilities import PUBLIC_REPO, fetch_public, github_source
from .extract import MAX_FILE, SUPPORTED, InputError, Passage, archive_members, extract, sha
from .hermes import Interrupted
from .index import STOP, tokens

MAX_FULL_ARCHIVE = 4 * 1024**3
MAX_FULL_EXPANDED = 8 * 1024**3
VERSION = re.compile(r"\bv(?:ersion)?[ -]*(\d+(?:\.\d+)*)(?!\d)", re.I)
ZIP_VERSION = re.compile(r"v(?:ersion)?[ -]*(\d+(?:\.\d+)*)$", re.I)
ZIP_MENTION = re.compile(r"[\w.()-]+\.zip\b", re.I)


def archive_version(value):
    match = VERSION.search(value)
    if not match:
        filename = ZIP_MENTION.search(value)
        if filename:
            match = ZIP_VERSION.search(filename[0][:-4])
    return match[1].rstrip(".") if match else ""


def archive_name_key(filename):
    return "".join(character for character in filename.casefold() if character.isalnum())


def exact_zip_mention(question, filename):
    """Compare filename mentions across spacing, case, and separator changes."""
    expected = archive_name_key(filename)
    for mention in ZIP_MENTION.finditer(question):
        prefix = question[max(0, mention.end() - 200):mention.end()]
        starts = [0, *(match.end() for match in re.finditer(r"[\s\"“‘'/\\]", prefix))]
        if any(archive_name_key(prefix[start:]) == expected for start in starts):
            return True
    return False


def similar_zip_name(mention, filename):
    """Recognize a close spoken filename without guessing a different project or version."""
    requested_version = archive_version(mention)
    candidate_version = archive_version(filename)
    if requested_version and requested_version != candidate_version:
        return False
    requested = archive_name_key(mention[:-4])
    stem = filename[:-4]
    names = [archive_name_key(stem)]
    if not requested_version:
        names.append(archive_name_key(ZIP_VERSION.sub("", stem)))
    for candidate in names:
        same_numbers = re.findall(r"\d+", requested) == re.findall(r"\d+", candidate)
        if not same_numbers or min(len(requested), len(candidate)) < 8:
            continue
        match = SequenceMatcher(None, requested, candidate, autojunk=False)
        shared = match.find_longest_match().size
        if match.ratio() >= .86 or (re.search(r"\d{3,}", requested) and shared >= 8 and match.ratio() >= .75):
            return True
    return False


def index_large_zip(path, name):
    """Build a bounded text index while retaining every ZIP member for inventory."""
    passages, issues = [], []
    consumed = 0
    with zipfile.ZipFile(path) as archive:
        members = archive_members(archive, max_member=MAX_FULL_ARCHIVE, max_expanded=MAX_FULL_EXPANDED)
        for member in members:
            if Path(member.filename).suffix.casefold() not in SUPPORTED:
                continue
            source = f"{name}/{member.filename}"
            if member.file_size > 12 * 1024**2 or consumed + member.file_size > 56 * 1024**2:
                issues.append({"source": source, "issue": "Retained for on-demand access"})
                continue
            consumed += member.file_size
            try:
                passages.extend(extract(source, archive.read(member), pdf_layout=False))
            except (ValueError, OSError, RuntimeError, zipfile.BadZipFile) as exc:
                issues.append({"source": source, "issue": f"Extraction failed ({type(exc).__name__})"})
    if not passages:
        passages = [Passage(name, "ZIP member directory", "\n".join(member.filename for member in members)
                            or "Empty ZIP archive.")]
    return passages, issues


def is_zip_url(url):
    return urlsplit(url).path.lower().endswith(".zip")


def requested_zip(question):
    return (re.search(r"\b(zip|archive|dataset)\b", question, re.I)
            and re.search(r"\b(download|fetch|extract|unzip)\b", question, re.I))


def requires_full(question):
    words = question.casefold()
    if re.search(r"\b(?:full|whole|entire) (?:zip|archive|dataset)\b|\b(?:all files|every file|everything)\b|"
                          r"\b(?:with|including) (?:the )?(?:raw |large )?(?:dataset|hdf5)\b|"
                          r"\b(?:download|extract|save|retain) (?:the )?(?:raw |large |original )?(?:dataset|hdf5|[\w.-]+\.h5)\b", words):
        return True
    return bool(re.search(r"\b(?:download|fetch|save)\b", words)
                and re.search(r"\b(?:extract|unzip)\b", words)
                and not re.search(r"\b(?:preview|selected members|selected files)\b", words))


def preferred_zip(options, question):
    explicit = re.findall(r"[\w.-]+\.zip\b", question, re.I)
    version = archive_version(question)
    for option in options:
        name = PurePosixPath(unquote(urlsplit(option).path)).name.lower()
        if explicit and name not in {match.lower() for match in explicit}:
            continue
        if not explicit and version and archive_version(name) != version:
            continue
        return option
    return ""


def resolve_zip(url, question):
    target = urlsplit(url)
    if target.scheme != "https" or target.username or target.password:
        raise InputError("Use a public HTTPS archive or GitHub link")
    parts = [unquote(part) for part in target.path.split("/") if part]
    if target.hostname != "github.com" or len(parts) < 2:
        if is_zip_url(url):
            return url
        raise InputError("The link does not identify a ZIP or GitHub repository")
    repo = "/".join(parts[:2])
    if not PUBLIC_REPO.fullmatch(repo):
        raise InputError("The GitHub link does not identify a valid repository")
    if is_zip_url(url):
        if len(parts) >= 5 and parts[2] in {"blob", "raw"}:
            return "https://raw.githubusercontent.com/" + repo + "/" + quote("/".join(parts[3:]), safe="/")
        return url
    api = "https://api.github.com/repos/" + repo
    headers = {"Accept": "application/vnd.github+json"}
    if len(parts) >= 5 and parts[2:4] == ["releases", "tag"]:
        releases = [json.loads(fetch_public(api + "/releases/tags/" + quote("/".join(parts[4:]), safe=""), headers)[0])]
    else:
        releases = json.loads(fetch_public(api + "/releases?per_page=8", headers)[0])
    prefix = f"https://github.com/{repo}/releases/download/".lower()
    assets = [asset["browser_download_url"] for release in releases if not release.get("draft")
              for asset in release.get("assets", []) if isinstance(asset.get("browser_download_url"), str)
              and asset["browser_download_url"].lower().startswith(prefix)
              and is_zip_url(asset["browser_download_url"])]
    if zip_url := preferred_zip(assets, question):
        return zip_url
    revision = parts[3] if len(parts) >= 4 and parts[2] == "tree" else ""
    tree = github_source(repo, "", revision)
    paths = (f"https://raw.githubusercontent.com/{repo}/{tree['commit']}/" + quote(path, safe="/")
             for path in tree["files"] if path.lower().endswith(".zip"))
    if zip_url := preferred_zip(paths, question):
        return zip_url
    raise InputError("No matching ZIP was found in that GitHub repository’s releases or files")


class RemoteZip(io.RawIOBase):
    def __init__(self, url, stop):
        self.url, self.stop = url, stop
        self.offset, self.transferred, self.size = 0, 0, 0
        self.deadline = time.monotonic() + 42
        self.buffer, self.buffer_start = b"", 0
        self._request(0, 0)

    def _request(self, start, end):
        if self.stop.is_set():
            raise Interrupted("Request was stopped")
        count = end - start + 1
        if count > MAX_FILE - self.transferred or time.monotonic() >= self.deadline:
            raise InputError("The ZIP exceeded the bounded download budget")
        raw, content_range, target = fetch_public(self.url, {"Range": f"bytes={start}-{end}",
            "Cache-Control": "no-cache"}, limit=count, byte_range=True)
        match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", content_range)
        if (not match or (int(match[1]), int(match[2]), len(raw)) != (start, end, count)
                or int(match[3]) <= end or (self.size and self.size != int(match[3]))):
            raise InputError("The archive host returned an inconsistent byte range")
        self.size = int(match[3])
        self.url, self.transferred = target, self.transferred + count
        return raw

    def seekable(self):
        return True

    def tell(self):
        return self.offset

    def seek(self, offset, whence=io.SEEK_SET):
        origin = {io.SEEK_SET: 0, io.SEEK_CUR: self.offset, io.SEEK_END: self.size}[whence]
        if origin + offset < 0:
            raise OSError("Invalid ZIP offset")
        self.offset = origin + offset
        return self.offset

    def read(self, size=-1):
        remaining = self.size - self.offset
        count = remaining if size < 0 else min(size, remaining)
        if count <= 0:
            return b""
        start, end = self.offset, self.offset + count
        if not self.buffer_start <= start < end <= self.buffer_start + len(self.buffer):
            self.buffer = self._request(start, min(self.size, start + max(count, 32_768)) - 1)
            self.buffer_start = start
        self.offset = end
        return self.buffer[start - self.buffer_start:end - self.buffer_start]


def read_zip(url, question, stop):
    url = resolve_zip(url, question)
    filename = PurePosixPath(unquote(urlsplit(url).path)).name
    evidence_url = urlsplit(url)._replace(query="", fragment="").geturl()
    try:
        remote = RemoteZip(url, stop)
    except InputError as exc:
        if str(exc) != "The archive host did not honor the byte-range request":
            raise
        remote = None
    archive_digest = ""
    if remote and remote.size >= MAX_FILE:
        archive_source = remote
        archive_size = remote.size
    else:
        raw = fetch_public(url, limit=MAX_FILE)[0]
        archive_source = io.BytesIO(raw)
        archive_size, archive_digest = len(raw), sha(raw)
    by_member = {}
    issues = []
    scanned_at = time.monotonic()
    try:
        with zipfile.ZipFile(archive_source) as archive:
            members = archive_members(archive, include=lambda entry:
                PurePosixPath(entry.filename).suffix.lower() in SUPPORTED and entry.file_size <= 12 * 1024 * 1024)
            selected = {member.filename for member in members}
            for member in archive.infolist():
                if not member.is_dir() and member.filename not in selected:
                    issues.append({"member": member.filename, "reason": "unsupported format or member size limit"})
            for member in members[:32]:
                if stop.is_set():
                    raise Interrupted("Request was stopped")
                if time.monotonic() - scanned_at > 42:
                    issues.append({"member": member.filename, "reason": "extraction time limit"})
                    break
                try:
                    raw = archive.read(member)
                    found = [item for item in extract(member.filename, raw, pdf_layout=False) if item.kind != "visual"]
                except (InputError, OSError, ValueError, RuntimeError, zipfile.BadZipFile) as exc:
                    issues.append({"member": member.filename, "reason": f"extraction failed ({type(exc).__name__})"})
                    continue
                if found:
                    by_member[member.filename] = found
                else:
                    issues.append({"member": member.filename, "reason": "no readable text"})
            issues.extend({"member": item.filename, "reason": "member count limit"} for item in members[32:])
    except zipfile.BadZipFile as exc:
        raise InputError("The downloaded resource is not a readable ZIP archive") from exc
    if not by_member:
        raise InputError("The ZIP contains no supported, readable files for this request")

    records = ranked_members(by_member, question, filename, evidence_url)
    return records, {"filename": filename, "url": evidence_url, "archive_bytes": archive_size,
                     "download_mode": "complete" if archive_digest else "byte_ranges",
                     "downloaded_bytes": archive_size if archive_digest else remote.transferred,
                     "sha256": archive_digest, "extracted_members": list(by_member), "issues": issues[:16]}


def ranked_members(by_member, question, filename, evidence_url):
    wanted = set(tokens(question)) - STOP
    records = []
    buckets = defaultdict(list)
    for member, passages in by_member.items():
        for passage in passages:
            matches = len(wanted.intersection(tokens(passage.text)))
            if PurePosixPath(member).stem.casefold() in {"readme", "index"}:
                matches -= 5
            buckets[member].append((matches, passage))
        buckets[member].sort(key=lambda item: -item[0])
    groups = sorted(buckets, key=lambda name: -buckets[name][0][0])
    # Preserve the strongest sources' later pages as well as the other members.
    priorities = [(member, index) for member in groups[:2] for index in range(min(5, len(buckets[member])))]
    coverage = [(member, index) for index in range(3) for member in groups if index < len(buckets[member])]
    for member, index in list(dict.fromkeys(priorities + coverage))[:18]:
        passage = buckets[member][index][1]
        body = focused_text(passage.text, question, 4400)
        record = supplied_record("", f"{filename}/{member}", body, kind="external", url=evidence_url)
        records.append({**record, "locator": passage.locator, "digest": passage.digest, "archive_member": member})
    return records


def release_digest(url):
    parts = urlsplit(url).path.strip("/").split("/")
    if urlsplit(url).hostname != "github.com" or len(parts) != 6 or parts[2:4] != ["releases", "download"]:
        return ""
    repo = "/".join(parts[:2])
    data = "https://api.github.com/repos/" + repo + "/releases/tags/" + quote(unquote(parts[4]), safe="")
    try:
        release = json.loads(fetch_public(data, {"Accept": "application/vnd.github+json"})[0])
    except (InputError, OSError, ValueError):
        return ""
    for asset in release.get("assets", []):
        digest = asset.get("digest") or ""
        if asset.get("browser_download_url") == url and re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            return digest[7:]
    return ""


def put_member(archive, member, target, stop):
    digest = hashlib.sha256()
    written = 0
    target.parent.mkdir(parents=True, exist_ok=True)
    with archive.open(member) as source, target.open("xb") as output:
        while block := source.read(1024 * 1024):
            if stop.is_set():
                raise Interrupted("Request was stopped")
            output.write(block)
            written += len(block)
            digest.update(block)
    if written != member.file_size:
        raise InputError("An extracted member did not match its declared length")
    return {"name": member.filename, "bytes": written, "sha256": digest.hexdigest()}


def save_uploaded_members(archive, members, destination, stop):
    """Materialize the selected upload atomically under its own digest directory."""
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    manifest = destination / "manifest.json"
    if not manifest.is_file():
        required = sum(member.file_size for member in members)
        if required > shutil.disk_usage(destination.parent).free:
            raise InputError("The Pi does not have enough space to extract this ZIP")
        with tempfile.TemporaryDirectory(prefix=".incoming-", dir=destination.parent) as directory:
            root = Path(directory)
            entries = [put_member(archive, member, root / "files" / member.filename, stop) for member in members]
            if stop.is_set():
                raise Interrupted("Request was stopped")
            (root / "manifest.json").write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")
            try:
                root.rename(destination)
            except OSError:
                if not manifest.is_file():
                    raise
    entries = json.loads(manifest.read_text(encoding="utf-8"))
    if [(entry["name"], entry["bytes"]) for entry in entries] != [
        (member.filename, member.file_size) for member in members
    ]:
        raise InputError("The saved extraction does not match this ZIP")
    for entry in entries:
        if stop.is_set():
            raise Interrupted("Request was stopped")
        path = destination / "files" / entry["name"]
        if path.resolve() != path or not path.is_file() or path.stat().st_size != entry["bytes"]:
            raise InputError("An extracted file is missing or changed")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != entry["sha256"]:
                raise InputError("An extracted file is missing or changed")
    return entries


def dataset_record(path, entry, filename, url):
    if path.suffix.lower() not in {".h5", ".hdf5"}:
        return None
    magic = b"\x89HDF\r\n\x1a\n"
    with path.open("rb") as source:
        if source.read(8) != magic:
            return None
    lines = [f"HDF5 dataset extracted to {entry['name']}; size {entry['bytes']} bytes.",
             "SHA-256: " + entry["sha256"]]
    try:
        import h5py

        with h5py.File(path, "r") as dataset:
            for name in list(dataset.keys())[:50]:
                if isinstance(dataset.get(name, getlink=True), h5py.ExternalLink):
                    continue
                item = dataset.get(name)
                if isinstance(item, h5py.Dataset):
                    lines.append(f"{name}: shape {item.shape}, dtype {item.dtype}")
    except (ImportError, OSError, ValueError, RuntimeError):
        pass
    record = supplied_record("", f"{filename}/{entry['name']}", "\n".join(lines), kind="external", url=url)
    return {**record, "locator": "HDF5 file and extracted metadata", "digest": entry["sha256"], "archive_member": entry["name"]}


def full_zip(url, question, stop, destination, progress=None):
    url = resolve_zip(url, question)
    title = PurePosixPath(unquote(urlsplit(url).path)).name
    evidence_url = urlsplit(url)._replace(query="", fragment="").geturl()
    publisher_sha = release_digest(url)
    destination.mkdir(mode=0o700, exist_ok=True)
    # A verified publisher digest lets subsequent requests reuse exactly the same asset.
    if publisher_sha:
        existing = destination / publisher_sha
        if (existing / "manifest.json").is_file():
            saved = json.loads((existing / "manifest.json").read_text(encoding="utf-8"))
            if saved["sha256"] == publisher_sha and saved["url"] == evidence_url:
                return describe_full(existing, saved, question, stop, cached=True)
    with tempfile.TemporaryDirectory(prefix=".incoming-", dir=destination) as directory:
        root = Path(directory)
        path = root / "source.zip"
        available = shutil.disk_usage(destination).free
        capacity = min(MAX_FULL_ARCHIVE, available - 64 * 1024**2)
        if capacity <= 0:
            raise InputError("The Pi does not have space for the ZIP")
        with path.open("xb") as handle:
            downloaded, _, _ = fetch_public(url, limit=capacity, output=handle, stop=stop,
                progress=(lambda count, total: progress("downloading_archive", downloaded=count, total=total)) if progress else None,
                deadline=time.monotonic() + 900)
        with path.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
        if publisher_sha and digest != publisher_sha:
            raise InputError("The downloaded ZIP differs from GitHub’s published SHA-256")
        entries = []
        with zipfile.ZipFile(path) as archive:
            members = archive_members(archive, max_member=MAX_FULL_ARCHIVE, max_expanded=MAX_FULL_EXPANDED)
            if sum(item.file_size for item in members) > shutil.disk_usage(destination).free - 64 * 1024**2:
                raise InputError("The Pi does not have space to extract the ZIP")
            for member in members:
                if progress:
                    progress("extracting_archive", extracted=len(entries), members=len(members))
                entries.append(put_member(archive, member, root / "files" / member.filename, stop))
        saved = {"filename": title, "url": evidence_url, "archive_bytes": downloaded, "download_mode": "complete",
                 "downloaded_bytes": downloaded, "sha256": digest, "publisher_sha256_matched": bool(publisher_sha),
                 "extracted_members": [entry["name"] for entry in entries], "extracted_files": entries, "issues": []}
        (root / "manifest.json").write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
        final = destination / digest
        try:
            os.rename(root, final)
        except OSError:
            if not (final / "manifest.json").is_file():
                raise
        return describe_full(final, saved, question, stop)


def describe_full(directory, receipt, question, stop, *, cached=False):
    title, url = receipt["filename"], receipt["url"]
    by_member, data_evidence, read_issues, data_files = {}, [], [], []
    for entry in receipt["extracted_files"]:
        if stop.is_set():
            raise Interrupted("Request was stopped")
        path = directory / "files" / entry["name"]
        if not path.is_file() or path.is_symlink() or path.stat().st_size != entry["bytes"]:
            raise InputError("An extracted file is unavailable or changed")
        ext = path.suffix.lower()
        if ext in {".h5", ".hdf5", ".parquet"}:
            data_files.append((path, entry))
        if record := dataset_record(path, entry, title, url):
            data_evidence.append(record)
        if ext in SUPPORTED and entry["bytes"] <= 12 * 1024 * 1024 and len(by_member) < 48:
            try:
                found = [item for item in extract(entry["name"], path.read_bytes(), pdf_layout=False) if item.kind != "visual"]
                if found:
                    by_member[entry["name"]] = found
            except (OSError, ValueError, RuntimeError) as exc:
                read_issues.append({"member": entry["name"], "reason": f"text extraction failed ({type(exc).__name__})"})
    assets = [(directory / "source.zip", {"name": title, "bytes": receipt["archive_bytes"], "sha256": receipt["sha256"]}),
              *data_files[:7]]
    records = data_evidence + ranked_members(by_member, question, title, url)
    return records[:22], {**receipt, "reused_download": cached, "read_issues": read_issues}, assets

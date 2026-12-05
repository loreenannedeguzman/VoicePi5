"""Read-only track lookup confined to the Pi's configured music folder."""
from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path

from .extract import InputError

EXTENSIONS = {".mp3", ".wav", ".ogg", ".m4a", ".aac", ".flac", ".opus", ".webm"}


def words(text):
    plain = unicodedata.normalize("NFKD", text.casefold())
    return " ".join(re.findall(r"[^\W_]+", "".join(char for char in plain if not unicodedata.combining(char))))


def command(question):
    text = question.strip().rstrip(".!?")
    lower = text.casefold()
    inventory = re.sub(r"[.!?]+\s+(?=in\b)", " ", lower)
    if re.fullmatch(r"(?:what are|list|show(?: me)?)\s+(?:the |my )?music files(?:\s+in (?:my|the) (?:music )?folder)?", inventory):
        return "list", ""
    if re.fullmatch(r"(?:(?:list|show(?: me)?) (?:my |the )?(?:other|remaining) (?:music|songs|tracks)|what else can you play)", lower):
        return "list_other", ""
    if re.fullmatch(r"(?:list|show(?: me)?|what are) (?:the )?(?:(?:songs|tracks)|(?:files|songs|tracks) (?:in|on) (?:my|the) (?:local )?music (?:folder|library))", lower):
        return "list", ""
    if lower in {"list my music", "what music do i have", "what songs do i have", "what's in my music folder"}:
        return "list", ""
    if match := re.fullmatch(r"(pause|resume|stop) (?:my |the )?(?:music|song|track|playback)", lower):
        return match[1], ""
    if match := re.fullmatch(r"(?:please )?(?:set |put )?(?:(?:the |my )?music volume|(?:the )?volume of (?:the |my )?music) (?:to|at) (\d{1,3})\s*(?:%|percent)", lower):
        return "volume", int(match[1])
    if re.fullmatch(r"(?:please )?(?:(?:lower|decrease|reduce) (?:the )?(?:music volume|volume(?: of (?:the |my )?music)?)|turn (?:the )?(?:music|volume) down|turn down (?:the )?(?:music|volume))", lower):
        return "volume_down", ""
    if re.fullmatch(r"(?:please )?(?:(?:raise|increase) (?:the )?(?:music volume|volume(?: of (?:the |my )?music)?)|turn (?:the )?(?:music|volume) up|turn up (?:the )?(?:music|volume))", lower):
        return "volume_up", ""
    if match := re.fullmatch(r"(?:please )?play (?:the (?:song|track) )?(.{1,180})", text, flags=re.I):
        title = re.sub(r"\s+from (?:my|the) (?:local )?music(?: (?:folder|library))?$", "", match[1], flags=re.I)
        if not re.search(r"https?://|\b(?:video|youtube|spotify)\b", title, re.I):
            return "play", title.strip("\"'“”")
    return None


class Music:
    def __init__(self, folder):
        self.folder = Path(folder).expanduser().resolve()

    def tracks(self):
        if not self.folder.is_dir():
            raise InputError("The Pi’s music folder is unavailable.")
        matches = []
        examined = 0
        for folder, subfolders, names in os.walk(self.folder, followlinks=False):
            subfolders[:] = sorted(name for name in subfolders if not name.startswith(".")
                                   and not (Path(folder) / name).is_symlink())
            for name in sorted(names):
                examined += 1
                if examined > 10_000:
                    return matches
                path = Path(folder) / name
                if path.suffix.casefold() in EXTENSIONS and not path.is_symlink() and path.is_file():
                    matches.append(path)
        return matches

    def match(self, title):
        wanted = words(title)
        if not wanted:
            return []
        files = self.tracks()
        exact = [path for path in files if words(path.stem) == wanted]
        if exact:
            return exact
        return [path for path in files if f" {wanted} " in f" {words(path.stem)} "]

    def verified_file(self, path):
        if (path.suffix.casefold() not in EXTENSIONS or path.is_symlink() or not path.is_file()
                or path.resolve() != path or not path.is_relative_to(self.folder)):
            raise InputError("The selected track is no longer available in the Pi’s music folder.")
        return path

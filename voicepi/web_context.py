"""Resolve references to public sources seen in the current conversation."""
from dataclasses import dataclass, field
import re
import unicodedata

from .extract import normalized
from .index import tokens


@dataclass(frozen=True)
class WebSource:
    title: str
    url: str
    expected_heading: str = ""
    scholarly: bool = False
    passages: tuple[dict, ...] = field(default=(), compare=False, hash=False)
    authors: tuple[str, ...] = field(default=(), compare=False, hash=False)
    pdf_artifact: tuple[str, ...] = field(default=(), compare=False, hash=False)


@dataclass(frozen=True)
class WebContext:
    sources: tuple[WebSource, ...] = ()
    active: WebSource | None = None

    def links(self):
        return [{"title": f"{n}. {item.title}" if len(self.sources) > 1 else item.title,
                 "url": item.url} for n, item in enumerate(self.sources, 1) if item.url]


ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "last": -1}
CARDINALS = dict(zip("one two three four five uno dos tres cuatro cinco".split(), (1, 2, 3, 4, 5) * 2))
CHOICE_NUMBER = "|".join((*CARDINALS, r"[1-5]"))
NUMBER_LABEL = r"(?:number|n[uú]mero)"
ARTIFACT = r"(?:document|declaration|article|essay|report|paper|page|link|source|result|pdf|file|one)"
REFERENCE = re.compile(rf"\b(?:it|this|that)\b(?=\s*(?:[.!?]*$|for me\b|aloud\b|about\b|says?\b|written\b))|"
                       r"\bwhat (?:does|did) it (?!take\b|cost\b|mean to\b)\w+\b|"
                       rf"\b(?:this|that|the) (?:official )?{ARTIFACT}\b|\bthe one you found\b", re.I)
RESULT = r"(?:document|declaration|article|essay|report|paper|link|source|(?:search )?result|pdf|file|one)"
NUMBERED = re.compile(rf"\b({'|'.join(ORDINALS)}|[1-5])\s+{RESULT}\b|"
                      rf"\b{NUMBER_LABEL}\s+({CHOICE_NUMBER})\s+{RESULT}\b|"
                      rf"\b{RESULT}\s+(?:{NUMBER_LABEL}\s+)?({CHOICE_NUMBER})\b", re.I)


def _number(value):
    return ORDINALS.get(value) or CARDINALS.get(value) or int(value)


def source_choice(question):
    match = re.fullmatch(rf"(?:the |el )?(?:{NUMBER_LABEL}\s+)?({CHOICE_NUMBER})(?:\s+please)?",
                         _request_text(question))
    if match:
        return _number(match[1])
    return None


def title_key(title):
    folded = unicodedata.normalize("NFKD", title.casefold())
    return " ".join(tokens("".join(char for char in folded if not unicodedata.combining(char))))


def is_source_lookup(question):
    if re.fullmatch(r"(?:please )?(?:open|view|visit)(?: (?:this |the )?link)?\s+https://\S+", question, re.I):
        return True
    return bool(re.match(r"(?:please )?(?:search the web for|search for|look up)\b", question, re.I)
                and not re.search(r"\b(?:information|compare|summari[sz]e|explain|tell me|why|what|when|how)\b", question, re.I))


def _request_text(question):
    text = normalized(question).strip(" .?!")
    return re.sub(r"^(?:please |could you |can you |try to |and then |and |then )+", "", text)


def web_action(question):
    text = _request_text(question)
    if re.match(r"(?:open|show|view|visit|go to|navigate to)\b", text):
        return "open"
    if re.match(r"(?:download|save)\b", text):
        return "download"
    if re.match(r"(?:summari[sz]e|recap|sum up|(?:give|show)(?: me)? (?:a |the )?summary"
                r"|what(?: is|'s) (?:a |the )?summary (?:of|for))\b", text):
        return "summary"
    if re.match(r"(?:read|explain|inspect|what|which|who|when|where|why|how|does|did|is|are|tell me)\b|"
                r"(?:in|on|at|for|to|by|with|from|under)\s+(?:what|which|whose|whom)\b", text):
        return "question"
    return None


def referenced_kind(question):
    match = re.search(r"\b(?:the|this|that|original)\s+(essay|article|paper|pdf|report)\b", _request_text(question))
    return match[1] if match else ""


def resolve_web_followup(question: str, context: WebContext):
    text = _request_text(question)
    action = web_action(question)
    if action is None:
        return None
    if re.search(r"https?://|\b(?:search the web|look up|research online)\b", text):
        return None
    options = context.sources
    if match := NUMBERED.search(text):
        index = _number(next(value for value in match.groups() if value))
        if index == -1:
            index = len(options)
        return (action, options[index - 1] if 1 <= index <= len(options) else None) if options else None
    words = " " + " ".join(tokens(text)) + " "
    named_papers = [source for source in options if source.scholarly and len(tokens(source.title)) >= 4
                    and " " + " ".join(tokens(source.title)) + " " in words]
    if named_papers:
        return action, named_papers[0] if len(named_papers) == 1 else None
    if action in {"open", "download"}:
        target = re.sub(r"^(?:open|show|view|visit|download|save) (?:me )?(?:a copy of )?(?:the )?(?:original )?", "", text)
        named = [source for source in options if normalized(source.title).strip(" .?!") == target]
        if len(named) == 1:
            return action, named[0]
        if not re.fullmatch(rf"(?:it|this|that|(?:this |that )?(?:(?:official|repository) )?{ARTIFACT}|one you found)(?: for me)?", target):
            return None
    if action != "download" and not REFERENCE.search(text):
        return None
    if context.active:
        return action, context.active
    if options:
        return action, options[0] if len(options) == 1 else None
    if action == "download" or re.search(rf"\bofficial {ARTIFACT}\b|\bthe one you found\b", text):
        return action, None
    return None

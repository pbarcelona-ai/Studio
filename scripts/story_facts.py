"""The facts of the user's input, locked (#11).

Whatever the user gave Studio (a line, a treatment, a book, a screenplay) states facts that every later step has to
keep: how a character looks and what they wear, the places, the props, the lines they say, the ending. Before, each
model-written step rewrote descriptions freely and nothing compared them with the input: a film's treatment
says Sam wears "a solid brown shirt, jeans and white socks" and Mom "a cardigan"; the continuity book gave Sam a
maroon shirt and black trousers and Mom a black apron, and every picture followed the book.

  steps/01_ingest/story_facts.json
    {"source_sha": "...", "characters": [{"name": "Sam", "facts": [{"text": "solid brown shirt", "quote": "..."}]}],
     "places": [...], "props": [...], "lines": [{"speaker": "Sam", "text": "Hi! My name is Sam"}], "ending": {...}}

Every fact carries the words of the input it came from (`quote`), checked to be in the input word for word, so a fact
the model made up is dropped. check_book() compares the continuity book with the facts; restore_book() puts a
colour the book changed back to the input's (the input wins) and lists what it cannot settle for the user.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

FACTS_FILE = "story_facts.json"
COLOURS = ("black", "white", "grey", "gray", "silver", "gold", "golden", "red", "maroon", "crimson", "burgundy", "pink",
           "orange", "yellow", "mustard", "brown", "tan", "beige", "cream", "green", "olive", "blue", "navy", "teal",
           "turquoise", "purple", "violet", "lavender")
_SAME = {"gray": "grey", "golden": "gold", "crimson": "red"}
GARMENTS = ("shirt", "t-shirt", "tshirt", "jeans", "trousers", "pants", "shorts", "skirt", "dress", "socks", "shoes",
            "boots", "sneakers", "slippers", "hat", "cap", "helmet", "jacket", "coat", "cardigan", "sweater", "jumper",
            "hoodie", "vest", "apron", "uniform", "fatigues", "tunic", "robe", "cape", "scarf", "gloves", "collar",
            "harness", "glasses", "hair", "eyes", "coat", "fur", "overalls", "pajamas", "pyjamas", "sash", "belt", "bow")
_GARMENT_RE = "|".join(sorted((re.escape(g) for g in set(GARMENTS)), key=len, reverse=True))
_PAIR_RE = re.compile(rf"(?i)\b((?:{'|'.join(COLOURS)})(?:[- ](?:{'|'.join(COLOURS)}))?)\s+(?:[a-z-]+\s+){{0,2}}?({_GARMENT_RE})\b")
_NO_RE = re.compile(rf"(?i)\b(?:no|without|never\s+wears?)\s+(?:a\s+|an\s+)?(?:[a-z-]+\s+)?({_GARMENT_RE})\b")
_LINE_RE = re.compile(r"(?m)(?:^|(?<=[.!?\"”]\s))([A-Z][A-Za-z'-]*(?:\s[A-Z][A-Za-z'-]*){0,3}):\s*[\"“]([^\"”]{2,400})[\"”]")


def facts_path(pd: Path) -> Path:
    import step_layout
    return step_layout.project_path(pd) / FACTS_FILE


def source_text(pd: Path) -> str:
    """The user's input as Step 01 read it in (source_text.txt), else the chapters joined."""
    import step_layout
    p = step_layout.project_path(pd)
    try:
        t = (p / "source_text.txt").read_text(encoding="utf-8", errors="replace")
        if t.strip():
            return t
    except OSError:
        pass
    parts = []
    for c in sorted((p / "chapters").glob("chapter-*.txt")) if (p / "chapters").is_dir() else []:
        try:
            parts.append(c.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
    return "\n\n".join(parts)


def _norm(t: str) -> str:
    return " ".join(str(t or "").replace("“", '"').replace("”", '"').replace("’", "'").split()).lower()


def _colour(c: str) -> str:
    c = c.lower().split("-")[-1].split(" ")[-1]
    return _SAME.get(c, c)


def pairs(text: str) -> dict[str, str]:
    """{garment: colour} stated in a description ("a solid brown shirt, jeans" -> {"shirt": "brown"})."""
    out: dict[str, str] = {}
    for m in _PAIR_RE.finditer(str(text or "")):
        out.setdefault(m.group(2).lower().replace("tshirt", "t-shirt"), _colour(m.group(1)))
    return out


ANIMALS = ("dog", "puppy", "hound", "cat", "kitten", "fox", "horse", "pony", "bird", "rabbit", "bunny", "bear", "wolf",
           "mouse", "rat", "owl", "crow", "raven", "cow", "pig", "sheep", "goat", "duck", "chicken", "hen", "deer",
           "lion", "tiger", "dragon", "squirrel", "hamster", "parrot", "turtle", "frog", "monkey", "elephant")
_BODY_RE = re.compile(rf"(?i)\b((?:{'|'.join(COLOURS)})(?:[- ](?:{'|'.join(COLOURS)}))?)\s+(?:[a-z-]+\s+){{0,2}}?"
                      rf"({'|'.join(ANIMALS)}|fur)s?\b")


def body_colours(text: str) -> dict[str, str]:
    """{animal or "fur": colour} an animal's own colour, as said ("his big black dog" -> {"dog": "black"}; "a golden
    retriever dog with golden fur" -> {"dog": "gold", "fur": "gold"})."""
    return {k: _colour(v) for k, v in _body_words(text).items()}


def _body_words(text: str) -> dict[str, str]:
    """body_colours with the colour as written ("golden"), for putting the input's back in its place."""
    out: dict[str, str] = {}
    for m in _BODY_RE.finditer(str(text or "")):
        out.setdefault(m.group(2).lower(), m.group(1))
    return out


def negatives(text: str) -> set[str]:
    """Things a description says the character does not have ("no collar")."""
    return {m.group(1).lower() for m in _NO_RE.finditer(str(text or ""))}


def _worn(text: str) -> set[str]:
    """The garments a fact names ("wearing a cardigan" -> {"cardigan"}); hair, eyes and fur are looks, not clothes."""
    return {g.lower() for g in re.findall(rf"(?i)\b({_GARMENT_RE})\b", str(text or ""))} - {"hair", "eyes", "fur", "coat"}


_SAYS = (r"(?:said|says|asked|asks|replied|replies|answered|answers|whispered|whispers|shouted|shouts|cried|cries|called|calls|yelled|yells|muttered|mutters|"
         r"murmured|murmurs|added|adds|exclaimed|laughed|laughs|sighed|sighs|repeated|repeats|began|continued|told|snapped|growled|breathed|gasped|agreed|"
         r"announced|declared|explained|insisted|promised|warned|admitted|begged|joked|teased|sang|sings|mumbled|grumbled|screamed|hissed)")
_WHO = r"((?:[A-Z][\w'’-]*)(?:\s[A-Z][\w'’-]*){0,2})"
_QUOTE_RE = re.compile(r"[\"“]([^\"”“]{2,400})[\"”]")
_AFTER = re.compile(rf"^\s*(?:{_WHO}\s+(?:[a-z]+ly\s+)?{_SAYS}|{_SAYS}\s+(?:the\s+)?(?:old\s+|young\s+|little\s+)?{_WHO})\b")
_BEFORE = re.compile(rf"{_WHO}\s+(?:[a-z]+ly\s+)?{_SAYS}\b[^.!?\"”]{{0,40}}$")
_NOBODY = {"He", "She", "It", "They", "I", "We", "You", "The", "A", "An", "Then", "But", "And", "His", "Her", "Their", "When", "As", "At", "In", "On", "No", "Yes"}


def spoken_lines(text: str) -> list[dict[str, str]]:
    """The input's spoken lines, word for word and in its order: Name: "words", and the quotations of a story ("Still trying?"
    Tobias asked.), these with "from": "prose". A quoted title or a word in quotation marks is no line. The speaker of a prose line is
    "" when the text names nobody beside it."""
    text = str(text or "")
    found: dict[int, dict[str, str]] = {}
    taken: list[tuple[int, int]] = []
    for m in _LINE_RE.finditer(text):
        who = m.group(1).strip()
        if len(who.split()) <= 4:
            found[m.start()] = {"speaker": who, "text": " ".join(m.group(2).split())}
            taken.append(m.span())
    at = 0
    for par in re.split(r"(\n\s*\n)", text):
        speaker, end = "", 0
        for m in _QUOTE_RE.finditer(par):
            words, start = " ".join(m.group(1).split()), at + m.start()
            before, after = par[end:m.start()], par[m.end():m.end() + 80]
            hit = _AFTER.search(after)
            near = (hit.group(1) or hit.group(2)) if hit else (b.group(1) if (b := _BEFORE.search(before)) else "")
            if not near and (s := re.search(rf"(?:^|[.!?]\s+){_WHO}\s+[a-z][^.!?]*[.!?]?\s*$", before.strip())):
                near = s.group(1)                              # Marta looked up. "It sang once."
            near = "" if near.split(" ")[0] in _NOBODY else re.sub(r"['’]s$", "", near)
            speaker, end = near or speaker, m.end()
            if any(a <= start < b for a, b in taken) or len(words.split()) < 2 or not (hit or near or re.search(r"[.!?,…—-]$", words)):
                continue
            found[start] = {"speaker": speaker, "text": words[:-1] + "." if words.endswith(",") else words, "from": "prose"}
        at += len(par)
    return [found[k] for k in sorted(found)]


SYSTEM = ("You read a story, treatment or screenplay and list only the facts it states. You never add, guess or "
          "improve anything. You reply with one JSON object and nothing else.")


def _prompt(text: str) -> str:
    return (
        "List the facts this input states, each with the exact words of the input it comes from (quote: copied word for "
        "word, 3 to 30 words).\n"
        "- characters: every character who appears; facts = how they look, their age, size, species or kind, and what "
        "they wear (one short fact each, e.g. \"solid brown shirt\", \"5 years old\", \"no collar\").\n"
        "- places: every place; facts = what is there.\n- props: objects the story uses; facts = how they look.\n"
        "- ending: the last thing that happens.\n"
        "Leave out anything the input does not say. Reply as:\n"
        '{"characters": [{"name": "...", "facts": [{"text": "...", "quote": "..."}]}], '
        '"places": [{"name": "...", "facts": [...]}], "props": [{"name": "...", "facts": [...]}], '
        '"ending": {"text": "...", "quote": "..."}}\n\nINPUT:\n' + text[:60000])


def _keep_quoted(items: Any, src: str) -> list[dict]:
    """Entries whose facts are each backed by words of the input (a fact the model made up is dropped)."""
    out = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict) or not str(it.get("name") or "").strip():
            continue
        facts = [{"text": " ".join(str(f.get("text") or "").split()), "quote": " ".join(str(f.get("quote") or "").split())}
                 for f in it.get("facts") or [] if isinstance(f, dict)]
        facts = [f for f in facts if f["text"] and f["quote"] and _norm(f["quote"]) in src]
        out.append({"name": " ".join(str(it["name"]).split())[:60], "facts": facts})
    return out


def build(pd: Path, ask=None, *, force: bool = False) -> dict:
    """Read the input's facts once (again when the input changes or force). ask(prompt, system) -> dict is the writer
    (the local one by default). The spoken lines are taken from the text itself, not from the model."""
    text = source_text(pd)
    sha = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16]
    fp = facts_path(pd)
    if not force and fp.is_file():
        try:
            old = json.loads(fp.read_text(encoding="utf-8"))
            if isinstance(old, dict) and old.get("source_sha") == sha:
                return old
        except (OSError, ValueError):
            pass
    doc: dict[str, Any] = {"source_sha": sha, "characters": [], "places": [], "props": [], "lines": spoken_lines(text), "ending": {}}
    if text.strip():
        src = _norm(text)
        try:
            if ask is None:
                import bookkit
                model = bookkit.default_local_model()
                data = bookkit.llm_json(_prompt(text), SYSTEM, model or None, "local", retries=1, temperature=0.1)
            else:
                data = ask(_prompt(text), SYSTEM)
        except Exception as e:  # noqa: BLE001 - no writer: the lines (read from the text) are still locked
            log.warning("story facts: the writer did not answer: %s", e)
            data = {}
        data = data if isinstance(data, dict) else {}
        for k in ("characters", "places", "props"):
            doc[k] = _keep_quoted(data.get(k), src)
        end = data.get("ending") if isinstance(data.get("ending"), dict) else {}
        if end.get("quote") and _norm(end["quote"]) in src:
            doc["ending"] = {"text": " ".join(str(end.get("text") or "").split()), "quote": " ".join(str(end["quote"]).split())}
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
    return doc


def load(pd: Path) -> dict:
    try:
        d = json.loads(facts_path(pd).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _facts_by_character(facts: dict, cast_names: list[str]) -> dict[str, list[dict]]:
    """{book name: facts} with the input's names matched to the book's (a role title is the same person)."""
    import character_identity
    out: dict[str, list[dict]] = {}
    for c in facts.get("characters") or []:
        who = character_identity.resolve_cast_name(str(c.get("name") or ""), cast_names)
        if who and who in cast_names:
            out.setdefault(who, []).extend(c.get("facts") or [])
    return out


def check_book(pd: Path, book: dict | None = None, facts: dict | None = None) -> list[dict]:
    """Where the continuity book's characters disagree with the input: a colour changed ("maroon shirt" for the
    input's "brown shirt"), or something the input says is not there ("no collar") is there. [{character, kind,
    input, book, quote}]"""
    import continuity_book
    book = book if book is not None else (continuity_book.load(pd) or {})
    facts = facts if facts is not None else load(pd)
    chars = [c for c in book.get("characters") or [] if isinstance(c, dict) and c.get("name")]
    by = _facts_by_character(facts, [str(c["name"]) for c in chars])
    out = []
    for c in chars:
        tok = str(c.get("token") or "")
        have = pairs(tok)
        # an animal's own colour: the input's "big black dog" against the book's "golden retriever" (a screenplay can
        # change it, and the book follows the screenplay). Its fur is the same colour.
        said = {}
        for f in by.get(str(c["name"]), []):
            said.update({k: v for k, v in body_colours(f["text"]).items() if k != "fur"})
        if said:
            want = next(iter(said.values()))
            for noun, word in _body_words(tok).items():
                if _colour(word) != want:
                    out.append({"character": c["name"], "kind": "colour", "garment": noun, "input": want, "book": word,
                                "quote": next(f["quote"] for f in by[str(c["name"])] if body_colours(f["text"]))})
        for f in by.get(str(c["name"]), []):
            for g, col in pairs(f["text"]).items():
                if g in have and have[g] != col:
                    out.append({"character": c["name"], "kind": "colour", "garment": g, "input": col, "book": have[g],
                                "quote": f["quote"]})
            neg = negatives(f["text"])
            for g in _worn(f["text"]) - neg - set(pairs(f["text"])):
                if not re.search(rf"(?i)\b{re.escape(g)}s?\b", tok):
                    out.append({"character": c["name"], "kind": "missing", "garment": g, "input": f["text"], "book": "",
                                "quote": f["quote"]})
            for g in neg:
                if re.search(rf"(?i)\b{re.escape(g)}\b", tok) and g not in negatives(tok):
                    out.append({"character": c["name"], "kind": "absent", "garment": g, "input": f"no {g}", "book": g,
                                "quote": f["quote"]})
    return out


def put_back(pd: Path, book: dict) -> tuple[list[dict], list[dict]]:
    """Put the input's facts back into `book` (in memory) where it changed them: a changed colour gets the input's
    colour back; something the input says is not there is taken out of the description. Returns (fixed, left)."""
    found = check_book(pd, book)
    fixed, left = [], []
    for x in found:
        c = next((c for c in book.get("characters") or [] if isinstance(c, dict) and c.get("name") == x["character"]), None)
        if c is None:
            left.append(x)
            continue
        tok = str(c.get("token") or "")
        if x["kind"] == "missing":
            new = tok.rstrip(" .;,") + f", {x['input']}"           # the input's garment goes back on (the book had dropped it)
        elif x["kind"] == "colour":
            new = re.sub(rf"(?i)\b{re.escape(x['book'])}(\s+(?:[a-z-]+\s+){{0,2}}?{re.escape(x['garment'])})\b",
                         lambda m: x["input"] + m.group(1), tok, count=1)
        else:
            new = re.sub(rf"(?i),?\s*(?:a\s+|an\s+)?(?:(?:solid|bright|dark|light)\s+)?(?:[a-z-]+\s+)?{re.escape(x['garment'])}\b", "", tok, count=1)
        if new != tok:
            c["token"] = " ".join(new.split())
            if x["kind"] == "colour" and isinstance(c.get("record"), dict):
                # the record's fields too: the look text is built again from them (a golden dog came back)
                rx = re.compile(rf"(?i)\b{re.escape(x['book'])}(\s+(?:[a-z-]+\s+){{0,2}}?{re.escape(x['garment'])})\b")
                for k, v in list(c["record"].items()):
                    if isinstance(v, str):
                        c["record"][k] = rx.sub(lambda m: x["input"] + m.group(1), v)
            fixed.append(x)
        else:
            left.append(x)
    return fixed, left


def restore_book(pd: Path) -> dict:
    """put_back() on the saved continuity book, when the user asks for it. Returns {fixed, left}."""
    import continuity_book
    from bookkit import continuity_file
    book = continuity_book.load(pd) or {}
    fixed, left = put_back(pd, book)
    if fixed:
        p = continuity_file(pd)
        p.write_text(json.dumps(book, indent=1, ensure_ascii=False), encoding="utf-8")
    return {"fixed": fixed, "left": left}

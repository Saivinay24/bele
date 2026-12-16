"""The crop advisor (final spec F8): answers only from passages stored in data/advisor/, each cited; escalates to the
Kisan Call Centre when retrieval is weak; a code filter blocks any answer that names a banned pesticide.

What the model may do (only through ctx.ai.ask_json, and only when a key is set):
  * turn his voice note, his text in any language, and his photo into English search terms (it never diagnoses);
  * word the answer from the retrieved passages, in his language.
What code does, always: the retrieval and its score, the threshold, the confidence, the escalation, the banned-name
filter, the check that the wording cites only retrieved passages and names no pesticide the passages do not name.

Fallback (no key): his typed English words are the search terms; the passages are returned as they are, labelled.
A photo or a voice note alone cannot be read: the answer is the escalation, not a guess.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from bele.lang import DEFAULT as DEFAULT_LANG

from . import params as P

STOP = set("""a an and are as at be been but by can could did do does doing for from had has have how i if in into is it
its me my no not of on or our should so some than that the their them then there these they this to too us was we were
what when where which who why will with would you your please tell about any get got also very much many there here
much one two all more most other such only same just now day days time crop crops field plant plants""".split())

KNOWN_ACTIVES = (
    # pesticide names a model might volunteer; a model's wording that names one of these that the retrieved passages
    # do not name is not used (the passages are returned as they are instead). Not a recommendation list.
    "spinetoram", "chlorantraniliprole", "emamectin", "thiodicarb", "thiram", "metalaxyl", "azoxystrobin",
    "difenoconazole", "pendimethalin", "mancozeb", "azadirachtin", "imidacloprid", "thiamethoxam", "cyantraniliprole",
    "chlorpyriphos", "chlorpyrifos", "profenofos", "lambda cyhalothrin", "cyhalothrin", "flubendiamide", "novaluron",
    "atrazine", "carbendazim", "propiconazole", "tebuconazole", "hexaconazole", "glyphosate", "acephate", "quinalphos",
    "dimethoate", "cypermethrin", "deltamethrin", "fipronil", "carbofuran", "zineb", "copper oxychloride", "tricyclazole",
    "topramezone", "tembotrione", "oxyfluorfen", "malathion", "monocrotophos", "indoxacarb", "spinosad",
)


def _norm(s: str) -> str:
    return " " + re.sub(r"[^a-z0-9]+", " ", s.lower()).strip() + " "


def tokens(text: str) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if w in STOP or len(w) < 2:
            continue
        if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


@dataclass(frozen=True)
class Passage:
    id: str
    source: str
    topic: str
    text: str
    terms: frozenset


class Corpus:
    def __init__(self, folder: Path) -> None:
        folder = Path(folder)
        c = json.loads((folder / "corpus.json").read_text(encoding="utf-8"))
        self.sources = {s["id"]: s for s in json.loads((folder / "sources.json").read_text(encoding="utf-8"))["sources"]}
        self.banned = json.loads((folder / "banned.json").read_text(encoding="utf-8"))
        self.helpline = json.loads((folder / "helpline.json").read_text(encoding="utf-8"))
        self.passages = [Passage(p["id"], p["source"], p["topic"], p["text"],
                                 frozenset(tokens(p["text"] + " " + " ".join(p.get("keywords", [])))))
                         for p in c["passages"]]
        n = len(self.passages)
        df: dict[str, int] = {}
        for p in self.passages:
            for t in p.terms:
                df[t] = df.get(t, 0) + 1
        self.idf = {t: math.log((n + 1) / (k + 1)) + 1.0 for t, k in df.items()}
        self.unknown_idf = math.log(n + 1) + 1.0
        self._blocks = [(_norm(x), item["name"], kind) for kind in ("banned", "withdrawn", "refused")
                        for item in self.banned[kind] for x in [item["name"], *item.get("aliases", [])]]
        self._restricted = [(_norm(x), item["name"], item["restriction"]) for item in self.banned["restricted"]
                            for x in [item["name"], *item.get("aliases", [])]]

    # ------------------------------------------------------------ retrieval (code)
    def score(self, query_terms: list[str], p: Passage) -> tuple[float, int]:
        q = set(query_terms)
        if not q:
            return 0.0, 0
        total = sum(self.idf.get(t, self.unknown_idf) for t in q)
        hit = [t for t in q if t in p.terms]
        return sum(self.idf[t] for t in hit) / total, len(hit)

    def retrieve(self, query: str) -> list[tuple[Passage, float]]:
        q = tokens(query)
        scored = []
        for p in self.passages:
            s, n = self.score(q, p)
            if s >= P.ADVISOR_MIN_SCORE and n >= P.ADVISOR_MIN_TERMS:
                scored.append((p, round(s, 4)))
        scored.sort(key=lambda x: (-x[1], x[0].id))
        return scored[:P.ADVISOR_TOP_K]

    def best_score(self, query: str) -> float:
        q = tokens(query)
        return round(max((self.score(q, p)[0] for p in self.passages), default=0.0), 4)

    # ------------------------------------------------------------ the filter (code)
    def banned_in(self, text: str) -> list[dict[str, str]]:
        t = _norm(text)
        found: dict[str, dict] = {}
        for pat, name, kind in self._blocks:
            if pat in t:
                found.setdefault(name, {"name": name, "list": kind})
        return list(found.values())

    def restricted_in(self, text: str) -> list[dict[str, str]]:
        t = _norm(text)
        found: dict[str, dict] = {}
        for pat, name, why in self._restricted:
            if pat in t:
                found.setdefault(name, {"name": name, "restriction": why})
        return list(found.values())

    def actives_in(self, text: str) -> set[str]:
        t = _norm(text)
        return {a for a in KNOWN_ACTIVES if _norm(a) in t}

    def cite(self, p: Passage, score: float) -> dict[str, Any]:
        s = self.sources[p.source]
        return {"id": p.id, "topic": p.topic, "text": p.text, "score": score,
                "source": {"id": s["id"], "name": s["name"], "publisher": s["publisher"], "url": s["url"],
                           "fetched": s["fetched"]}}


@lru_cache(maxsize=4)
def load_corpus(folder: str) -> Corpus:
    return Corpus(Path(folder))


def confidence(best: float) -> str:
    """The rule: the retrieval score of the best passage, never the model's own opinion."""
    if best >= P.ADVISOR_HIGH_SCORE:
        return "high"
    if best >= P.ADVISOR_MIN_SCORE:
        return "medium"
    return "low"


TERMS_SCHEMA = {"type": "OBJECT", "properties": {
    "keywords_en": {"type": "ARRAY", "items": {"type": "STRING"}},
    "question_en": {"type": "STRING"}}, "required": ["keywords_en", "question_en"]}

WORD_SCHEMA = {"type": "OBJECT", "properties": {
    "answer": {"type": "STRING"}, "passage_ids": {"type": "ARRAY", "items": {"type": "STRING"}}},
    "required": ["answer", "passage_ids"]}


def ask(ctx, corpus: Corpus, *, text: str | None, photo: tuple[bytes, str] | None, audio: tuple[bytes, str] | None,
        lang: str) -> dict[str, Any]:
    """One question to one answer. Returns the response body (without the farmer check, done by the route)."""
    M = _messages(lang)
    hl = corpus.helpline
    number = hl["number"] if hl.get("verified") else None
    escalate_line = M["ret_adv_escalate"].format(number=number) if number else M["ret_adv_escalate_nonumber"]
    helpline = {"name": hl["name"], "number": number, "verified": bool(hl.get("verified")), "url": hl["url"],
                "verified_on": hl.get("verified_on"), "hours": hl.get("hours")}
    ai_calls: list[dict] = []
    query = (text or "").strip()
    notes: list[str] = []
    live = ctx.ai is not None and ctx.ai.available
    if (photo or audio or (query and not query.isascii())) and live:
        prompt = ("A small farmer in India asks about his maize crop. Turn his question (typed text, a voice note, a "
                  "photo of the plant, or several) into English search keywords for a pest and disease guide, and his "
                  "question in plain English. For a photo, list only what is visible (for example: holes in leaves, "
                  "sawdust-like frass in the whorl, long grey lesions); do not name a disease, a pest or a chemical "
                  "unless the farmer did. Typed text: " + (query or "(none)"))
        res = ctx.ai.ask_json("retention", "advisor_terms", prompt, TERMS_SCHEMA,
                              images=[photo] if photo else (), audio=audio)
        ai_calls.append({"purpose": "advisor_terms", **res.label()})
        if res.live and res.data:
            kw = " ".join(str(k) for k in res.data.get("keywords_en", []) if isinstance(k, str))
            query = (query if query.isascii() else "") + " " + kw + " " + str(res.data.get("question_en", ""))
    elif photo and not live:
        notes.append("the photo was not read: no AI key on this server (prototype fallback)")
    elif audio and not live:
        notes.append("the voice note was not heard: no AI key on this server (prototype fallback)")
    if query and not query.isascii() and not live:
        notes.append("in fallback only typed English words are searched")
        query = " ".join(w for w in query.split() if w.isascii())
    query = query.strip()
    best = corpus.best_score(query) if query else 0.0
    hits = corpus.retrieve(query) if query else []
    base = {"mode": "live" if live else "fallback", "ai_calls": ai_calls, "not_a_diagnosis": True,
            "helpline": helpline, "notes": notes, "best_score": best, "threshold": P.ADVISOR_MIN_SCORE,
            "confidence_rule": (f"high when the best passage scores at least {P.ADVISOR_HIGH_SCORE}, medium at least "
                                f"{P.ADVISOR_MIN_SCORE}, below that no answer: the farmer is sent to the helpline")}
    if not hits:
        said = (M["ret_adv_photo_nokey"] + " " if photo and not live and not (text or "").strip() else "") + escalate_line
        return {**base, "outcome": "escalated", "confidence": "low", "said": said, "answer": None, "passages": [],
                "why": "no passage in the official guides matched the question well enough" if query
                       else "nothing to search: no typed words could be read"}
    cited = [corpus.cite(p, s) for p, s in hits]
    # the passages themselves pass the filter first (a source line naming a banned pesticide is never shown)
    clean = [c for c in cited if not corpus.banned_in(c["text"])]
    withheld = [c["id"] for c in cited if c not in clean]
    if not clean:
        return {**base, "outcome": "escalated", "confidence": "low", "said": escalate_line, "answer": None,
                "passages": [], "withheld_passages": withheld, "why": "every matching passage named a banned pesticide"}
    conf = confidence(max(c["score"] for c in clean))
    conf_line = M["ret_adv_conf_high"] if conf == "high" else M["ret_adv_conf_medium"]
    answer: dict[str, Any] = {"ai": False, "mode": "fallback", "kind": "passages_as_stored",
                              "label": "official passages as stored, not reworded (prototype fallback)",
                              "text": "\n".join(f"[{c['id']}] {c['text']}" for c in clean)}
    if live:
        prompt = ("Answer the farmer's question using ONLY the passages below. Do not add any fact, dose or chemical "
                  "that is not in them. Say which passage ids you used. Write in the language with code "
                  f"'{lang}' (kn Kannada, te Telugu, hi Hindi, en English), short and plain.\nQuestion: {query}\n"
                  + "\n".join(f"[{c['id']}] {c['text']}" for c in clean))
        res = ctx.ai.ask_json("retention", "advisor_word", prompt, WORD_SCHEMA)
        ai_calls.append({"purpose": "advisor_word", **res.label()})
        if res.live and res.data and isinstance(res.data.get("answer"), str):
            worded = res.data["answer"]
            banned = corpus.banned_in(worded)
            if banned:
                names = ", ".join(b["name"] for b in banned)
                return {**base, "outcome": "blocked", "confidence": conf, "answer": None, "passages": [],
                        "refusal": {"code": "BANNED_PESTICIDE", "named": banned,
                                    "message": (f"the answer named {names}, which is on the list of pesticides banned, "
                                                "withdrawn or refused registration in India (DPPQS, as on "
                                                f"{corpus.banned['as_on']}), so it was not given"),
                                    "list_url": corpus.banned["url"]},
                        "said": M["ret_adv_blocked"].format(chem=names) + " " + escalate_line}
            ids = [i for i in res.data.get("passage_ids", []) if isinstance(i, str)]
            known = {c["id"] for c in clean}
            extra = corpus.actives_in(worded) - corpus.actives_in(" ".join(c["text"] for c in clean))
            if ids and set(ids) <= known and not extra:
                answer = {"ai": True, "mode": "live", "kind": "worded_from_passages", "text": worded,
                          "cites": ids, "label": "worded by the language model from the cited passages only"}
            else:
                notes.append("the model's wording was not used: " + (
                    f"it named {', '.join(sorted(extra))}, which the passages do not name" if extra
                    else "it did not cite only the retrieved passages") + "; the passages are shown as stored")
    caution = corpus.restricted_in(answer["text"])
    said = conf_line + ("" if conf == "high" else " " + escalate_line)
    return {**base, "outcome": "answered", "confidence": conf, "answer": answer, "passages": clean,
            "withheld_passages": withheld, "restricted_named": caution, "said": said}


def _messages(lang: str) -> dict[str, str]:
    from .agenda import messages_and_crop

    return messages_and_crop(lang or DEFAULT_LANG, "maize")[0]

"""Plagiarism / similarity checker.

Compares a paper against source documents the user supplies (the papers they read,
their reference PDFs, earlier reports) and finds sentences that match:

    exact       - nearly word for word (5-word overlap >= 80 %)
    near        - largely copied with small edits (5-word overlap >= 50 %)
    paraphrase  - same wording reordered or lightly reworded (TF-IDF cosine >= 0.65)

A matching sentence counts as *credited* when it is inside quotation marks or carries
a citation such as [3] or (Smith, 2020). The headline similarity figure counts only
uncredited matches; credited matches are reported separately.

This only finds overlap with the sources provided. It does not search the internet or
a publication database the way commercial checkers do.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from typing import Any

SHINGLE = 5
MIN_WORDS = 6
EXACT = 0.8
NEAR = 0.5
PARAPHRASE = 0.65

STOPWORDS = set(
    """a about above after again against all am an and any are as at be because been before being below between both but by
    can could did do does doing down during each few for from further had has have having he her here hers herself him himself
    his how i if in into is it its itself just me more most my myself no nor not now of off on once only or other our ours
    ourselves out over own same she should so some such than that the their theirs them themselves then there these they this
    those through to too under until up very was we were what when where which while who whom why will with would you your
    yours yourself yourselves also may might must shall using used use based paper proposed""".split()
)
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"“(\[])")
_CITATION = re.compile(r"\[\d+(?:\s*[,–-]\s*\d+)*\]|\([A-Z][A-Za-z-]+(?: et al\.| (?:&|and) [A-Z][A-Za-z-]+)?,? \d{4}[a-z]?\)")
_QUOTED = re.compile(r"[\"“]([^\"”]{12,})[\"”]")


def split_sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE_SPLIT.split(text.strip()) if part.strip()]


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:'[a-z]+)?", text.lower())


def _shingles(tokens: list[str]) -> set[tuple[str, ...]]:
    return {tuple(tokens[i:i + SHINGLE]) for i in range(len(tokens) - SHINGLE + 1)}


_SUFFIXES = ("ational", "ization", "ations", "ation", "ities", "ness", "ments", "ment", "ings", "ing", "ions", "ion",
             "ies", "ied", "ers", "er", "ed", "es", "ly", "s")


def _stem(word: str) -> str:
    """Very small suffix stripper so 'classifying', 'classification' and 'classified' compare equal."""
    for suffix in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            stem = word[: -len(suffix)]
            if suffix in ("ies", "ied"):
                stem += "y"
            return stem.rstrip("e")[:7]
    return word.rstrip("e")[:7]


def _content_terms(tokens: list[str]) -> list[str]:
    words = [_stem(token) for token in tokens if token not in STOPWORDS and len(token) > 2]
    return words + [f"{a}_{b}" for a, b in zip(words, words[1:])]


def _is_credited(sentence: str) -> tuple[bool, str]:
    if _CITATION.search(sentence):
        return True, "cited"
    quoted = sum(len(match.group(1)) for match in _QUOTED.finditer(sentence))
    if quoted and quoted >= 0.5 * len(sentence):
        return True, "quoted"
    return False, ""


class _SourceIndex:
    def __init__(self, sources: list[dict[str, Any]]):
        self.sentences: list[dict[str, Any]] = []
        self.shingle_index: dict[tuple[str, ...], set[int]] = defaultdict(set)
        self.term_index: dict[str, set[int]] = defaultdict(set)
        document_frequency: Counter[str] = Counter()
        for source_id, source in enumerate(sources):
            for paragraph in source.get("paragraphs", []):
                for sentence in split_sentences(str(paragraph.get("text", ""))):
                    tokens = _tokens(sentence)
                    if len(tokens) < MIN_WORDS:
                        continue
                    sid = len(self.sentences)
                    terms = Counter(_content_terms(tokens))
                    self.sentences.append({"source": source_id, "text": sentence, "shingles": _shingles(tokens), "terms": terms})
                    for shingle in self.sentences[-1]["shingles"]:
                        self.shingle_index[shingle].add(sid)
                    for term in terms:
                        self.term_index[term].add(sid)
                    document_frequency.update(terms.keys())
        total = max(1, len(self.sentences))
        self.idf = {term: math.log((1 + total) / (1 + count)) + 1 for term, count in document_frequency.items()}
        for sentence in self.sentences:
            sentence["vector"], sentence["norm"] = self.vectorize(sentence["terms"])

    def vectorize(self, terms: Counter[str]) -> tuple[dict[str, float], float]:
        default_idf = math.log(1 + max(1, len(self.sentences))) + 1
        # Two-word phrases count half, so reordered sentences still score as paraphrases.
        vector = {
            term: (1 + math.log(count)) * self.idf.get(term, default_idf) * (0.5 if "_" in term else 1.0)
            for term, count in terms.items()
        }
        norm = math.sqrt(sum(value * value for value in vector.values())) or 1.0
        return vector, norm

    def best_match(self, sentence: str) -> dict[str, Any] | None:
        tokens = _tokens(sentence)
        if len(tokens) < MIN_WORDS or not self.sentences:
            return None
        shingles = _shingles(tokens)
        best: dict[str, Any] | None = None

        candidates: Counter[int] = Counter()
        for shingle in shingles:
            for sid in self.shingle_index.get(shingle, ()):
                candidates[sid] += 1
        if shingles and candidates:
            sid, shared = candidates.most_common(1)[0]
            containment = shared / len(shingles)
            if containment >= NEAR:
                best = {"sid": sid, "score": containment, "type": "exact" if containment >= EXACT else "near"}

        if best is None or best["type"] != "exact":
            terms = Counter(_content_terms(tokens))
            vector, norm = self.vectorize(terms)
            # Only compare with source sentences that share at least two content terms.
            shared_terms: Counter[int] = Counter()
            for term in terms:
                for sid in self.term_index.get(term, ()):
                    shared_terms[sid] += 1
            for sid, count in shared_terms.items():
                if count < 2:
                    continue
                other = self.sentences[sid]
                dot = sum(value * other["vector"].get(term, 0.0) for term, value in vector.items())
                cosine = dot / (norm * other["norm"])
                if cosine >= PARAPHRASE and (best is None or cosine > best["score"]):
                    best = {"sid": sid, "score": cosine, "type": "paraphrase" if best is None or best["type"] == "paraphrase" else best["type"]}
        return best


def check_similarity(paragraphs: list[dict[str, Any]], sources: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare paper paragraphs with source documents.

    ``paragraphs``: [{"index", "text"}] from the paper.
    ``sources``: [{"name", "paragraphs": [{"text"}]}].
    """
    index = _SourceIndex(sources)
    total_words = 0
    uncredited_words = 0
    credited_words = 0
    per_source_words: Counter[int] = Counter()
    matches: list[dict[str, Any]] = []
    paragraph_results: list[dict[str, Any]] = []

    for paragraph in paragraphs:
        text = str(paragraph.get("text", ""))
        sentence_results = []
        paragraph_words = 0
        paragraph_matched = 0
        for sentence in split_sentences(text):
            words = len(_tokens(sentence))
            paragraph_words += words
            match = index.best_match(sentence)
            if match is None:
                sentence_results.append({"text": sentence, "match": None})
                continue
            credited, credit_reason = _is_credited(sentence)
            source_sentence = index.sentences[match["sid"]]
            record = {
                "paragraph_index": paragraph.get("index"),
                "text": sentence,
                "source_name": sources[source_sentence["source"]].get("name", f"Source {source_sentence['source'] + 1}"),
                "source_index": source_sentence["source"],
                "source_text": source_sentence["text"],
                "score": round(match["score"] * 100),
                "type": match["type"],
                "credited": credited,
                "credit_reason": credit_reason,
                "words": words,
            }
            matches.append(record)
            sentence_results.append({"text": sentence, "match": {key: record[key] for key in ("type", "score", "credited", "source_name")}})
            if credited:
                credited_words += words
            else:
                uncredited_words += words
                paragraph_matched += words
                per_source_words[source_sentence["source"]] += words
        total_words += paragraph_words
        paragraph_results.append({
            "index": paragraph.get("index"),
            "similarity": round(100 * paragraph_matched / paragraph_words) if paragraph_words else 0,
            "sentences": sentence_results,
        })

    def percent(value: int) -> float:
        return round(100 * value / total_words, 1) if total_words else 0.0

    return {
        "similarity_percent": percent(uncredited_words),
        "credited_percent": percent(credited_words),
        "total_words": total_words,
        "matched_words": uncredited_words,
        "source_count": len(sources),
        "sources": [
            {"name": source.get("name", f"Source {i + 1}"), "percent": percent(per_source_words[i]), "words": per_source_words[i]}
            for i, source in enumerate(sources)
        ],
        "matches": sorted(matches, key=lambda item: (item["credited"], -item["score"])),
        "paragraphs": paragraph_results,
        "note": "Similarity is measured only against the sources you uploaded; it is not an internet or database search.",
    }

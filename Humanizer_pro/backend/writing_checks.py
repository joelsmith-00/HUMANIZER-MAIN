"""Writing feedback for academic papers. Every check here reports problems; none rewrites text.

- missing_citations : sentences that state facts, figures or prior work without a citation
- readability       : readability scores, long sentences, passive voice, wordy phrases, repeated words
- consistency       : the same term written different ways (data set / dataset, Fig. / Figure, -ise / -ize)
- abstract_check    : does the abstract state the problem, method, results and conclusion?
- grammar_check     : grammar and spelling via the LanguageTool public API, with offline fallback rules
"""

from __future__ import annotations

import logging
import os
import re
from collections import Counter, defaultdict
from typing import Any

import httpx

from similarity import split_sentences

logger = logging.getLogger(__name__)

_CITATION = re.compile(r"\[\d+(?:\s*[,–-]\s*\d+)*\]|\([A-Z][A-Za-z-]+(?: et al\.| (?:&|and) [A-Z][A-Za-z-]+)?,? \d{4}[a-z]?\)")
_CLAIM_CUES = re.compile(
    r"\b(studies|research(?:ers)? (?:has|have)|it (?:has been|is) (?:shown|reported|known|proven|demonstrated)|"
    r"according to|previous(?:ly)?|prior work|existing (?:work|methods|systems|approaches)|recent(?:ly)? (?:work|studies|advances)|"
    r"widely (?:used|adopted|accepted)|state[- ]of[- ]the[- ]art|literature|reported|proposed by|introduced by|"
    r"survey|statistics show|globally|worldwide|million|billion|according)\b",
    re.IGNORECASE,
)
_NUMBER_FACT = re.compile(r"\b\d+(?:\.\d+)?\s?(?:%|(?:percent|million|billion|crore|lakh)\b)", re.IGNORECASE)
_OWN_WORK = re.compile(r"\b(we|our|this paper|this work|this study|the proposed|in this)\b", re.IGNORECASE)
_PASSIVE = re.compile(r"\b(?:is|are|was|were|be|been|being)\s+(?:\w+ly\s+)?(\w+(?:ed|en|wn|lt|pt|ght))\b", re.IGNORECASE)
_PASSIVE_EXCEPTIONS = {"used", "based", "seen", "given", "taken", "known", "shown"}
WORDY_PHRASES = {
    "in order to": "to",
    "due to the fact that": "because",
    "at this point in time": "now",
    "a large number of": "many",
    "a majority of": "most",
    "has the ability to": "can",
    "is able to": "can",
    "in the event that": "if",
    "with regard to": "about",
    "for the purpose of": "for",
    "it is important to note that": "(delete)",
    "it should be noted that": "(delete)",
    "in spite of the fact that": "although",
    "on a daily basis": "daily",
    "make use of": "use",
    "utilize": "use",
    "utilization": "use",
    "prior to": "before",
    "a number of": "several",
    "in close proximity": "near",
}
_STOP = set("the a an and or of to in for on with by is are was were be this that these those it its as at from which we our their".split())


def missing_citations(paragraphs: list[dict[str, Any]], limit: int = 25) -> list[dict[str, Any]]:
    findings = []
    for paragraph in paragraphs:
        for sentence in split_sentences(str(paragraph.get("text", ""))):
            if _CITATION.search(sentence) or len(sentence.split()) < 6:
                continue
            reasons = []
            if _CLAIM_CUES.search(sentence):
                reasons.append("refers to prior work or general knowledge")
            if _NUMBER_FACT.search(sentence) and not _OWN_WORK.search(sentence):
                reasons.append("states a statistic")
            if reasons:
                findings.append({"paragraph_index": paragraph.get("index"), "sentence": sentence, "reason": " and ".join(reasons)})
                if len(findings) >= limit:
                    return findings
    return findings


def _syllables(word: str) -> int:
    word = word.lower()
    groups = re.findall(r"[aeiouy]+", word)
    count = len(groups)
    if word.endswith("e") and not word.endswith(("le", "ee")) and count > 1:
        count -= 1
    return max(1, count)


def _flesch(words: list[str], sentence_count: int) -> tuple[float, float]:
    """Flesch reading ease and Flesch-Kincaid grade, computed locally (no dictionary download)."""
    if not words:
        return 0.0, 0.0
    words_per_sentence = len(words) / sentence_count
    syllables_per_word = sum(_syllables(word) for word in words) / len(words)
    ease = 206.835 - 1.015 * words_per_sentence - 84.6 * syllables_per_word
    grade = 0.39 * words_per_sentence + 11.8 * syllables_per_word - 15.59
    return round(ease, 1), round(max(0.0, grade), 1)


def readability(text: str) -> dict[str, Any]:
    sentences = split_sentences(text)
    words = re.findall(r"\b[\w'-]+\b", text)
    long_sentences = [s for s in sentences if len(s.split()) > 30]
    passive = []
    for sentence in sentences:
        match = _PASSIVE.search(sentence)
        if match and match.group(1).lower() not in _PASSIVE_EXCEPTIONS:
            passive.append(sentence)
    lowered = text.lower()
    wordy = [{"phrase": phrase, "suggestion": better, "count": lowered.count(phrase)} for phrase, better in WORDY_PHRASES.items() if phrase in lowered]

    repeated = []
    for sentence in sentences:
        counts = Counter(word for word in re.findall(r"[a-z]{5,}", sentence.lower()) if word not in _STOP)
        for word, count in counts.items():
            if count >= 3:
                repeated.append({"word": word, "count": count, "sentence": sentence})
    flesch, grade = _flesch(words, max(1, len(sentences)))
    return {
        "word_count": len(words),
        "sentence_count": len(sentences),
        "average_sentence_words": round(len(words) / len(sentences), 1) if sentences else 0,
        "flesch_reading_ease": flesch,
        "grade_level": grade,
        "long_sentences": long_sentences[:15],
        "long_sentence_count": len(long_sentences),
        "passive_sentences": passive[:15],
        "passive_percent": round(100 * len(passive) / len(sentences), 1) if sentences else 0,
        "wordy_phrases": sorted(wordy, key=lambda item: -item["count"]),
        "repeated_words": repeated[:15],
        "guidance": "Technical papers usually score 20-50 on reading ease. Aim for sentences under 25 words and passive voice under about 30%.",
    }


def consistency(text: str) -> list[dict[str, Any]]:
    findings = []
    lowered = text.lower()

    # Compound terms written joined, hyphenated and spaced (dataset / data-set / data set).
    variants: dict[str, Counter[str]] = defaultdict(Counter)
    token_counts = Counter(re.findall(r"[a-z]+", lowered))
    # Lookahead so overlapping word pairs are all seen ("the data set" yields "the data" and "data set").
    for match in re.finditer(r"(?=\b([a-z]{2,})([- ])([a-z]{2,})\b)", lowered):
        joined = match.group(1) + match.group(3)
        if token_counts.get(joined):
            variants[joined][match.group(1) + match.group(2) + match.group(3)] += 1
    for joined, forms in variants.items():
        forms[joined] += token_counts[joined]
        if len(forms) > 1 and sum(forms.values()) >= 3 and len(joined) >= 6:
            findings.append({"issue": "Same term written differently", "forms": dict(forms), "advice": f"Pick one spelling (for example “{forms.most_common(1)[0][0]}”) and use it throughout."})

    fig_short = len(re.findall(r"\bFig\.\s*\d", text))
    fig_long = len(re.findall(r"\bFigure\s+\d", text))
    if fig_short and fig_long:
        findings.append({"issue": "Figure references mixed", "forms": {"Fig.": fig_short, "Figure": fig_long}, "advice": "IEEE uses “Fig. 1” in text, except “Figure 1” at the start of a sentence."})

    ize = Counter(m.group(0) for m in re.finditer(r"\b\w{3,}iz(?:e|es|ed|ing|ation)\b", lowered))
    ise = Counter(m.group(0) for m in re.finditer(r"\b\w{3,}is(?:e|es|ed|ing|ation)\b", lowered) if not re.search(r"(?:wise|rise|cise|vise|prise|mise|guise|noise|raise|advise|exercise|otherwise|precise|concise|analyse)$", m.group(0)))
    if ize and ise:
        findings.append({"issue": "US and UK spellings mixed", "forms": {"-ize": sum(ize.values()), "-ise": sum(ise.values())}, "advice": "Use one spelling style throughout (IEEE uses US spelling: “organize”, “normalize”)."})
    for us, uk in (("color", "colour"), ("behavior", "behaviour"), ("center", "centre"), ("modeling", "modelling"), ("labeled", "labelled")):
        if re.search(rf"\b{us}", lowered) and re.search(rf"\b{uk}", lowered):
            findings.append({"issue": "US and UK spellings mixed", "forms": {us: lowered.count(us), uk: lowered.count(uk)}, "advice": "Use one spelling style throughout."})

    percent_sign = len(re.findall(r"\d\s?%", text))
    percent_word = len(re.findall(r"\d\s?percent\b", lowered))
    if percent_sign and percent_word:
        findings.append({"issue": "Percentages written two ways", "forms": {"%": percent_sign, "percent": percent_word}, "advice": "Use the % sign with numbers consistently."})
    return findings


_ABSTRACT_PARTS = {
    "problem": (r"\b(problem|challenge|difficult|issue|limitation|need|lack|costly|time[- ]consuming|important|critical|growing)\b", "the problem or motivation"),
    "method": (r"\b(propose|present|develop|design|implement|introduce|use|using|approach|method|system|framework|model|algorithm|architecture)\b", "what you built or the method"),
    "results": (r"\b(result|achiev|accuracy|precision|recall|f1|improv|outperform|reduc|increas|\d+(?:\.\d+)?\s?%|faster|experiment|evaluat)\w*", "results, ideally with numbers"),
    "conclusion": (r"\b(show|demonstrat|conclud|suggest|indicat|enabl|effective|feasible|practical|promising|future)\w*", "a conclusion or significance"),
}


def abstract_check(abstract: str, word_range: tuple[int, int] = (150, 250)) -> dict[str, Any]:
    words = len(re.findall(r"\b[\w'-]+\b", abstract))
    parts = []
    for key, (pattern, label) in _ABSTRACT_PARTS.items():
        found = bool(re.search(pattern, abstract, re.IGNORECASE))
        parts.append({"part": key, "label": label, "found": found})
    issues = []
    if not abstract.strip():
        issues.append("No abstract found.")
    else:
        if not word_range[0] <= words <= word_range[1]:
            issues.append(f"{words} words; aim for {word_range[0]}-{word_range[1]}.")
        if _CITATION.search(abstract):
            issues.append("Remove citations from the abstract.")
        if re.search(r"\b(Fig\.|Figure|Table|Eq\.)\s*\d", abstract, re.IGNORECASE):
            issues.append("Don't refer to figures, tables or equations in the abstract.")
        if re.search(r"\b(?:[A-Z]{2,6})\b", abstract) and not re.search(r"\([A-Z]{2,6}\)", abstract):
            issues.append("Spell out acronyms in the abstract the first time you use them.")
    missing = [part["label"] for part in parts if not part["found"]]
    if abstract.strip() and missing:
        issues.append("Consider adding " + ", ".join(missing) + ".")
    return {"word_count": words, "parts": parts, "issues": issues}


# ---------------------------------------------------------------------------- grammar

LANGUAGETOOL_URL = os.getenv("LANGUAGETOOL_URL", "https://api.languagetool.org/v2/check")
GRAMMAR_MAX_CHARS = 18000


def _fallback_grammar(text: str) -> list[dict[str, Any]]:
    """Small offline rule set used when LanguageTool is unreachable."""
    rules = [
        (r"\b(\w+)\s+\1\b", lambda m: m.group(1), "Repeated word", "duplication"),
        (r"\ba\s+(?=[aeiouAEIOU]\w)(?!(?:uni|use|usu|one|eu|ur)\w*)(\w+)", lambda m: f"an {m.group(1)}", "Use “an” before a vowel sound", "grammar"),
        (r"\ban\s+(?=[b-df-hj-np-tv-zB-DF-HJ-NP-TV-Z])(?!(?:hour|honest|honor|heir|MRI|SVM|FPGA|LSTM|RNN|NLP)\b)(\w+)", lambda m: f"a {m.group(1)}", "Use “a” before a consonant sound", "grammar"),
        (r"\s+([,.;:])", lambda m: m.group(1), "No space before punctuation", "typography"),
        (r"([,;:])(?=[A-Za-z])", lambda m: m.group(1) + " ", "Add a space after punctuation", "typography"),
        (r"(?<=[.!?]\s)([a-z])", lambda m: m.group(1).upper(), "Start the sentence with a capital letter", "grammar"),
        (r" {2,}", lambda m: " ", "Extra spaces", "typography"),
    ]
    matches = []
    for pattern, fix, message, category in rules:
        for match in re.finditer(pattern, text):
            if category == "duplication" and match.group(1).lower() in {"that", "had"}:
                continue
            matches.append({
                "offset": match.start(), "length": match.end() - match.start(), "message": message,
                "replacements": [fix(match)], "category": category, "context": text[max(0, match.start() - 30): match.end() + 30],
            })
    return sorted(matches, key=lambda item: item["offset"])


def grammar_check(text: str, language: str = "en-US", client: httpx.Client | None = None) -> dict[str, Any]:
    text = text[:GRAMMAR_MAX_CHARS]
    try:
        owns_client = client is None
        client = client or httpx.Client(timeout=20)
        try:
            response = client.post(LANGUAGETOOL_URL, data={"text": text, "language": language})
            response.raise_for_status()
            payload = response.json()
        finally:
            if owns_client:
                client.close()
        matches = []
        for item in payload.get("matches", []):
            matches.append({
                "offset": item.get("offset", 0),
                "length": item.get("length", 0),
                "message": item.get("message", ""),
                "replacements": [r.get("value", "") for r in item.get("replacements", [])[:5]],
                "category": (item.get("rule", {}).get("category", {}) or {}).get("name", "").lower() or "grammar",
                "context": (item.get("context", {}) or {}).get("text", ""),
            })
        return {"engine": "languagetool", "matches": matches, "checked_chars": len(text)}
    except Exception as exc:
        logger.warning("LanguageTool unavailable (%s); using offline rules.", type(exc).__name__)
        return {"engine": "offline", "matches": _fallback_grammar(text), "checked_chars": len(text)}


# ------------------------------------------------------------------ figure / table mentions

_ROMAN_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
_FIG_CAPTION = re.compile(r"^\s*(?:Fig\.|Figure)\s*(\d+)\s*[.:]", re.IGNORECASE)
_TABLE_CAPTION = re.compile(r"^\s*TABLE\s+([IVXLC]+|\d+)\b\.?\s*(?:$|[A-Z:.])", re.IGNORECASE)
_FIG_MENTION = re.compile(r"\b(?:Fig\.|Figs\.|Figure|Figures)\s*(\d+)(?:\s*(?:and|,|–|-)\s*(\d+))?", re.IGNORECASE)
_TABLE_MENTION = re.compile(r"\bTables?\s+([IVXLC]+|\d+)\b(?:\s*(?:and|,|–|-)\s*([IVXLC]+|\d+)\b)?")


def _number(token: str) -> int:
    if token.isdigit():
        return int(token)
    total, previous = 0, 0
    for char in reversed(token.upper()):
        value = _ROMAN_VALUES.get(char, 0)
        total = total - value if value < previous else total + value
        previous = max(previous, value)
    return total


def figure_table_mentions(paragraphs: list[dict[str, Any]]) -> dict[str, Any]:
    """Every figure and table should be mentioned in the text, and mentions should point at something that exists.

    Returns captions found, numbers never mentioned, mentions with no caption, and out-of-order first mentions.
    """
    captions = {"figure": {}, "table": {}}
    mentions: dict[str, list[int]] = {"figure": [], "table": []}
    for paragraph in paragraphs:
        text = str(paragraph.get("text", ""))
        is_caption = False
        for kind, pattern in (("figure", _FIG_CAPTION), ("table", _TABLE_CAPTION)):
            match = pattern.match(text)
            if match and len(text) < 400:
                captions[kind].setdefault(_number(match.group(1)), text.strip()[:120])
                is_caption = True
        if is_caption:
            continue
        for kind, pattern in (("figure", _FIG_MENTION), ("table", _TABLE_MENTION)):
            for match in pattern.finditer(text):
                first = _number(match.group(1))
                last = _number(match.group(2)) if match.group(2) else first
                if 0 < first <= last <= first + 20:
                    mentions[kind].extend(range(first, last + 1))
                elif first > 0:
                    mentions[kind].append(first)

    issues = []
    result: dict[str, Any] = {}
    for kind, label in (("figure", "Fig."), ("table", "Table")):
        caption_numbers = sorted(captions[kind])
        mentioned = set(mentions[kind])
        unmentioned = [n for n in caption_numbers if n not in mentioned]
        missing = sorted({n for n in mentioned if n not in captions[kind]}) if caption_numbers else []
        first_order = list(dict.fromkeys(mentions[kind]))
        out_of_order = first_order != sorted(first_order)
        for n in unmentioned:
            issues.append(f"{label} {n} has a caption but is never mentioned in the text.")
        for n in missing:
            issues.append(f"The text mentions {label} {n}, but no caption for it was found.")
        if out_of_order and caption_numbers:
            issues.append(f"{label} numbers are first mentioned out of order ({', '.join(map(str, first_order))}); number them in the order they are first cited.")
        result[f"{kind}s"] = {"captions": caption_numbers, "mentioned": sorted(mentioned), "unmentioned": unmentioned, "missing_caption": missing, "out_of_order": out_of_order and bool(caption_numbers)}
    result["issues"] = issues
    return result

"""Evaluate detector scores against known_human/ and known_ai/ sample folders."""

import argparse
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from document_ingest import chunk_paragraphs, extract_paragraphs
from main import _score_paragraphs


SUPPORTED = {".txt", ".docx"}


def score_file(path: Path) -> float:
    paragraphs = chunk_paragraphs(extract_paragraphs(path.read_bytes(), path.name))
    results = _score_paragraphs(paragraphs)
    return statistics.mean(float(result["ai_likelihood"]) for result in results) if results else 0.0


def best_threshold(human: list[float], ai: list[float]) -> tuple[int, float]:
    best = (0, -1.0)
    for threshold in range(101):
        correct = sum(score < threshold for score in human) + sum(score >= threshold for score in ai)
        total = len(human) + len(ai)
        accuracy = correct / total if total else 0.0
        if accuracy > best[1]:
            best = (threshold, accuracy)
    return best


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", nargs="?", type=Path, default=Path("."))
    args = parser.parse_args()
    classes = {
        "known_human": sorted(path for path in (args.root / "known_human").glob("*") if path.suffix.lower() in SUPPORTED),
        "known_ai": sorted(path for path in (args.root / "known_ai").glob("*") if path.suffix.lower() in SUPPORTED),
    }
    scores = {label: [score_file(path) for path in paths] for label, paths in classes.items()}
    if not scores["known_human"] or not scores["known_ai"]:
        raise SystemExit("Both known_human/ and known_ai/ must contain at least one .txt or .docx file.")

    human = scores["known_human"]
    ai = scores["known_ai"]
    lower = max(min(human), min(ai))
    upper = min(max(human), max(ai))
    threshold, accuracy = best_threshold(human, ai)
    print(f"known_human files: {len(human)}")
    print(f"known_ai files: {len(ai)}")
    print(f"known_human mean document score: {statistics.mean(human):.2f}")
    print(f"known_ai mean document score: {statistics.mean(ai):.2f}")
    print(f"score overlap: {'yes' if lower <= upper else 'no'} ({lower:.2f} to {upper:.2f})")
    print(f"best separating threshold: {threshold} ({accuracy:.1%} accuracy on these samples)")


if __name__ == "__main__":
    main()

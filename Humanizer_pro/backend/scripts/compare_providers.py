"""Compare configured rewrite providers without changing production thresholds."""

from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path

from dotenv import load_dotenv

from llm import get_router
from main import _protect_factual_tokens, _restore_factual_tokens, _rewrite_matches_original


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("sample", type=Path)
    args = parser.parse_args()
    load_dotenv()
    paragraphs = [line.strip() for line in args.sample.read_text(encoding="utf-8").split("\n\n") if line.strip()][:20]
    router = get_router()
    providers = router.providers("rewrite")
    for provider in providers:
        original = router.providers
        router.providers = lambda _task, selected=provider: [selected]
        accepted = 0
        unchanged = 0
        ratios = []
        latencies = []
        for index, paragraph in enumerate(paragraphs):
            masked, replacements = _protect_factual_tokens(paragraph)
            prompt = f'Rewrite this paragraph and return only JSON: {{"id": {index}, "text": "..."}}\nParagraph: {masked}'
            started = time.perf_counter()
            try:
                text, used = router.generate_json("rewrite", prompt)
                item = json.loads(text.strip().removeprefix("```json").removesuffix("```").strip())
                candidate = item[0]["text"] if isinstance(item, list) else item.get("text", "")
                restored = _restore_factual_tokens(candidate, replacements)
                valid, _, _ = _rewrite_matches_original(masked, candidate)
                if valid and restored:
                    accepted += 1
                    unchanged += int(restored.strip() == paragraph.strip())
                    ratios.append(len(restored) / max(1, len(paragraph)))
            except Exception:
                pass
            latencies.append(time.perf_counter() - started)
        router.providers = original
        print(json.dumps({
            "provider": provider,
            "acceptance_rate": accepted / max(1, len(paragraphs)),
            "average_latency_seconds": statistics.mean(latencies) if latencies else 0,
            "average_length_ratio": statistics.mean(ratios) if ratios else 0,
            "unchanged_paragraphs": unchanged,
            "estimated_tokens": sum(len(item.split()) for item in paragraphs),
        }, indent=2))


if __name__ == "__main__":
    main()

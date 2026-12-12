"""Standalone diagnostic for the configured Gemini API key and model."""

import os
import traceback
from importlib.metadata import version
from pathlib import Path

from dotenv import load_dotenv
from google import genai


BACKEND_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(BACKEND_ROOT / ".env")

API_KEY = os.environ.get("GEMINI_API_KEY", "")
MASKED_KEY = f"{API_KEY[:6]}...{API_KEY[-4:]}" if len(API_KEY) >= 10 else "<empty-or-placeholder>"
MODEL_NAME = "gemini-3.5-flash-lite"

print(f"GEMINI_API_KEY: {MASKED_KEY}")
print(f"google-genai version: {version('google-genai')}")
print(f"Model: {MODEL_NAME}")

if not API_KEY or any(marker in API_KEY.lower() for marker in ("placeholder", "replace-with", "your-")):
    raise SystemExit("GEMINI_API_KEY is empty or still a placeholder; fill backend/.env and rerun.")

client = genai.Client(api_key=API_KEY)
try:
    response = client.models.generate_content(model=MODEL_NAME, contents="Say hello.")
    print("Gemini response:")
    print(response.text)
except Exception as exc:
    print(f"Gemini call failed: {type(exc).__name__}: {exc}")
    traceback_text = traceback.format_exc().replace(API_KEY, "[REDACTED]")
    print(traceback_text)
    raise SystemExit(1) from exc

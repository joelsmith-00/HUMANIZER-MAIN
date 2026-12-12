import os
import sys
import tempfile
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

# Keep test jobs and drafts out of the real store, and never rate-limit the test client.
os.environ.setdefault("JOB_STORE_DIR", tempfile.mkdtemp(prefix="humanizer-test-store-"))
os.environ.setdefault("RATE_LIMIT_PER_MINUTE", "0")
os.environ.setdefault("RATE_LIMIT_PER_DAY", "0")

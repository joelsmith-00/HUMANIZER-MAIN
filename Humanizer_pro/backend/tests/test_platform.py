"""Rate limiting, the disk-backed job store, and paper-draft ownership."""

import os
import tempfile
import unittest

from fastapi.testclient import TestClient

import main
from job_store import RecordStore, evict_expired
from rate_limit import RateLimiter, RateLimitExceeded


class RateLimiterTests(unittest.TestCase):
    def test_minute_and_day_windows(self):
        now = [1000.0]
        limiter = RateLimiter(clock=lambda: now[0])
        limiter.check("u", per_minute=2, per_day=3)
        limiter.check("u", per_minute=2, per_day=3)
        with self.assertRaises(RateLimitExceeded) as minute:
            limiter.check("u", per_minute=2, per_day=3)
        self.assertEqual(minute.exception.window, "minute")
        self.assertEqual(minute.exception.retry_after, 60)
        limiter.check("other", per_minute=2, per_day=3)  # users are independent

        now[0] += 61
        limiter.check("u", per_minute=2, per_day=3)
        with self.assertRaises(RateLimitExceeded) as day:
            limiter.check("u", per_minute=2, per_day=3)
        self.assertEqual(day.exception.window, "day")

    def test_zero_disables_limits(self):
        limiter = RateLimiter()
        for _ in range(50):
            limiter.check("u", per_minute=0, per_day=0)

    def test_endpoint_returns_429_with_retry_after(self):
        original_override = main.app.dependency_overrides.get(main.get_current_user)
        original_env = os.environ.get("RATE_LIMIT_PER_MINUTE")
        main.app.dependency_overrides[main.get_current_user] = lambda: {"id": "rate-test"}
        os.environ["RATE_LIMIT_PER_MINUTE"] = "1"
        main.limiter.reset()
        try:
            client = TestClient(main.app)
            first = client.post("/api/analyze", files={"file": ("a.exe", b"x", "application/octet-stream")})
            self.assertEqual(first.status_code, 400)  # passes the limiter, fails validation
            second = client.post("/api/analyze", files={"file": ("a.exe", b"x", "application/octet-stream")})
            self.assertEqual(second.status_code, 429)
            self.assertEqual(second.json()["error_code"], "RATE_LIMITED")
            self.assertIn("Retry-After", second.headers)
        finally:
            main.limiter.reset()
            if original_env is None:
                os.environ.pop("RATE_LIMIT_PER_MINUTE", None)
            else:
                os.environ["RATE_LIMIT_PER_MINUTE"] = original_env
            if original_override is None:
                main.app.dependency_overrides.pop(main.get_current_user, None)
            else:
                main.app.dependency_overrides[main.get_current_user] = original_override


class RecordStoreTests(unittest.TestCase):
    def test_round_trip_bytes_and_eviction(self):
        with tempfile.TemporaryDirectory() as directory:
            store = RecordStore("jobs", base_dir=directory)
            store.save("job-1", {"status": "done", "output": b"\x00\x01docx", "nested": [{"img": b"png"}], "expires_at": 10})
            store.save("job-2", {"status": "done", "expires_at": 10_000_000_000})
            store.save("../escape", {"status": "bad"})  # unsafe ids are ignored

            reloaded = RecordStore("jobs", base_dir=directory).load_all()
            self.assertEqual(set(reloaded), {"job-1", "job-2"})
            self.assertEqual(reloaded["job-1"]["output"], b"\x00\x01docx")
            self.assertEqual(reloaded["job-1"]["nested"][0]["img"], b"png")

            removed = evict_expired(reloaded, store, now=100)
            self.assertEqual(removed, ["job-1"])
            self.assertEqual(set(store.load_all()), {"job-2"})


class JobRestartTests(unittest.TestCase):
    def test_running_jobs_are_marked_failed_after_restart(self):
        main._job_store.save("restart-running", {"job_id": "restart-running", "user_id": "u", "status": "running"})
        main._job_store.save("restart-done", {"job_id": "restart-done", "user_id": "u", "status": "done", "output": b"doc", "expires_at": 10_000_000_000})
        try:
            jobs = main._load_persisted_jobs()
            self.assertEqual(jobs["restart-running"]["status"], "failed")
            self.assertEqual(jobs["restart-running"]["error_code"], "SERVER_RESTARTED")
            self.assertEqual(jobs["restart-done"]["output"], b"doc")
        finally:
            main._job_store.delete("restart-running")
            main._job_store.delete("restart-done")


class PaperDraftOwnershipTests(unittest.TestCase):
    def setUp(self):
        self.original_override = main.app.dependency_overrides.get(main.get_current_user)
        self.original_plan = main._gemini_paper_plan
        self.original_history = main._record_document_history
        self.user = {"id": "owner"}
        main.app.dependency_overrides[main.get_current_user] = lambda: self.user
        main._gemini_paper_plan = lambda raw, spec, pages: {
            "sections": [{"heading": heading, "content": f"{heading} text."} for heading in spec["sections"]]
        }
        main._record_document_history = lambda **kwargs: None
        self.client = TestClient(main.app)

    def tearDown(self):
        main._gemini_paper_plan = self.original_plan
        main._record_document_history = self.original_history
        if self.original_override is None:
            main.app.dependency_overrides.pop(main.get_current_user, None)
        else:
            main.app.dependency_overrides[main.get_current_user] = self.original_override

    def test_only_the_owner_can_finalize_a_draft(self):
        response = self.client.post("/api/generate-paper-draft", data={
            "title": "A Study",
            "authors": '[{"name": "A", "department": "D", "university": "U", "email": "a@u.edu"}]',
            "raw_content": "Notes about the project.",
            "publisher_format": "ieee",
            "target_pages": "4",
            "references": "[]",
            "keywords": "zeta, alpha",
            "acknowledgment": "We thank our guide.",
        })
        self.assertEqual(response.status_code, 200, response.text)
        draft_id = response.json()["draft_id"]
        draft = main.PAPER_DRAFTS[draft_id]
        self.assertEqual(draft["user_id"], "owner")
        index_terms = next(s for s in draft["sections"] if s["heading"] == "Index Terms")
        self.assertEqual(index_terms["content"], "Alpha, zeta")
        self.assertIn("Acknowledgment", [s["heading"] for s in draft["sections"]])
        self.assertIn(draft_id, main._draft_store.load_all())

        self.user = {"id": "someone-else"}
        stolen = self.client.post("/api/finalize-paper", json={"draft_id": draft_id, "humanize": False})
        self.assertEqual(stolen.status_code, 404)

        self.user = {"id": "owner"}
        owned = self.client.post("/api/finalize-paper", json={"draft_id": draft_id, "humanize": False})
        self.assertEqual(owned.status_code, 200)
        self.assertGreater(len(owned.content), 1000)


if __name__ == "__main__":
    unittest.main()

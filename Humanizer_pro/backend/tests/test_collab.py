"""Version compare and guide review links (local store)."""

import time
import unittest

from fastapi.testclient import TestClient

import main
from collab import clean_comment, compare_paragraphs, is_expired


class CompareTests(unittest.TestCase):
    def test_changed_added_removed(self):
        old = ["Intro text stays.", "The model reached 90% accuracy on the test set.", "This paragraph is removed entirely."]
        new = ["Intro text stays.", "The model reached 94% accuracy on the test set.", "A brand new closing paragraph."]
        result = compare_paragraphs(old, new)
        types = [row["type"] for row in result["rows"]]
        self.assertEqual(types[0], "same")
        self.assertEqual(types[1], "changed")
        self.assertIn("removed", types)
        self.assertIn("added", types)
        segments = result["rows"][1]["segments"]
        self.assertIn({"type": "removed", "text": "90%"}, segments)
        self.assertIn({"type": "added", "text": "94%"}, segments)
        self.assertEqual(result["stats"]["same"], 1)

    def test_identical(self):
        result = compare_paragraphs(["a b", "c"], ["a b", "c"])
        self.assertEqual(result["stats"]["changed"] + result["stats"]["added"] + result["stats"]["removed"], 0)


class ReviewHelpersTests(unittest.TestCase):
    def test_clean_comment(self):
        self.assertEqual(clean_comment("  Dr.   Rao ", " Good. "), ("Dr. Rao", "Good."))
        self.assertEqual(clean_comment("", "x")[0], "Guide")
        with self.assertRaises(ValueError):
            clean_comment("a", "   ")
        with self.assertRaises(ValueError):
            clean_comment("a", "x" * 2001)

    def test_is_expired(self):
        past = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 60))
        future = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() + 3600))
        self.assertTrue(is_expired({"expires_at": past}))
        self.assertFalse(is_expired({"expires_at": future}))


class ReviewApiTests(unittest.TestCase):
    def setUp(self):
        self.original_override = main.app.dependency_overrides.get(main.get_current_user)
        self.user = {"id": "student-1"}
        main.app.dependency_overrides[main.get_current_user] = lambda: self.user
        main.limiter.reset()
        self.client = TestClient(main.app)

    def tearDown(self):
        main.limiter.reset()
        if self.original_override is None:
            main.app.dependency_overrides.pop(main.get_current_user, None)
        else:
            main.app.dependency_overrides[main.get_current_user] = self.original_override

    def test_share_comment_and_ownership(self):
        text = b"My Paper\n\nAbstract: We study X.\n\nI. Introduction\n\nX matters."
        created = self.client.post("/api/reviews", files={"file": ("paper.txt", text, "text/plain")}, data={"title": "Draft 1"})
        self.assertEqual(created.status_code, 200, created.text)
        token, review_id = created.json()["token"], created.json()["id"]

        public = self.client.get(f"/api/review/{token}")
        self.assertEqual(public.status_code, 200)
        self.assertEqual(public.json()["title"], "Draft 1")
        self.assertNotIn("owner_id", public.json())

        comment = self.client.post(f"/api/review/{token}/comments", json={"paragraph_index": 3, "author_name": "Guide", "body": "Cite a source here."})
        self.assertEqual(comment.status_code, 200, comment.text)
        bad_index = self.client.post(f"/api/review/{token}/comments", json={"paragraph_index": 99, "body": "x"})
        self.assertEqual(bad_index.status_code, 400)
        self.assertEqual(self.client.get("/api/review/not-a-real-token-123456").status_code, 404)

        listed = self.client.get("/api/reviews").json()["reviews"]
        self.assertEqual(next(r for r in listed if r["id"] == review_id)["comment_count"], 1)
        own = self.client.get(f"/api/reviews/{review_id}").json()
        self.assertEqual(own["comments"][0]["body"], "Cite a source here.")

        self.user = {"id": "someone-else"}
        self.assertEqual(self.client.get(f"/api/reviews/{review_id}").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/reviews/{review_id}").status_code, 404)

        self.user = {"id": "student-1"}
        self.assertEqual(self.client.delete(f"/api/reviews/{review_id}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/review/{token}").status_code, 404)

    def test_comment_rate_limit_by_ip(self):
        created = self.client.post("/api/reviews", files={"file": ("p.txt", b"One.\n\nTwo.", "text/plain")}).json()
        statuses = [
            self.client.post(f"/api/review/{created['token']}/comments", json={"paragraph_index": 0, "body": f"c{i}"}).status_code
            for i in range(11)
        ]
        self.assertEqual(statuses[:10], [200] * 10)
        self.assertEqual(statuses[10], 429)

    def test_compare_endpoint(self):
        response = self.client.post("/api/compare", files={
            "old_file": ("v1.txt", b"Same.\n\nOld result 90%.", "text/plain"),
            "new_file": ("v2.txt", b"Same.\n\nOld result 94%.\n\nNew part.", "text/plain"),
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["stats"]["changed"], 1)
        self.assertEqual(response.json()["stats"]["added"], 1)
        missing = self.client.post("/api/compare", files={"old_file": ("v1.txt", b"x", "text/plain")})
        self.assertEqual(missing.status_code, 400)


if __name__ == "__main__":
    unittest.main()

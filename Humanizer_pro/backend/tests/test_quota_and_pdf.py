"""Tool usage limit, PDF tools and the admin user list."""

import io
import os
import tempfile
import unittest
import zipfile

import pymupdf
from fastapi.testclient import TestClient

import main
import pdf_tools
from job_store import RecordStore
from pdf_tools import PdfToolError, parse_pages
from tool_quota import QuotaExceeded, ToolQuota, quota, wait_message
from user_directory import UserDirectory, merge_with_profiles


def make_pdf(pages=3, label="P"):
    document = pymupdf.open()
    for number in range(pages):
        page = document.new_page()
        page.insert_text((72, 72), f"{label}{number + 1}")
    data = document.tobytes()
    document.close()
    return data


def page_texts(data):
    with pymupdf.open(stream=data, filetype="pdf") as document:
        return [page.get_text().strip().splitlines()[0] if page.get_text().strip() else "" for page in document]


def png_bytes(width=40, height=20):
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, width, height), False)
    pixmap.clear_with(200)
    return pixmap.tobytes("png")


class ToolQuotaTests(unittest.TestCase):
    def test_three_uses_then_wait(self):
        limiter = ToolQuota(limit=3, window_seconds=3600)
        for _ in range(3):
            limiter.reserve("u1", "slides")
        with self.assertRaises(QuotaExceeded) as caught:
            limiter.reserve("u1", "slides")
        self.assertGreater(caught.exception.retry_after, 3500)
        limiter.reserve("u1", "poster")  # other tools are counted separately
        limiter.reserve("u2", "slides")  # and so are other users

    def test_released_use_is_given_back(self):
        limiter = ToolQuota(limit=1, window_seconds=3600)
        stamp = limiter.reserve("u1", "compare")
        limiter.release("u1", "compare", stamp)
        limiter.reserve("u1", "compare")
        self.assertEqual(limiter.status("u1")["compare"]["remaining"], 0)

    def test_window_expires(self):
        limiter = ToolQuota(limit=1, window_seconds=1)
        stamp = limiter.reserve("u1", "compare")
        limiter._uses[("u1", "compare")][0] = stamp - 2
        limiter.reserve("u1", "compare")

    def test_wait_message(self):
        self.assertEqual(wait_message("Slides", 3, 61), "You've used Slides 3 times in the last hour. Please wait 2 minutes and try again.")
        self.assertIn("1 minute and", wait_message("Slides", 3, 30))


class QuotaApiTests(unittest.TestCase):
    def setUp(self):
        self.saved_override = main.app.dependency_overrides.get(main.get_current_user)
        self.saved_admins = os.environ.get("ADMIN_EMAILS")
        os.environ["ADMIN_EMAILS"] = "admin@college.edu"
        self.user = {"id": "student-1", "email": "student@college.edu", "name": "Asha"}
        main.app.dependency_overrides[main.get_current_user] = lambda: self.user
        self.client = TestClient(main.app)

    def tearDown(self):
        if self.saved_override is None:
            main.app.dependency_overrides.pop(main.get_current_user, None)
        else:
            main.app.dependency_overrides[main.get_current_user] = self.saved_override
        if self.saved_admins is None:
            os.environ.pop("ADMIN_EMAILS", None)
        else:
            os.environ["ADMIN_EMAILS"] = self.saved_admins

    def compress(self):
        return self.client.post("/api/pdf/compress", files={"files": ("a.pdf", make_pdf(), "application/pdf")})

    def test_fourth_use_in_an_hour_is_refused(self):
        for _ in range(3):
            self.assertEqual(self.compress().status_code, 200)
        refused = self.compress()
        self.assertEqual(refused.status_code, 429)
        self.assertIn("Retry-After", refused.headers)
        self.assertIn("Compress PDF 3 times in the last hour", refused.json()["message"])
        usage = self.client.get("/api/usage/me").json()
        self.assertEqual(usage["tools"]["pdf-compress"]["remaining"], 0)
        self.assertGreater(usage["tools"]["pdf-compress"]["reset_in"], 0)
        self.assertEqual(usage["tools"]["pdf-merge"]["remaining"], 3)

    def test_failed_requests_do_not_use_up_tries(self):
        for _ in range(5):
            bad = self.client.post("/api/pdf/compress", files={"files": ("a.pdf", b"not a pdf", "application/pdf")})
            self.assertEqual(bad.status_code, 400)
        self.assertEqual(self.client.get("/api/usage/me").json()["tools"]["pdf-compress"]["remaining"], 3)

    def test_admins_are_not_limited(self):
        self.user = {"id": "admin-1", "email": "admin@college.edu", "name": "Admin"}
        for _ in range(5):
            self.assertEqual(self.compress().status_code, 200)
        self.assertTrue(self.client.get("/api/usage/me").json()["unlimited"])

    def test_check_format_is_limited(self):
        files = {"file": ("p.txt", b"Title\n\nAbstract\nThis paper studies things.", "text/plain")}
        for _ in range(3):
            self.assertEqual(self.client.post("/api/check-format", files=files).status_code, 200)
        self.assertEqual(self.client.post("/api/check-format", files=files).status_code, 429)


class PdfToolTests(unittest.TestCase):
    def test_parse_pages(self):
        self.assertEqual(parse_pages("1, 3-4, 6-", 7), [0, 2, 3, 5, 6])
        self.assertEqual(parse_pages("3-1", 3), [2, 1, 0])
        self.assertEqual(parse_pages("last", 4), [3])
        self.assertEqual(parse_pages("all", 2), [0, 1])
        with self.assertRaisesRegex(PdfToolError, "This PDF has 3 pages"):
            parse_pages("5", 3)
        with self.assertRaises(PdfToolError):
            parse_pages("abc", 3)

    def test_merge_remove_extract_reorder(self):
        merged = pdf_tools.merge([("a.pdf", make_pdf(2, "A")), ("b.pdf", make_pdf(2, "B"))])
        self.assertEqual(page_texts(merged), ["A1", "A2", "B1", "B2"])
        self.assertEqual(page_texts(pdf_tools.remove_pages(merged, "2-3")), ["A1", "B2"])
        self.assertEqual(page_texts(pdf_tools.extract_pages(merged, "4,1")), ["B2", "A1"])
        self.assertEqual(page_texts(pdf_tools.reorder_pages(merged, "4,3,2,1")), ["B2", "B1", "A2", "A1"])
        with self.assertRaisesRegex(PdfToolError, "missing 4"):
            pdf_tools.reorder_pages(merged, "1,2,3")
        with self.assertRaisesRegex(PdfToolError, "at least one"):
            pdf_tools.remove_pages(merged, "all")
        with self.assertRaisesRegex(PdfToolError, "two PDFs"):
            pdf_tools.merge([("a.pdf", make_pdf())])

    def test_split(self):
        archive = zipfile.ZipFile(io.BytesIO(pdf_tools.split(make_pdf(5), "every", "2", "paper")))
        self.assertEqual(sorted(archive.namelist()), ["paper_part01_pages_1-2.pdf", "paper_part02_pages_3-4.pdf", "paper_part03_pages_5.pdf"])
        ranges = zipfile.ZipFile(io.BytesIO(pdf_tools.split(make_pdf(5), "ranges", "1-2, 3-", "paper")))
        self.assertEqual(len(ranges.namelist()), 2)

    def test_insert_rotate_numbers_watermark_compress(self):
        base = make_pdf(2, "A")
        with_pdf = pdf_tools.insert_pages(base, 1, other=make_pdf(1, "X"))
        self.assertEqual(page_texts(with_pdf), ["A1", "X1", "A2"])
        with_blank = pdf_tools.insert_pages(base, 0, blank_count=2)
        self.assertEqual(page_texts(with_blank), ["", "", "A1", "A2"])
        with pymupdf.open(stream=pdf_tools.rotate_pages(base, "2", 90), filetype="pdf") as rotated:
            self.assertEqual([page.rotation for page in rotated], [0, 90])
        numbered = pdf_tools.add_page_numbers(base, "bottom-right", 5, False, "Page {n} of {total}")
        with pymupdf.open(stream=numbered, filetype="pdf") as document:
            self.assertIn("Page 6 of 2", document[1].get_text())
        marked = pdf_tools.add_watermark(base, "DRAFT")
        with pymupdf.open(stream=marked, filetype="pdf") as document:
            self.assertIn("DRAFT", document[0].get_text())
        with pymupdf.open(stream=pdf_tools.compress(base), filetype="pdf") as document:
            self.assertEqual(document.page_count, 2)

    def test_images_to_pdf(self):
        output = pdf_tools.images_to_pdf([("a.png", png_bytes(80, 40)), ("b.png", png_bytes(40, 80))], "a4")
        with pymupdf.open(stream=output, filetype="pdf") as document:
            self.assertEqual(document.page_count, 2)
            self.assertGreater(document[0].rect.width, document[0].rect.height)  # landscape image -> landscape page
        with self.assertRaises(PdfToolError):
            pdf_tools.images_to_pdf([("a.png", b"nope")])

    def test_password_protected_pdf_is_refused(self):
        document = pymupdf.open()
        document.new_page()
        data = document.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y")
        with self.assertRaisesRegex(PdfToolError, "password"):
            pdf_tools.compress(data)


class UserListTests(unittest.TestCase):
    def test_directory_keeps_names_across_restarts(self):
        with tempfile.TemporaryDirectory() as folder:
            first = UserDirectory(RecordStore("users", folder))
            first.note("u1", name="Asha Kumar", role="Student")
            first.count_use("u1")
            second = UserDirectory(RecordStore("users", folder))
            [record] = second.all()
            self.assertEqual((record["name"], record["role"], record["tool_uses"]), ("Asha Kumar", "Student", 1))

    def test_merge_shows_names_only(self):
        users = merge_with_profiles(
            [{"id": "u1", "name": "", "role": "", "first_seen": 1.0, "last_seen": 2.0, "tool_uses": 4}],
            [{"id": "u1", "full_name": "Ravi", "role": "Faculty", "created_at": "2026-01-01", "email": "r@x.in", "phone": "+91"},
             {"id": "u2", "full_name": "", "role": "Student", "created_at": "2026-02-01"}],
        )
        self.assertEqual([user["name"] for user in users], ["Ravi", "Unnamed user"])
        self.assertEqual(users[0]["tool_uses"], 4)
        self.assertNotIn("email", users[0])
        self.assertNotIn("phone", users[0])

    def test_admin_endpoint(self):
        saved_override = main.app.dependency_overrides.get(main.get_current_user)
        saved_admins = os.environ.get("ADMIN_EMAILS")
        os.environ["ADMIN_EMAILS"] = "admin@college.edu"
        client = TestClient(main.app)
        try:
            main.app.dependency_overrides[main.get_current_user] = lambda: {"id": "s", "email": "s@college.edu"}
            self.assertEqual(client.get("/api/admin/users").status_code, 403)
            main.app.dependency_overrides[main.get_current_user] = lambda: {"id": "a", "email": "admin@college.edu"}
            main.user_directory.note("listed-user", name="Meena", role="Student")
            body = client.get("/api/admin/users").json()
            self.assertIn("Meena", [user["name"] for user in body["users"]])
            self.assertTrue(all("email" not in user for user in body["users"]))
        finally:
            if saved_override is None:
                main.app.dependency_overrides.pop(main.get_current_user, None)
            else:
                main.app.dependency_overrides[main.get_current_user] = saved_override
            if saved_admins is None:
                os.environ.pop("ADMIN_EMAILS", None)
            else:
                os.environ["ADMIN_EMAILS"] = saved_admins

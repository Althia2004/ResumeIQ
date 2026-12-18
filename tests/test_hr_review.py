import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from database import db
from hr import portal
from ml import inference


class ReviewTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(db, "DB_PATH", Path(directory) / "test.db"))
        db.initialize()

    def add(self, i, job=1):
        return db.create_application(job, f"Example {i}", f"{i}@example.test",
                                     "sample.pdf", "sample.pdf", "Data analyst")

    def test_page_boundaries(self):
        for n in range(26):
            if n:
                self.add(n)
            if n not in (0, 1, 10, 11, 20, 25):
                continue
            ids = []
            last = max(1, (n + 9) // 10)
            for page in range(1, last + 1):
                _, _, selection, summary, numbers, prev, following = portal.load_queue(
                    "", "", "", "", None, page)
                self.assertEqual(numbers["value"], str(page))
                self.assertEqual(prev["interactive"], page > 1)
                self.assertEqual(following["interactive"], page < last)
                start = (page - 1) * 10 + 1 if n else 0
                self.assertIn(f"Showing {start}–{min(n, page * 10)} of {n} applicants", summary)
                ids.extend(int(key) for _, key in selection["choices"])
            self.assertEqual(ids, list(range(n, 0, -1)))

    def test_filters_selection_and_status(self):
        for i in range(1, 26):
            key = self.add(i, 2 if i == 25 else 1)
            if i % 2 == 0 or i == 25:
                db.save_screening(key, inference.MODEL_ID, inference.MODEL_VERSION, fit_label="Good Fit")
        filters = ("EXAMPLE", "1", "Good Fit", "Submitted")
        page = portal.load_queue(*filters, "4", 2)
        self.assertEqual(page[2]["value"], "4")
        self.assertIn("of 12 applicants", page[3])
        self.assertIn("Example 4", portal.profile("4")[0])
        for key in ("4", "2"):
            portal.save_status(key, "Under Review")
        page = portal.load_queue(*filters, "4", 2)
        self.assertEqual(page[4]["value"], "1")
        self.assertIsNone(page[2]["value"])
        self.assertEqual(db.applicant_page("app-0004", "", "", "Under Review", 1)[1], 1)
        self.assertEqual(db.applicant_page("", "", "Not screened", "", 1)[1], 12)

    def test_score_mapping_and_read_only_display(self):
        key = self.add(1)
        for i, label in enumerate(inference.FIT_LABELS):
            db.save_screening(key, inference.MODEL_ID, inference.MODEL_VERSION, fit_label=label)
            before = db.get_application(key)
            scores = [-1., -1., -1.]
            scores[i] = 1.
            with patch.object(inference, "_prediction", return_value={"label": label, "decision_scores": scores}):
                html = portal.screening(key)
            shares = re.findall(r'aria-label="(.*?) normalized decision-score share" value="(\d+)"', html)
            self.assertEqual([name for name, _ in shares], list(inference.FIT_LABELS))
            self.assertEqual(sum(int(value) for _, value in shares), 1000)
            self.assertEqual(int(shares[i][1]), 787)
            self.assertEqual(before, db.get_application(key))
        with patch.object(inference, "_prediction", return_value={"label": "Good Fit"}):
            self.assertIn("unavailable", portal.screening(key))
        db.save_screening(key, inference.MODEL_ID, "old", fit_label="Good Fit")
        self.assertNotIn("<progress", portal.screening(key))

"""SPEC section 6: the accuracy report's counting.

What the code must offer, in doc_extract/score.py:
  score(items) -> dict of counts. Each item is one value of one document:
      {"shape": "text" | "amount" | "number" | "date", "key": text or None,
       "runs": [{"value": text or None, "state": state}, ...]}
  share_range(right, total) -> (low, high), the 95% range as shares
  most_missed(sure) -> the highest true share of missed errors that zero found still allows (rule of three)
"""
import importlib
import unittest


def item(key, *values, state="Sure", shape="text"):
    return {"shape": shape, "key": key, "runs": [{"value": v, "state": state} for v in values]}


class Scoring(unittest.TestCase):
    def setUp(self):
        self.s = importlib.import_module("doc_extract.score")

    def test_a_value_with_no_run_is_refused(self):
        with self.assertRaises(ValueError):
            self.s.score([{"shape": "text", "key": "A", "runs": []}])

    def test_anything_written_where_the_page_is_blank_is_invented(self):
        out = self.s.score([item(None, "18G,500", "18G,500", "18G,500", shape="amount")])
        self.assertEqual((out["right"], out["invented"], out["missed"]), (0, 1, [0]))

    def test_an_answer_key_that_cannot_be_read_is_refused(self):
        with self.assertRaises(ValueError):
            self.s.score([item("14/10/2026", "2026-10-14", "2026-10-14", "2026-10-14", shape="date")])

    def test_an_item_read_fewer_times_than_the_others_is_refused(self):
        with self.assertRaises(ValueError):
            self.s.score([item("36", "36")])
        self.assertEqual(self.s.score([item("36", "36")], runs=1)["right"], 1)

    def test_whole_documents_are_counted(self):
        items = [{**item("A", "A", "A", "A"), "doc": "one"}, {**item("B", "B", "B", "B"), "doc": "one"},
                 {**item("C", "C", "C", "C", state="Needs a check"), "doc": "two"},
                 {**item("D", "E", "E", "E"), "doc": "three"}, {**item("F", "F", "F", "F"), "doc": "three"}]
        out = self.s.score(items)
        self.assertEqual((out["documents"], out["documents_right"], out["documents_no_person"]), (3, 2, 2))

    def test_right_only_if_all_three_runs_are_right(self):
        out = self.s.score([item("36", "36", "36", "36"), item("36", "36", "36", "38")])
        self.assertEqual((out["total"], out["right"], out["wrong"]), (2, 1, 1))

    def test_wrong_missing_and_invented_are_counted_apart(self):
        out = self.s.score([item("A", "B", "B", "B"), item("A", None, None, None, state="Blank"),
                            item(None, "A", "A", "A"), item(None, None, None, None, state="Blank")])
        self.assertEqual((out["right"], out["wrong"], out["missing"], out["invented"]), (1, 1, 1, 1))

    def test_a_wrong_run_counts_as_wrong_even_if_another_run_left_it_blank(self):
        out = self.s.score([item("36", "38", None, "36")])
        self.assertEqual((out["wrong"], out["missing"]), (1, 0))

    def test_a_right_blank_counts_and_the_score_is_also_given_without_blanks(self):
        out = self.s.score([item(None, None, None, None, state="Blank"), item("A", "A", "A", "A"),
                            item("A", "B", "B", "B")])
        self.assertEqual((out["right"], out["total"]), (2, 3))
        self.assertEqual((out["right_shown"], out["total_shown"]), (1, 2))

    def test_tidying_never_gives_part_credit(self):
        cases = (("amount", "2,337.60", "2337.6", True), ("amount", "2,337.60", "2,337.61", False),
                 ("amount", "-45.00", "45.00", False), ("date", "2026-10-14", "14 Oct 2026", True),
                 ("date", "2026-10-14", "2026-10-15", False), ("text", "Odile Tennick", "Odile  Tennick", True),
                 ("text", "Odile Tennick", "O. Tennick", False), ("text", "LM-20417", "LM-2O417", False))
        for shape, key, read, right in cases:
            with self.subTest(key=key, read=read):
                self.assertEqual(self.s.score([item(key, read, read, read, shape=shape)])["right"], int(right))

    def test_a_missed_error_is_a_wrong_value_marked_sure_in_any_run(self):
        once = item("36", "36", "36", "38")
        flagged = item("36", "38", "38", "38", state="Needs a check")
        out = self.s.score([once, flagged, item("36", "36", "36", "36")])
        self.assertEqual(out["missed"], [0])  # listed one by one, by place in the list
        self.assertEqual(out["sure"], 2)      # values marked Sure in every run

    def test_only_the_wrong_run_has_to_be_sure(self):
        wrong_and_sure = item("36", "36", "36", "38")
        wrong_and_sure["runs"][0]["state"] = "Needs a check"
        wrong_but_flagged = item("36", "36", "36", "38")
        wrong_but_flagged["runs"][2]["state"] = "Needs a check"
        self.assertEqual(self.s.score([wrong_but_flagged, wrong_and_sure])["missed"], [1])

    def test_flagging_everything_shows_up_as_everything_needing_a_person(self):
        out = self.s.score([item("36", "36", "36", "36", state="Needs a check")] * 4)
        self.assertEqual((out["missed"], out["need_person"], out["total"]), ([], 4, 4))

    def test_the_range_for_98_percent_of_495(self):
        low, high = self.s.share_range(485, 495)
        self.assertTrue(0.96 <= low <= 0.97 and 0.985 <= high <= 0.995, (low, high))

    def test_a_perfect_score_still_has_a_range(self):
        low, high = self.s.share_range(60, 60)
        self.assertTrue(low < 0.96 and high == 1, (low, high))

    def test_the_rule_of_three(self):
        self.assertAlmostEqual(self.s.most_missed(300), 0.01)
        self.assertAlmostEqual(self.s.most_missed(150), 0.02)


if __name__ == "__main__":
    unittest.main()

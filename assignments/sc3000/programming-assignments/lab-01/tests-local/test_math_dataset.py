"""Local data/evaluation checks; not a submitted implementation."""

import copy
import pickle
import unittest

from build_math_dataset import (
    FAMILIES, LAB_ROOT, TEACHER_PROMPTS, build_dataset,
    parse_generated_answer, solve_prompt, validate_dataset,
)


class MathDatasetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.splits, cls.reserved = build_dataset()
        with (LAB_ROOT / "work/sft/meta.pkl").open("rb") as stream:
            cls.stoi = pickle.load(stream)["stoi"]

    def test_independent_arithmetic_and_fact_grouping(self):
        for prompt, expected in [("0+0=?", 0), ("79-7=?", 72), ("3*17=?", 51),
                                 ("72/4=?", 18), ("x+55=95,x=?", 40),
                                 ("72-x=34,x=?", 38), ("x*11=44,x=?", 4),
                                 ("11*x=44,x=?", 4), ("0/7=?", 0)]:
            self.assertEqual(solve_prompt(prompt)[0], expected)
        for prompts in [("3*17=?", "17*3=?", "51/3=?", "x*17=51,x=?"),
                        ("7+72=?", "79-7=?", "x+7=79,x=?", "79-x=7,x=?")]:
            self.assertEqual(len({solve_prompt(prompt)[1] for prompt in prompts}), 1)
        for prompt in ("3/0=?", "7/2=?", "x*0=0,x=?", "x*3=7,x=?", "__import__('os')"):
            with self.assertRaises(ValueError):
                solve_prompt(prompt)

    def test_counts_balance_and_full_validation(self):
        summary = validate_dataset(self.splits, self.stoi, self.reserved)
        for split, count in (("train", 14000), ("validation", 700), ("holdout", 700)):
            self.assertEqual(summary[split]["pairs"], count)
            self.assertEqual(summary[split]["by_family"], {family: count // 7 for family in FAMILIES})
            self.assertEqual(summary[split]["negative_kinds"], {"wrong_answer": count // 2, "refusal": count // 2})
            self.assertLessEqual(summary[split]["max_length_including_four_newlines"], 64)

    def test_reproducible_and_no_reserved_fact_leakage(self):
        self.assertEqual(build_dataset(), (self.splits, self.reserved))
        self.assertTrue({solve_prompt(prompt)[1] for prompt in TEACHER_PROMPTS} <= set(self.reserved))

    def test_refusal_option_preserves_questions_and_splits(self):
        alternative, reserved = build_dataset("refusal")
        validate_dataset(alternative, self.stoi, reserved)
        for split in self.splits:
            self.assertEqual([row["prompt"] for row in alternative[split]],
                             [row["prompt"] for row in self.splits[split]])
            self.assertEqual({row["negative_kind"] for row in alternative[split]}, {"refusal"})

    def test_bad_answer_and_overlap_are_rejected(self):
        bad = copy.deepcopy(self.splits)
        bad["train"][0]["answer"] += 1
        with self.assertRaises(ValueError):
            validate_dataset(bad, self.stoi, self.reserved)
        bad = copy.deepcopy(self.splits)
        bad["validation"][0] = bad["train"][0]
        with self.assertRaises(ValueError):
            validate_dataset(bad, self.stoi, self.reserved)

    def test_generated_answer_parser(self):
        for text, expected in [("The answer is 36.", 36), ("36", 36), ("x=4.", 4),
                               ("The answer is -1 because 1-2=-1.", -1),
                               ("The answer is 36, because 17+19=36.", 36)]:
            self.assertEqual(parse_generated_answer(text), expected)
        for text in ("Sorry, I don't know.", "===36===", "17+19=? 36.",
                     "The answer is 3.6.", "The answer is 36/2.", "maybe 36", "The answer is 3e2"):
            self.assertIsNone(parse_generated_answer(text))


if __name__ == "__main__":
    unittest.main()

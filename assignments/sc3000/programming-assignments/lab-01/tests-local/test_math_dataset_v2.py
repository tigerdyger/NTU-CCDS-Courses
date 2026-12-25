"""Local data-expansion regression checks, not student submission code."""

from collections import Counter
from pathlib import Path
import pickle
import unittest
from unittest.mock import patch

from baseline_pilot import select_generation_questions
from build_math_dataset import EXPANDED_FAMILIES, FAMILIES, LAB_ROOT, solve_prompt, validate_dataset
from build_math_dataset_v2 import extend_splits, load_source
from sft_dpo_experiment import select_fit_questions


class ExpandedDatasetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest, cls.source = load_source(LAB_ROOT / 'work/dpo/math-v1-mixed')
        cls.expanded = extend_splits(cls.source)
        with (LAB_ROOT / 'work/sft/meta.pkl').open('rb') as stream:
            cls.stoi = pickle.load(stream)['stoi']

    def test_new_equations_and_zero_cases(self):
        for prompt, expected, fact in [
            ('x-18=21,x=?', 39, 'add:18:21'),
            ('x-0=0,x=?', 0, 'add:0:0'),
            ('x/10=6,x=?', 60, 'mul:6:10'),
            ('x/7=0,x=?', 0, 'mul:0:7'),
        ]:
            self.assertEqual(solve_prompt(prompt), (expected, fact))
        with self.assertRaises(ValueError):
            solve_prompt('x/0=3,x=?')

    def test_source_loader_never_opens_holdout(self):
        original_text, original_bytes = Path.read_text, Path.read_bytes
        names = []

        def guard(method):
            def wrapped(path, *args, **kwargs):
                self.assertFalse(path.name.startswith('holdout'))
                names.append(path.name)
                return method(path, *args, **kwargs)
            return wrapped

        with patch.object(Path, 'read_text', guard(original_text)), patch.object(Path, 'read_bytes', guard(original_bytes)):
            load_source(LAB_ROOT / 'work/dpo/math-v1-mixed')
        self.assertEqual(set(names), {'manifest.json', 'train_questions.json', 'validation_questions.json',
                                     'pos_neg_pairs.json', 'validation_pairs.json'})

    def test_original_rows_order_and_facts_preserved(self):
        for split, original in self.source.items():
            self.assertEqual(self.expanded[split][:len(original)], original)
            self.assertEqual({r['fact_key'] for r in self.expanded[split]}, {r['fact_key'] for r in original})
        self.assertEqual(self.expanded, extend_splits(self.source))

    def test_arithmetic_no_leakage_lengths_and_negative_balance(self):
        summary = validate_dataset(self.expanded, self.stoi, self.manifest['reserved_fact_keys'])
        for split in self.source:
            self.assertEqual(set(summary[split]['by_family']), set(EXPANDED_FAMILIES))
            self.assertGreater(summary[split]['pairs'], len(self.source[split]))
            self.assertLessEqual(summary[split]['max_length_including_four_newlines'], 64)
            additions = self.expanded[split][len(self.source[split]):]
            for family in EXPANDED_FAMILIES:
                counts = Counter(r['negative_kind'] for r in additions if r['family'] == family)
                self.assertLessEqual(abs(counts['wrong_answer'] - counts['refusal']), 1)

    def test_ninety_development_prompts_retain_original_seventy(self):
        old = select_generation_questions(self.source['validation'], 10)
        new = select_generation_questions(self.expanded['validation'], 10, EXPANDED_FAMILIES)
        self.assertEqual(len(new), 90)
        self.assertEqual([r for r in new if r['family'] in FAMILIES], old)
        self.assertEqual(Counter(r['family'] for r in new), {f: 10 for f in EXPANDED_FAMILIES})
        with self.assertRaises(ValueError):
            select_generation_questions(self.expanded['validation'], 10)

    def test_fit_subset_includes_new_families(self):
        chosen = select_fit_questions(self.expanded['train'], families=EXPANDED_FAMILIES)
        self.assertEqual(len(chosen), 32)
        self.assertEqual(set(r['family'] for r in chosen), set(EXPANDED_FAMILIES))


if __name__ == '__main__':
    unittest.main()

"""Local numerical tests for the bounded fit -> SFT -> original DPO route."""

from collections import Counter
import math
import unittest

import torch

from baseline_pilot import load_data
from baseline_smoke import LAB_ROOT
from preference_objectives import dpo_loss, freeze_reference, response_scores, sft_loss
from sft_dpo_experiment import encode_rows, select_fit_questions
from test_response_scoring import FixedLogits


class PreferenceObjectiveTests(unittest.TestCase):
    def test_response_sum_and_token_weighted_nll(self):
        ids = torch.tensor([[1, 3, 4, 5, 6, 0], [1, 2, 3, 4, 6, 0]])
        model = FixedLogits(2, 5, 8)
        sums, counts = response_scores(model, ids, 3)
        logps = model.logits.log_softmax(-1)
        expected = torch.stack([logps[0, 1, 4] + logps[0, 2, 5] + logps[0, 3, 6],
                                logps[1, 2, 4] + logps[1, 3, 6]])
        torch.testing.assert_close(sums, expected)
        self.assertEqual(counts.tolist(), [3, 2])
        torch.testing.assert_close(sft_loss(sums, counts), -expected.sum() / 5)
        sft_loss(sums, counts).backward()
        self.assertEqual(torch.count_nonzero(model.logits.grad[:, 0]).item(), 0)
        self.assertEqual(torch.count_nonzero(model.logits.grad[:, 4]).item(), 0)

    def test_identical_reference_policy_loss_log_two(self):
        pos, neg = torch.tensor([-2., -8.]), torch.tensor([-9., -3.])
        for beta in (0.1, 0.5, 1.0):
            self.assertAlmostEqual(dpo_loss(pos, neg, pos, neg, beta).item(), math.log(2), places=6)

    def test_exact_formula_and_beta_direction(self):
        # Policy margin 5 minus reference margin 2 = 3, scaled by beta=.1.
        loss = dpo_loss(torch.tensor([-2.]), torch.tensor([-7.]), torch.tensor([-3.]), torch.tensor([-5.]), .1)
        self.assertAlmostEqual(loss.item(), math.log1p(math.exp(-.3)), places=6)

    def test_policy_gradients_and_detached_reference(self):
        pos, neg, rp, rn = [torch.tensor([value], requires_grad=True) for value in (-2., -4., -3., -4.)]
        dpo_loss(pos, neg, rp, rn, .1).backward()
        self.assertLess(pos.grad.item(), 0)
        self.assertGreater(neg.grad.item(), 0)
        self.assertIsNone(rp.grad)
        self.assertIsNone(rn.grad)

    def test_reference_copy_is_frozen_and_independent(self):
        policy = torch.nn.Sequential(torch.nn.Linear(2, 3), torch.nn.Dropout(.2))
        reference = freeze_reference(policy)
        before = {k: v.clone() for k, v in reference.state_dict().items()}
        self.assertFalse(reference.training)
        self.assertTrue(all(not p.requires_grad for p in reference.parameters()))
        optimizer = torch.optim.SGD(policy.parameters(), lr=.1)
        policy(torch.ones(4, 2)).sum().backward()
        optimizer.step()
        for name, value in reference.state_dict().items():
            torch.testing.assert_close(value, before[name], rtol=0, atol=0)

    def test_fit_selection_is_fixed_balanced_and_training_only(self):
        _, data = load_data(LAB_ROOT / 'work/dpo/math-v1-mixed')
        rows = data['train_questions.json']
        selected = select_fit_questions(rows)
        self.assertEqual(selected, select_fit_questions(rows))
        self.assertEqual(len({r['prompt'] for r in selected}), 32)
        self.assertEqual(set(Counter(r['family'] for r in selected).values()), {4, 5})
        self.assertFalse({r['fact_key'] for r in selected} & {r['fact_key'] for r in data['validation_questions.json']})

    def test_encoding_never_truncates(self):
        stoi = {c: i + 1 for i, c in enumerate('1+2=? Theansweris3.')}
        row = {'prompt': '1+2=?', 'positive': '1+2=? The answer is 3.'}
        encoded = encode_rows([row], 'positive', stoi, torch.device('cpu'))
        self.assertEqual(encoded.shape, (1, 64))
        for bad in ('1+2=? ' + '1' * 70 + '.', '1+2=? No!', '1+2=?\n.'):
            with self.assertRaises(ValueError):
                encode_rows([dict(row, positive=bad)], 'positive', stoi, torch.device('cpu'))

    @unittest.skipUnless(torch.cuda.is_available(), 'CUDA unavailable locally')
    def test_gpu_dpo_loss_and_gradient(self):
        args = [torch.tensor([-2., -3.], device='cuda', requires_grad=True) for _ in range(4)]
        loss = dpo_loss(*args, beta=.1)
        self.assertAlmostEqual(loss.item(), math.log(2), places=6)
        loss.backward()
        self.assertTrue(torch.all(args[0].grad < 0))
        self.assertTrue(torch.all(args[1].grad > 0))
        self.assertIsNone(args[2].grad)


if __name__ == '__main__':
    unittest.main()

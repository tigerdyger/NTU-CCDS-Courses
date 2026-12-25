"""Mask alignment, loss/gradient checks, and v1 data boundary coverage."""

import json
import pickle
import unittest

import torch

from baseline_smoke import LAB_ROOT
from response_scoring import response_logprob, response_token_mask


class FixedLogits(torch.nn.Module):
    def __init__(self, batch, length, vocabulary):
        super().__init__()
        self.logits = torch.nn.Parameter(torch.arange(batch * length * vocabulary, dtype=torch.float32).reshape(batch, length, vocabulary) / 37)
        self.received = None

    def forward(self, tokens, full_seq=False):
        assert full_seq
        self.received = tokens.detach().clone()
        return self.logits, None


class ResponseScoringTests(unittest.TestCase):
    def setUp(self):
        # '?'=3, first response space=4, answer token=5, final period=6, PAD=0.
        self.ids = torch.tensor([[1, 2, 3, 4, 5, 6, 0, 0],
                                 [1, 2, 1, 2, 3, 4, 5, 6]])
        self.expected = torch.tensor([[False, False, True, True, True, False, False],
                                      [False, False, False, False, True, True, True]])

    def test_shift_alignment_and_variable_prompt_lengths(self):
        self.assertTrue(torch.equal(response_token_mask(self.ids, 3), self.expected))

    def test_scores_equal_manual_answer_token_means(self):
        model = FixedLogits(2, 7, 8)
        score = response_logprob(model, self.ids, 3)
        logprobs = model.logits.log_softmax(-1)
        expected = torch.stack([
            torch.stack([logprobs[b, t, self.ids[b, t + 1]] for t in range(7) if self.expected[b, t]]).mean()
            for b in range(2)
        ])
        torch.testing.assert_close(score, expected)
        self.assertTrue(torch.equal(model.received, self.ids[:, :-1]))

    def test_prompt_and_padding_logits_have_no_direct_loss_gradient(self):
        model = FixedLogits(2, 7, 8)
        (-response_logprob(model, self.ids, 3).mean()).backward()
        gradients = model.logits.grad
        self.assertEqual(torch.count_nonzero(gradients[~self.expected]).item(), 0)
        self.assertTrue(torch.all(gradients[self.expected].abs().sum(-1) > 0))

    def test_prompt_logits_do_not_change_score_but_answer_logits_do(self):
        model = FixedLogits(2, 7, 8)
        original = response_logprob(model, self.ids, 3).detach()
        with torch.no_grad():
            model.logits[~self.expected] = torch.arange(8, dtype=torch.float32) * 100
        torch.testing.assert_close(response_logprob(model, self.ids, 3), original, rtol=0, atol=0)
        with torch.no_grad():
            model.logits[0, 2, 4] += 5
        self.assertGreater(response_logprob(model, self.ids, 3)[0].item(), original[0].item())

    def test_invalid_boundaries_fail_explicitly(self):
        for tokens in ([[1, 2, 4, 5]], [[1, 3, 3, 4]], [[1, 3, 0, 0]], [[1]]):
            with self.assertRaises(ValueError):
                response_token_mask(torch.tensor(tokens), 3)
        with self.assertRaises(ValueError):
            response_token_mask(self.ids.float(), 3)

    @unittest.skipUnless(torch.cuda.is_available(), "CUDA is not available locally")
    def test_cuda_mask_scores_and_backward(self):
        model = FixedLogits(2, 7, 8)
        expected = response_logprob(model, self.ids, 3).detach()
        model = model.cuda()
        ids = self.ids.cuda()
        score = response_logprob(model, ids, 3)
        torch.testing.assert_close(score.detach().cpu(), expected, rtol=1e-6, atol=1e-6)
        self.assertTrue(torch.equal(response_token_mask(ids, 3).cpu(), self.expected))
        (-score.mean()).backward()
        self.assertEqual(torch.count_nonzero(model.logits.grad[~self.expected.cuda()]).item(), 0)

    def test_all_training_validation_boundaries_match_metadata(self):
        with (LAB_ROOT / "work/sft/meta.pkl").open("rb") as stream:
            stoi = pickle.load(stream)["stoi"]
        # No final holdout data are opened by this regression check.
        for variant in ("mixed", "refusal"):
            for split in ("train", "validation"):
                rows = json.loads((LAB_ROOT / f"work/dpo/math-v1-{variant}/{split}_questions.json").read_text())
                for start in range(0, len(rows), 256):
                    encoded, lengths = [], []
                    for row in rows[start:start + 256]:
                        for side in ("positive", "negative"):
                            text = row[side]
                            self.assertTrue(text.startswith(row["prompt"] + " "))
                            encoded.append([stoi[c] for c in text] + [0] * (64 - len(text)))
                            lengths.append(len(text) - len(row["prompt"]))
                    masks = response_token_mask(torch.tensor(encoded), stoi["?"])
                    self.assertEqual(masks.sum(1).tolist(), lengths)


if __name__ == "__main__":
    unittest.main()

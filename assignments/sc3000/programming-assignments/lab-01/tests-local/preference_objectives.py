"""Assistant-authored local diagnostics, not student submission code.

DPO follows Rafailov et al. (2023), Eq. 7, and the authors' trainers.py:
https://github.com/eric-mitchell/direct-preference-optimization
Use conditional RESPONSE log-probability sums, a fixed reference, and beta
MULTIPLYING the reference-corrected margin. No auxiliary SFT term in DPO.
"""

import torch
import torch.nn.functional as F

from response_scoring import response_token_mask


def response_scores(model, input_ids, question_token_id):
    """Return each response's log-probability sum and scored token count."""
    mask = response_token_mask(input_ids, question_token_id)
    logits, _ = model(input_ids[:, :-1], full_seq=True)
    targets = input_ids[:, 1:]
    if logits.shape[:2] != targets.shape:
        raise ValueError("Logits must cover all shifted targets")
    token_logps = logits.log_softmax(-1).gather(-1, targets.unsqueeze(-1)).squeeze(-1)
    return (token_logps * mask).sum(-1), mask.sum(-1)


def sft_loss(logp_sums, token_counts):
    """Token-weighted positive-response cross entropy, excluding the prompt."""
    return -logp_sums.sum() / token_counts.sum()


def dpo_loss(chosen, rejected, reference_chosen, reference_rejected, beta):
    """Original DPO pair loss; reference scores never receive gradients."""
    if beta <= 0:
        raise ValueError("DPO beta must be positive")
    if not (chosen.shape == rejected.shape == reference_chosen.shape == reference_rejected.shape):
        raise ValueError("Policy and reference scores must have matching shapes")
    margin = (chosen - rejected) - (reference_chosen - reference_rejected).detach()
    return -F.logsigmoid(beta * margin).mean()


def freeze_reference(policy):
    """Copy the initial policy once; never optimize this reference."""
    from copy import deepcopy
    reference = deepcopy(policy).eval()
    reference.requires_grad_(False)
    return reference

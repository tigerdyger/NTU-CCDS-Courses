"""Answer-only scoring for a controlled, local teacher-baseline experiment.

Assistant-authored diagnostic, not student submission code. The input question
remains visible to causal attention; only its direct prediction loss is masked.
The v1 data format has exactly one '?' ending the question. The following space
and the entire answer, including its final '.', are scored. Token 0 remains
ignored, exactly as in the teacher helper; this experiment does not change EOS
handling, the mean-over-tokens reduction, or the preference objective.
"""

import torch
import torch.nn.functional as F


def response_token_mask(input_ids, question_token_id, pad_token_id=0):
    """Return a mask aligned with shifted next-token targets input_ids[:, 1:]."""
    if input_ids.ndim != 2 or input_ids.shape[0] == 0 or input_ids.shape[1] < 2:
        raise ValueError("Expected a nonempty batch of complete token sequences")
    if input_ids.dtype != torch.long or question_token_id == pad_token_id:
        raise ValueError("Expected integer tokens and distinct question/padding IDs")
    question_ends = input_ids.eq(question_token_id)
    if not torch.all(question_ends.sum(dim=1) == 1):
        raise ValueError("Each v1 text must contain exactly one question-ending '?'")
    end_positions = question_ends.long().argmax(dim=1)
    target_positions = torch.arange(1, input_ids.shape[1], device=input_ids.device)
    mask = (target_positions.unsqueeze(0) > end_positions.unsqueeze(1)) & input_ids[:, 1:].ne(pad_token_id)
    if torch.any(mask.sum(dim=1) == 0):
        raise ValueError("Every question must have at least one scored response token")
    return mask


def response_logprob(model, input_ids, question_token_id, pad_token_id=0):
    """Mean response-token log probability with the original prompt as context."""
    mask = response_token_mask(input_ids, question_token_id, pad_token_id)
    targets = input_ids[:, 1:]
    logits, _ = model(input_ids[:, :-1], full_seq=True)
    if logits.shape[:2] != targets.shape:
        raise ValueError("Model logits are not aligned with all next-token targets")
    losses = F.cross_entropy(
        logits.reshape(-1, logits.shape[-1]), targets.reshape(-1),
        ignore_index=pad_token_id, reduction="none",
    ).reshape_as(targets)
    # Dividing by the number of *response* tokens keeps a per-token mean score.
    return -(losses * mask).sum(dim=1) / mask.sum(dim=1)

"""Assistant-authored integration diagnostics, NOT student submission code.

Validate data/batching and connect the student's existing evaluation functions.
No training controller, checkpoint writer, final holdout access or GPU job.
"""
from contextlib import nullcontext
from functools import partial
import math
import random

import torch

from baseline_pilot import load_data, select_generation_questions
from baseline_smoke import LAB_ROOT, isolated_rng
from build_math_dataset import FAMILIES, parse_generated_answer


def encode_pair(pair, stoi, max_length=64):
    """Check the shared question and response contract before creating tensors."""
    if not isinstance(pair, dict) or not {"positive", "negative"} <= pair.keys():
        raise ValueError("A pair must contain positive and negative strings")
    if type(max_length) is not int or max_length < 2:
        raise ValueError("max_length must be an integer >= 2")
    if stoi.get("\n") != 0:
        raise ValueError("Expected the verified teacher token-0 convention")
    encoded, prompts = {}, []
    for side in ("positive", "negative"):
        text = pair[side]
        if not isinstance(text, str) or text.count("?") != 1:
            raise ValueError("Each sequence must contain exactly one question delimiter")
        prompt, response = text.split("?", 1)
        if not prompt.strip() or not response.startswith(" ") or not response.strip().endswith("."):
            raise ValueError("Expected a nonempty question and a period-ended response")
        if not response.strip().rstrip(".").strip():
            raise ValueError("Response cannot be empty")
        if "\n" in text or set(text) - set(stoi):
            raise ValueError("Unsupported character or embedded padding token")
        # Same four-newline convention as the teacher; reject instead of truncate.
        ids = [stoi[char] for char in text + "\n\n\n\n"]
        if len(ids) > max_length:
            raise ValueError("Text would be truncated; increase the reviewed limit or reject it")
        encoded[side] = ids + [0] * (max_length - len(ids))
        prompts.append(prompt)
    if prompts[0] != prompts[1]:
        raise ValueError("Positive and negative questions differ")
    if pair["positive"] == pair["negative"]:
        raise ValueError("Positive and negative responses must differ")
    return encoded


def checked_batches(rows, *, stoi, device, batch_size=64, max_length=64,
                    shuffle=False, rng=None):
    """Teacher-style batching, repaired locally: retain tail and caller order."""
    if not rows:
        raise ValueError("A data split must not be empty")
    if type(batch_size) is not int or batch_size < 1:
        raise ValueError("batch_size must be a positive integer")
    order = list(range(len(rows)))
    if shuffle:
        if not isinstance(rng, random.Random):
            raise ValueError("Shuffled batching requires an explicit Python RNG")
        rng.shuffle(order)
    for start in range(0, len(order), batch_size):
        encoded = [encode_pair(rows[index], stoi, max_length)
                   for index in order[start:start + batch_size]]
        negative = torch.tensor([pair["negative"] for pair in encoded],
                                dtype=torch.long, device=device)
        positive = torch.tensor([pair["positive"] for pair in encoded],
                                dtype=torch.long, device=device)
        yield negative, positive


def load_v1_development(meta):
    """Read only the established v1 train/development files; no holdout."""
    manifest, data = load_data(LAB_ROOT / "work/dpo/math-v1-mixed")
    if manifest["version"] != "math-v1" or manifest["negative_mode"] != "mixed":
        raise ValueError("Expected the existing v1 mixed dataset")
    train = data["pos_neg_pairs.json"]
    validation = data["validation_pairs.json"]
    questions = select_generation_questions(data["validation_questions.json"], 10, FAMILIES)
    if len(train) != 14000 or len(validation) != 700 or len(questions) != 70:
        raise ValueError("The reviewed development split changed")
    # Validate all rows BEFORE an optimizer can be constructed by the caller.
    for pair in train + validation:
        encode_pair(pair, meta["stoi"])
    return train, validation, questions


def evaluate_development(policy, *, functions, validation_pairs, questions, meta,
                         device, batch_size=64, max_new_tokens=64):
    """Use student NLL/generation; expose scores, not a model-selection decision."""
    device = torch.device(device)
    if type(max_new_tokens) is not int or max_new_tokens < 1:
        raise ValueError("max_new_tokens must be a positive integer")
    if not questions or not validation_pairs:
        raise ValueError("Development data must not be empty")
    if device.type == "cuda" and device.index is None:
        device = torch.device("cuda", torch.cuda.current_device())
    if any(parameter.device != device for parameter in policy.parameters()):
        raise ValueError("Model and input device differ")
    if device.type not in ("cpu", "cuda"):
        raise ValueError("Only the checked CPU/CUDA paths are supported")
    if policy.config.block_size < 63:
        raise ValueError("The reviewed 64-token batches require a context of at least 63")
    # Validate every prompt before the first generation; pass NO answers as input.
    for row in questions:
        prompt = row["prompt"]
        if (not isinstance(prompt, str) or len(prompt) < 2
                or prompt.count("?") != 1 or not prompt.endswith("?")
                or "\n" in prompt or set(prompt) - set(meta["stoi"])):
            raise ValueError("Invalid generation prompt")
        if len(prompt) > policy.config.block_size:
            raise ValueError("Generation prompt exceeds model context")
    device_scope = torch.cuda.device(device) if device.type == "cuda" else nullcontext()
    with device_scope, isolated_rng(42, device):
        batches = checked_batches(validation_pairs, stoi=meta["stoi"], device=device,
                                  batch_size=batch_size)
        nll = functions["validation_nll"](policy, batches, meta["stoi"]["?"])
        if not math.isfinite(nll):
            raise ValueError("Non-finite validation NLL")
        generations = []
        for row in questions:
            prompt = row["prompt"]
            text = functions["generate_text"](
                policy, prompt, meta["stoi"], meta["itos"], device,
                max_new_tokens=max_new_tokens,
            )
            if not text.startswith(prompt):
                raise ValueError("Generated prefix differs from the input question")
            answer = parse_generated_answer(text[len(prompt):])
            generations.append({
                "prompt": prompt, "output": text, "expected": row["answer"],
                "parsed_answer": answer, "correct": answer == row["answer"],
                "exact_positive": text == row["positive"],
            })
    return {
        "correct": sum(row["correct"] for row in generations),
        "nll": nll,
        "total": len(generations),
        "exact_positive": sum(row["exact_positive"] for row in generations),
        "generations": generations,
    }


def integration_callbacks(meta, device, functions):
    """Supply fresh train batches and an evaluator to the student's next exercise."""
    train, validation, questions = load_v1_development(meta)
    # Reset this factory once for each new stage, not each epoch or batch.
    make_batches = partial(checked_batches, train, stoi=meta["stoi"], device=device,
                           shuffle=True, rng=random.Random(42))
    evaluate = partial(evaluate_development, functions=functions,
                       validation_pairs=validation, questions=questions,
                       meta=meta, device=device)
    return make_batches, evaluate

"""Local teacher-baseline experiment, not a completed student submission.

This assistant-authored diagnostic retains the teacher model and objective
formula. --score-scope=response changes only the tokens included in the score.
Development accuracy is measured by generating from questions alone; the final
holdout is never opened. Always start from the original teacher checkpoint.
"""

import argparse
from collections import Counter
from datetime import datetime, timezone
from functools import partial
import json
import os
from pathlib import Path
import pickle
import random
import sys
import time

import torch

from baseline_smoke import LAB_ROOT, baseline_loss, isolated_rng, load_teacher_helpers, sha256
from build_math_dataset import FAMILIES, parse_generated_answer, solve_prompt
from response_scoring import response_logprob


def load_data(directory):
    manifest = json.loads((directory / "manifest.json").read_text())
    loaded = {}
    # Deliberately do not open holdout files, even to obtain metrics.
    for name in ("pos_neg_pairs.json", "train_questions.json", "validation_pairs.json", "validation_questions.json"):
        path = directory / name
        if sha256(path) != manifest["sha256"][name]:
            raise ValueError(f"Dataset hash mismatch: {name}")
        loaded[name] = json.loads(path.read_text())
    for split, pair_name in (("train", "pos_neg_pairs.json"), ("validation", "validation_pairs.json")):
        rows, pairs = loaded[f"{split}_questions.json"], loaded[pair_name]
        if pairs != [{key: row[key] for key in ("positive", "negative")} for row in rows]:
            raise ValueError("Question metadata does not match preference pairs")
        if len({row["prompt"] for row in rows}) != len(rows):
            raise ValueError("Duplicate questions")
        for row in rows:
            if solve_prompt(row["prompt"]) != (row["answer"], row["fact_key"]):
                raise ValueError("Question answer/fact key mismatch")
    train_facts = {row["fact_key"] for row in loaded["train_questions.json"]}
    val_facts = {row["fact_key"] for row in loaded["validation_questions.json"]}
    if train_facts & val_facts:
        raise ValueError("Validation arithmetic facts leaked into training")
    return manifest, loaded


def select_generation_questions(rows, per_family, families=FAMILIES):
    if per_family < 1 or len(set(families)) != len(families):
        raise ValueError("Invalid generation sampling configuration")
    counts = Counter()
    selected = []
    for row in rows:
        if row["family"] not in families:
            raise ValueError("Unexpected question family")
        if counts[row["family"]] < per_family:
            selected.append(row)
            counts[row["family"]] += 1
    if dict(counts) != {family: per_family for family in families}:
        raise ValueError("Insufficient validation questions for balanced generation")
    return selected


@torch.no_grad()
def evaluate(model, helpers, pairs, questions, itos, device):
    model.eval()
    positive, negative = [], []
    with isolated_rng(42, device):
        # Set each chunk's batch size explicitly so no validation tail is lost.
        for start in range(0, len(pairs), 64):
            chunk = pairs[start:start + 64]
            neg, pos = next(helpers["get_batches"](chunk.copy(), len(chunk)))
            positive.append(helpers["compute_logprob"](pos))
            negative.append(helpers["compute_logprob"](neg))
        pos, neg = torch.cat(positive), torch.cat(negative)
        if not torch.isfinite(pos).all() or not torch.isfinite(neg).all():
            raise RuntimeError("Non-finite validation scores")
        generations, totals, correct = [], Counter(), Counter()
        for row in questions:
            prompt = row["prompt"]
            tokens = torch.tensor([helpers["encode"](prompt)], dtype=torch.long, device=device)
            # top_k=1 gives greedy decoding through the unchanged teacher method.
            output, _ = model.generate(tokens, max_new_tokens=64, temperature=1.0, top_k=1)
            text = "".join(itos[token] for token in output[0].tolist())
            if not text.startswith(prompt):
                raise RuntimeError("Generated prefix does not match the question")
            response = text[len(prompt):]
            answer = parse_generated_answer(response)
            is_correct = answer == row["answer"]
            totals[row["family"]] += 1
            correct[row["family"]] += is_correct
            generations.append({
                "family": row["family"], "prompt": prompt, "expected": row["answer"],
                "output": text, "parsed_answer": answer, "correct": is_correct,
            })
    return {
        "validation_pairs": len(pairs), "preference_loss": baseline_loss(pos, neg).item(),
        "positive_nll": -pos.mean().item(), "negative_nll": -neg.mean().item(),
        "preference_rate": (pos > neg).float().mean().item(),
        "generation_questions": len(questions), "generation_correct": sum(correct.values()),
        "generation_accuracy": sum(correct.values()) / len(questions),
        "parseable_answers": sum(row["parsed_answer"] is not None for row in generations),
        "by_family": {family: {"correct": correct[family], "total": totals[family]}
                      for family in FAMILIES},
        "generations": generations,
    }


def run(args, evidence):
    os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
    torch.set_num_threads(2)
    torch.use_deterministic_algorithms(True)
    torch.backends.cudnn.benchmark = False
    torch.backends.cuda.matmul.allow_tf32 = False
    if args.device == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA requested but unavailable")
    device = torch.device(args.device)
    random.seed(42)
    torch.manual_seed(42)
    manifest, data = load_data(args.data_dir)
    lines = data["pos_neg_pairs.json"]
    val_pairs = data["validation_pairs.json"]
    questions = select_generation_questions(data["validation_questions.json"], args.validation_per_family)
    with (LAB_ROOT / "work/sft/meta.pkl").open("rb") as stream:
        meta = pickle.load(stream)
    checkpoint_path = LAB_ROOT / "work/sft/gpt.pt"
    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
    model_args = checkpoint["model_args"]
    sys.path.insert(0, str(LAB_ROOT / "work"))
    from model import GPT, GPTConfig
    model = GPT(GPTConfig(**model_args))
    model.load_state_dict({key.removeprefix("_orig_mod."): value for key, value in checkpoint["model"].items()}, strict=True)
    del checkpoint
    model.to(device)
    notebook_path = LAB_ROOT / "work/dpo/dpo.ipynb"
    helpers, _, helper_hash = load_teacher_helpers(json.loads(notebook_path.read_text()), model, meta["stoi"], device)
    if args.score_scope == "response":
        helpers["compute_logprob"] = partial(response_logprob, model, question_token_id=meta["stoi"]["?"])
    for pair in lines + val_pairs:
        for text in pair.values():
            if set(text) - set(meta["stoi"]) or len(text) + 4 > 64:
                raise ValueError("Unsupported character or silent sequence truncation")
    evidence.update({
        "config": {"device": str(device), "seed": 42, "epochs": args.epochs,
                   "learning_rate": args.learning_rate, "weight_decay": 0.01, "batch_size": 64,
                   "scheduler": "constant learning rate", "max_steps": args.max_steps,
                   "decoding": "greedy via teacher generate(top_k=1), max_new_tokens=64",
                   "generation_validation_per_family": args.validation_per_family,
                   "score_scope": args.score_scope,
                   "objective": "teacher preference loss formula with mean token scores; not reference-model DPO"},
        "environment": {"python": sys.version, "torch": str(torch.__version__),
                        "cuda_build": torch.version.cuda, "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
                        "gpu": torch.cuda.get_device_name() if device.type == "cuda" else None},
        "hashes": {"pretrained_checkpoint": sha256(checkpoint_path), "notebook": sha256(notebook_path),
                   "helper_cell": helper_hash, "model_source": sha256(LAB_ROOT / "work/model.py"),
                   "dataset_manifest": sha256(args.data_dir / "manifest.json"),
                   "script": sha256(Path(__file__)), "baseline_helpers": sha256(LAB_ROOT / "tests-local/baseline_smoke.py"),
                   "data_helpers": sha256(LAB_ROOT / "tests-local/build_math_dataset.py"),
                   "response_scoring": sha256(LAB_ROOT / "tests-local/response_scoring.py")},
        "dataset": {"negative_mode": manifest["negative_mode"], "train_pairs": len(lines),
                    "validation_pairs": len(val_pairs), "holdout_opened": False},
    })
    print("Evaluating original checkpoint on fixed development questions", flush=True)
    evidence["before"] = evaluate(model, helpers, val_pairs, questions, meta["itos"], device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate, weight_decay=0.01)
    evidence["training_steps"], evidence["epochs"] = [], []
    steps = 0
    for epoch in range(1, args.epochs + 1):
        model.train()
        seen = 0
        for neg_batch, pos_batch in helpers["get_batches"](lines.copy(), 64):
            optimizer.zero_grad(set_to_none=True)
            negative = helpers["compute_logprob"](neg_batch)
            positive = helpers["compute_logprob"](pos_batch)
            loss = baseline_loss(positive, negative)
            if not torch.isfinite(loss):
                raise RuntimeError("Non-finite loss")
            loss.backward()
            # Check norm without clipping, preserving the initial teacher baseline.
            norm = torch.nn.utils.clip_grad_norm_(model.parameters(), float("inf"), error_if_nonfinite=True)
            optimizer.step()
            steps += 1
            seen += len(pos_batch)
            evidence["training_steps"].append({"epoch": epoch, "step": steps, "loss": loss.item(), "gradient_norm": norm.item()})
            if steps % 25 == 0 or steps == 1:
                print(f"Epoch {epoch}, step {steps}, train loss {loss.item():.6f}", flush=True)
            if args.max_steps is not None and steps >= args.max_steps:
                break
        print(f"Evaluating epoch {epoch} after {seen} training pairs", flush=True)
        metrics = evaluate(model, helpers, val_pairs, questions, meta["itos"], device)
        metrics.update({"epoch": epoch, "training_pairs_seen": seen,
                        "unused_pairs_this_epoch": len(lines) - seen})
        evidence["epochs"].append(metrics)
        print(f"Development generation: {metrics['generation_correct']}/{metrics['generation_questions']}; preference loss {metrics['preference_loss']:.6f}", flush=True)
        if args.max_steps is not None and steps >= args.max_steps:
            break
    if not steps:
        raise RuntimeError("No training batches")
    for parameter in model.parameters():
        if not torch.isfinite(parameter).all():
            raise RuntimeError("Non-finite final weights")
    output_checkpoint = args.output_dir / "pilot_checkpoint.pt"
    torch.save({"model_state_dict": {key: value.detach().cpu() for key, value in model.state_dict().items()},
                "model_args": model_args, "pilot_only": True, "score_scope": args.score_scope}, output_checkpoint)
    saved = torch.load(output_checkpoint, map_location="cpu", weights_only=True)
    restored = GPT(GPTConfig(**saved["model_args"]))
    restored.load_state_dict(saved["model_state_dict"], strict=True)
    restored.to(device).eval()
    probe = torch.tensor([helpers["encode"](questions[0]["prompt"])], device=device)
    with torch.no_grad():
        torch.testing.assert_close(model(probe, full_seq=True)[0], restored(probe, full_seq=True)[0], rtol=0, atol=0)
    evidence["checkpoint"] = {"sha256": sha256(output_checkpoint), "strict_reload_forward_equal": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--epochs", type=int, choices=range(1, 6), default=1)
    parser.add_argument("--learning-rate", type=float, default=1e-4)
    parser.add_argument("--max-steps", type=int)
    parser.add_argument("--validation-per-family", type=int, choices=range(1, 101), default=10)
    parser.add_argument("--score-scope", choices=("full", "response"), default="full")
    args = parser.parse_args()
    if not 0 < args.learning_rate <= 1e-3 or (args.max_steps is not None and args.max_steps < 1):
        parser.error("Learning rate must be positive and <=1e-3; max steps must be positive")
    args.output_dir.mkdir(parents=True, exist_ok=False)
    started = time.perf_counter()
    evidence = {"status": "running", "started_utc": datetime.now(timezone.utc).isoformat(),
                "scope": "Assistant-authored local pilot; development data are not the final holdout or the TA private test set."}
    try:
        run(args, evidence)
        evidence["status"] = "completed"
    except Exception as error:
        evidence.update({"status": "failed", "error": f"{type(error).__name__}: {error}"})
        raise
    finally:
        evidence["elapsed_seconds"] = time.perf_counter() - started
        (args.output_dir / "evidence.json").write_text(json.dumps(evidence, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
        print(f"Evidence saved to {args.output_dir / 'evidence.json'}", flush=True)


if __name__ == "__main__":
    main()

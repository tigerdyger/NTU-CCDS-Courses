"""Assistant-authored diagnostic only; not submission or student code.

Exercise the unchanged teacher model, helper cell and suggested baseline loss
on ten prototype pairs. All reported quantities are sanity checks on training
examples, not evidence of arithmetic accuracy or generalisation.
"""

import argparse
import ast
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import pickle
import platform
import random
import sys
import time

import torch
import torch.nn.functional as F


LAB_ROOT = Path(__file__).resolve().parents[1]
SEED = 42
BATCH_SIZE = 5
MAX_LENGTH = 64
HELPER_CELL_ID = "d03655c3"


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@contextmanager
def isolated_rng(seed, device):
    """Restore Python and active-device Torch RNGs after diagnostic sampling."""
    python_state = random.getstate()
    devices = [torch.cuda.current_device()] if device.type == "cuda" else []
    try:
        with torch.random.fork_rng(devices=devices):
            random.seed(seed)
            torch.random.default_generator.manual_seed(seed)
            if device.type == "cuda":
                torch.cuda.manual_seed(seed)
            yield
    finally:
        random.setstate(python_state)


def baseline_loss(positive, negative):
    # Exactly the teacher's suggested Step 7 loss, not reference-model DPO.
    return -F.logsigmoid((positive - negative) / 0.5).mean() - 0.1 * positive.mean()


def load_teacher_helpers(notebook, model, stoi, device):
    cells = {cell.get("id"): cell for cell in notebook["cells"]}
    cell = cells[HELPER_CELL_ID]
    source = "".join(cell["source"])
    tree = ast.parse(source)
    expected = {"compute_logprob", "pad_or_truncate", "get_batches"}
    if cell["cell_type"] != "code" or any(
        not isinstance(node, ast.FunctionDef) for node in tree.body
    ) or {node.name for node in tree.body} != expected:
        raise ValueError("Teacher helper cell changed; review it before execution")
    namespace = {
        "torch": torch, "F": F, "random": random, "gpt": model,
        "encode": lambda text: [stoi[char] for char in text],
        "max_length": MAX_LENGTH, "device": device,
    }
    # No setup, installation, student-task, training or testing cells execute.
    exec(compile(source, f"teacher-cell-{HELPER_CELL_ID}", "exec"), namespace)
    prompt_source = "".join(cells["09027262"]["source"])
    prompt_lists = [
        ast.literal_eval(node.value)
        for node in ast.parse(prompt_source).body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "test_set"
                for target in node.targets)
    ]
    if len(prompt_lists) != 1:
        raise ValueError("Expected one literal teacher test_set")
    prompts = list(dict.fromkeys(prompt_lists[0]))
    if len(prompts) != 5:
        raise ValueError("Expected five unique teacher generation prompts")
    return namespace, prompts, hashlib.sha256(source.encode()).hexdigest()


def validate_pairs(pairs, stoi, itos, prompts, model_args):
    if len(pairs) != 10 or set(stoi.values()) != set(range(model_args["vocab_size"])):
        raise ValueError("Expected ten pairs and contiguous model vocabulary IDs")
    if any(itos[index] != char for char, index in stoi.items()) or stoi["\n"] != 0:
        raise ValueError("Tokenizer is inconsistent with teacher padding")
    lengths, questions = [], []
    for pair in pairs:
        if set(pair) != {"positive", "negative"}:
            raise ValueError("Each pair must contain only positive and negative")
        question, response = pair["positive"].split(" ", 1)
        left, right = map(int, question.removesuffix("=?").split("+"))
        answer = left + right
        if response != f"The answer is {answer}, because {left} + {right} = {answer}.":
            raise ValueError("Prototype addition answer or explanation is wrong")
        if pair["negative"] != f"{question} I don't know.":
            raise ValueError("Negative response must share the prototype question")
        questions.append(question)
        for text in pair.values():
            suffixed = text + "\n\n\n\n"
            if set(suffixed) - set(stoi):
                raise ValueError("Prototype contains unsupported characters")
            lengths.append(len(suffixed))
            if len(suffixed) > MAX_LENGTH or len(suffixed) > model_args["block_size"]:
                raise ValueError("Teacher helper would truncate prototype text")
    if len(set(questions)) != len(pairs):
        raise ValueError("Expected ten unique prototype questions")
    if any(set(prompt) - set(stoi) for prompt in prompts):
        raise ValueError("Teacher prompt contains unsupported characters")
    return {
        "pairs": len(pairs), "unique_questions": len(set(questions)),
        "vocabulary_size": len(stoi), "suffix_tokens": 4,
        "minimum_suffixed_length": min(lengths), "maximum_suffixed_length": max(lengths),
        "teacher_max_length": MAX_LENGTH, "no_truncation": True,
        "arithmetic_and_shared_questions_valid": True,
    }


@torch.no_grad()
def evaluate_prototypes(model, helpers, pairs, device):
    model.eval()  # Teacher dropout is disabled only for diagnostic evaluation.
    positive, negative = [], []
    with isolated_rng(SEED, device):
        for neg, pos in helpers["get_batches"](pairs.copy(), BATCH_SIZE):
            positive.append(helpers["compute_logprob"](pos))
            negative.append(helpers["compute_logprob"](neg))
    positive, negative = torch.cat(positive), torch.cat(negative)
    loss = baseline_loss(positive, negative)
    if not torch.isfinite(loss) or not torch.isfinite(positive).all() or not torch.isfinite(negative).all():
        raise RuntimeError("Non-finite prototype evaluation")
    return {
        "mode": "eval", "examples": len(positive), "loss": loss.item(),
        "preference_rate_positive_gt_negative": (positive > negative).float().mean().item(),
        "mean_positive_logprob": positive.mean().item(),
        "mean_negative_logprob": negative.mean().item(),
        "mean_margin": (positive - negative).mean().item(),
    }


@torch.no_grad()
def generate_examples(model, helpers, itos, prompts, device):
    model.eval()
    examples = []
    for index, prompt in enumerate(prompts):
        # The same per-prompt seeds are used before and after training.
        seed = SEED + index
        with isolated_rng(seed, device):
            encoded = torch.tensor([helpers["encode"](prompt)], dtype=torch.long, device=device)
            output, _ = model.generate(encoded, max_new_tokens=200, temperature=0.8, top_k=200)
            decoded = "".join(itos[token] for token in output[0].tolist())
        examples.append({"prompt": prompt, "sampling_seed": seed, "output": decoded})
    return examples


def run(args, evidence):
    # Must precede the first CUDA operation; preserve the scheduler's GPU mapping.
    if args.device == "cuda":
        os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
        if not torch.cuda.is_available():
            raise RuntimeError("CUDA requested but not available")
        torch.backends.cuda.matmul.allow_tf32 = False
        torch.backends.cudnn.benchmark = False
        torch.backends.cudnn.deterministic = True
    device = torch.device(args.device)
    torch.set_num_threads(2)
    torch.use_deterministic_algorithms(True)
    random.seed(SEED)
    torch.manual_seed(SEED)
    paths = {
        "model_source": LAB_ROOT / "work/model.py",
        "teacher_notebook": LAB_ROOT / "work/dpo/dpo.ipynb",
        "prototype_pairs": LAB_ROOT / "work/dpo/prototype_pairs.json",
        "pretrained_checkpoint": LAB_ROOT / "work/sft/gpt.pt",
        "tokenizer_meta": LAB_ROOT / "work/sft/meta.pkl",
    }
    evidence["inputs"] = {name: {"path": str(path), "sha256": sha256(path)} for name, path in paths.items()}
    evidence["diagnostic_script_sha256"] = sha256(Path(__file__).resolve())
    evidence["environment"] = {
        "python": sys.version, "platform": platform.platform(), "torch": str(torch.__version__),
        "cuda_build": torch.version.cuda, "device": str(device), "torch_threads": torch.get_num_threads(),
        "deterministic_algorithms": torch.are_deterministic_algorithms_enabled(),
        "gpu_name": torch.cuda.get_device_name() if device.type == "cuda" else None,
        "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
        "cublas_workspace_config": os.environ.get("CUBLAS_WORKSPACE_CONFIG"),
    }
    sys.path.insert(0, str(LAB_ROOT / "work"))
    from model import GPT, GPTConfig

    # The tokenizer pickle is a trusted local teacher asset, not downloaded here.
    with paths["tokenizer_meta"].open("rb") as stream:
        meta = pickle.load(stream)
    checkpoint = torch.load(paths["pretrained_checkpoint"], map_location="cpu", weights_only=True)
    model_args = checkpoint["model_args"]
    state = {key.removeprefix("_orig_mod."): value for key, value in checkpoint["model"].items()}
    model = GPT(GPTConfig(**model_args))
    model.load_state_dict(state, strict=True)
    del checkpoint, state  # In particular, do not copy the old optimizer onto GPU.
    initial = {name: parameter.detach().cpu().clone() for name, parameter in model.named_parameters()}
    model.to(device)
    notebook = json.loads(paths["teacher_notebook"].read_text(encoding="utf-8"))
    helpers, prompts, helper_hash = load_teacher_helpers(notebook, model, meta["stoi"], device)
    pairs = json.loads(paths["prototype_pairs"].read_text(encoding="utf-8"))
    evidence["data_checks"] = validate_pairs(pairs, meta["stoi"], meta["itos"], prompts, model_args)
    evidence["teacher_helper"] = {"cell_id": HELPER_CELL_ID, "source_sha256": helper_hash}
    evidence["model_args"] = model_args
    evidence["parameter_count"] = sum(parameter.numel() for parameter in model.parameters())
    evidence["config"] = {
        "seed": SEED, "batch_size": BATCH_SIZE, "steps": args.steps,
        "optimizer": "AdamW", "learning_rate": 1e-4, "weight_decay": 0.01,
        "loss": "-logsigmoid((pos-neg)/0.5).mean()-0.1*pos.mean()",
        "max_new_tokens": 200, "temperature": 0.8, "top_k": 200,
        "train_mode_dropout": model_args["dropout"], "evaluation_mode": "eval",
    }
    evidence["before"] = evaluate_prototypes(model, helpers, pairs, device)
    evidence["generations_before"] = generate_examples(model, helpers, meta["itos"], prompts, device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-4, weight_decay=0.01)
    evidence["training_steps"] = []
    batches = iter(())
    model.train()  # Retain the teacher model's dropout during all updates.
    for step in range(1, args.steps + 1):
        try:
            negative_batch, positive_batch = next(batches)
        except StopIteration:
            batches = iter(helpers["get_batches"](pairs.copy(), BATCH_SIZE))
            negative_batch, positive_batch = next(batches)
        optimizer.zero_grad(set_to_none=True)
        negative = helpers["compute_logprob"](negative_batch)
        positive = helpers["compute_logprob"](positive_batch)
        loss = baseline_loss(positive, negative)
        if not torch.isfinite(loss):
            raise RuntimeError(f"Non-finite training loss at step {step}")
        loss.backward()
        gradients = [parameter.grad for parameter in model.parameters() if parameter.grad is not None]
        if not gradients or any(not torch.isfinite(grad).all() for grad in gradients):
            raise RuntimeError(f"Missing or non-finite gradients at step {step}")
        grad_norm = sum(grad.detach().double().square().sum().item() for grad in gradients) ** 0.5
        if grad_norm == 0:
            raise RuntimeError(f"All-zero gradients at step {step}")
        optimizer.step()
        evidence["training_steps"].append({
            "step": step, "mode": "train", "loss": loss.item(),
            "gradient_l2_norm": grad_norm, "gradient_tensors": len(gradients),
            "all_gradients_finite": True,
        })
        print(f"Sanity step {step}/{args.steps}: loss={loss.item():.6f}, grad_norm={grad_norm:.6f}", flush=True)
    del optimizer
    changed = 0
    max_change = 0.0
    for name, parameter in model.named_parameters():
        value = parameter.detach().cpu()
        if not torch.isfinite(value).all():
            raise RuntimeError(f"Non-finite final parameter: {name}")
        delta = (value - initial[name]).abs().max().item()
        changed += delta > 0
        max_change = max(max_change, delta)
    if not changed:
        raise RuntimeError("No model parameters changed")
    evidence["parameter_update"] = {"changed_parameter_tensors": changed, "max_absolute_change": max_change, "all_parameters_finite": True}
    del initial
    evidence["after"] = evaluate_prototypes(model, helpers, pairs, device)
    evidence["generations_after"] = generate_examples(model, helpers, meta["itos"], prompts, device)
    checkpoint_path = args.output_dir / "diagnostic_checkpoint.pt"
    torch.save({
        "model_state_dict": {name: value.detach().cpu() for name, value in model.state_dict().items()},
        "model_args": model_args, "diagnostic_only": True, "steps": args.steps,
    }, checkpoint_path)
    saved = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
    reloaded = GPT(GPTConfig(**saved["model_args"]))
    reloaded.load_state_dict(saved["model_state_dict"], strict=True)
    reloaded.to(device).eval()
    with isolated_rng(SEED, device), torch.no_grad():
        _, probe = next(helpers["get_batches"](pairs.copy(), BATCH_SIZE))
        original_logits, _ = model(probe[:, :-1], full_seq=True)
        reloaded_logits, _ = reloaded(probe[:, :-1], full_seq=True)
    if not torch.equal(original_logits, reloaded_logits):
        raise RuntimeError("Strictly reloaded checkpoint forward differs")
    evidence["checkpoint_round_trip"] = {
        "path": str(checkpoint_path), "sha256": sha256(checkpoint_path),
        "strict_load": True, "saved_tensors_on_cpu": all(value.device.type == "cpu" for value in saved["model_state_dict"].values()),
        "forward_bitwise_equal": True, "max_absolute_logit_difference": 0.0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--steps", type=int, choices=range(1, 21), default=4)
    parser.add_argument("--output-dir", type=Path, required=True, help="New directory; an existing path is never overwritten")
    args = parser.parse_args()
    args.output_dir = args.output_dir.resolve()
    args.output_dir.mkdir(parents=True, exist_ok=False)
    started = time.perf_counter()
    evidence = {
        "status": "running", "started_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "Assistant-authored diagnostic only; not submission or student code. Ten training prototypes and five sampled teacher prompts provide sanity checks, not generalisation evidence.",
    }
    try:
        run(args, evidence)
        evidence["status"] = "passed"
    except Exception as error:
        evidence["status"] = "failed"
        evidence["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        evidence["elapsed_seconds"] = time.perf_counter() - started
        evidence_path = args.output_dir / "evidence.json"
        evidence_path.write_text(json.dumps(evidence, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
        print(f"Diagnostic evidence: {evidence_path}", flush=True)


if __name__ == "__main__":
    main()

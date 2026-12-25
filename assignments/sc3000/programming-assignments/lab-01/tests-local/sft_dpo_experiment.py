"""Bounded, assistant-authored fit/SFT/DPO diagnostics; NOT submission code.

The teacher model.py, tokenizer, original notebook and data are not edited.
No holdout data are opened. Fit is a memorization diagnostic, not a test score.
SFT and DPO start from explicit checkpoints, never implicitly from a fit run.
"""

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import pickle
import random
import sys
import time

import torch

from baseline_pilot import load_data, select_generation_questions
from baseline_smoke import LAB_ROOT, isolated_rng, sha256
from build_math_dataset import EXPANDED_FAMILIES, FAMILIES, parse_generated_answer
from preference_objectives import dpo_loss, freeze_reference, response_scores, sft_loss


def select_fit_questions(rows, count=32, families=FAMILIES):
    """Fixed, approximately family-balanced subset of TRAINING data only."""
    grouped = {family: [row for row in rows if row['family'] == family] for family in families}
    ordered = [row for group in zip(*(grouped[family] for family in families)) for row in group]
    if count < 1 or count > len(ordered):
        raise ValueError("Insufficient training rows for the fitting diagnostic")
    return ordered[:count]


def encode_rows(rows, side, stoi, device):
    encoded = []
    for row in rows:
        text = row[side]
        if not text.startswith(row['prompt'] + ' ') or text.count('?') != 1:
            raise ValueError("Invalid prompt/response boundary")
        if len(text) > 64 or '\n' in text or set(text) - set(stoi):
            raise ValueError("Unsupported text; never silently truncate")
        if not text.endswith('.'):
            raise ValueError("The current response convention ends with a scored period")
        encoded.append([stoi[c] for c in text] + [0] * (64 - len(text)))
    return torch.tensor(encoded, dtype=torch.long, device=device)


def state_digest(model):
    digest = hashlib.sha256()
    for name, tensor in model.state_dict().items():
        digest.update(name.encode())
        digest.update(tensor.detach().cpu().contiguous().numpy().tobytes())
    return digest.hexdigest()


@torch.no_grad()
def generate_answers(model, rows, meta, device, families=FAMILIES):
    model.eval()
    generations = []
    with isolated_rng(42, device):
        for row in rows:
            prompt = row['prompt']
            tokens = torch.tensor([[meta['stoi'][c] for c in prompt]], device=device)
            output, _ = model.generate(tokens, max_new_tokens=64, temperature=1.0, top_k=1)
            text = ''.join(meta['itos'][i] for i in output[0].tolist())
            if not text.startswith(prompt):
                raise RuntimeError("Generated question prefix changed")
            answer = parse_generated_answer(text[len(prompt):])
            generations.append({'prompt': prompt, 'family': row['family'], 'expected': row['answer'],
                                'output': text, 'parsed_answer': answer,
                                'correct': answer == row['answer'], 'exact_positive': text == row['positive']})
    return {'total': len(rows), 'correct': sum(item['correct'] for item in generations),
            'exact_positive': sum(item['exact_positive'] for item in generations),
            'by_family': {family: {'total': sum(r['family'] == family for r in generations),
                                   'correct': sum(r['correct'] for r in generations if r['family'] == family)}
                          for family in families}, 'generations': generations}


@torch.no_grad()
def evaluate(model, reference, rows, generation_rows, train_probe, meta, device, beta, families=FAMILIES):
    model.eval()
    sums, counts, pair_losses, margins = [], [], [], []
    for start in range(0, len(rows), 64):
        chunk = rows[start:start + 64]
        positive = encode_rows(chunk, 'positive', meta['stoi'], device)
        pos, count = response_scores(model, positive, meta['stoi']['?'])
        sums.append(pos.sum().item())
        counts.append(count.sum().item())
        if reference is not None:
            negative = encode_rows(chunk, 'negative', meta['stoi'], device)
            neg, _ = response_scores(model, negative, meta['stoi']['?'])
            ref_pos, _ = response_scores(reference, positive, meta['stoi']['?'])
            ref_neg, _ = response_scores(reference, negative, meta['stoi']['?'])
            pair_losses.append(dpo_loss(pos, neg, ref_pos, ref_neg, beta).item() * len(chunk))
            margins.extend((beta * ((pos - neg) - (ref_pos - ref_neg))).tolist())
    result = {'positive_response_nll': -sum(sums) / sum(counts), 'scored_rows': len(rows),
              'generation': generate_answers(model, generation_rows, meta, device, families)}
    if train_probe:
        result['training_probe'] = generate_answers(model, train_probe, meta, device, families)
    if reference is not None:
        result.update({'dpo_loss': sum(pair_losses) / len(rows),
                       'reference_corrected_preference_rate': sum(m > 0 for m in margins) / len(rows)})
    if not math.isfinite(result['positive_response_nll']):
        raise RuntimeError("Non-finite evaluation score")
    return result


def save_checkpoint(model, model_args, path, stage, step, meta, device, prompt):
    torch.save({'model_state_dict': {k: v.detach().cpu() for k, v in model.state_dict().items()},
                'model_args': model_args, 'diagnostic_only': True, 'stage': stage, 'step': step}, path)
    # Strict reload and bitwise same-device forward check for every saved checkpoint.
    from model import GPT, GPTConfig
    with isolated_rng(42, device):
        saved = torch.load(path, map_location='cpu', weights_only=True)
        restored = GPT(GPTConfig(**saved['model_args']))
        restored.load_state_dict(saved['model_state_dict'], strict=True)
        restored.to(device).eval()
        tokens = torch.tensor([[meta['stoi'][c] for c in prompt]], device=device)
        model.eval()
        with torch.no_grad():
            torch.testing.assert_close(model(tokens, full_seq=True)[0], restored(tokens, full_seq=True)[0], rtol=0, atol=0)
    return {'path': str(path), 'sha256': sha256(path), 'step': step, 'strict_reload_forward_equal': True}


def run(args, evidence):
    os.environ.setdefault('CUBLAS_WORKSPACE_CONFIG', ':4096:8')
    torch.set_num_threads(2)
    torch.use_deterministic_algorithms(True)
    torch.backends.cudnn.benchmark = False
    torch.backends.cuda.matmul.allow_tf32 = False
    if args.device == 'cuda' and not torch.cuda.is_available():
        raise RuntimeError('CUDA is unavailable')
    device = torch.device(args.device)
    random.seed(42)
    torch.manual_seed(42)
    manifest, data = load_data(args.data_dir)
    families = tuple(manifest.get('families', FAMILIES))
    if not families or len(set(families)) != len(families) or set(families) - set(EXPANDED_FAMILIES):
        raise ValueError('Unsupported or repeated family in dataset manifest')
    train = data['train_questions.json']
    fit = select_fit_questions(train, families=families)
    if args.stage == 'fit':
        train = fit
        scoring_rows = generation_rows = fit
        train_probe = []
    else:
        scoring_rows = data['validation_questions.json']
        generation_rows = select_generation_questions(scoring_rows, 10, families)
        train_probe = select_generation_questions(train, 10, families)
    with (LAB_ROOT / 'work/sft/meta.pkl').open('rb') as stream:
        meta = pickle.load(stream)
    # Check all used train/validation strings, but never open the holdout.
    for rows in (train, scoring_rows):
        for start in range(0, len(rows), 256):
            for side in ('positive', 'negative'):
                encode_rows(rows[start:start + 256], side, meta['stoi'], torch.device('cpu'))
    sys.path.insert(0, str(LAB_ROOT / 'work'))
    from model import GPT, GPTConfig
    checkpoint = torch.load(args.init_checkpoint, map_location='cpu', weights_only=True)
    if args.stage == 'dpo' and checkpoint.get('stage') != 'sft':
        raise ValueError('This route requires an explicitly selected SFT checkpoint for DPO')
    model_args = dict(checkpoint['model_args'])
    # Explicit experiment setting, not a modification to teacher model.py.
    model_args['dropout'] = 0.0
    policy = GPT(GPTConfig(**model_args))
    state = checkpoint.get('model_state_dict', checkpoint.get('model'))
    policy.load_state_dict({k.removeprefix('_orig_mod.'): v for k, v in state.items()}, strict=True)
    policy.to(device)
    del checkpoint, state
    reference = freeze_reference(policy) if args.stage == 'dpo' else None
    reference_hash = state_digest(reference) if reference is not None else None
    evidence.update({
        'config': {'stage': args.stage, 'seed': 42, 'learning_rate': args.learning_rate,
                   'weight_decay': 0.01, 'gradient_clip_norm': 1.0, 'dropout': 0.0,
                   'batch_size': 32 if args.stage == 'fit' else 64, 'epochs': args.epochs,
                   'max_steps': args.max_steps, 'beta': args.beta if reference is not None else None,
                   'scheduler': 'constant', 'dtype': 'float32',
                   'objective': 'original reference-model DPO, response logprob sums, no SFT term'
                   if reference is not None else 'positive-response token-weighted cross entropy',
                   'decoding': 'teacher greedy top_k=1; max_new_tokens=64',
                   'selection': 'generation correct count, then lower positive-response NLL; includes initialization'},
        'dataset': {'negative_mode': manifest['negative_mode'], 'train_rows': len(train), 'families': list(families),
                    'holdout_opened': False, 'scoring_split': 'training-only' if args.stage == 'fit' else 'validation'},
        'environment': {'python': sys.version, 'torch': str(torch.__version__), 'cuda': torch.version.cuda,
                        'gpu': torch.cuda.get_device_name() if device.type == 'cuda' else None},
        'hashes': {'init_checkpoint': sha256(args.init_checkpoint), 'model_source': sha256(LAB_ROOT / 'work/model.py'),
                   'tokenizer': sha256(LAB_ROOT / 'work/sft/meta.pkl'), 'notebook': sha256(LAB_ROOT / 'work/dpo/dpo.ipynb'),
                   'dataset_manifest': sha256(args.data_dir / 'manifest.json'),
                   'sources': {name: sha256(Path(__file__).parent / name) for name in (
                       'sft_dpo_experiment.py', 'preference_objectives.py', 'response_scoring.py',
                       'baseline_pilot.py', 'baseline_smoke.py', 'build_math_dataset.py')}},
        'fit_questions': fit if args.stage == 'fit' else None,
        'steps': [], 'evaluations': [],
    })
    optimizer = torch.optim.AdamW(policy.parameters(), lr=args.learning_rate, weight_decay=0.01)
    best_key = None

    def check(step, epoch):
        nonlocal best_key
        metrics = evaluate(policy, reference, scoring_rows, generation_rows, train_probe, meta, device, args.beta, families)
        metrics.update({'step': step, 'epoch': epoch})
        evidence['evaluations'].append(metrics)
        count = metrics['generation']['correct']
        key = (count, -metrics['positive_response_nll'])
        print(f"{args.stage} step={step} epoch={epoch}: generation={count}/{len(generation_rows)}, "
              f"exact={metrics['generation']['exact_positive']}, NLL={metrics['positive_response_nll']:.6f}", flush=True)
        if best_key is None or key > best_key:
            best_key = key
            evidence['best_checkpoint'] = save_checkpoint(policy, model_args, args.output_dir / 'best_checkpoint.pt',
                                                          args.stage, step, meta, device, generation_rows[0]['prompt'])
            evidence['best_checkpoint']['generation_correct'] = count
        return metrics

    before = check(0, 0)
    if reference is not None and not math.isclose(before['dpo_loss'], math.log(2), abs_tol=1e-6):
        raise RuntimeError('Initial identical policy/reference DPO loss is not log(2)')
    step = 0
    fit_passed = False
    batch_size = 32 if args.stage == 'fit' else 64
    total_epochs = args.max_steps if args.stage == 'fit' else args.epochs
    order_rng = random.Random(42)
    for epoch in range(1, total_epochs + 1):
        order = list(range(len(train)))
        order_rng.shuffle(order)
        seen = 0
        for start in range(0, len(order), batch_size):
            policy.train()
            chunk = [train[i] for i in order[start:start + batch_size]]
            positive = encode_rows(chunk, 'positive', meta['stoi'], device)
            optimizer.zero_grad(set_to_none=True)
            if reference is None:
                sums, counts = response_scores(policy, positive, meta['stoi']['?'])
                loss = sft_loss(sums, counts)
            else:
                negative = encode_rows(chunk, 'negative', meta['stoi'], device)
                both = torch.cat((positive, negative))
                policy_sums, _ = response_scores(policy, both, meta['stoi']['?'])
                with torch.no_grad():
                    ref_sums, _ = response_scores(reference, both, meta['stoi']['?'])
                pos, neg = policy_sums.chunk(2)
                ref_pos, ref_neg = ref_sums.chunk(2)
                loss = dpo_loss(pos, neg, ref_pos, ref_neg, args.beta)
            if not torch.isfinite(loss):
                raise RuntimeError('Non-finite training loss')
            loss.backward()
            norm = torch.nn.utils.clip_grad_norm_(policy.parameters(), 1.0, error_if_nonfinite=True)
            optimizer.step()
            step += 1
            seen += len(chunk)
            evidence['steps'].append({'step': step, 'epoch': epoch, 'batch_rows': len(chunk),
                                      'loss': loss.item(), 'gradient_norm_before_clip': norm.item()})
            if step == 1 or step % 50 == 0:
                print(f"{args.stage} training step={step} loss={loss.item():.6f}", flush=True)
            if args.max_steps is not None and step >= args.max_steps:
                break
        due = args.stage != 'fit' or step % 50 == 0 or step >= args.max_steps
        if due:
            metrics = check(step, epoch)
            metrics['training_rows_seen_this_epoch'] = seen
            if args.stage == 'fit' and metrics['generation']['correct'] == len(fit):
                fit_passed = True
                break
        if args.max_steps is not None and step >= args.max_steps:
            break
    evidence['fit_gate_passed'] = fit_passed if args.stage == 'fit' else None
    evidence['last_checkpoint'] = save_checkpoint(policy, model_args, args.output_dir / 'last_checkpoint.pt',
                                                  args.stage, step, meta, device, generation_rows[0]['prompt'])
    if reference is not None:
        if state_digest(reference) != reference_hash or any(p.grad is not None or p.requires_grad for p in reference.parameters()):
            raise RuntimeError('Reference model changed or received gradients')
        evidence['reference'] = {'initial_state_sha256': reference_hash, 'unchanged': True, 'gradients_absent': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage', choices=('fit', 'sft', 'dpo'), required=True)
    parser.add_argument('--device', choices=('cpu', 'cuda'), default='cpu')
    parser.add_argument('--data-dir', type=Path, required=True)
    parser.add_argument('--init-checkpoint', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--epochs', type=int, default=5)
    parser.add_argument('--max-steps', type=int)
    parser.add_argument('--learning-rate', type=float, required=True)
    parser.add_argument('--beta', type=float, default=0.1)
    args = parser.parse_args()
    if args.stage == 'fit' and args.max_steps is None:
        args.max_steps = 500
    if not 1 <= args.epochs <= 20 or not 0 < args.learning_rate <= 1e-3 or not 0 < args.beta <= 1:
        parser.error('Invalid bounded experiment settings')
    if args.max_steps is not None and not 1 <= args.max_steps <= 2000:
        parser.error('max-steps must be between 1 and 2000')
    args.output_dir.mkdir(parents=True, exist_ok=False)
    evidence = {'status': 'running', 'started_utc': datetime.now(timezone.utc).isoformat(),
                'scope': 'Assistant-authored local diagnostic, not student submission or TA test performance.'}
    started = time.perf_counter()
    try:
        run(args, evidence)
        evidence['status'] = 'completed'
    except Exception as error:
        evidence.update({'status': 'failed', 'error': f'{type(error).__name__}: {error}'})
        raise
    finally:
        evidence['elapsed_seconds'] = time.perf_counter() - started
        (args.output_dir / 'evidence.json').write_text(json.dumps(evidence, indent=2, ensure_ascii=False, allow_nan=False) + '\n')


if __name__ == '__main__':
    main()

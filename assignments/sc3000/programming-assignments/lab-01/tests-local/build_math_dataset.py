"""Assistant-assisted data preparation, extending the student's addition loop.

Local working utility, not student submission code. Answers are computed rather
than sampled from an LLM. Equivalent arithmetic facts stay in the same split.
"""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import pickle
import random
import re


LAB_ROOT = Path(__file__).resolve().parents[1]
FAMILIES = ("addition", "subtraction", "linear_add", "linear_sub",
            "multiplication", "division", "linear_mul")
EXPANDED_FAMILIES = FAMILIES + ("linear_sub_left", "linear_div")
TEACHER_PROMPTS = ("17+19=?", "3*17=?", "72/4=?", "72-x=34,x=?", "x*11=44,x=?")


def fact_key(kind, left, right):
    return f"{kind}:{min(left, right)}:{max(left, right)}"


def solve_prompt(prompt):
    """Independent integer arithmetic checker; never evaluate arbitrary code."""
    match = re.fullmatch(r"(\d+)([+*/-])(\d+)=\?", prompt)
    if match:
        left, operator, right = match.groups()
        left, right = int(left), int(right)
        if operator == "+":
            return left + right, fact_key("add", left, right)
        if operator == "-":
            return left - right, fact_key("add", right, left - right)
        if operator == "*":
            return left * right, fact_key("mul", left, right)
        if right == 0 or left % right:
            raise ValueError("This initial dataset permits exact integer division only")
        return left // right, fact_key("mul", right, left // right)
    match = re.fullmatch(r"x\+(\d+)=(\d+),x=\?", prompt)
    if match:
        known, total = map(int, match.groups())
        return total - known, fact_key("add", known, total - known)
    match = re.fullmatch(r"(\d+)-x=(\d+),x=\?", prompt)
    if match:
        total, known = map(int, match.groups())
        return total - known, fact_key("add", known, total - known)
    match = re.fullmatch(r"x-(\d+)=(\d+),x=\?", prompt)
    if match:
        known, difference = map(int, match.groups())
        return known + difference, fact_key("add", known, difference)
    match = re.fullmatch(r"x/(\d+)=(\d+),x=\?", prompt)
    if match:
        divisor, quotient = map(int, match.groups())
        if divisor == 0:
            raise ValueError("Division by zero is undefined")
        return divisor * quotient, fact_key("mul", divisor, quotient)
    match = re.fullmatch(r"(?:x\*(\d+)|(\d+)\*x)=(\d+),x=\?", prompt)
    if match:
        first, second, product = match.groups()
        factor, product = int(first or second), int(product)
        if factor == 0 or product % factor:
            raise ValueError("Equation must have a unique integer solution")
        return product // factor, fact_key("mul", factor, product // factor)
    raise ValueError(f"Unrecognised prompt: {prompt!r}")


def parse_generated_answer(response):
    """Read an explicit first integer answer, never a number in the question.

    Supports the training format, a bare integer, or x=<integer>. This is an
    operational metric, not a parser for every possible valid math explanation.
    """
    match = re.fullmatch(
        r"\s*(?:The answer is\s+|x\s*=\s*)?(-?\d+)"
        r"(?:\s*\.?\s*|\s*,?\s+because\b[^\n]*)", response
    )
    return int(match.group(1)) if match else None


def rows_for_fact(kind, left, right, rng):
    if kind == "add":
        total = left + right
        return [
            ("addition", f"{left}+{right}=?", total, f"{left}+{right}"),
            ("subtraction", f"{total}-{left}=?", right, f"{total}-{left}"),
            ("linear_add", f"x+{left}={total},x=?", right, f"{total}-{left}"),
            ("linear_sub", f"{total}-x={left},x=?", right, f"{total}-{left}"),
        ]
    product = left * right
    equation = rng.choice((f"x*{right}={product},x=?", f"{right}*x={product},x=?"))
    return [
        ("multiplication", f"{left}*{right}=?", product, f"{left}*{right}"),
        ("division", f"{product}/{right}=?", left, f"{product}/{right}"),
        ("linear_mul", equation, left, f"{product}/{right}"),
    ]


def build_dataset(negative_mode="mixed", train_facts=2000, validation_facts=100,
                  holdout_facts=100):
    split_sizes = {"train": train_facts, "validation": validation_facts, "holdout": holdout_facts}
    if any(size <= 0 for size in split_sizes.values()):
        raise ValueError("All splits must be nonempty")
    if negative_mode not in ("mixed", "refusal"):
        raise ValueError("Unsupported negative mode")
    reserved = {solve_prompt(prompt)[1] for prompt in TEACHER_PROMPTS}
    prototype = LAB_ROOT / "work/dpo/prototype_pairs.json"
    if prototype.exists():
        reserved.update(solve_prompt(row["positive"].split(" ", 1)[0])[1]
                        for row in json.loads(prototype.read_text()))
    splits = {name: [] for name in split_sizes}
    for kind in ("add", "mul"):
        pool = [(a, b) for a in range(100)
                for b in range(a if kind == "add" else max(1, a), 100)
                if fact_key(kind, a, b) not in reserved]
        random.Random(20260915 if kind == "add" else 20260916).shuffle(pool)
        if sum(split_sizes.values()) > len(pool):
            raise ValueError("Requested more unique arithmetic facts than available")
        offset = 0
        for split_index, (split, count) in enumerate(split_sizes.items()):
            rng = random.Random(4200 + split_index + (0 if kind == "add" else 10))
            for index, (left, right) in enumerate(pool[offset:offset + count]):
                key = fact_key(kind, left, right)
                for family_index, (family, prompt, answer, explanation) in enumerate(
                        rows_for_fact(kind, left, right, rng)):
                    positive = f"{prompt} The answer is {answer} because {explanation}={answer}."
                    wrong_answer = answer + rng.choice((-2, -1, 1, 2))
                    wrong = f"{prompt} The answer is {wrong_answer} because {explanation}={wrong_answer}."
                    refusal = f"{prompt} Sorry, I don't know."
                    negative_kind = "wrong_answer" if negative_mode == "mixed" and (index + family_index) % 2 == 0 else "refusal"
                    splits[split].append({
                        "family": family, "prompt": prompt, "answer": answer,
                        "fact_key": key, "positive": positive,
                        "negative": wrong if negative_kind == "wrong_answer" else refusal,
                        "negative_kind": negative_kind,
                    })
            offset += count
    for index, rows in enumerate(splits.values()):
        random.Random(6300 + index).shuffle(rows)
    return splits, sorted(reserved)


def validate_dataset(splits, stoi, reserved):
    fact_sets, prompt_sets, summaries = {}, {}, {}
    for split, rows in splits.items():
        fact_sets[split] = {row["fact_key"] for row in rows}
        prompt_sets[split] = {row["prompt"] for row in rows}
        if len(prompt_sets[split]) != len(rows):
            raise ValueError("Duplicate prompts")
        if fact_sets[split] & set(reserved):
            raise ValueError("Teacher/prototype arithmetic facts leaked into a split")
        lengths = []
        for row in rows:
            answer, key = solve_prompt(row["prompt"])
            if (answer, key) != (row["answer"], row["fact_key"]):
                raise ValueError("Independent arithmetic check failed")
            for label in ("positive", "negative"):
                prefix = row["prompt"] + " "
                if not row[label].startswith(prefix):
                    raise ValueError("Positive/negative questions differ")
                text = row[label] + "\n\n\n\n"
                if set(text) - set(stoi) or len(text) > 64:
                    raise ValueError("Unsupported character or teacher truncation")
                lengths.append(len(text))
                parsed = parse_generated_answer(row[label][len(prefix):])
                if (label == "positive" and parsed != answer) or (label == "negative" and parsed == answer):
                    raise ValueError("Preference answer check failed")
                if label == "negative" and row["negative_kind"] == "wrong_answer" and parsed is None:
                    raise ValueError("Wrong-answer negative did not contain an answer")
                if parsed is not None:
                    explanation = re.fullmatch(
                        r"The answer is (-?\d+) because (\d+[+*/-]\d+)=(-?\d+)\.",
                        row[label][len(prefix):],
                    )
                    if not explanation:
                        raise ValueError("Missing one-step arithmetic explanation")
                    first, expression, last = explanation.groups()
                    computed, expression_key = solve_prompt(expression + "=?")
                    if int(first) != int(last) or (computed, expression_key) != (answer, key):
                        raise ValueError("Explanation does not match the question's arithmetic fact")
        summaries[split] = {
            "pairs": len(rows), "unique_prompts": len(prompt_sets[split]),
            "unique_arithmetic_facts": len(fact_sets[split]),
            "by_family": dict(sorted(Counter(row["family"] for row in rows).items())),
            "negative_kinds": dict(Counter(row["negative_kind"] for row in rows)),
            "max_length_including_four_newlines": max(lengths),
        }
    for index, first in enumerate(splits):
        for second in list(splits)[index + 1:]:
            if fact_sets[first] & fact_sets[second] or prompt_sets[first] & prompt_sets[second]:
                raise ValueError("Train/validation/holdout leakage")
    return summaries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--negative-mode", choices=("mixed", "refusal"), default="mixed")
    args = parser.parse_args()
    with (LAB_ROOT / "work/sft/meta.pkl").open("rb") as stream:
        stoi = pickle.load(stream)["stoi"]
    splits, reserved = build_dataset(args.negative_mode)
    summary = validate_dataset(splits, stoi, reserved)
    args.output_dir.mkdir(parents=True, exist_ok=False)
    files = {}
    for split, rows in splits.items():
        name = "pos_neg_pairs.json" if split == "train" else f"{split}_pairs.json"
        pairs = [{key: row[key] for key in ("positive", "negative")} for row in rows]
        for filename, values in ((name, pairs), (f"{split}_questions.json", rows)):
            path = args.output_dir / filename
            path.write_text(json.dumps(values, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            files[filename] = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest = {
        "version": "math-v1", "negative_mode": args.negative_mode,
        "provenance": "Assistant-assisted extension of the student's addition loop; local data preparation, not student submission code.",
        "generator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "split_policy": "Disjoint canonical arithmetic facts, including inverse operations and equation variants; teacher examples and earlier prototype facts excluded.",
        "domain": "Nonnegative integers from operands 0..99; multiplication factors not both zero; division and equations have unique integer answers. Products up to 9801 and sums up to 198.",
        "limits": "This is an initial synthetic distribution, not a claim about the TA private test distribution. No fractions, multi-step expressions or negative correct answers yet.",
        "reserved_fact_keys": reserved, "splits": summary, "sha256": files,
    }
    (args.output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

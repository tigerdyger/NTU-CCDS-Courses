"""Assistant-assisted data preparation, NOT student submission code.

Extend only v1 train/validation facts. The original rows and order are preserved,
new prompts are appended, and no holdout file is opened or rewritten.
"""

import argparse
from collections import Counter
import copy
import hashlib
import json
from pathlib import Path
import pickle
import random

from build_math_dataset import EXPANDED_FAMILIES, LAB_ROOT, validate_dataset


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_source(directory):
    manifest = json.loads((directory / "manifest.json").read_text())
    if manifest["version"] != "math-v1" or manifest["negative_mode"] != "mixed":
        raise ValueError("v2 requires the existing mixed-negative v1 dataset")
    splits = {}
    for split in ("train", "validation"):
        question_name = f"{split}_questions.json"
        pair_name = "pos_neg_pairs.json" if split == "train" else "validation_pairs.json"
        for name in (question_name, pair_name):
            if sha256(directory / name) != manifest["sha256"][name]:
                raise ValueError(f"Source hash mismatch: {name}")
        rows = json.loads((directory / question_name).read_text())
        pairs = json.loads((directory / pair_name).read_text())
        if pairs != [{key: row[key] for key in ("positive", "negative")} for row in rows]:
            raise ValueError("Source pairs and question records disagree")
        splits[split] = rows
    return manifest, splits


def extend_splits(source_splits):
    result = copy.deepcopy(source_splits)
    for split_index, (split, rows) in enumerate(result.items()):
        rng = random.Random(2026091600 + split_index)
        prompts = {row["prompt"] for row in rows}
        facts = sorted({row["fact_key"] for row in rows})
        new_counts = Counter()
        for key in facts:
            kind, left, right = key.split(":")
            left, right = int(left), int(right)
            if kind == "add":
                variants = [("linear_sub_left", f"x-{left}={right},x=?",
                             left + right, f"{left}+{right}")]
            elif kind == "mul":
                product = left * right
                variants = [
                    ("linear_div", f"x/{right}={left},x=?", product, f"{left}*{right}"),
                    ("multiplication", f"{right}*{left}=?", product, f"{right}*{left}"),
                ]
                if left != 0:
                    variants.append(("division", f"{product}/{left}=?", right, f"{product}/{left}"))
            else:
                raise ValueError(f"Unexpected arithmetic fact kind: {kind}")
            for family, prompt, answer, expression in variants:
                if prompt in prompts:
                    continue
                # Balance new negatives within each family, without touching v1.
                negative_kind = "wrong_answer" if new_counts[family] % 2 == 0 else "refusal"
                wrong = answer + rng.choice((-2, -1, 1, 2))
                rows.append({
                    "family": family, "prompt": prompt, "answer": answer, "fact_key": key,
                    "positive": f"{prompt} The answer is {answer} because {expression}={answer}.",
                    "negative": (f"{prompt} The answer is {wrong} because {expression}={wrong}."
                                 if negative_kind == "wrong_answer" else f"{prompt} Sorry, I don't know."),
                    "negative_kind": negative_kind,
                })
                prompts.add(prompt)
                new_counts[family] += 1
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, default=LAB_ROOT / "work/dpo/math-v1-mixed")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    original_manifest, source = load_source(args.source_dir)
    with (LAB_ROOT / "work/sft/meta.pkl").open("rb") as stream:
        stoi = pickle.load(stream)["stoi"]
    reserved = original_manifest["reserved_fact_keys"]
    validate_dataset(source, stoi, reserved)
    expanded = extend_splits(source)
    summaries = validate_dataset(expanded, stoi, reserved)
    for split in source:
        if expanded[split][:len(source[split])] != source[split]:
            raise RuntimeError("Original rows/order changed")
        if {r["fact_key"] for r in expanded[split]} != {r["fact_key"] for r in source[split]}:
            raise RuntimeError("Fact membership changed")
    args.output_dir.mkdir(parents=True, exist_ok=False)
    files = {}
    for split, rows in expanded.items():
        pair_name = "pos_neg_pairs.json" if split == "train" else "validation_pairs.json"
        pairs = [{key: row[key] for key in ("positive", "negative")} for row in rows]
        for name, values in ((pair_name, pairs), (f"{split}_questions.json", rows)):
            path = args.output_dir / name
            path.write_text(json.dumps(values, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            files[name] = sha256(path)
    manifest = {
        "version": "math-v2", "negative_mode": "mixed", "families": list(EXPANDED_FAMILIES),
        "provenance": "Assistant-assisted data preparation extending the student's original loop; not student submission code.",
        "generator_sha256": sha256(Path(__file__)),
        "validator_sha256": sha256(Path(__file__).with_name("build_math_dataset.py")),
        "source_manifest_sha256": sha256(args.source_dir / "manifest.json"),
        "source_split_sha256": {name: value for name, value in original_manifest["sha256"].items()
                                if name in files},
        "split_policy": "Preserve all v1 train/validation rows, order and fact membership; append variants only within the same split.",
        "domain": original_manifest["domain"],
        "limits": "No new independent arithmetic facts or larger numeric ranges. Added x-a=b, x/a=b, reversed multiplication and inverse-division orientation. No fractions, negative correct answers or multistep expressions.",
        "holdout_policy": "No holdout files opened or rewritten. The existing v1 holdout remains local and sealed; it covers the original seven families, not the two new equation families.",
        "reserved_fact_keys": reserved, "splits": summaries, "sha256": files,
    }
    (args.output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summaries, indent=2))


if __name__ == "__main__":
    main()

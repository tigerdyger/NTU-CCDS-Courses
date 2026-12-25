"""Run an isolated notebook copy, never overwrite student/candidate artifacts.

Assistant-authored execution tooling, not submission code. Smoke mode changes
only the copy's configuration and data bindings and labels the result clearly.
Full and canonical modes require a scheduled CUDA allocation; canonical mode
executes an unmodified copy of the notebook source and retains its real outputs.
"""
import argparse
import ast
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys

import nbformat
from nbclient import NotebookClient


LAB_ROOT = Path(__file__).resolve().parents[1]
DATA_FILES = ("manifest.json", "train_questions.json", "validation_pairs.json",
              "validation_questions.json")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(args):
    dataset_name = args.dataset_name
    if Path(dataset_name).name != dataset_name or dataset_name in ("", ".", ".."):
        raise ValueError("Dataset name must be a single directory name")
    if args.capture_metrics and args.mode != "canonical":
        raise ValueError("--capture-metrics is for canonical runs")
    if args.mode in ("full", "canonical") and (args.device != "cuda" or not os.environ.get("SLURM_JOB_ID")):
        raise ValueError("Complete runs require --device cuda inside a Slurm allocation")
    if args.preexisting_checkpoint and args.mode != "smoke":
        raise ValueError("A preexisting checkpoint sentinel is only for smoke diagnostics")
    if args.mode == "canonical":
        import torch
        if not torch.cuda.is_available():
            raise RuntimeError("Canonical GPU execution requires available CUDA")
    output = args.output_dir.resolve()
    output.relative_to((LAB_ROOT / "outputs").resolve())
    source = LAB_ROOT / "work/dpo/dpo.ipynb"
    pretrained = LAB_ROOT / "work/sft/gpt.pt"
    if digest(pretrained) != "7fa3d597e629bdf45ebf0136e310e4bec05682f3c024a78fe402903fbb3bc050":
        raise ValueError("Pretrained model differs from reviewed input")
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    dpo = work / "dpo"
    (work / "sft").mkdir(parents=True)
    (dpo / dataset_name).mkdir(parents=True)
    copied = {}
    for relative in ("model.py", "configurator.py", "sft/meta.pkl", "dpo/pos_neg_pairs.json"):
        src, dest = LAB_ROOT / "work" / relative, work / relative
        shutil.copy2(src, dest)
        copied[relative] = digest(dest)
    # Read-only reference to the large immutable input; never used as an output.
    (work / "sft/gpt.pt").symlink_to(pretrained)
    copied["sft/gpt.pt"] = digest(pretrained)
    for name in DATA_FILES:
        src, dest = LAB_ROOT / "work/dpo" / dataset_name / name, dpo / dataset_name / name
        shutil.copy2(src, dest)
        copied["dpo/" + dataset_name + "/" + name] = digest(dest)
    if args.preexisting_checkpoint:
        (dpo / "dpo.pt").write_bytes(b"Preexisting rerun diagnostic sentinel, not model weights.")
    notebook = nbformat.read(source, as_version=4)
    for cell in notebook.cells:
        if cell.cell_type == "code":
            cell.outputs = []
            cell.execution_count = None
    if args.mode != "canonical":
        cells = {c.id: c for c in notebook.cells}
        cells["876dd92d"].source += (
            "\n# Isolated runner: assert the requested runtime; retain the original training settings.\n"
            "torch.set_num_threads(2)\n"
            f"device = torch.device({args.device!r})\n"
            "if device.type == 'cuda' and not torch.cuda.is_available():\n"
            "    raise RuntimeError('Requested CUDA is unavailable')\n"
            "print('Runtime:', sys.executable, torch.__version__, device)\n"
        )
        if args.mode == "smoke":
            cells["876dd92d"].source += (
                "\n# SMOKE ONLY: not the full experiment or a quality estimate.\n"
                "sft_epochs = 1\ndpo_epochs = 1\nbatch_size = 2\nmax_new_tokens = 2\n"
            )
            cells["7edf3d44"].source += (
                "\n# SMOKE ONLY: original files checked above; reduce runtime bindings in this copy.\n"
                "train_tokens = tuple(t[:3] for t in train_tokens)\n"
                "validation_tokens = tuple(t[:3] for t in validation_tokens)\n"
                "generation_questions = generation_questions[:2]\n"
                "make_sft_batches = batch_factory(train_tokens, batch_size, device, rng=random.Random(seed))\n"
                "make_dpo_batches = batch_factory(train_tokens, batch_size, device, rng=random.Random(seed))\n"
                "make_validation_batches = batch_factory(validation_tokens, batch_size, device)\n"
                "print('SMOKE ONLY: 3 train rows, 3 validation rows, 2 prompts, 1 epoch per stage.')\n"
            )
        notebook.cells.insert(0, nbformat.v4.new_markdown_cell(
            f"# Isolated {args.mode} execution\n\n"
            "Generated execution artifact, not the canonical student notebook or a submission. "
            "Runtime overrides are labelled in the affected cells; original source is preserved."
        ))
    if args.mode != "canonical" or args.capture_metrics:
        notebook.cells.append(nbformat.v4.new_code_cell(
            "# Execution evidence only; not part of the student's training algorithm.\n"
            "run_metrics = {\n"
            "    'sft_key': list(sft_key), 'dpo_key': list(dpo_key),\n"
            "    'sft_epochs': sft_epochs, 'dpo_epochs': dpo_epochs,\n"
            "    'training_rows': len(train_tokens[0]), 'validation_rows': len(validation_tokens[0]),\n"
            "    'generation_questions': len(generation_questions),\n"
            "    'max_new_tokens': max_new_tokens, 'device': str(device),\n"
            "    'torch_version': str(torch.__version__), 'python_executable': sys.executable,\n"
            "    'history': evaluation_history,\n"
            "    'selected_dpo_differs_from_sft': any(not torch.equal(v, best_sft_state[k])\n"
            "                                         for k, v in best_dpo_state.items()),\n"
            "    'reference_matches_selected_sft': all(torch.equal(v, best_sft_state[k])\n"
            "                                           for k, v in reference.state_dict().items()),\n"
            "}\n"
            "with (notebook_dir / 'run_metrics.json').open('x', encoding='utf-8') as metrics_file:\n"
            "    json.dump(run_metrics, metrics_file, indent=2)\n"
            "print('Execution evidence recorded.')\n"
        ))
    destination = dpo / "dpo.ipynb"
    evidence = {
        "mode": args.mode, "submission": False, "started_utc": datetime.now(timezone.utc).isoformat(),
        "source_notebook_sha256": digest(source), "inputs_sha256": copied,
        "slurm_job_id": os.environ.get("SLURM_JOB_ID"), "status": "running",
        "preexisting_checkpoint": args.preexisting_checkpoint,
    }
    expected_evaluations = None
    try:
        client = NotebookClient(notebook, timeout=1200, kernel_name="python3",
                                resources={"metadata": {"path": str(dpo)}})
        kernel_env = dict(os.environ, PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", ""))
        client.execute(env=kernel_env)
        if args.mode == "canonical":
            if args.capture_metrics:
                # The added cell only observes the completed run. Keep its
                # metrics sidecar, but save exactly the original notebook cells.
                notebook.cells.pop()
            original = nbformat.read(source, as_version=4)
            if [(cell.cell_type, cell.id, cell.source) for cell in notebook.cells] != [
                (cell.cell_type, cell.id, cell.source) for cell in original.cells
            ]:
                raise RuntimeError("Canonical run changed the notebook source")
            streams = "".join("".join(output.get("text", ""))
                              for cell in notebook.cells if cell.cell_type == "code"
                              for output in cell.outputs if output.output_type == "stream")
            configuration = next(cell.source for cell in original.cells if cell.id == "876dd92d")
            epochs = {}
            for node in ast.parse(configuration).body:
                if isinstance(node, ast.Assign) and len(node.targets) == 1:
                    name = getattr(node.targets[0], "id", None)
                    if name in ("sft_epochs", "dpo_epochs"):
                        epochs[name] = ast.literal_eval(node.value)
            expected_evaluations = epochs["sft_epochs"] + epochs["dpo_epochs"] + 2
            evaluation_count = len(re.findall(r"(?m)^Evaluation \d+: \d+/\d+ correct;", streams))
            if evaluation_count != expected_evaluations:
                raise RuntimeError(f"Expected {expected_evaluations} complete evaluations, got {evaluation_count}")
            if any(output.output_type == "error" for cell in notebook.cells if cell.cell_type == "code"
                   for output in cell.outputs):
                raise RuntimeError("Canonical run contains an error output")
            executed_code_cells = sum(cell.execution_count is not None
                                      for cell in notebook.cells if cell.cell_type == "code")
            if executed_code_cells != sum(cell.cell_type == "code" for cell in notebook.cells):
                raise RuntimeError("Not every canonical code cell executed")
            evidence.update(status="completed", checkpoint_sha256=digest(dpo / "dpo.pt"),
                            evaluations=evaluation_count,
                            executed_code_cells=executed_code_cells)
            if args.capture_metrics:
                metrics = json.loads((dpo / "run_metrics.json").read_text())
                if len(metrics["history"]) != expected_evaluations or not metrics["reference_matches_selected_sft"]:
                    raise RuntimeError("Post-run metrics or reference check failed")
                evidence.update(metrics=metrics, post_run_metrics_cell_removed=True)
        else:
            metrics = json.loads((dpo / "run_metrics.json").read_text())
            expected_evaluations = metrics["sft_epochs"] + metrics["dpo_epochs"] + 2
            if len(metrics["history"]) != expected_evaluations:
                raise RuntimeError("Unexpected evaluation count")
            if not metrics["reference_matches_selected_sft"]:
                raise RuntimeError("Reference changed during DPO")
            evidence.update(status="completed", checkpoint_sha256=digest(dpo / "dpo.pt"), metrics=metrics)
    except BaseException as error:
        evidence.update(status="failed", error=f"{type(error).__name__}: {error}")
        raise
    finally:
        nbformat.write(notebook, destination)
        evidence["finished_utc"] = datetime.now(timezone.utc).isoformat()
        (output / "evidence.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    print(json.dumps({"status": evidence["status"], "mode": args.mode,
                      "output": str(output), "evaluations": evidence.get("evaluations", expected_evaluations),
                      "source_notebook_unchanged": digest(source) == evidence["source_notebook_sha256"]}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("smoke", "full", "canonical"), default="smoke")
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--dataset-name", default="math-v1-mixed")
    parser.add_argument("--capture-metrics", action="store_true",
                        help="Record post-run metrics while retaining the canonical notebook cells")
    parser.add_argument("--preexisting-checkpoint", action="store_true",
                        help="Smoke-test Run All with an existing dpo.pt in the isolated copy")
    run(parser.parse_args())

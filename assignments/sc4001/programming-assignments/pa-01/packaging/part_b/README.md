# SC4001 PA1 Part B: Chest X-ray Classification

This archive contains the code required to reproduce Part B. Place the supplied
`chestxray_binary_64.npz` file in the archive root before running the commands
below. Generated files are written to `outputs/part_b/`.

## Labels and architecture rules

- Label 0 is normal/healthy; label 1 is pneumonia and is the positive class.
- B1 applies dropout p=0.5 only after ReLU in hidden `fc,64` and `fc,32`.
- B2 and B3 use no dropout.
- Every convolution is followed by batch normalization and ReLU and has no
  bias. Fully connected layers use bias.
- The final `fc,1` layer returns one raw logit, passed directly to
  `BCEWithLogitsLoss` without sigmoid.

## Local environment and checks

The project supports Python 3.11--3.14. `pyproject.toml` and `uv.lock` specify
the local environment; the core dependencies are PyTorch 2.x, NumPy 2.x, and
Matplotlib 3.11+.

```bash
uv sync
uv run python -m pytest -q
uv run python -m src.run_part_b --stage smoke --device auto
```

Model selection uses seed 42 and Grad-CAM sampling uses seed 2026. Adam is used
for at most 20 epochs. Early stopping monitors validation BCE loss with patience
4 and minimum improvement 1e-4. B1 learning rate and B2 batch size are selected
by validation classification error at their loss-selected checkpoints, with
validation loss as a deterministic tie-break. After selection, each of B1, B2
and B3 is freshly initialised and trained on all 5,232 train-plus-validation
images for its own best epoch count (14, 12, and 14 in the reported run).
This final training uses a new optimiser and no further early stopping. Image
normalisation retains the original training-partition statistics specified in
the handout. The test split is evaluated only after final training, and B4 uses
these final models, not the validation-selected checkpoints.

Grad-CAM targets the last Conv-BN-ReLU output for AlexNet-like (`features.4`)
and VGG-like (`features.7`), and the final residual block output after addition
and ReLU for ResNet-like (`blocks.2`). B4 records these targets in its summary.

## TC1 GPU reproduction

The verified TC1 environment is Python 3.11.14, PyTorch 2.5.1+cu118, CUDA build
11.8, NumPy 2.1.3, and one Tesla V100 32 GB. From the project directory on TC1,
submit each job only after the previous job has completed successfully. Check
its exit status and logs in `outputs/slurm/` for errors (a nonempty `.err` file
may also contain normal test progress):

```bash
mkdir -p outputs/slurm
sbatch cluster/tc1_setup_env.sbatch
sbatch cluster/tc1_environment_probe.sbatch
sbatch cluster/tc1_gpu_smoke.sbatch
sbatch cluster/tc1_part_b.sbatch
```

The final job runs B1--B3 selection and combined-data retraining. Copy
`outputs/part_b/` back to the local project,
then generate the validation plots and B4 Grad-CAM figure from the saved
checkpoints:

```bash
rsync -av USER@TC1_HOST:~/sc4001-pa1/outputs/part_b/ outputs/part_b/
uv run python -m src.run_part_b --stage b4 --device cpu
```

On a CUDA-capable local system, the whole pipeline can instead be run with:

```bash
uv run python -m src.run_part_b --stage all --device auto
```

If the B1--B3 selection outputs already exist, the final training alone can be
repeated with `sbatch cluster/tc1_part_b_refit.sbatch` on TC1, or:

```bash
uv run python -m src.run_part_b --stage refit --device cuda --num-workers 4
uv run python -m src.run_part_b --stage b4 --device cpu
```

This reuses the selected hyperparameters and best epochs in the saved summaries;
it does not load selected weights for further training. Selection outputs are
not included in this code archive, so a clean checkout should start with
`--stage all` or the full TC1 workflow above. For manual CUDA commands, set
`CUBLAS_WORKSPACE_CONFIG=:4096:8` before starting Python, as the TC1 scripts do.

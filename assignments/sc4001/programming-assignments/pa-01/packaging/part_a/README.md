# SC4001 PA1 Part A: HDB Price Prediction

This archive contains the code required to reproduce Part A. Place the supplied
`hdb_price_prediction.csv` file in the archive root before running the commands
below. Generated files are written to `outputs/part_a/`.

## Environment and dependencies

The submitted runs used Python 3.12.13. The project supports Python
3.11--3.14. `pyproject.toml` and `uv.lock` specify the reproducible environment;
the main dependencies are PyTorch 2.x, NumPy 2.x, Pandas 3.x, Matplotlib
3.11+, Ray Tune 2.58+, and Captum 0.9+.

Install [uv](https://docs.astral.sh/uv/), then run:

```bash
uv sync
PYTHONPATH=src uv run python -m unittest discover -s tests -v
```

## Reproduction commands

A quick end-to-end check is:

```bash
uv run python -m src.run_part_a --quick --stage all --workers 2
```

The full experiment used:

```bash
uv run python -m src.run_part_a --stage all --workers 4
```

Model selection uses seed 42. Repeated experiments use seeds 42, 123, 456,
789, and 2026. Adam is used for at most 20 epochs. Early stopping monitors
validation RMSE with patience 4 and minimum improvement 1e-4. A3 selects lambda
and one epoch budget using seed 42 with validation early stopping. For the
reported run, lambda is 2 and all five final seeds use exactly 3 epochs, without
seed-specific reselection or final early stopping. Each final model is freshly
initialised and trained on 2017--2021, with preprocessing refitted on those
combined data. A2 retains A1's fixed six-epoch budget for all runs. The 2022 test
curve requested in A1 is recorded only after selection and is never used to
choose an epoch, model, or hyperparameter.

A2 and A3 final runs evaluate the test set only at the end. A2 also trains
separate six-epoch diagnostic models on 2017--2020, with preprocessing fitted
only there and 2021 held out for validation. End-of-epoch train/validation RMSE
and R2 curves are plotted separately for both ablations, with the baseline
for comparison (five-seed means and sample standard deviations). These
diagnostics do not access the test set or select new hyperparameters.

To repeat A2 or just A3 and
its dependent A4 analysis after A1/A2 have already completed:

```bash
uv run python -m src.run_part_a --stage a2
uv run python -m src.run_part_a --stage a3
uv run python -m src.run_part_a --stage a4
```

Raw metrics, aggregate tables, checkpoints, and report figures are written to
`outputs/part_a/`.

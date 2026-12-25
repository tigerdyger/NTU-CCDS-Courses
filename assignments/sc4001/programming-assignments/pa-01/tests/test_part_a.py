import unittest
import csv
import tempfile
from pathlib import Path
from unittest.mock import patch

import torch

from src.config import Config
from src.model import PriceModel, WideDeepPriceModel
from src.training import count_trainable_parameters, train_fixed_epochs, train_diagnostic_epochs


class PartAModelTests(unittest.TestCase):
    def setUp(self):
        self.config = Config()
        self.cardinalities = [13, 27, 44, 18]

    def test_baseline_parameter_count(self):
        model = PriceModel(self.cardinalities, 500_000.0, 100_000.0, self.config)
        self.assertEqual(count_trainable_parameters(model), 3505)

    def test_model_output_shapes(self):
        categorical = torch.zeros((7, 4), dtype=torch.long)
        continuous = torch.zeros((7, 6))
        baseline = PriceModel(
            self.cardinalities, 500_000.0, 100_000.0, self.config
        )
        wide_deep = WideDeepPriceModel(
            self.cardinalities, 500_000.0, 100_000.0, self.config, 0.5
        )
        self.assertEqual(tuple(baseline(categorical, continuous).shape), (7,))
        self.assertEqual(tuple(wide_deep(categorical, continuous).shape), (7,))

    def test_continuous_only_removes_embeddings(self):
        model = PriceModel(
            self.cardinalities,
            500_000.0,
            100_000.0,
            self.config,
            use_categorical=False,
        )
        self.assertEqual(len(model.encoder.embeddings), 0)
        self.assertEqual(model.mlp[0].in_features, 6)


class PartAProtocolTests(unittest.TestCase):
    def test_fixed_training_can_evaluate_test_only_once(self):
        model = torch.nn.Linear(1, 1)
        dataset = torch.utils.data.TensorDataset(torch.ones(2, 1))
        with (
            patch("src.training._train_epoch", return_value=10.0) as train,
            patch("src.training.evaluate_model", return_value={"rmse": 9.0, "r2": 0.5}) as evaluate,
        ):
            result = train_fixed_epochs(
                model, dataset, dataset, Config(), 3, torch.device("cpu"),
                record_test_curve=False,
            )
        self.assertEqual(train.call_count, 3)
        self.assertEqual(evaluate.call_count, 1)
        self.assertTrue(all("test_rmse" not in row for row in result["history"]))

    def test_diagnostic_curves_only_evaluate_train_and_validation(self):
        model = torch.nn.Linear(1, 1)
        train_data = torch.utils.data.TensorDataset(torch.ones(2, 1))
        validation_data = object()
        with (
            patch("src.training._train_epoch", return_value=10.0) as train,
            patch("src.training.evaluate_model", return_value={"rmse": 9.0, "r2": 0.5}) as evaluate,
        ):
            history = train_diagnostic_epochs(
                model, train_data, validation_data, Config(), 6, torch.device("cpu"),
            )
        self.assertEqual(train.call_count, 6)
        self.assertEqual([call.args[1] for call in evaluate.call_args_list],
                         [train_data, validation_data] * 6)
        self.assertEqual([row["epoch"] for row in history], list(range(1, 7)))
        self.assertTrue(all(set(row) == {"epoch", "train_rmse", "train_r2", "validation_rmse", "validation_r2"} for row in history))

    def test_a3_shares_one_selected_epoch_budget_and_reinitialises(self):
        from src import run_part_a as runner

        epoch_by_seed = {42: 3, 123: 5, 456: 2, 789: 6, 2026: 4}
        train, validation, combined, test = object(), object(), object(), object()
        prepared = {"train": train, "validation": validation, "combined": combined, "test": test}
        final_calls = []

        def build(_data, config, wide_weight):
            model = torch.nn.Linear(1, 1)
            torch.nn.init.zeros_(model.weight)
            model.wide_weight = wide_weight
            return model

        def select(model, train_data, validation_data, config, device):
            self.assertIs(train_data, train)
            self.assertIs(validation_data, validation)
            with torch.no_grad():
                model.weight.fill_(99.0)
            self.assertEqual(config.seed, 42)
            best = epoch_by_seed[42]
            return {
                "model": model, "best_epoch": best,
                "best_validation_rmse": 100.0 - model.wide_weight,
                "history": [{"epoch": i} for i in range(1, best + 5)],
            }

        def fit(model, train_data, test_data, config, epochs, device, **kwargs):
            self.assertIs(train_data, combined)
            self.assertIs(test_data, test)
            self.assertEqual(float(model.weight.item()), 0.0)
            self.assertEqual(model.wide_weight, 2.0)
            self.assertEqual(epochs, 3)
            self.assertFalse(kwargs["record_test_curve"])
            final_calls.append((config.seed, epochs))
            return {
                "model": model, "test": {"rmse": 100.0 + epochs, "r2": 0.5},
                "history": [{"epoch": i} for i in range(1, epochs + 1)],
            }

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            runner.write_json(root / "a1/summary.json", {
                "selected_hidden_width": 16, "selected_embedding_dimension": 2,
            })
            runner.write_csv(root / "a2/runs.csv", [
                {"model": "baseline_relu", "test_rmse": 100 + i, "test_r2": 0.5}
                for i in range(5)
            ])
            with (
                patch.object(runner, "prepare_data", return_value=prepared) as prep,
                patch.object(runner, "build_wide_deep", side_effect=build),
                patch.object(runner, "train_with_validation", side_effect=select) as selection,
                patch.object(runner, "train_fixed_epochs", side_effect=fit),
                patch.object(runner, "lambda_curve"),
                patch.object(runner, "model_comparison"),
            ):
                result = runner.run_a3(root)
            self.assertEqual(selection.call_count, 5)  # Only the five lambdas.
            self.assertEqual(sum(c.kwargs["fit_on_combined"] for c in prep.call_args_list), 5)
            self.assertEqual(prep.call_count, 10)  # Five selection + five combined refits.
            self.assertEqual(final_calls, [(seed, 3) for seed in epoch_by_seed])
            self.assertEqual(result["final_epoch_budget"], 3)
            self.assertFalse((root / "a3/epoch_selection.csv").exists())

    def test_a2_keeps_diagnostics_separate_from_combined_final_models(self):
        from src import run_part_a as runner

        train, validation, combined, test = object(), object(), object(), object()
        prepared = {"train": train, "validation": validation, "combined": combined, "test": test}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            runner.write_json(root / "a1/summary.json", {
                "selected_hidden_width": 16, "selected_embedding_dimension": 2,
                "selected_epoch_budget": 6,
            })
            with (
                patch.object(runner, "prepare_data", return_value=prepared) as prep,
                patch.object(runner, "build_baseline", side_effect=lambda *args: torch.nn.Linear(1, 1)),
                patch.object(runner, "train_fixed_epochs", return_value={
                    "history": [{"epoch": i} for i in range(1, 7)],
                    "test": {"rmse": 100.0, "r2": 0.5},
                }) as fit,
                patch.object(runner, "train_diagnostic_epochs", return_value=[
                    {"epoch": i, "train_rmse": 1.0, "train_r2": 0.8,
                     "validation_rmse": 2.0, "validation_r2": 0.6}
                    for i in range(1, 7)
                ]) as diagnostic,
                patch.object(runner, "model_comparison"),
                patch.object(runner, "ablation_learning_curves") as plots,
            ):
                runner.run_a2(root)
            self.assertEqual(fit.call_count, 15)
            self.assertEqual(diagnostic.call_count, 15)
            self.assertEqual(plots.call_count, 2)
            self.assertEqual([c.kwargs["fit_on_combined"] for c in prep.call_args_list], [True, False] * 15)
            for final, heldout in zip(fit.call_args_list, diagnostic.call_args_list):
                self.assertIs(final.args[1], combined)
                self.assertIs(final.args[2], test)
                self.assertFalse(final.kwargs["record_test_curve"])
                self.assertIs(heldout.args[1], train)
                self.assertIs(heldout.args[2], validation)
                self.assertEqual(final.args[4], heldout.args[4])
                self.assertEqual(final.args[4], 6)
                self.assertIsNot(final.args[0], heldout.args[0])


if __name__ == "__main__":
    unittest.main()

#!/bin/bash
# Resource limits rechecked with MyTCinfo on 2026-10-11.
#SBATCH --partition=UGGPU-TC1
#SBATCH --qos=normal
#SBATCH --nodes=1
#SBATCH --ntasks-per-node=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --mem=16G
#SBATCH --time=02:00:00
#SBATCH --job-name=sc4001-pa1-refit
#SBATCH --output=outputs/slurm/refit_%j.out
#SBATCH --error=outputs/slurm/refit_%j.err

set -euo pipefail
export CUBLAS_WORKSPACE_CONFIG=:4096:8
project_dir="${SLURM_SUBMIT_DIR:-$PWD}"
venv_dir="${SC4001_VENV:-${HOME}/sc4001-venv}"
cd "$project_dir"
export OMP_NUM_THREADS=4
export PYTHONDONTWRITEBYTECODE=1
nvidia-smi
"$venv_dir/bin/python" -m unittest discover -s tests -p test_part_b.py -v
"$venv_dir/bin/python" -u -m src.run_part_b --stage refit --device cuda --num-workers 4

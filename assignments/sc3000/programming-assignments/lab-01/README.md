# SC3000 Lab 1 · Teaching NanoGPT to Do Math

用监督微调（SFT）和直接偏好优化（DPO）训练字符级 NanoGPT 解算术题。[数据生成、训练诊断和测试](tests-local/)与[集群脚本](cluster/)均可直接查看。最终 notebook 以相对于教师 starter 的[修改文件](patches/dpo.ipynb.ed)发布。

## 从 starter 还原 notebook

在 Lab 1 的新副本中，把[指定版本的教师 starter](https://github.com/zhouyuan888888/NanoGPT-Math/tree/7e96102c0459e0b3d92a7cbd2a75526ad6754a30)另行下载，再将所需的 `sft/` 文件和原始 `dpo/dpo.ipynb` 复制到 `work/` 下的对应位置。按教师说明准备 `work/sft/gpt.pt` 与 `work/sft/meta.pkl`。以下命令仅适用于该版本的原始 notebook，在 Lab 1 根目录执行。

```sh
test "$(git hash-object work/dpo/dpo.ipynb)" = 90bad7eb802c87174574db547977110ecb1691c3 &&
  ed -s work/dpo/dpo.ipynb < patches/dpo.ipynb.ed
```

还原版保留提交版本的全部讲解和代码单元，执行输出已清空。[合成数据目录](work/dpo/math-v2-mixed/)保存了提交时使用的 21,898 对训练样本、1,094 对验证样本及其校验清单。将训练文件复制到 notebook 读取的位置，运行时会逐一核对文件哈希。

```sh
cp work/dpo/math-v2-mixed/pos_neg_pairs.json work/dpo/pos_neg_pairs.json
```

## 本地环境

本地调试使用 Python 3.11。在本目录执行：

```bash
uv venv --python 3.11 .venv
uv pip sync --python .venv/bin/python requirements-macos.lock
```

准备好本地教师材料后，可从 `work/dpo/` 使用本实验的 Python 启动 Jupyter：

```bash
cd work/dpo
../../.venv/bin/python -m jupyterlab dpo.ipynb
```

依赖锁文件用于 macOS 本地环境，不能直接视为学校 Linux/CUDA 环境的安装清单。

测试会读取两个早期数据集。先用随仓库提供的 [10 对原型样本](work/dpo/prototype_pairs.json)固定保留题目，再运行以下命令。

```sh
python3 tests-local/build_math_dataset.py --output-dir work/dpo/math-v1-mixed
python3 tests-local/build_math_dataset.py --negative-mode refusal --output-dir work/dpo/math-v1-refusal
python3 -m unittest discover -s tests-local
```

## TC1 启动脚本

训练前请按上面的步骤准备 notebook 和数据，并配置 GPU Python 环境。

脚本通过 Slurm 申请计算资源，保留调度器设置的 `CUDA_VISIBLE_DEVICES`。可使用 `SC3000_PYTHON` 指定 Python；默认环境按脚本区分：

- `tc1_baseline_smoke.sbatch`、`tc1_baseline_pilot.sbatch` 与 `tc1_sft_dpo.sbatch` 默认复用 `~/sc4001-venv/bin/python`。
- [`tc1_notebook_full.sbatch`](cluster/tc1_notebook_full.sbatch) 与 [`tc1_notebook_canonical.sbatch`](cluster/tc1_notebook_canonical.sbatch) 默认使用独立的 `~/sc3000-notebook-venv/bin/python`。前者顺序执行 smoke 与 full 验证，后者执行不插入诊断单元、不改写源单元的 canonical 验证；二者依赖本地 `tests-local/run_student_notebook.py`，结果写入按 job ID 区分的新目录。

这些启动脚本不安装依赖或修改 SC4001 的作业文件。提交前需确认当前账号的 partition、QoS 和资源配额仍适用，并创建 `outputs/slurm/` 日志目录。保留脚本用于复现，不表示需要重新训练当前已完成的提交包。

## 教师 starter 来源

- [NanoGPT-Math 教师仓库](https://github.com/zhouyuan888888/NanoGPT-Math)
- 本地准备时锁定提交：`7e96102c0459e0b3d92a7cbd2a75526ad6754a30`。

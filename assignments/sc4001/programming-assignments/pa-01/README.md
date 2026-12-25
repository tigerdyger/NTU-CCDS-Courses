# SC4001 Programming Assignment 1

Part A 预测组屋转售价格，Part B 比较胸部 X 光二分类模型。两部分的训练入口、绘图程序和测试收在 [src](src/) 和 [tests](tests/)。

## 运行

- **Part A** 的[最终报告](report/PartA_report.pdf)给出基线、消融实验、模型比较和特征归因。训练使用课程提供的 `hdb_price_prediction.csv`。在本项目的新副本中，将教师 HDB starter 的 `src/{baseline,config,data,model}.py` 四个文件复制到同名位置，再在项目根目录执行下列命令。校验通过后，三个编辑脚本会把 starter 改为本实验使用的版本。`config.py` 沿用原件。

```sh
(
  set -e
  shasum -a 256 -c patches/starter.sha256
  for name in baseline data model; do
    ed -s "src/$name.py" < "patches/$name.py.ed"
  done
)
```

- **Part B** 使用 [run_part_b.py](src/run_part_b.py) 和课程提供的 `chestxray_binary_64.npz`。模型和训练程序均在仓库中，可以直接阅读[报告源文](report/part_b_report.tex)。含原始胸片的 Grad-CAM 图随实验在本地生成。

[Part A 运行参数](packaging/part_a/README.md)和 [Part B 运行参数](packaging/part_b/README.md)记录了实验入口、模型设置与输出。数据文件均放在 PA1 根目录。

## 本地依赖配置

`.python-version` 指定本地 Python 3.12；依赖声明位于 `pyproject.toml`，解析后的版本位于 `uv.lock`。如需重建本地环境，可在本目录执行：

```bash
uv sync --locked
```

训练和评估需要对应的课程数据。

## TC1 环境脚本

[cluster](cluster/) 收录环境配置、GPU 检查和 Part B 训练脚本。

- `tc1_setup_env.sbatch`：加载集群 Python 3.11 与 uv，安装指定的 PyTorch CUDA 11.8 和 NumPy 版本。
- `tc1_environment_probe.sbatch`：申请一块 GPU，输出环境版本并执行简单张量运算。

集群使用上述 Slurm 配置，本地环境使用 `uv.lock`。

使用前先确认当前账号的 partition、QoS、软件模块与资源配额仍适用，并在提交目录创建日志目录：

```bash
mkdir -p outputs/slurm
```

先提交安装作业，确认成功后再提交 GPU 检查作业：

```bash
sbatch cluster/tc1_setup_env.sbatch
```

```bash
sbatch cluster/tc1_environment_probe.sbatch
```

目标环境可通过 `SC4001_VENV` 指定，默认是 `~/sc4001-venv`。安装脚本会修改目标环境中的软件包；若该环境正被其他实验复用，不应随意重复运行安装。所有集群环境安装和 GPU 检查都通过 Slurm 计算节点执行。

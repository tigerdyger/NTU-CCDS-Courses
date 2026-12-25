# SC3000 Lab 2 · Introduction to Prolog

[实验报告（隐去学号）](report/Prolog.pdf)涵盖谓词逻辑、递归依赖和规则顺序。[数据发布规则](work/qn_1_2.pl)判断上传操作是否违反策略，[软件依赖](work/qn_2_1.pl)递归查询直接或间接依赖。[三个对照程序](work/experiments/)用于比较规则顺序和循环依赖。

在本目录使用 SWI-Prolog 分别运行两组测试：

```sh
swipl -q -s tests-local/qn_1_2_tests.pl -g run_tests -t halt
swipl -q -s tests-local/qn_2_1_tests.pl -g run_tests -t halt
```

原始邮件附件与含学号的提交报告保存在本地。

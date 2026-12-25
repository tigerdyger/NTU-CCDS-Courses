# SC4061 Lab 2

[lab2.m](work/lab2.m) 比较 Otsu、Niblack 和 Sauvola 文档分割，并运行双目匹配实验。[ssd_disparity.m](work/ssd_disparity.m) 用同一扫描线上的窗口计算 SSD 视差。[测试](tests-local/)包含合成平移、边界处理和与逐窗口计算的对比。

在 Lab 2 根目录启动 MATLAB，安装 Image Processing Toolbox 后运行：

```matlab
addpath('work', 'tests-local')
test_ssd_disparity()
lab2()
```

第一条测试使用合成数据。完整实验会提示选择课程材料目录。2026-10-18 已提交报告和两份 MATLAB 文件；含课程图片的报告及原始图像保存在本地。

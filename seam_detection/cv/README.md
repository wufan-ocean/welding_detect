# 焊缝识别与中心线计算 - CV线

基于传统计算机视觉的焊缝边缘检测和中心线计算模块。

## 目录结构

```
seam_detection/
├── __init__.py          # 包初始化，导出主要接口
├── config.py             # 配置参数
├── cv_detector.py        # 边缘检测核心算法
├── centerline.py         # 中心线计算和拟合
├── seam_detector.py      # 主入口，整合边缘检测和中心线提取
└── demo.py               # 演示脚本
```

## 快速开始

### 基本用法

```python
from seam_detection import SeamDetector, imread

# 读取图片
image = imread('path/to/weld_image.jpg')

# 创建检测器
detector = SeamDetector()

# 执行检测
result = detector.detect(image)

# 打印结果
print(f"Confidence: {result['confidence']:.2%}")
print(f"Valid: {result['valid']}")
print(f"Centerline points: {len(result['smoothed_centerline'])}")
```

### 可视化结果

```python
# 检测并可视化
vis, result = detector.detect_and_visualize(image)

# 保存结果
from seam_detection import imwrite
imwrite('output.jpg', vis)
```

### 自定义参数

```python
from seam_detection import SeamDetector, CVConfig

# 使用自定义配置
config = CVConfig(
    canny_low=30,              # Canny边缘检测低阈值
    canny_high=120,            # Canny边缘检测高阈值
    morphology_iterations=3,    # 形态学处理迭代次数
    jump_threshold_x=15.0,      # 中心线x方向最大跳变
)

detector = SeamDetector(config)

# 或动态更新参数
detector.set_params(canny_low=40, canny_high=140)
```

## 核心模块

### 1. CVDetector - 边缘检测

检测图像中的焊缝边界。

```python
from seam_detection import CVDetector

detector = CVDetector()
result = detector.detect(image)

# result 包含:
# - 'gray': 灰度图
# - 'edges': 边缘图像
# - 'left_boundary': 左边界点 [(x, y), ...]
# - 'right_boundary': 右边界点 [(x, y), ...]
# - 'confidence': 检测置信度
```

### 2. CenterlineExtractor - 中心线提取

从边界点提取并平滑中心线。

```python
from seam_detection import CenterlineExtractor

extractor = CenterlineExtractor()
result = extractor.extract(left_boundary, right_boundary)

# result 包含:
# - 'centerline': 原始中心线
# - 'smoothed_centerline': 平滑后的中心线
# - 'valid': 是否有效
```

### 3. SeamDetector - 整合检测

整合边缘检测和中心线提取的完整流程。

```python
from seam_detection import SeamDetector

detector = SeamDetector()
result = detector.detect(image)

# result 包含以上所有字段
```

## 参数说明

### CVConfig 参数

| 参数 | 默认值 | 说明 |
|------|--------|------|
| gaussian_blur_size | 5 | 高斯模糊核大小 |
| equalize_hist | True | 是否直方图均衡化 |
| canny_low | 50 | Canny低阈值 |
| canny_high | 150 | Canny高阈值 |
| morphology_enabled | True | 是否启用形态学处理 |
| morphology_kernel_size | 3 | 形态学核大小 |
| morphology_iterations | 2 | 形态学迭代次数 |
| scan_step | 5 | 边界扫描步长 |
| min_boundary_distance | 10 | 左右边界最小距离 |
| jump_threshold_x | 20.0 | x方向最大跳变阈值 |
| jump_threshold_y | 50.0 | y方向最大跳变阈值 |
| output_num_points | 100 | 输出中心线点数 |

## 演示脚本

### 交互式演示

调整参数实时查看效果：

```bash
python demo.py
```

### 单张图片演示

```bash
python demo.py -m image -i path/to/image.jpg -o output/
```

### 批量处理文件夹

```bash
python demo.py -m folder -i path/to/images/ -o output/
```

## 算法流程

```
输入图片
    ↓
灰度化 + 直方图均衡化 + 高斯模糊
    ↓
Canny边缘检测
    ↓
形态学闭运算（连接断裂边缘）
    ↓
逐行扫描提取左右边界
    ↓
计算边界中点作为中心线
    ↓
熔断机制（修复异常跳变）
    ↓
三次样条拟合平滑
    ↓
输出中心线
```

## 适用场景

- ✅ 光照均匀的工业现场
- ✅ 焊缝与背景对比度好
- ✅ 直线或缓曲线焊缝
- ✅ 背景简单的环境

## 局限性

- ❌ 光照不均匀环境
- ❌ 复杂背景或噪声多
- ❌ 焊缝断裂严重
- ❌ 极细或极粗的焊缝

## 下一步

- 根据实际场景调整Canny阈值
- 测试不同形态学参数
- 考虑融合深度学习线提高鲁棒性

## 依赖

- opencv-python
- numpy
- scipy

安装依赖：

```bash
pip install opencv-python numpy scipy
```

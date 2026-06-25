"""
焊缝区域检测 — 银白色亮条优化版
Weld Seam Detection — Bright Strip Optimization

核心改进：
1. 局部自适应亮度阈值（针对银白色亮条）
2. 多尺度形态学（检测不同宽度的焊缝）
3. 亮度+形状双重筛选
4. 边缘增强预处理
"""
import cv2
import numpy as np
from typing import List, Dict, Any, Tuple, Optional
from dataclasses import dataclass


@dataclass
class BrightSeamConfig:
    """银白色焊缝检测配置"""
    # 亮度参数
    brightness_threshold: float = 180      # 基础亮度阈值 (0-255)
    brightness_percentile: float = 0.85   # 亮度百分比（局部阈值参考）
    local_window_size: int = 101          # 局部自适应窗口大小

    # 形态学参数
    seam_width_range: Tuple[int, int] = (5, 100)   # 焊缝宽度范围（像素）
    morphology_close_size: int = 5        # 闭运算核大小
    morphology_close_iter: int = 2        # 闭运算次数

    # 筛选参数
    min_aspect_ratio: float = 3.0        # 最小长宽比
    min_area: int = 500                   # 最小面积
    min_brightness: float = 0.7           # 最小平均亮度（相对于最大亮度）

    # 对比度增强
    enhance_contrast: bool = True         # 是否增强对比度
    CLAHE_clip_limit: float = 2.0         # CLAHE对比度限制
    CLAHE_grid_size: int = 8              # CLAHE网格大小


class BrightSeamDetector:
    """
    银白色亮条焊缝检测器

    适用场景：
    - 焊缝为银白色/亮色条状区域
    - 与周围金属有明显亮度差异
    - 背景相对较暗或对比度明显
    """

    def __init__(self, config: Optional[BrightSeamConfig] = None):
        self.config = config or BrightSeamConfig()

    def detect(self, image: np.ndarray) -> Dict[str, Any]:
        """
        执行焊缝检测

        Args:
            image: BGR图像

        Returns:
            检测结果字典
        """
        orig_h, orig_w = image.shape[:2]

        # 缩放处理大图
        scale = 1.0
        max_dim = 1024
        if max(orig_h, orig_w) > max_dim:
            scale = max_dim / max(orig_h, orig_w)
            image = cv2.resize(image, (int(orig_w * scale), int(orig_h * scale)))

        h, w = image.shape[:2]

        # 1. 预处理：增强对比度
        processed = self._preprocess(image)

        # 2. 提取亮度通道
        gray = cv2.cvtColor(processed, cv2.COLOR_BGR2GRAY)

        # 3. 多种方法检测亮条
        candidates = []

        # 方法1: 局部自适应阈值
        mask1 = self._local_adaptive_threshold(gray)
        candidates.extend(self._extract_candidates(mask1, gray, "局部自适应"))

        # 方法2: 全局亮度阈值
        mask2 = self._global_brightness_threshold(gray)
        candidates.extend(self._extract_candidates(mask2, gray, "全局亮度"))

        # 方法3: 形态学顶帽变换（提取亮结构）
        mask3 = self._top_hat_transform(gray)
        candidates.extend(self._extract_candidates(mask3, gray, "顶帽变换"))

        # 4. 合并去重
        merged_candidates = self._merge_candidates(candidates)

        if not merged_candidates:
            print("[结果] 未找到合格焊缝")
            return self._empty(processed)

        # 5. 选择最佳候选
        merged_candidates.sort(key=lambda x: x['score'], reverse=True)
        best = merged_candidates[0]

        print(f"[结果] 长宽比={best['aspect']:.1f}  "
              f"平均亮度={best['avg_brightness']:.1f}  "
              f"焊缝宽度={best['short_side']:.0f}px  "
              f"得分={best['score']:.0f}")

        weld_mask = best['cnt_mask']
        viz = self._draw_result(processed, best, weld_mask, merged_candidates[:5])

        # 恢复原始尺寸
        if scale < 1.0:
            weld_mask = cv2.resize(weld_mask, (orig_w, orig_h), interpolation=cv2.INTER_NEAREST)

        confidence = min(best['avg_brightness'] / 255.0 * min(best['aspect'] / 10, 1.0), 1.0)

        return {
            'mask': weld_mask,
            'vesselness': viz,
            'metal_heatmap': gray,
            'components': [{
                'area': c['area'],
                'aspect_ratio': c['aspect'],
                'avg_brightness': c['avg_brightness'],
                'score': c['score'],
            } for c in merged_candidates[:20]],
            'confidence': float(confidence),
        }

    def _preprocess(self, image: np.ndarray) -> np.ndarray:
        """预处理：增强对比度"""
        if self.config.enhance_contrast:
            # 转换到LAB空间，对L通道做CLAHE
            lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
            l, a, b = cv2.split(lab)

            clahe = cv2.createCLAHE(
                clipLimit=self.config.CLAHE_clip_limit,
                tileGridSize=(self.config.CLAHE_grid_size, self.config.CLAHE_grid_size)
            )
            l_enhanced = clahe.apply(l)

            lab_enhanced = cv2.merge([l_enhanced, a, b])
            image = cv2.cvtColor(lab_enhanced, cv2.COLOR_LAB2BGR)

        # 高斯模糊去噪
        blurred = cv2.GaussianBlur(image, (3, 3), 0)

        return blurred

    def _local_adaptive_threshold(self, gray: np.ndarray) -> np.ndarray:
        """
        局部自适应阈值检测亮区
        针对银白色焊缝的亮度特征
        """
        h, w = gray.shape
        window = self.config.local_window_size

        # 计算局部均值和标准差
        mean = cv2.blur(gray.astype(np.float32), (window, window))

        # 局部阈值 = 均值 + 偏移量
        offset = 20  # 偏移量，确保只选最亮的
        local_thresh = mean + offset

        # 二值化
        mask = (gray > local_thresh).astype(np.uint8) * 255

        # 形态学清理
        mask = self._morphology_clean(mask)

        return mask

    def _global_brightness_threshold(self, gray: np.ndarray) -> np.ndarray:
        """全局亮度阈值检测亮区"""
        # 计算亮度直方图
        hist = cv2.calcHist([gray], [0], None, [256], [0, 256]).flatten()

        # 取top百分比作为阈值
        total_pixels = gray.shape[0] * gray.shape[1]
        cumsum = np.cumsum(hist)

        # 找到使亮度最高的一定百分比像素的阈值
        threshold = self.config.brightness_threshold
        mask = (gray > threshold).astype(np.uint8) * 255

        # 形态学清理
        mask = self._morphology_clean(mask)

        return mask

    def _top_hat_transform(self, gray: np.ndarray) -> np.ndarray:
        """
        顶帽变换提取亮结构
        非常适合提取细长的亮条
        """
        # 创建横向结构元素（匹配焊缝方向）
        min_w, max_w = self.config.seam_width_range
        kernel = cv2.getStructuringElement(
            cv2.MORPH_RECT,
            (max(min_w * 2, 15), 3)  # 横向细长核
        )

        # 顶帽变换：提取亮结构
        tophat = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, kernel)

        # 自适应阈值
        mean_val = np.mean(tophat)
        std_val = np.std(tophat)
        thresh = max(mean_val + std_val, 30)

        mask = (tophat > thresh).astype(np.uint8) * 255

        return mask

    def _morphology_clean(self, mask: np.ndarray) -> np.ndarray:
        """形态学清理，保留细长结构"""
        kernel_size = self.config.morphology_close_size
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size))

        # 闭运算：填充细缝
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel,
                                iterations=self.config.morphology_close_iter)

        return mask

    def _extract_candidates(self, mask: np.ndarray, gray: np.ndarray, method: str) -> List[Dict]:
        """从mask提取候选焊缝区域"""
        candidates = []
        h, w = mask.shape

        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area < self.config.min_area or len(cnt) < 5:
                continue

            # 最小外接矩形
            rect = cv2.minAreaRect(cnt)
            rw, rh = rect[1]
            if min(rw, rh) <= 1:
                continue

            aspect = max(rw, rh) / min(rw, rh)
            short_side = min(rw, rh)

            # 宽度筛选
            min_w, max_w = self.config.seam_width_range
            if aspect < self.config.min_aspect_ratio:
                continue
            if short_side < min_w or short_side > max_w:
                continue

            # 计算填充度
            cnt_mask = np.zeros((h, w), dtype=np.uint8)
            cv2.drawContours(cnt_mask, [cnt], 0, 255, -1)

            box = cv2.boxPoints(rect)
            box = np.int32(box)
            box_mask = np.zeros((h, w), dtype=np.uint8)
            cv2.drawContours(box_mask, [box], 0, 255, -1)

            overlap = cv2.countNonZero(cv2.bitwise_and(cnt_mask, box_mask))
            fill = overlap / max(1, cv2.countNonZero(cnt_mask))
            if fill < 0.3:
                continue

            # 计算区域平均亮度
            roi = gray.copy()
            roi[cnt_mask == 0] = 0
            avg_brightness = np.mean(roi[cnt_mask > 0]) if cv2.countNonZero(cnt_mask) > 0 else 0

            # 亮度筛选：必须是亮区
            if avg_brightness < self.config.min_brightness * 255:
                continue

            # 综合评分
            score = aspect * np.log1p(area) * fill * (avg_brightness / 255.0)

            cand = {
                'rect': rect,
                'box': box,
                'area': int(area),
                'aspect': float(aspect),
                'short_side': float(short_side),
                'fill': float(fill),
                'avg_brightness': float(avg_brightness),
                'score': float(score),
                'cnt_mask': cnt_mask,
                'method': method,
            }
            candidates.append(cand)

        return candidates

    def _merge_candidates(self, candidates: List[Dict]) -> List[Dict]:
        """合并重叠的候选区域"""
        if not candidates:
            return []

        # 按得分排序
        candidates.sort(key=lambda x: x['score'], reverse=True)

        # NMS去重
        merged = []
        used = set()

        for i, cand in enumerate(candidates):
            if i in used:
                continue

            # 找重叠区域
            mask_i = cand['cnt_mask']
            keep = True

            for j, other in enumerate(candidates[i+1:], i+1):
                if j in used:
                    continue

                mask_j = other['cnt_mask']

                # 计算重叠度
                intersection = cv2.bitwise_and(mask_i, mask_j)
                overlap_i = cv2.countNonZero(intersection) / max(1, cv2.countNonZero(mask_i))
                overlap_j = cv2.countNonZero(intersection) / max(1, cv2.countNonZero(mask_j))

                # 重叠超过50%认为是同一个
                if overlap_i > 0.5 or overlap_j > 0.5:
                    used.add(j)

            merged.append(cand)

        return merged

    def _draw_result(self, image, best, mask, all_candidates):
        """绘制结果"""
        viz = image.copy()

        # 绘制所有候选（灰色）
        for c in all_candidates[1:]:
            cv2.drawContours(viz, [c['box']], 0, (128, 128, 128), 1)

        # 绘制最佳候选（绿色）
        cv2.drawContours(viz, [best['box']], 0, (0, 255, 0), 2)

        # 填充掩码
        overlay = viz.copy()
        overlay[mask > 0] = (0, 255, 0)
        cv2.addWeighted(overlay, 0.3, viz, 0.7, 0, viz)

        # 绘制中心线
        rect = best['rect']
        center = (int(rect[0][0]), int(rect[0][1]))
        angle_rad = np.deg2rad(rect[2])
        long_side = max(rect[1])

        dx = np.cos(angle_rad) * long_side / 2
        dy = np.sin(angle_rad) * long_side / 2

        cv2.line(viz,
                  (int(center[0] - dx), int(center[1] - dy)),
                  (int(center[0] + dx), int(center[1] + dy)),
                  (0, 255, 255), 2)

        # 绘制信息
        box = best['box']
        x, y = int(box[:, 0].min()), int(box[:, 1].min())
        text = f"亮度={best['avg_brightness']:.0f} 比={best['aspect']:.1f}"
        cv2.putText(viz, text, (x, y - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1)

        return viz

    def _empty(self, image: np.ndarray) -> Dict[str, Any]:
        """空结果"""
        return {
            'mask': np.zeros(image.shape[:2], dtype=np.uint8),
            'vesselness': image,
            'metal_heatmap': np.zeros(image.shape[:2], dtype=np.uint8),
            'components': [],
            'confidence': 0.0,
        }


def quick_test(image_path: str):
    """快速测试"""
    import os

    # 读取图片
    def imread(path):
        if not os.path.exists(path):
            return None
        return cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)

    image = imread(image_path)
    if image is None:
        print(f"无法读取: {image_path}")
        return

    # 检测
    detector = BrightSeamDetector()
    result = detector.detect(image)

    # 保存结果
    output_path = image_path.replace('.jpg', '_bright_result.jpg')
    cv2.imwrite(output_path, result['vesselness'])
    print(f"结果已保存: {output_path}")

    # 显示
    cv2.imshow("Result", result['vesselness'])
    cv2.waitKey(0)
    cv2.destroyAllWindows()


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        quick_test(sys.argv[1])
    else:
        # 默认测试
        test_images = [
            r"c:\焊缝yolo\宁兴数据集\32_0.jpg",
            r"c:\焊缝yolo\宁兴数据集\32_20.jpg",
        ]

        for img_path in test_images:
            print(f"\n{'='*50}")
            print(f"测试: {img_path}")
            print('='*50)
            quick_test(img_path)

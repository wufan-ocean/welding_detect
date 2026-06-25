"""
数据清洗与增强模块
针对焊缝检测场景的数据预处理

功能:
1. 油污干扰处理
2. 反光抑制
3. 小缺陷增强
4. 数据质量评估

使用示例:
    from data_processor import WeldDataCleaner, WeldAugmentor

    cleaner = WeldDataCleaner()
    cleaned = cleaner.clean_image("test.jpg")

    augmentor = WeldAugmentor()
    augmented = augmentor.augment_batch(input_dir, output_dir)
"""

import cv2
import numpy as np
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass
import logging

logger = logging.getLogger(__name__)


@dataclass
class ImageQuality:
    """图像质量评估"""
    score: float  # 0-100
    brightness: float  # 亮度 (0-255)
    contrast: float  # 对比度
    sharpness: float  # 清晰度
    has_noise: bool  # 是否有噪声
    has_glare: bool  # 是否有反光
    has_oil_stain: bool  # 是否有油污
    is_blurry: bool  # 是否模糊
    suggestions: List[str] = None

    def __post_init__(self):
        if self.suggestions is None:
            self.suggestions = []


class WeldDataCleaner:
    """
    焊缝数据清洗器

    解决工业现场常见问题:
    1. 油污导致反光
    2. 光照不均
    3. 阴影干扰
    4. 噪声干扰
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """
        初始化清洗器

        Args:
            config: 配置参数
        """
        self.config = config or {}

        # 反光检测参数
        self.glare_threshold = self.config.get("glare_threshold", 230)  # 高于这个值认为是反光
        self.glare_kernel_size = self.config.get("glare_kernel_size", 15)

        # 油污检测参数
        self.oil_lower = self.config.get("oil_lower", np.array([0, 0, 100]))
        self.oil_upper = self.config.get("oil_upper", np.array([180, 50, 255]))

        # 模糊检测参数
        self.blur_threshold = self.config.get("blur_threshold", 100)  # Laplacian方差阈值

        logger.info("WeldDataCleaner 初始化完成")

    def assess_quality(self, image: np.ndarray) -> ImageQuality:
        """
        评估图像质量

        Args:
            image: 输入图像 (BGR格式)

        Returns:
            质量评估结果
        """
        # 转换为灰度图
        if len(image.shape) == 3:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        else:
            gray = image

        h, w = gray.shape

        # 1. 亮度评估
        brightness = np.mean(gray)
        brightness_score = 100 - abs(brightness - 128) / 1.28

        # 2. 对比度评估
        contrast = np.std(gray)
        contrast_score = min(contrast / 64 * 100, 100)

        # 3. 清晰度评估 (Laplacian方差)
        laplacian = cv2.Laplacian(gray, cv2.CV_64F)
        sharpness = laplacian.var()
        is_blurry = sharpness < self.blur_threshold
        sharpness_score = min(sharpness / self.blur_threshold * 100, 100)

        # 4. 反光检测
        bright_pixels = np.sum(gray > self.glare_threshold)
        glare_ratio = bright_pixels / (h * w)
        has_glare = glare_ratio > 0.05  # 超过5%的过亮像素

        # 5. 噪声检测
        noise = self._estimate_noise(gray)
        has_noise = noise > 10

        # 6. 油污检测 (HSV空间的暗色区域)
        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        oil_mask = cv2.inRange(hsv, self.oil_lower, self.oil_upper)
        oil_ratio = np.sum(oil_mask > 0) / (h * w)
        has_oil_stain = oil_ratio > 0.1  # 超过10%的油污区域

        # 计算总分
        score = (
            brightness_score * 0.2 +
            contrast_score * 0.2 +
            sharpness_score * 0.3 +
            (0 if has_glare else 100) * 0.15 +
            (0 if has_noise else 100) * 0.15
        )

        # 生成建议
        suggestions = []
        if brightness < 50:
            suggestions.append("亮度偏低，建议增加光照")
        elif brightness > 200:
            suggestions.append("亮度过高，建议减少光照")
        if is_blurry:
            suggestions.append("图像模糊，建议对焦")
        if has_glare:
            suggestions.append("检测到反光，建议调整角度或光源")
        if has_oil_stain:
            suggestions.append("检测到油污，建议清洁表面")
        if has_noise:
            suggestions.append("检测到噪声，建议检查相机")

        return ImageQuality(
            score=score,
            brightness=brightness,
            contrast=contrast,
            sharpness=sharpness,
            has_noise=has_noise,
            has_glare=has_glare,
            has_oil_stain=has_oil_stain,
            is_blurry=is_blurry,
            suggestions=suggestions
        )

    def _estimate_noise(self, gray: np.ndarray) -> float:
        """估计图像噪声"""
        # 使用高斯差分法估计噪声
        blur1 = cv2.GaussianBlur(gray, (5, 5), 0)
        blur2 = cv2.GaussianBlur(gray, (9, 9), 0)
        noise = np.abs(blur1.astype(float) - blur2.astype(float))
        return np.mean(noise)

    def clean_image(
        self,
        image: np.ndarray,
        remove_glare: bool = True,
        reduce_oil: bool = True,
        enhance_contrast: bool = True
    ) -> np.ndarray:
        """
        清洗图像

        Args:
            image: 输入图像 (BGR格式)
            remove_glare: 是否去除反光
            reduce_oil: 是否减少油污影响
            enhance_contrast: 是否增强对比度

        Returns:
            清洗后的图像
        """
        result = image.copy()

        # 1. 去反光
        if remove_glare:
            result = self._remove_glare(result)

        # 2. 油污区域处理
        if reduce_oil:
            result = self._reduce_oil_effect(result)

        # 3. 对比度增强
        if enhance_contrast:
            result = self._enhance_contrast(result)

        # 4. 锐化
        result = self._sharpen(result)

        return result

    def _remove_glare(self, image: np.ndarray) -> np.ndarray:
        """去除反光"""
        # 转换到LAB色彩空间
        lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)

        # 检测过亮区域
        _, l_mask = cv2.threshold(l, self.glare_threshold, 255, cv2.THRESH_BINARY_INV)

        # 对过亮区域进行模糊替代
        l_blur = cv2.GaussianBlur(l, (self.glare_kernel_size, self.glare_kernel_size), 0)
        l = cv2.bitwise_and(l, l_mask) + cv2.bitwise_and(l_blur, cv2.bitwise_not(l_mask))

        lab = cv2.merge([l, a, b])
        result = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)

        return result

    def _reduce_oil_effect(self, image: np.ndarray) -> np.ndarray:
        """减少油污影响"""
        # 转换为HSV
        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)

        # 油污在HSV中通常有较低的明度
        # 提高暗区域的明度
        h, s, v = cv2.split(hsv)

        # 暗区域掩码
        dark_mask = cv2.inRange(v, 0, 80)

        # CLAHE增强暗区域
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        v_enhanced = clahe.apply(v)

        # 只在暗区域应用增强
        v = np.where(dark_mask > 0, v_enhanced, v)

        hsv = cv2.merge([h, s, v])
        result = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)

        return result

    def _enhance_contrast(self, image: np.ndarray) -> np.ndarray:
        """增强对比度"""
        # 自适应直方图均衡化
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))

        # 分别对每个通道处理
        result = np.zeros_like(image)
        for i in range(3):
            result[:, :, i] = clahe.apply(image[:, :, i])

        return result

    def _sharpen(self, image: np.ndarray) -> np.ndarray:
        """锐化图像"""
        kernel = np.array([
            [-1, -1, -1],
            [-1,  9, -1],
            [-1, -1, -1]
        ])
        return cv2.filter2D(image, -1, kernel)

    def clean_batch(
        self,
        input_dir: str,
        output_dir: str,
        file_patterns: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """
        批量清洗图像

        Args:
            input_dir: 输入目录
            output_dir: 输出目录
            file_patterns: 文件匹配模式

        Returns:
            处理统计
        """
        if file_patterns is None:
            file_patterns = ["*.jpg", "*.jpeg", "*.png", "*.bmp"]

        input_path = Path(input_dir)
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        stats = {
            "total": 0,
            "success": 0,
            "failed": 0,
            "quality_issues": []
        }

        for pattern in file_patterns:
            for img_path in input_path.glob(pattern):
                stats["total"] += 1

                try:
                    image = cv2.imread(str(img_path))
                    if image is None:
                        stats["failed"] += 1
                        continue

                    # 评估质量
                    quality = self.assess_quality(image)

                    # 清洗
                    cleaned = self.clean_image(image)

                    # 保存
                    output_file = output_path / img_path.name
                    cv2.imwrite(str(output_file), cleaned)

                    stats["success"] += 1

                    # 记录质量问题
                    if quality.score < 70:
                        stats["quality_issues"].append({
                            "file": str(img_path.name),
                            "score": quality.score,
                            "issues": quality.suggestions
                        })

                except Exception as e:
                    logger.error(f"处理失败 {img_path}: {e}")
                    stats["failed"] += 1

        logger.info(f"批量清洗完成: 成功={stats['success']}, 失败={stats['failed']}")
        return stats


class WeldAugmentor:
    """
    焊缝数据增强器

    针对小缺陷检测的数据增强策略
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """
        初始化增强器

        Args:
            config: 配置参数
        """
        self.config = config or {}

        # 增强参数
        self.rotation_range = self.config.get("rotation_range", 15)  # 旋转角度范围
        self.brightness_range = self.config.get("brightness_range", 0.2)  # 亮度变化范围
        self.contrast_range = self.config.get("contrast_range", 0.2)  # 对比度变化范围
        self.noise_level = self.config.get("noise_level", 0.02)  # 噪声水平

        logger.info("WeldAugmentor 初始化完成")

    def augment_image(
        self,
        image: np.ndarray,
        labels: Optional[List[Dict]] = None
    ) -> List[Tuple[np.ndarray, List[Dict]]]:
        """
        增强单张图像

        Args:
            image: 输入图像
            labels: 标签列表

        Returns:
            增强后的图像和标签列表
        """
        results = []

        # 1. 原始图像
        results.append((image, labels.copy() if labels else []))

        # 2. 水平翻转
        flipped = cv2.flip(image, 1)
        if labels:
            flipped_labels = self._flip_labels(labels, image.shape, horizontal=True)
            results.append((flipped, flipped_labels))
        else:
            results.append((flipped, []))

        # 3. 旋转 (小角度)
        for angle in [-10, 10]:
            rotated = self._rotate_image(image, angle)
            if labels:
                rotated_labels = self._rotate_labels(labels, image.shape, angle)
                results.append((rotated, rotated_labels))
            else:
                results.append((rotated, []))

        # 4. 亮度调整
        for factor in [0.8, 1.2]:
            adjusted = self._adjust_brightness(image, factor)
            results.append((adjusted, labels.copy() if labels else []))

        # 5. 对比度调整
        for factor in [0.9, 1.1]:
            adjusted = self._adjust_contrast(image, factor)
            results.append((adjusted, labels.copy() if labels else []))

        # 6. 添加噪声 (模拟工业环境)
        noisy = self._add_noise(image)
        results.append((noisy, labels.copy() if labels else []))

        return results

    def _rotate_image(self, image: np.ndarray, angle: float) -> np.ndarray:
        """旋转图像"""
        h, w = image.shape[:2]
        center = (w // 2, h // 2)
        matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
        return cv2.warpAffine(image, matrix, (w, h))

    def _flip_labels(
        self,
        labels: List[Dict],
        shape: Tuple[int, int],
        horizontal: bool = True
    ) -> List[Dict]:
        """翻转标签"""
        h, w = shape[:2]
        flipped_labels = []

        for label in labels:
            new_label = label.copy()

            if "bbox" in label:
                x1, y1, x2, y2 = label["bbox"]
                if horizontal:
                    new_label["bbox"] = [w - x2, y1, w - x1, y2]

            flipped_labels.append(new_label)

        return flipped_labels

    def _rotate_labels(
        self,
        labels: List[Dict],
        shape: Tuple[int, int],
        angle: float
    ) -> List[Dict]:
        """旋转标签 (简化处理，保持原标签)"""
        # 实际应用中需要更复杂的坐标变换
        return labels

    def _adjust_brightness(self, image: np.ndarray, factor: float) -> np.ndarray:
        """调整亮度"""
        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV).astype(float)
        hsv[:, :, 2] = np.clip(hsv[:, :, 2] * factor, 0, 255)
        return cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)

    def _adjust_contrast(self, image: np.ndarray, factor: float) -> np.ndarray:
        """调整对比度"""
        mean = np.mean(image)
        result = np.clip((image - mean) * factor + mean, 0, 255)
        return result.astype(np.uint8)

    def _add_noise(self, image: np.ndarray) -> np.ndarray:
        """添加噪声"""
        noise = np.random.randn(*image.shape) * self.noise_level * 255
        noisy = np.clip(image.astype(float) + noise, 0, 255)
        return noisy.astype(np.uint8)

    def augment_batch(
        self,
        input_dir: str,
        output_dir: str,
        labels_dir: Optional[str] = None,
        augment_factor: int = 5
    ) -> Dict[str, Any]:
        """
        批量增强

        Args:
            input_dir: 输入目录
            output_dir: 输出目录
            labels_dir: 标签目录 (可选)
            augment_factor: 增强倍数

        Returns:
            增强统计
        """
        input_path = Path(input_dir)
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        stats = {"total_input": 0, "total_output": 0}

        for img_path in input_path.glob("*.jpg"):
            image = cv2.imread(str(img_path))
            if image is None:
                continue

            stats["total_input"] += 1
            augmented = self.augment_image(image)

            for i, (aug_img, _) in enumerate(augmented):
                output_name = f"{img_path.stem}_aug{i}{img_path.suffix}"
                cv2.imwrite(str(output_path / output_name), aug_img)
                stats["total_output"] += 1

        logger.info(f"批量增强完成: 输入={stats['total_input']}, 输出={stats['total_output']}")
        return stats


# ==================== 快捷函数 ====================

def quick_clean(image_path: str, output_path: str) -> bool:
    """
    快速清洗单张图像

    Args:
        image_path: 输入图像路径
        output_path: 输出图像路径

    Returns:
        是否成功
    """
    try:
        image = cv2.imread(image_path)
        if image is None:
            return False

        cleaner = WeldDataCleaner()
        cleaned = cleaner.clean_image(image)
        cv2.imwrite(output_path, cleaned)

        return True
    except Exception as e:
        logger.error(f"清洗失败: {e}")
        return False


def assess_and_clean(image_path: str) -> Tuple[np.ndarray, ImageQuality]:
    """
    评估并清洗图像

    Args:
        image_path: 图像路径

    Returns:
        清洗后的图像和质量评估
    """
    image = cv2.imread(image_path)
    if image is None:
        raise ValueError(f"无法读取图像: {image_path}")

    cleaner = WeldDataCleaner()
    quality = cleaner.assess_quality(image)
    cleaned = cleaner.clean_image(image)

    return cleaned, quality


if __name__ == "__main__":
    # 测试代码
    print("测试数据清洗模块...")

    import sys
    if len(sys.argv) > 1:
        image_path = sys.argv[1]
        print(f"处理图像: {image_path}")

        # 评估质量
        cleaner = WeldDataCleaner()
        image = cv2.imread(image_path)

        if image is not None:
            quality = cleaner.assess_quality(image)
            print(f"质量评分: {quality.score:.1f}")
            print(f"亮度: {quality.brightness:.1f}")
            print(f"对比度: {quality.contrast:.1f}")
            print(f"清晰度: {quality.sharpness:.1f}")
            print(f"问题: {quality.suggestions}")

            # 清洗
            cleaned = cleaner.clean_image(image)

            # 保存
            output_path = image_path.replace(".jpg", "_cleaned.jpg")
            cv2.imwrite(output_path, cleaned)
            print(f"已保存到: {output_path}")
    else:
        print("用法: python data_processor.py <image_path>")

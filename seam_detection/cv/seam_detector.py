"""
焊缝检测主入口 - 整合区域检测和中心线提取
"""

import cv2
import numpy as np
import os
from typing import Dict, Any, Optional, Tuple
from cv_detector import CVDetector
from centerline import CenterlineExtractor
from config import CVConfig, default_config


def imread(path: str) -> Optional[np.ndarray]:
    """读取图片，支持中文路径"""
    if not os.path.exists(path):
        return None
    return cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)


def imwrite(path: str, image: np.ndarray) -> bool:
    """保存图片，支持中文路径"""
    try:
        result, encoded = cv2.imencode('.jpg', image)
        if result:
            encoded.tofile(path)
            return True
    except Exception:
        pass
    return False


def mask_to_base64(mask: np.ndarray) -> str:
    """将 mask 转为 base64 字符串（用于前端显示）"""
    import base64
    # 编码为 PNG
    result, encoded = cv2.imencode('.png', mask)
    if result:
        return base64.b64encode(encoded.tobytes()).decode('utf-8')
    return ''


class SeamDetector:
    """
    焊缝检测主类

    流程：
    1. CVDetector 检测焊缝区域（mask）
    2. CenterlineExtractor 从 mask 提取中心线
    """

    def __init__(self, config: Optional[CVConfig] = None):
        self.config = config or default_config
        self.cv_detector = CVDetector(self.config)
        self.centerline_extractor = CenterlineExtractor(self.config)

    def detect(self, image: np.ndarray) -> Dict[str, Any]:
        """
        执行完整的焊缝检测

        Args:
            image: BGR 图像

        Returns:
            检测结果字典
        """
        # 1. 区域检测
        detection = self.cv_detector.detect(image)
        mask = detection['mask']

        # 2. 中心线提取
        centerline_result = self.centerline_extractor.extract(mask)

        # 整合结果
        return {
            'mask': mask,
            'vesselness': detection.get('vesselness'),
            'metal_heatmap': detection.get('metal_heatmap'),
            'confidence': detection['confidence'],
            'components': detection['components'],
            'centerline': centerline_result['centerline'],
            'smoothed_centerline': centerline_result['smoothed_centerline'],
            'skeleton': centerline_result.get('skeleton'),
            'valid': centerline_result['valid'],
            'reason': centerline_result['reason'],
        }

    def set_params(self, **kwargs):
        """动态更新配置参数"""
        for key, value in kwargs.items():
            if hasattr(self.config, key):
                setattr(self.config, key, value)
        self.cv_detector = CVDetector(self.config)
        self.centerline_extractor = CenterlineExtractor(self.config)

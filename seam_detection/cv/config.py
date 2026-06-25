"""
配置文件 - 焊缝检测参数
"""
from dataclasses import dataclass


@dataclass
class CVConfig:
    # 预处理
    gaussian_blur_size: int = 3
    manual_threshold: int = -1      # -1=Otsu自动, 0~255=手动

    # 形态学
    morphology_kernel_size: int = 5
    morphology_close_iterations: int = 2
    morphology_open_iterations: int = 1

    # 轮廓筛选
    min_area: int = 500
    min_aspect_ratio: float = 3.0


default_config = CVConfig()

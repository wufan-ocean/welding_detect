"""
中心线提取 - 基于骨架化
Centerline Extraction using Skeletonization

方向无关算法：Zhang-Suen 骨架化（向量化版本）
"""

import cv2
import numpy as np
from typing import List, Tuple, Optional, Dict, Any
from scipy import interpolate
from config import CVConfig, default_config


def zhang_suen_thinning(image: np.ndarray) -> np.ndarray:
    """
    Zhang-Suen 骨架化算法（向量化版本）

    比纯 Python 版本快 50-100 倍，能处理大图
    """
    img = (image > 0).astype(np.uint8)
    rows, cols = img.shape

    if rows < 3 or cols < 3:
        return img * 255

    changing = True
    iteration = 0
    max_iterations = 200

    while changing and iteration < max_iterations:
        changing = False
        iteration += 1

        for step in [1, 2]:
            # 提取邻域（向量化）
            # P2=top, P3=top-right, P4=right, P5=bottom-right,
            # P6=bottom, P7=bottom-left, P8=left, P9=top-left
            P2 = img[0:rows-2, 1:cols-1]
            P3 = img[0:rows-2, 2:cols]
            P4 = img[1:rows-1, 2:cols]
            P5 = img[2:rows, 2:cols]
            P6 = img[2:rows, 1:cols-1]
            P7 = img[2:rows, 0:cols-2]
            P8 = img[1:rows-1, 0:cols-2]
            P9 = img[0:rows-2, 0:cols-2]

            # 当前中心像素
            center = img[1:rows-1, 1:cols-1]

            # 条件1: 邻居数 2 <= B <= 6
            B = P2 + P3 + P4 + P5 + P6 + P7 + P8 + P9
            cond1 = (B >= 2) & (B <= 6)

            # 条件2: 0->1 转换次数 A = 1
            neighbors_stack = np.stack([P2, P3, P4, P5, P6, P7, P8, P9], axis=0)
            A = np.zeros_like(center)
            for k in range(8):
                A += ((neighbors_stack[k] == 0) & (neighbors_stack[(k + 1) % 8] == 1)).astype(np.uint8)
            cond2 = (A == 1)

            # 条件3
            if step == 1:
                cond3 = (P2 * P4 * P6 == 0) & (P4 * P6 * P8 == 0)
            else:
                cond3 = (P2 * P4 * P8 == 0) & (P2 * P6 * P8 == 0)

            to_delete = (center == 1) & cond1 & cond2 & cond3

            if np.any(to_delete):
                changing = True
                center = center.copy()
                center[to_delete] = 0
                img[1:rows-1, 1:cols-1] = center

    return (img * 255).astype(np.uint8)


def thin_skeleton(mask: np.ndarray) -> np.ndarray:
    """
    骨架化函数（自动选择最优实现）
    """
    binary = (mask > 0).astype(np.uint8) * 255

    # 优先用 ximgproc（C++实现，最快）
    try:
        return cv2.ximgproc.thinning(binary)
    except (AttributeError, cv2.error):
        pass

    # 退化时用 scikit-image
    try:
        from skimage.morphology import skeletonize
        return (skeletonize(mask > 0).astype(np.uint8) * 255)
    except ImportError:
        pass

    # 最后用向量化 Zhang-Suen
    return zhang_suen_thinning(binary)


class CenterlineExtractor:
    """
    中心线提取器

    流程：
    1. 骨架化（方向无关）
    2. 提取骨架点
    3. 用最近邻排序成线
    4. 样条平滑
    """

    def __init__(self, config: Optional[CVConfig] = None):
        self.config = config or default_config

    def extract(self, mask: np.ndarray) -> Dict[str, Any]:
        """
        从焊缝 mask 提取中心线
        """
        if mask is None or np.sum(mask > 0) == 0:
            return {
                'centerline': [],
                'smoothed_centerline': [],
                'skeleton': None,
                'valid': False,
                'reason': 'Empty mask'
            }

        # 1. 骨架化
        skeleton = thin_skeleton(mask)
        skeleton_points_count = int(np.sum(skeleton > 0))

        if skeleton_points_count < self.config.centerline_min_points:
            return {
                'centerline': [],
                'smoothed_centerline': [],
                'skeleton': skeleton,
                'valid': False,
                'reason': f'Only {skeleton_points_count} skeleton points'
            }

        # 2. 提取骨架点
        points = self._extract_points(skeleton)

        # 3. 排序成线
        centerline = self._order_points(points)

        # 4. 样条平滑
        if len(centerline) >= 4 and self.config.smoothing_enabled:
            smoothed = self._spline_fit(centerline)
        else:
            smoothed = centerline

        return {
            'centerline': centerline,
            'smoothed_centerline': smoothed,
            'skeleton': skeleton,
            'valid': True,
            'reason': 'Success'
        }

    def _extract_points(self, skeleton: np.ndarray) -> np.ndarray:
        """提取骨架点坐标"""
        points = np.where(skeleton > 0)
        return np.column_stack([points[1], points[0]])

    def _order_points(self, points: np.ndarray) -> List[Tuple[float, float]]:
        """
        将骨架点排序成连续的线

        算法：贪心最近邻，从最远端点开始
        """
        if len(points) == 0:
            return []
        if len(points) == 1:
            return [(float(points[0][0]), float(points[0][1]))]

        n = len(points)
        points = points.astype(np.float32)
        visited = np.zeros(n, dtype=bool)

        # 找起点：到重心最远的点
        centroid = np.mean(points, axis=0)
        distances = np.linalg.norm(points - centroid, axis=1)
        start_idx = int(np.argmax(distances))
        visited[start_idx] = True

        ordered_indices = [start_idx]
        current = points[start_idx]

        # 贪心遍历
        remaining = n - 1
        for _ in range(remaining):
            # 计算到所有点的距离
            distances = np.linalg.norm(points - current, axis=1)
            distances[visited] = np.inf
            nearest_idx = int(np.argmin(distances))
            ordered_indices.append(nearest_idx)
            visited[nearest_idx] = True
            current = points[nearest_idx]

        return [(float(points[i][0]), float(points[i][1])) for i in ordered_indices]

    def _spline_fit(
        self, centerline: List[Tuple[float, float]]
    ) -> List[Tuple[float, float]]:
        """样条拟合平滑"""
        if len(centerline) < 4:
            return centerline

        x = np.array([p[0] for p in centerline])
        y = np.array([p[1] for p in centerline])

        t = np.arange(len(x))
        t_new = np.linspace(0, len(t) - 1, self.config.output_num_points)

        try:
            tck_x = interpolate.splrep(t, x, s=self.config.smoothing_factor)
            tck_y = interpolate.splrep(t, y, s=self.config.smoothing_factor)

            x_smooth = interpolate.splev(t_new, tck_x)
            y_smooth = interpolate.splev(t_new, tck_y)

            return list(zip(x_smooth, y_smooth))
        except Exception:
            return centerline

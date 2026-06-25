"""数据集工具：数据集探查、统计、标注格式转换。"""

import cv2
import os
import numpy as np
from collections import defaultdict
from pathlib import Path


def label_to_contours(label_path, img_w, img_h):
    """将 YOLO 分割标注转为 OpenCV 轮廓点列表。

    标注格式: class_id x1 y1 x2 y2 ... (归一化坐标)
    返回: [(class_id, contour_pts), ...] 其中 contour_pts 是 (N,1,2) numpy 数组
    """
    results = []
    with open(label_path, "r") as f:
        for line in f:
            parts = line.strip().split()
            if len(parts) < 3:
                continue
            cls_id = int(parts[0])
            coords = [float(x) for x in parts[1:]]
            pts = []
            for i in range(0, len(coords), 2):
                x = int(coords[i] * img_w)
                y = int(coords[i + 1] * img_h)
                pts.append([x, y])
            pts = np.array(pts, dtype=np.int32).reshape(-1, 1, 2)
            results.append((cls_id, pts))
    return results


def label_to_bbox(label_path, img_w, img_h):
    """从 YOLO 分割标注提取外接矩形框。

    返回: [(class_id, x1, y1, x2, y2), ...] 像素坐标
    """
    results = []
    with open(label_path, "r") as f:
        for line in f:
            parts = line.strip().split()
            if len(parts) < 3:
                continue
            cls_id = int(parts[0])
            coords = [float(x) for x in parts[1:]]
            xs, ys = [], []
            for i in range(0, len(coords), 2):
                xs.append(coords[i] * img_w)
                ys.append(coords[i + 1] * img_h)
            x1, y1 = min(xs), min(ys)
            x2, y2 = max(xs), max(ys)
            results.append((cls_id, int(x1), int(y1), int(x2), int(y2)))
    return results


def dataset_stats(data_dir, class_names=None):
    """统计数据集的类别分布。

    参数:
        data_dir: 数据集根目录，含 images/ 和 labels/
        class_names: 类别名列表

    返回: {
        "total": 总标注数,
        "per_class": {cls: count},
        "images_with_objects": 有目标的图片数,
        "empty_images": 无目标的图片数
    }
    """
    labels_dir = Path(data_dir) / "labels"
    if not labels_dir.exists():
        return {}

    class_counts = defaultdict(int)
    images_with_objects = 0
    empty_images = 0
    total = 0

    for label_file in labels_dir.glob("*.txt"):
        has_objects = False
        with open(label_file, "r") as f:
            for line in f:
                parts = line.strip().split()
                if len(parts) >= 3:
                    cls_id = int(parts[0])
                    name = class_names[cls_id] if class_names else str(cls_id)
                    class_counts[name] += 1
                    total += 1
                    has_objects = True
        if has_objects:
            images_with_objects += 1
        else:
            empty_images += 1

    return {
        "total": total,
        "per_class": dict(class_counts),
        "images_with_objects": images_with_objects,
        "empty_images": empty_images,
    }


def draw_contours_on_image(image, annotations, class_names, colors=None):
    """在图像上绘制分割轮廓。

    参数:
        image: numpy 数组 (H, W, 3)
        annotations: [(class_id, contour_pts), ...] 来自 label_to_contours
        class_names: 类别名列表
        colors: 可选，每个类别的颜色 [(B,G,R), ...]

    返回:
        带标注的图像
    """
    if colors is None:
        np.random.seed(42)
        colors = {
            i: tuple(int(c) for c in np.random.randint(0, 255, 3).tolist())
            for i in range(len(class_names))
        }

    img = image.copy()
    for cls_id, pts in annotations:
        name = class_names[cls_id] if cls_id < len(class_names) else str(cls_id)
        color = colors.get(cls_id, (0, 255, 0))
        cv2.polylines(img, [pts], isClosed=True, color=color, thickness=2)
        cv2.drawContours(img, [pts], -1, color, thickness=cv2.FILLED)
        # 半透明填充
        overlay = img.copy()
        cv2.drawContours(overlay, [pts], -1, color, thickness=cv2.FILLED)
        alpha = 0.3
        cv2.addWeighted(overlay, alpha, img, 1 - alpha, 0, img)
        # 标签文字
        x, y = pts[0][0]
        cv2.putText(
            img, name, (x, max(y - 8, 15)),
            cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2
        )

    return img
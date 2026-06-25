"""可视化工具：训练曲线、推理结果、混淆矩阵。"""

import cv2
import numpy as np
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont


# ====== 19类完整定义 ======
CLASS_NAMES = [
    "Crack",            # 0 裂纹
    "Porosity",         # 1 气孔
    "Spatters",         # 2 飞溅
    "Weld_Line",        # 3 焊缝
    "Overlap",          # 4 焊瘤
    "Undercut",         # 5 咬边
    "Incomplete_Fusion", # 6 未熔合
    "Slag_Inclusion",   # 7 夹渣
    "Incomplete_Penetration", # 8 未焊透
    "Formation_Defect", # 9 成形不良
    "Burn_Through",     # 10 烧穿
    "Sag",              # 11 下榻
    "Misalignment",     # 12 错边
    "Miss_Weld",        # 13 漏焊
    "Size_Defect",      # 14 尺寸不合格
    "Arc_Strike",       # 15 电弧擦伤
    "Base_Metal_Tear",  # 16 母材表面撕裂
    "Grinding_Mark",    # 17 磨凿痕
    "Over_Grinding",    # 18 打磨过量
]

# 固定颜色 (BGR格式)
CLASS_COLORS = {
    0: (0, 0, 255),       # 裂纹 -> 红色
    1: (0, 255, 0),       # 气孔 -> 绿色
    2: (255, 0, 0),       # 飞溅 -> 蓝色
    3: (255, 255, 0),     # 焊缝 -> 青色
    4: (255, 0, 255),     # 焊瘤 -> 紫色
    5: (0, 255, 255),     # 咬边 -> 黄色
    6: (128, 128, 255),   # 未熔合 -> 浅红
    7: (128, 255, 128),   # 夹渣 -> 浅绿
    8: (255, 128, 128),   # 未焊透 -> 浅蓝
    9: (255, 128, 255),   # 成形不良 -> 粉紫
    10: (128, 0, 128),    # 烧穿 -> 深紫
    11: (0, 128, 255),    # 下榻 -> 橙
    12: (255, 165, 0),    # 错边 -> 橙黄
    13: (165, 42, 42),    # 漏焊 -> 棕色
    14: (0, 165, 255),    # 尺寸不合格 -> 深橙
    15: (139, 69, 19),    # 电弧擦伤 -> 深棕
    16: (220, 20, 60),    # 母材撕裂 -> 深红
    17: (210, 105, 30),    # 磨凿痕 -> 巧克力色
    18: (255, 228, 181),  # 打磨过量 -> 米色
}

# 类别中文名
CLASS_NAMES_CN = {
    0: "裂纹",
    1: "气孔",
    2: "飞溅",
    3: "焊缝",
    4: "焊瘤",
    5: "咬边",
    6: "未熔合",
    7: "夹渣",
    8: "未焊透",
    9: "成形不良",
    10: "烧穿",
    11: "下榻",
    12: "错边",
    13: "漏焊",
    14: "尺寸不合格",
    15: "电弧擦伤",
    16: "母材撕裂",
    17: "磨凿痕",
    18: "打磨过量",
}

# 尝试加载中文字体
def get_font(size=14):
    """获取中文字体"""
    font_paths = [
        "C:/Windows/Fonts/simhei.ttf",      # 黑体
        "C:/Windows/Fonts/msyh.ttc",        # 微软雅黑
        "C:/Windows/Fonts/simsun.ttc",      # 宋体
    ]
    for path in font_paths:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def draw_yolo_seg_result(image, result, class_names=None, conf_threshold=0.25, use_chinese=True):
    """在图像上绘制 Ultralytics YOLO 分割结果。

    参数:
        image: numpy 数组 (H, W, 3)
        result: ultralytics Results 对象
        class_names: 类别名列表
        conf_threshold: 置信度阈值
        use_chinese: 是否使用中文标签

    返回:
        带标注的图像
    """
    if class_names is None:
        class_names = CLASS_NAMES_CN if use_chinese else CLASS_NAMES

    img = image.copy()
    if result.masks is None or result.boxes is None:
        return img

    # 先用cv2绘制多边形和填充
    for i in range(len(result.masks)):
        conf = float(result.boxes.conf[i])
        if conf < conf_threshold:
            continue
        cls_id = int(result.boxes.cls[i])
        color = CLASS_COLORS.get(cls_id, (0, 255, 0))

        pts = result.masks.xy[i] if i < len(result.masks.xy) else None
        if pts is not None and len(pts) > 0:
            pts_int = pts.astype(np.int32).reshape(-1, 1, 2)
            cv2.polylines(img, [pts_int], isClosed=True, color=color, thickness=2)
            overlay = img.copy()
            cv2.drawContours(overlay, [pts_int], -1, color, thickness=cv2.FILLED)
            cv2.addWeighted(overlay, 0.3, img, 0.7, 0, img)

    # 转换为PIL Image绘制中文标签
    pil_img = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(pil_img)
    font = get_font(14)

    for i in range(len(result.masks)):
        conf = float(result.boxes.conf[i])
        if conf < conf_threshold:
            continue
        cls_id = int(result.boxes.cls[i])
        name = class_names[cls_id] if cls_id < len(class_names) else f"cls_{cls_id}"

        pts = result.masks.xy[i] if i < len(result.masks.xy) else None
        if pts is not None and len(pts) > 0:
            x, y = int(pts[0][0]), int(pts[0][1])
            label_text = f"{name} {conf:.2f}"
            bbox = draw.textbbox((x, y - 20), label_text, font=font)
            text_w = bbox[2] - bbox[0]
            text_h = bbox[3] - bbox[1]

            # 在pil_img上绘制背景和文字
            color_rgb = CLASS_COLORS.get(cls_id, (0, 255, 0))[::-1]
            draw.rectangle([x, y - text_h - 6, x + text_w + 4, y], fill=color_rgb)
            draw.text((x + 2, y - text_h - 4), label_text, fill=(255, 255, 255), font=font)

    # 转换回OpenCV格式
    result_img = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
    return result_img


def draw_comparison(original, annotated, output_path):
    """生成原始图与检测结果对比图（左右拼接）。"""
    h = max(original.shape[0], annotated.shape[0])
    w = original.shape[1] + original.shape[1]
    canvas = np.zeros((h, w, 3), dtype=np.uint8)

    oh, ow = original.shape[:2]
    canvas[:oh, :ow] = original

    ah, aw = annotated.shape[:2]
    canvas[:ah, ow:ow + aw] = annotated

    cv2.putText(canvas, "Original", (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
    cv2.putText(canvas, "Detected", (ow + 10, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)

    cv2.imwrite(str(output_path), canvas)
    return canvas


def draw_class_distribution(stats_dict, output_path, class_names=None):
    """绘制类别分布柱状图并保存。

    参数:
        stats_dict: 来自 dataset_stats 的统计结果
        output_path: 保存路径
        class_names: 类别名列表
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    per_class = stats_dict.get("per_class", {})
    if not per_class:
        return

    if class_names is None:
        class_names = CLASS_NAMES

    names = []
    counts = []
    for i, name in enumerate(class_names):
        names.append(name)
        counts.append(per_class.get(name, 0))

    fig, ax = plt.subplots(figsize=(12, 6))
    colors = [f"#{c[2]:02x}{c[1]:02x}{c[0]:02x}" for c in [CLASS_COLORS.get(i, (128, 128, 128)) for i in range(len(class_names))]]
    bars = ax.bar(names, counts, color=colors[:len(names)])
    ax.set_ylabel("Count")
    ax.set_title("Weld Defect Class Distribution")
    ax.tick_params(axis='x', rotation=45)
    for bar, count in zip(bars, counts):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 5,
                str(count), ha="center", fontsize=10)
    plt.tight_layout()
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(str(output_path), dpi=150)
    plt.close()

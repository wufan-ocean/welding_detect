"""模型评估指标计算。"""

import numpy as np
from sklearn.metrics import confusion_matrix, classification_report
from pathlib import Path
import json


def compute_iou(box1, box2):
    """计算两个矩形框的 IoU。

    参数:
        box1, box2: (x1, y1, x2, y2) 像素坐标
    """
    x1 = max(box1[0], box2[0])
    y1 = max(box1[1], box2[1])
    x2 = min(box1[2], box2[2])
    y2 = min(box1[3], box2[3])

    inter = max(0, x2 - x1) * max(0, y2 - y1)
    area1 = (box1[2] - box1[0]) * (box1[3] - box1[1])
    area2 = (box2[2] - box2[0]) * (box2[3] - box2[1])
    union = area1 + area2 - inter
    return inter / union if union > 0 else 0


def compute_ap(precisions, recalls):
    """使用 11-point interpolation 计算 Average Precision。"""
    if len(precisions) == 0:
        return 0.0
    # 在 recall 轴上插值
    ap = 0.0
    for t in np.linspace(0, 1, 11):
        p_at_t = max([p for p, r in zip(precisions, recalls) if r >= t], default=0.0)
        ap += p_at_t / 11.0
    return ap


def evaluate_predictions(gt_boxes, pred_boxes, iou_threshold=0.5):
    """基于外接框评估检测结果（简化版，不替代官方 mAP 计算）。

    参数:
        gt_boxes: [[cls_id, x1, y1, x2, y2], ...]
        pred_boxes: [[cls_id, conf, x1, y1, x2, y2], ...]
        iou_threshold: IoU 匹配阈值

    返回:
        {"tp": int, "fp": int, "fn": int}
    """
    if not gt_boxes and not pred_boxes:
        return {"tp": 0, "fp": 0, "fn": 0}
    if not gt_boxes:
        return {"tp": 0, "fp": len(pred_boxes), "fn": 0}
    if not pred_boxes:
        return {"tp": 0, "fp": 0, "fn": len(gt_boxes)}

    # 按置信度降序
    pred_boxes = sorted(pred_boxes, key=lambda x: x[1], reverse=True)
    matched_gt = set()
    tp, fp = 0, 0

    for pred in pred_boxes:
        p_cls, p_conf, px1, py1, px2, py2 = pred
        best_iou = 0
        best_gt = -1
        for j, gt in enumerate(gt_boxes):
            if j in matched_gt:
                continue
            gt_cls, gx1, gy1, gx2, gy2 = gt
            if gt_cls != p_cls:
                continue
            iou = compute_iou((px1, py1, px2, py2), (gx1, gy1, gx2, gy2))
            if iou > best_iou:
                best_iou = iou
                best_gt = j
        if best_iou >= iou_threshold and best_gt >= 0:
            tp += 1
            matched_gt.add(best_gt)
        else:
            fp += 1

    fn = len(gt_boxes) - len(matched_gt)
    return {"tp": tp, "fp": fp, "fn": fn}


def per_class_summary(per_class_stats, class_names):
    """按类别汇总 TP/FP/FN，计算 Precision / Recall / F1。

    参数:
        per_class_stats: {cls_id: [{"tp": int, "fp": int, "fn": int}, ...]}
        class_names: 类别名列表

    返回:
        {class_name: {"precision": float, "recall": float, "f1": float}, ...}
    """
    summary = {}
    for cls_id, stats_list in per_class_stats.items():
        tp = sum(s["tp"] for s in stats_list)
        fp = sum(s["fp"] for s in stats_list)
        fn = sum(s["fn"] for s in stats_list)
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0
        name = class_names[cls_id] if cls_id < len(class_names) else f"cls_{cls_id}"
        summary[name] = {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "tp": tp,
            "fp": fp,
            "fn": fn,
        }
    return summary


def save_eval_report(metrics, output_path):
    """将评估指标保存为 JSON 文件。"""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2, ensure_ascii=False)
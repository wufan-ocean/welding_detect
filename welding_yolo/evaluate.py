"""焊缝缺陷检测模型评估脚本。

在测试集上运行模型评估，输出 mAP、Per-class 指标、混淆矩阵等。

用法:
    python evaluate.py                          # 评估最新模型
    python evaluate.py --model runs/segment/xxx/weights/best.pt  # 指定模型
    python evaluate.py --split train            # 评估训练集(诊断过拟合)
"""

import argparse
import json
import sys
from pathlib import Path
from datetime import datetime

import cv2
import yaml
import numpy as np
from ultralytics import YOLO
from ultralytics.utils.metrics import ConfusionMatrix

from utils.dataset import label_to_bbox, label_to_contours
from utils.metrics import evaluate_predictions, per_class_summary, save_eval_report
from utils.visualize import draw_class_distribution, CLASS_NAMES


def find_best_model():
    runs_dir = Path("runs/segment")
    checkpoints = sorted(runs_dir.rglob("weld_defect_*/weights/best.pt"))
    return str(checkpoints[-1]) if checkpoints else None


def evaluate_with_ultralytics(model, data_yaml, output_dir, split, imgsz, device):
    """使用 ultralytics 内置 val 方法得到标准 mAP 等指标。"""
    results = model.val(
        data=data_yaml,
        split=split,
        imgsz=imgsz,
        batch=16,
        conf=0.001,
        iou=0.6,
        device=device,
        save_json=False,
        save_hybrid=False,
        plots=True,
        project=str(output_dir),
        name="evaluation",
        exist_ok=True,
    )
    return results


def evaluate_per_image(model, data_dir, class_names, conf_threshold=0.25, iou_threshold=0.5):
    """逐张图片评估，计算每张图片的 TP/FP/FN。

    返回:
        per_class_stats: {cls_id: [{"tp": N, "fp": N, "fn": N}, ...]}
    """
    images_dir = Path(data_dir) / "images"
    labels_dir = Path(data_dir) / "labels"

    image_files = list(images_dir.glob("*.jpg")) + list(images_dir.glob("*.png"))
    if not image_files:
        image_files = list(images_dir.glob("*.*"))

    per_class_stats = {i: [] for i in range(len(class_names))}
    total_tp, total_fp, total_fn = 0, 0, 0

    for i, img_path in enumerate(image_files):
        label_name = img_path.stem + ".txt"
        label_path = labels_dir / label_name

        if not label_path.exists():
            continue

        img = cv2.imread(str(img_path))
        if img is None:
            continue
        h, w = img.shape[:2]

        # 读取 ground truth 外接框
        gt_boxes = label_to_bbox(str(label_path), w, h)

        # 模型推理
        results = model(img_path, conf=conf_threshold, iou=iou_threshold, verbose=False)
        result = results[0]

        # 提取预测框
        pred_boxes = []
        if result.boxes is not None:
            for box in result.boxes:
                x1, y1, x2, y2 = box.xyxy[0].tolist()
                cls_id = int(box.cls[0])
                conf_val = float(box.conf[0])
                pred_boxes.append([cls_id, conf_val, x1, y1, x2, y2])

        # 统计 TP/FP/FN
        stats = evaluate_predictions(gt_boxes, pred_boxes, iou_threshold)
        total_tp += stats["tp"]
        total_fp += stats["fp"]
        total_fn += stats["fn"]

        # 按类别汇总
        gt_classes = set(b[0] for b in gt_boxes)
        pred_classes = set(b[0] for b in pred_boxes)
        all_classes = gt_classes | pred_classes
        for cls_id in all_classes:
            cls_gt = [b for b in gt_boxes if b[0] == cls_id]
            cls_pred = [b for b in pred_boxes if b[0] == cls_id]
            cls_stats = evaluate_predictions(cls_gt, cls_pred, iou_threshold)
            per_class_stats[cls_id].append(cls_stats)

        if (i + 1) % 100 == 0:
            print(f"  处理进度: {i + 1}/{len(image_files)}")

    # 整体指标
    overall_p = total_tp / (total_tp + total_fp) if (total_tp + total_fp) > 0 else 0
    overall_r = total_tp / (total_tp + total_fn) if (total_tp + total_fn) > 0 else 0
    overall_f1 = 2 * overall_p * overall_r / (overall_p + overall_r) if (overall_p + overall_r) > 0 else 0

    print(f"\n整体指标: Precision={overall_p:.4f}, Recall={overall_r:.4f}, F1={overall_f1:.4f}")
    print(f"  TP={total_tp}, FP={total_fp}, FN={total_fn}")

    return per_class_stats, {
        "precision": round(overall_p, 4),
        "recall": round(overall_r, 4),
        "f1": round(overall_f1, 4),
        "tp": total_tp,
        "fp": total_fp,
        "fn": total_fn,
    }


def main():
    parser = argparse.ArgumentParser(description="焊缝缺陷检测模型评估")
    parser.add_argument("--model", "-m", default=None, help="YOLO 模型路径 (.pt)")
    parser.add_argument("--config", default="config.yaml", help="配置文件路径")
    parser.add_argument("--data", default=None, help="数据集 data.yaml 路径")
    parser.add_argument("--split", default="test", choices=["train", "val", "test"], help="评估的数据集划分")
    parser.add_argument("--output", "-o", default="runs/evaluation", help="输出目录")
    parser.add_argument("--conf", type=float, default=0.25, help="置信度阈值")
    parser.add_argument("--iou", type=float, default=0.5, help="IoU 阈值")
    parser.add_argument("--imgsz", type=int, default=640, help="推理图像尺寸")
    parser.add_argument("--device", default=None, help="设备")
    parser.add_argument("--per-image", action="store_true", help="进行逐张图片评估")
    parser.add_argument("--no-ultralytics-val", action="store_true", help="跳过 ultralytics 标准 val")
    args = parser.parse_args()

    # 加载配置
    config_path = Path(args.config)
    config = {}
    if config_path.exists():
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)

    data_yaml = args.data or config.get("data_yaml", "C:/焊缝数据集/yolo数据集/data.yaml")
    output_dir = Path(args.output) / datetime.now().strftime("%Y%m%d_%H%M%S")
    output_dir.mkdir(parents=True, exist_ok=True)

    # 加载模型
    model_path = args.model or find_best_model()
    if model_path is None:
        print("未找到模型路径，请用 --model 指定")
        sys.exit(1)

    print(f"模型: {model_path}")
    print(f"数据集: {data_yaml}")
    print(f"评估划分: {args.split}")

    model = YOLO(model_path)

    # 1. ultralytics 标准评估 (mAP 等)
    if not args.no_ultralytics_val:
        print("\n===== Ultralytics 标准评估 =====")
        val_results = evaluate_with_ultralytics(
            model, data_yaml, output_dir, args.split, args.imgsz, args.device
        )
        print(f"  mAP@0.5: {val_results.box.map50:.4f}")
        print(f"  mAP@0.5:0.95: {val_results.box.map:.4f}")
        if val_results.seg:
            print(f"  Seg mAP@0.5: {val_results.seg.map50:.4f}")

    # 2. 逐张图片评估 (自定义指标)
    if args.per_image:
        print("\n===== 逐张图片评估 =====")
        # 确定评估目录
        split_map = {"train": "train", "val": "valid", "test": "test"}
        data_dir = Path(data_yaml).parent / split_map[args.split]

        per_class_stats, overall = evaluate_per_image(
            model, str(data_dir), CLASS_NAMES, args.conf, args.iou
        )

        cls_summary = per_class_summary(per_class_stats, CLASS_NAMES)

        print("\n===== 各类别指标 =====")
        for name, metrics in cls_summary.items():
            print(f"  {name}: P={metrics['precision']:.4f}, R={metrics['recall']:.4f}, F1={metrics['f1']:.4f} "
                  f"(tp={metrics['tp']}, fp={metrics['fp']}, fn={metrics['fn']})")

        # 保存报告
        report = {
            "model": model_path,
            "data": data_yaml,
            "split": args.split,
            "conf_threshold": args.conf,
            "iou_threshold": args.iou,
            "overall": overall,
            "per_class": cls_summary,
        }
        save_eval_report(report, output_dir / "evaluation_report.json")

    print(f"\n评估完成！结果保存在: {output_dir}")


if __name__ == "__main__":
    main()
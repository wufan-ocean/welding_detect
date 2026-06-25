"""焊缝缺陷检测训练脚本。

使用 Ultralytics YOLO 分割模型训练焊缝缺陷检测器。
支持 YOLOv8/YOLO11 系列分割模型。

用法:
    python train.py                           # 默认配置训练
    python train.py --model yolo11m-seg       # 选择更大模型
    python train.py --epochs 200 --batch 8    # 自定义参数
    python train.py --resume                  # 从断点恢复
"""

import argparse
import sys
from pathlib import Path
from datetime import datetime

import yaml
from ultralytics import YOLO


def load_config(config_path):
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def main():
    parser = argparse.ArgumentParser(description="焊缝缺陷检测训练")
    parser.add_argument("--config", default="config.yaml", help="配置文件路径")
    parser.add_argument("--model", default=None, help="YOLO 模型名称 (覆盖配置文件)")
    parser.add_argument("--data", default=None, help="数据集 data.yaml 路径")
    parser.add_argument("--epochs", type=int, default=None, help="训练轮数")
    parser.add_argument("--batch", type=int, default=None, help="批次大小")
    parser.add_argument("--imgsz", type=int, default=None, help="输入图像尺寸")
    parser.add_argument("--lr", type=float, default=None, help="初始学习率")
    parser.add_argument("--resume", action="store_true", help="从最近的断点恢复训练")
    parser.add_argument("--freeze", type=int, default=None, help="冻结 backbone 前 N 层")
    parser.add_argument("--workers", type=int, default=4, help="数据加载线程数")
    parser.add_argument("--device", default=None, help="设备 (0,1 / cpu / mps)")
    parser.add_argument("--no-amp", action="store_true", help="禁用 AMP（解决 AMP 下载慢的问题）")
    args = parser.parse_args()

    # 加载配置
    config_path = Path(args.config)
    if config_path.exists():
        config = load_config(config_path)
    else:
        config = {}

    model_name = args.model or config.get("model", "yolo11n-seg")
    data_yaml = args.data or config.get("data_yaml", "C:/焊缝数据集/yolo数据集/data.yaml")
    train_cfg = config.get("train", {})
    aug_cfg = config.get("augment", {})

    epochs = args.epochs or train_cfg.get("epochs", 100)
    batch = args.batch or train_cfg.get("batch", 16)
    imgsz = args.imgsz or train_cfg.get("imgsz", 640)
    lr0 = args.lr or train_cfg.get("lr0", 0.01)

    print(f"模型: {model_name}")
    print(f"数据集: {data_yaml}")
    print(f"Epochs: {epochs}, Batch: {batch}, Imgsz: {imgsz}")

    # 加载模型
    if args.resume:
        # 查找最近的 checkpoint
        runs_dir = Path("runs/segment")
        checkpoints = sorted(runs_dir.rglob("*/weights/last.pt"))
        if checkpoints:
            resume_path = str(checkpoints[-1])
            print(f"从断点恢复: {resume_path}")
            model = YOLO(resume_path)
        else:
            print("未找到 checkpoint，从头开始训练")
            model = YOLO(f"{model_name}.pt")
    else:
        model = YOLO(f"{model_name}.pt")

    # 训练
    results = model.train(
        data=data_yaml,
        epochs=epochs,
        imgsz=imgsz,
        batch=batch,
        lr0=lr0,
        lrf=train_cfg.get("lrf", 0.01),
        weight_decay=train_cfg.get("weight_decay", 0.0005),
        warmup_epochs=train_cfg.get("warmup_epochs", 3),
        patience=train_cfg.get("patience", 15),
        workers=args.workers,
        device=args.device,
        freeze=args.freeze,
        # 数据增强
        hsv_h=aug_cfg.get("hsv_h", 0.015),
        hsv_s=aug_cfg.get("hsv_s", 0.7),
        hsv_v=aug_cfg.get("hsv_v", 0.4),
        degrees=aug_cfg.get("degrees", 10.0),
        translate=aug_cfg.get("translate", 0.1),
        scale=aug_cfg.get("scale", 0.5),
        shear=aug_cfg.get("shear", 2.0),
        flipud=aug_cfg.get("flipud", 0.0),
        fliplr=aug_cfg.get("fliplr", 0.5),
        mosaic=aug_cfg.get("mosaic", 1.0),
        mixup=aug_cfg.get("mixup", 0.1),
        # 保存设置
        save=True,
        save_period=10,
        project="runs/segment",
        name=f"weld_defect_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
        exist_ok=True,
        # 日志
        verbose=True,
        # 预训练权重
        pretrained=True,
        amp=not args.no_amp,
    )

    print(f"\n训练完成！最佳模型保存在: {Path(results.save_dir) / 'weights' / 'best.pt'}")


if __name__ == "__main__":
    main()
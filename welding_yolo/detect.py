"""焊缝缺陷检测推理脚本。

支持单张图片、图片目录、视频文件。

用法:
    python detect.py --source image.jpg                    # 单张图片（使用默认版本）
    python detect.py --source image.jpg --version v1        # 使用v1版本
    python detect.py --source image.jpg --version v2        # 使用v2版本
    python detect.py --source ./test_images --save-txt     # 批量检测目录
    python detect.py --source video.mp4                    # 视频检测
    python detect.py --source image.jpg --show             # 显示结果
    python detect.py --source image.jpg --conf 0.5         # 调高置信度阈值

版本管理:
    python detect.py --list-versions                       # 列出所有可用版本
"""

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np
import yaml

from models.model_manager import ModelManager

# 延迟导入YOLO，避免--list-versions时也需要torch
YOLO = None


def detect_image(model, image_path, output_dir, conf, iou, show, save_txt):
    """对单张图片进行推理。"""
    from utils.visualize import draw_yolo_seg_result, draw_comparison

    results = model(image_path, conf=conf, iou=iou, verbose=False)
    result = results[0]

    img = cv2.imread(str(image_path))
    if img is None:
        print(f"无法读取图片: {image_path}")
        return

    annotated = draw_yolo_seg_result(img, result, conf_threshold=conf)

    # 保存结果
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    basename = Path(image_path).stem
    cv2.imwrite(str(output_dir / f"{basename}_detected.jpg"), annotated)

    # 原始图与检测结果对比
    comparison_path = output_dir / f"{basename}_comparison.jpg"
    draw_comparison(img, annotated, comparison_path)

    # 保存检测标签
    if save_txt and result.masks is not None and result.boxes is not None:
        txt_path = output_dir / f"{basename}.txt"
        with open(txt_path, "w") as f:
            for i in range(len(result.masks)):
                cls_id = int(result.boxes.cls[i])
                conf_val = float(result.boxes.conf[i])
                pts = result.masks.xy[i]
                # 写回归一化坐标
                h, w = img.shape[:2]
                coords = []
                for pt in pts:
                    coords.append(f"{pt[0] / w:.6f}")
                    coords.append(f"{pt[1] / h:.6f}")
                f.write(f"{cls_id} {' '.join(coords)}\n")

    print(f"  检测到 {len(result.masks) if result.masks else 0} 个缺陷")
    print(f"  结果已保存: {output_dir}")

    if show:
        cv2.imshow("Detection", annotated)
        cv2.waitKey(0)
        cv2.destroyAllWindows()

    return result


def detect_video(model, video_path, output_dir, conf, iou):
    """对视频进行逐帧推理。"""
    from utils.visualize import draw_yolo_seg_result

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        print(f"无法打开视频: {video_path}")
        return

    # 获取视频属性
    fps = int(cap.get(cv2.CAP_PROP_FPS))
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    video_name = Path(video_path).stem
    output_path = str(output_dir / f"{video_name}_detected.mp4")

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(output_path, fourcc, fps, (width, height))

    print(f"视频: {width}x{height}, {fps}fps, {total_frames} 帧")
    frame_idx = 0

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            frame_idx += 1
            results = model(frame, conf=conf, iou=iou, verbose=False)
            annotated = draw_yolo_seg_result(frame, results[0], conf_threshold=conf)
            writer.write(annotated)

            if frame_idx % 30 == 0:
                print(f"  处理进度: {frame_idx}/{total_frames}")

    except KeyboardInterrupt:
        print("\n用户中断")
    finally:
        cap.release()
        writer.release()

    print(f"视频检测完成，输出: {output_path}")


def main():
    parser = argparse.ArgumentParser(description="焊缝缺陷检测推理")
    parser.add_argument("--source", "-s", default=None, help="输入源 (图片/目录/视频路径)")
    parser.add_argument("--version", "-v", default=None, help="模型版本 (如 v1, v2)，默认使用版本注册表中的默认版本")
    parser.add_argument("--model", "-m", default=None, help="YOLO 模型路径 (.pt)，优先级高于 --version")
    parser.add_argument("--config", default="config.yaml", help="配置文件路径")
    parser.add_argument("--output", "-o", default="runs/detect", help="输出目录")
    parser.add_argument("--conf", type=float, default=None, help="置信度阈值")
    parser.add_argument("--iou", type=float, default=None, help="IoU 阈值")
    parser.add_argument("--imgsz", type=int, default=None, help="推理图像尺寸")
    parser.add_argument("--save-txt", action="store_true", help="保存检测结果为 txt 标签文件")
    parser.add_argument("--show", action="store_true", help="显示检测结果")
    parser.add_argument("--device", default=None, help="设备 (0,1 / cpu / mps)")
    parser.add_argument("--list-versions", action="store_true", help="列出所有可用版本")
    args = parser.parse_args()

    # 初始化模型管理器
    model_manager = ModelManager()

    # 列出版本
    if args.list_versions:
        model_manager.print_versions()
        return

    # 检查输入源
    if args.source is None:
        print("错误: 请指定 --source 输入源")
        parser.print_help()
        return

    # 加载配置
    config_path = Path(args.config)
    config = {}
    if config_path.exists():
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)

    inference_cfg = config.get("inference", {})
    conf = args.conf if args.conf is not None else inference_cfg.get("conf", 0.25)
    iou = args.iou if args.iou is not None else inference_cfg.get("iou", 0.7)
    imgsz = args.imgsz or inference_cfg.get("imgsz", 640)

    # 确定模型路径
    model_path = args.model
    if model_path is None:
        # 优先使用指定版本
        if args.version:
            model_path = model_manager.get_model_path(args.version)
            if model_path is None:
                print(f"错误: 版本 '{args.version}' 不存在或模型文件缺失")
                print("可用版本:")
                model_manager.print_versions()
                sys.exit(1)
        else:
            # 使用版本管理器获取默认版本
            model_path = model_manager.get_default_path()
            if model_path is None:
                # 回退到自动查找
                runs_dir = Path("runs/segment")
                checkpoints = sorted(runs_dir.rglob("weld_defect_*/weights/best.pt"))
                if checkpoints:
                    model_path = str(checkpoints[-1])
                    print(f"警告: 版本管理器未找到默认版本，自动选择: {model_path}")
                else:
                    print("未找到训练好的模型，使用预训练模型 yolo11n-seg.pt")
                    model_path = "yolo11n-seg.pt"

    print(f"模型: {model_path}")
    print(f"置信度: {conf}, IoU: {iou}")

    # 延迟导入YOLO
    global YOLO
    from ultralytics import YOLO

    # 加载模型
    device = args.device or "0"
    model = YOLO(model_path)

    source = Path(args.source)

    if not source.exists():
        print(f"输入源不存在: {source}")
        sys.exit(1)

    if source.is_file():
        ext = source.suffix.lower()
        if ext in (".mp4", ".avi", ".mov", ".mkv", ".webm"):
            detect_video(model, source, args.output, conf, iou)
        else:
            print(f"检测图片: {source}")
            detect_image(model, source, args.output, conf, iou, args.show, args.save_txt)

    elif source.is_dir():
        print(f"检测目录: {source}")
        image_exts = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
        images = [f for f in source.iterdir() if f.suffix.lower() in image_exts]
        print(f"共 {len(images)} 张图片")

        for img_path in images:
            print(f"  {img_path.name}")
            detect_image(model, img_path, args.output, conf, iou, args.show, args.save_txt)

    print(f"\n全部完成！结果保存在: {args.output}")


if __name__ == "__main__":
    main()
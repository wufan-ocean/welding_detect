"""
演示脚本 - 展示CV线焊缝检测效果
Demo Script for Weld Seam Detection using CV
"""

import cv2
import numpy as np
import os
import sys

# 当前文件所在目录
current_dir = os.path.dirname(os.path.abspath(__file__))
# seam_detection 目录
parent_dir = os.path.dirname(current_dir)

# 添加 seam_detection 到路径
sys.path.insert(0, parent_dir)

# 从当前包内导入
from cv_detector import CVDetector
from centerline import CenterlineExtractor
from seam_detector import SeamDetector, imread, imwrite
from config import CVConfig


def check_cv2_display():
    """检查OpenCV是否支持显示窗口"""
    try:
        cv2.namedWindow("test")
        cv2.destroyWindow("test")
        return True
    except cv2.error:
        return False


HAS_DISPLAY = check_cv2_display()


def demo_image(image_path: str, output_dir: str = None):
    """
    在单张图片上演示焊缝检测

    Args:
        image_path: 图片路径
        output_dir: 输出目录（可选）
    """
    # 读取图片
    image = imread(image_path)
    if image is None:
        print(f"Failed to load image: {image_path}")
        return

    print(f"Processing: {image_path}")
    print(f"Image shape: {image.shape}")

    # 创建检测器
    detector = SeamDetector()

    # 执行检测
    result = detector.detect(image)

    # 打印结果
    print(f"\n=== Detection Results ===")
    print(f"Confidence: {result['confidence']:.2%}")
    print(f"Valid: {result['valid']}")
    print(f"Left boundary points: {len(result['left_boundary'])}")
    print(f"Right boundary points: {len(result['right_boundary'])}")
    print(f"Centerline points: {len(result['smoothed_centerline'])}")

    # 打印中心线坐标
    if result['smoothed_centerline']:
        print(f"\n=== Centerline Coordinates (first 5 points) ===")
        for i, (x, y) in enumerate(result['smoothed_centerline'][:5]):
            print(f"  Point {i}: ({x:.2f}, {y:.2f})")
        if len(result['smoothed_centerline']) > 5:
            print(f"  ... ({len(result['smoothed_centerline']) - 5} more points)")

    # 可视化
    vis, _ = detector.detect_and_visualize(image)

    # 显示或保存
    if HAS_DISPLAY:
        cv2.imshow("Weld Seam Detection", vis)
        cv2.waitKey(0)
        cv2.destroyAllWindows()
    else:
        print("\n(No display available, skipping visualization)")

    # 保存结果
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
        basename = os.path.splitext(os.path.basename(image_path))[0]
        output_path = os.path.join(output_dir, f"{basename}_result.jpg")
        imwrite(output_path, vis)
        print(f"\nSaved result to: {output_path}")
    else:
        # 默认保存到当前目录
        basename = os.path.splitext(os.path.basename(image_path))[0]
        output_path = os.path.join(current_dir, f"{basename}_result.jpg")
        imwrite(output_path, vis)
        print(f"\nSaved result to: {output_path}")


def demo_folder(folder_path: str, output_dir: str = None):
    """
    在文件夹所有图片上演示

    Args:
        folder_path: 图片文件夹路径
        output_dir: 输出目录
    """
    # 获取所有图片
    extensions = ['.jpg', '.jpeg', '.png', '.bmp']
    image_files = []
    for f in os.listdir(folder_path):
        if any(f.lower().endswith(ext) for ext in extensions):
            image_files.append(os.path.join(folder_path, f))

    if not image_files:
        print(f"No images found in: {folder_path}")
        return

    print(f"Found {len(image_files)} images")

    # 创建输出目录
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)

    # 创建检测器
    detector = SeamDetector()

    # 处理每张图片
    results_summary = []
    for i, image_path in enumerate(image_files, 1):
        print(f"\n[{i}/{len(image_files)}] Processing: {os.path.basename(image_path)}")

        image = imread(image_path)
        if image is None:
            print(f"  Failed to load")
            continue

        result = detector.detect(image)

        print(f"  Confidence: {result['confidence']:.2%}")
        print(f"  Valid: {result['valid']}")
        print(f"  Centerline points: {len(result['smoothed_centerline'])}")

        results_summary.append({
            'file': os.path.basename(image_path),
            'confidence': result['confidence'],
            'valid': result['valid'],
            'centerline_points': len(result['smoothed_centerline'])
        })

        # 可视化
        vis, _ = detector.detect_and_visualize(image)

        # 显示
        if HAS_DISPLAY:
            cv2.imshow("Weld Seam Detection", vis)
            key = cv2.waitKey(100)
            if key == ord('q'):
                break
        else:
            # 无显示时自动保存
            if output_dir:
                basename = os.path.splitext(os.path.basename(image_path))[0]
                output_path = os.path.join(output_dir, f"{basename}_result.jpg")
            else:
                basename = os.path.splitext(os.path.basename(image_path))[0]
                output_path = os.path.join(current_dir, f"{basename}_result.jpg")
            imwrite(output_path, vis)

    if HAS_DISPLAY:
        cv2.destroyAllWindows()

    # 打印汇总
    print(f"\n=== Summary ===")
    print(f"Total processed: {len(results_summary)}")
    valid_count = sum(1 for r in results_summary if r['valid'])
    print(f"Valid detections: {valid_count}/{len(results_summary)}")
    avg_confidence = sum(r['confidence'] for r in results_summary) / len(results_summary) if results_summary else 0
    print(f"Average confidence: {avg_confidence:.2%}")


def interactive_demo():
    """
    交互式演示 - 调整参数实时查看效果
    """
    # 使用测试图片
    test_image = r"c:\焊缝yolo\testimage\6.jpg"

    if not os.path.exists(test_image):
        print(f"Test image not found: {test_image}")
        print("Using default parameters...")
        return

    image = imread(test_image)
    if image is None:
        print(f"Failed to load: {test_image}")
        return

    if not HAS_DISPLAY:
        print("No display available. Running with default parameters...")
        demo_image(test_image)
        return

    # 创建检测器
    detector = SeamDetector()

    def update():
        result = detector.detect(image)
        vis, _ = detector.detect_and_visualize(image)
        return vis

    # 创建窗口
    window_name = "Interactive CV Seam Detection"
    cv2.namedWindow(window_name)

    # 创建滑动条
    def on_canny_low(val):
        detector.set_params(canny_low=val)
        vis = update()
        cv2.imshow(window_name, vis)

    def on_canny_high(val):
        detector.set_params(canny_high=val)
        vis = update()
        cv2.imshow(window_name, vis)

    def on_morph_iter(val):
        detector.set_params(morphology_iterations=max(1, val))
        vis = update()
        cv2.imshow(window_name, vis)

    def on_jump_thresh(val):
        detector.set_params(jump_threshold_x=val)
        vis = update()
        cv2.imshow(window_name, vis)

    cv2.createTrackbar("Canny Low", window_name, 50, 255, on_canny_low)
    cv2.createTrackbar("Canny High", window_name, 150, 255, on_canny_high)
    cv2.createTrackbar("Morph Iter", window_name, 2, 10, on_morph_iter)
    cv2.createTrackbar("Jump Thresh", window_name, 20, 100, on_jump_thresh)

    # 初始显示
    vis = update()
    cv2.imshow(window_name, vis)

    print("Adjust sliders to optimize detection")
    print("Press 'q' to quit")

    while True:
        key = cv2.waitKey(1) & 0xFF
        if key == ord('q'):
            break

    cv2.destroyAllWindows()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Weld Seam Detection Demo")
    parser.add_argument("--mode", "-m", choices=["image", "folder", "interactive"],
                        default="interactive", help="Demo mode")
    parser.add_argument("--input", "-i", help="Input image or folder path")
    parser.add_argument("--output", "-o", help="Output directory for results")

    args = parser.parse_args()

    if args.mode == "image":
        if args.input:
            demo_image(args.input, args.output)
        else:
            print("Please specify --input for image mode")
            print("Example: python demo.py -m image -i path/to/image.jpg")
    elif args.mode == "folder":
        if args.input:
            demo_folder(args.input, args.output)
        else:
            print("Please specify --input for folder mode")
            print("Example: python demo.py -m folder -i path/to/images/")
    elif args.mode == "interactive":
        interactive_demo()

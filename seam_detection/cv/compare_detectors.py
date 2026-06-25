"""
对比测试：新旧检测器效果
"""
import cv2
import numpy as np
import os
from pathlib import Path


def imread(path):
    if not os.path.exists(path):
        return None
    return cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)


def imwrite(path, img):
    result, encoded = cv2.imencode('.jpg', img)
    if result:
        encoded.tofile(path)


def test_original(image_path, config):
    """原始检测器"""
    from cv_detector import CVDetector

    detector = CVDetector(config)
    image = imread(image_path)
    if image is None:
        return None, None

    result = detector.detect(image)
    return result['vesselness'], result['confidence']


def test_bright(image_path, config):
    """新检测器（银白色亮条优化版）"""
    from cv_detector_bright import BrightSeamDetector

    detector = BrightSeamDetector(config)
    image = imread(image_path)
    if image is None:
        return None, None

    result = detector.detect(image)
    return result['vesselness'], result['confidence']


def create_comparison(img1, img2, title1="Original", title2="Bright"):
    """创建左右对比图"""
    h = max(img1.shape[0], img2.shape[0])
    w = img1.shape[1] + img2.shape[1] + 10
    canvas = np.zeros((h, w, 3), dtype=np.uint8)

    canvas[:img1.shape[0], :img1.shape[1]] = img1
    canvas[:img2.shape[0], img1.shape[1]+10:] = img2

    # 添加标题
    cv2.putText(canvas, title1, (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
    cv2.putText(canvas, title2, (img1.shape[1] + 20, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 255), 2)

    return canvas


def main():
    # 测试图片列表
    test_images = [
        # 宁兴数据集
        r"c:\焊缝yolo\宁兴数据集\32_0.jpg",
        r"c:\焊缝yolo\宁兴数据集\32_20.jpg",
        r"c:\焊缝yolo\宁兴数据集\32_32.jpg",
        r"c:\焊缝yolo\宁兴数据集\1.jpg",
        r"c:\焊缝yolo\宁兴数据集\10.jpg",
        r"c:\焊缝yolo\宁兴数据集\30.jpg",
    ]

    output_dir = Path(r"c:\焊缝\seam_detection\cv\compare_output")
    output_dir.mkdir(exist_ok=True)

    for img_path in test_images:
        if not os.path.exists(img_path):
            print(f"跳过: {img_path} (不存在)")
            continue

        print(f"\n{'='*60}")
        print(f"测试: {img_path}")
        print('='*60)

        # 读取原图
        image = imread(img_path)
        if image is None:
            continue

        basename = Path(img_path).stem

        # 测试原始检测器
        print("\n[1/2] 原始检测器 (Otsu二值化)...")
        from config import default_config
        img1, conf1 = test_original(img_path, default_config)
        if img1 is not None:
            imwrite(output_dir / f"{basename}_original.jpg", img1)
            print(f"   置信度: {conf1:.2%}")

        # 测试新检测器
        print("\n[2/2] 新检测器 (银白色亮条优化)...")
        from cv_detector_bright import BrightSeamConfig, BrightSeamDetector
        config = BrightSeamConfig()
        detector = BrightSeamDetector(config)
        result = detector.detect(image)
        img2 = result['vesselness']
        conf2 = result['confidence']

        if img2 is not None:
            imwrite(output_dir / f"{basename}_bright.jpg", img2)
            print(f"   置信度: {conf2:.2%}")

        # 创建对比图
        if img1 is not None and img2 is not None:
            comparison = create_comparison(img1, img2, "Original (Otsu)", "Bright (New)")
            imwrite(output_dir / f"{basename}_compare.jpg", comparison)
            print(f"   对比图已保存: {output_dir / f'{basename}_compare.jpg'}")

        print(f"   原始结果: {output_dir / f'{basename}_original.jpg'}")
        print(f"   新结果: {output_dir / f'{basename}_bright.jpg'}")

    print(f"\n所有结果已保存到: {output_dir}")
    print("\n测试完成!")


if __name__ == "__main__":
    main()

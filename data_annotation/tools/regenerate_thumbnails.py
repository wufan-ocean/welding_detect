"""
补生成缺失的缩略图
运行方式: python regenerate_thumbnails.py
"""
import os
import sys
from pathlib import Path

# 添加 backend 目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))

from config import settings
from PIL import Image

def regenerate_thumbnails():
    """遍历所有项目的 original_images，生成缺失的缩略图"""
    created = 0
    skipped = 0
    errors = 0

    # 遍历所有项目目录
    for project_dir in settings.UPLOAD_DIR.iterdir():
        if not project_dir.is_dir():
            continue

        original_dir = project_dir / "original_images"
        thumbnail_dir = project_dir / "thumbnails"

        if not original_dir.exists():
            continue

        # 确保缩略图目录存在
        thumbnail_dir.mkdir(parents=True, exist_ok=True)

        # 遍历所有原图
        for img_path in original_dir.glob("*"):
            if img_path.suffix.lower() not in settings.ALLOWED_EXTENSIONS:
                continue

            thumb_filename = f"{img_path.stem}_thumb.jpg"
            thumb_path = thumbnail_dir / thumb_filename

            # 如果缩略图已存在，跳过
            if thumb_path.exists():
                skipped += 1
                continue

            # 生成缩略图
            try:
                with Image.open(img_path) as img:
                    if img.mode in ('RGBA', 'P'):
                        img = img.convert('RGB')
                    img.thumbnail((600, 600), Image.Resampling.LANCZOS)
                    img.save(thumb_path, 'JPEG', quality=85, optimize=True)
                created += 1
                print(f"生成: {thumb_path.relative_to(settings.UPLOAD_DIR)}")
            except Exception as e:
                errors += 1
                print(f"失败: {img_path.name} - {e}")

    print(f"\n完成！生成 {created} 张，跳过 {skipped} 张，失败 {errors} 张")


if __name__ == "__main__":
    print(f"图片目录: {settings.UPLOAD_DIR}")
    print("开始补生成缩略图...\n")
    regenerate_thumbnails()

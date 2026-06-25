"""批量生成缩略图脚本

使用方法：
    python generate_thumbnails.py                    # 生成所有项目的缩略图
    python generate_thumbnails.py project_id        # 生成指定项目的缩略图
"""

import sys
from pathlib import Path

# 添加 backend 目录到 path
sys.path.insert(0, str(Path(__file__).parent))

from config import settings
from PIL import Image


def create_thumbnail(image_path: Path, thumbnail_path: Path, max_size: int = 400):
    """生成缩略图"""
    try:
        with Image.open(image_path) as img:
            if img.mode in ('RGBA', 'P'):
                img = img.convert('RGB')
            img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
            img.save(thumbnail_path, 'JPEG', quality=85, optimize=True)
        return True
    except Exception as e:
        print(f"  [失败] {e}")
        return False


def generate_thumbnails_for_project(project_dir: Path):
    """为一个项目生成所有缩略图"""
    original_dir = project_dir / "original_images"
    thumbnail_dir = project_dir / "thumbnails"

    if not original_dir.exists():
        print(f"  目录不存在: {original_dir}")
        return 0

    thumbnail_dir.mkdir(parents=True, exist_ok=True)

    allowed_exts = {'.jpg', '.jpeg', '.png', '.bmp', '.gif'}
    files = [f for f in original_dir.iterdir() if f.suffix.lower() in allowed_exts]

    if not files:
        print(f"  没有找到图片文件")
        return 0

    print(f"  找到 {len(files)} 张图片，开始生成缩略图...")

    success = 0
    for i, img_file in enumerate(files, 1):
        thumb_file = thumbnail_dir / f"{img_file.stem}_thumb.jpg"

        # 如果缩略图已存在，跳过
        if thumb_file.exists():
            print(f"  [{i}/{len(files)}] 跳过（已存在）: {img_file.name}")
            success += 1
            continue

        if create_thumbnail(img_file, thumb_file):
            print(f"  [{i}/{len(files)}] 生成成功: {img_file.name}")
            success += 1
        else:
            print(f"  [{i}/{len(files)}] 生成失败: {img_file.name}")

    return success


def main():
    upload_dir = settings.UPLOAD_DIR

    if not upload_dir.exists():
        print(f"上传目录不存在: {upload_dir}")
        return

    # 检查命令行参数
    project_id = sys.argv[1] if len(sys.argv) > 1 else None

    if project_id:
        # 只处理指定项目
        project_dir = upload_dir / project_id
        if not project_dir.exists():
            print(f"项目不存在: {project_id}")
            return
        print(f"处理项目: {project_id}")
        count = generate_thumbnails_for_project(project_dir)
        print(f"完成！生成了 {count} 张缩略图")
    else:
        # 处理所有项目
        project_dirs = [d for d in upload_dir.iterdir() if d.is_dir()]

        if not project_dirs:
            print("没有找到任何项目")
            return

        print(f"找到 {len(project_dirs)} 个项目，开始批量生成缩略图...\n")

        total_success = 0
        for project_dir in project_dirs:
            print(f"项目: {project_dir.name}")
            count = generate_thumbnails_for_project(project_dir)
            total_success += count
            print(f"  本项目: {count} 张缩略图\n")

        print(f"=" * 50)
        print(f"全部完成！共生成 {total_success} 张缩略图")


if __name__ == "__main__":
    main()

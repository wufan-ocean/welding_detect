"""
模型版本注册脚本

用于将训练好的模型注册为新版本

使用方法:
    # 注册新版本（自动分配v2, v3...）
    python register_version.py --path runs/segment/.../weights/best.pt

    # 指定版本号
    python register_version.py --path runs/segment/.../weights/best.pt --version v5

    # 列出所有版本
    python register_version.py --list
"""

import argparse
import shutil
import yaml
from pathlib import Path
from datetime import datetime


def get_next_version(models_dir: Path) -> str:
    """获取下一个版本号"""
    versions = []
    for d in models_dir.iterdir():
        if d.is_dir() and d.name.startswith('v') and d.name[1:].isdigit():
            versions.append(int(d.name[1:]))

    if not versions:
        return "v1"

    return f"v{max(versions) + 1}"


def register_version(model_path: str, version: str = None, models_dir: str = None):
    """注册新版本模型"""

    if models_dir is None:
        models_dir = Path(__file__).parent
    else:
        models_dir = Path(models_dir)

    model_path = Path(model_path)
    if not model_path.exists():
        print(f"错误: 模型文件不存在: {model_path}")
        return

    # 确定版本号
    if version is None:
        version = get_next_version(models_dir)

    version_dir = models_dir / version
    if version_dir.exists():
        response = input(f"版本 {version} 已存在，是否覆盖？ (y/n): ")
        if response.lower() != 'y':
            print("取消注册")
            return
        shutil.rmtree(version_dir)

    # 创建版本目录
    version_dir.mkdir(parents=True, exist_ok=True)

    # 复制模型文件
    target_model = version_dir / "best.pt"
    shutil.copy2(model_path, target_model)
    print(f"已复制模型: {model_path} -> {target_model}")

    # 创建info.yaml
    info = {
        'version': version,
        'created_date': datetime.now().strftime('%Y-%m-%d'),
        'model_file': 'best.pt',
        'source_model': str(model_path),
        'notes': '新注册版本',
    }

    info_file = version_dir / "info.yaml"
    with open(info_file, 'w', encoding='utf-8') as f:
        yaml.dump(info, f, allow_unicode=True)

    print(f"已创建版本信息: {info_file}")

    # 更新versions.yaml
    versions_file = models_dir / "versions.yaml"
    versions = []

    for d in sorted(models_dir.iterdir(), key=lambda x: x.name):
        if d.is_dir() and d.name.startswith('v') and d.name[1:].isdigit():
            versions.append(d.name)

    config = {
        'versions': versions,
        'default': versions[-1] if versions else None
    }

    with open(versions_file, 'w', encoding='utf-8') as f:
        yaml.dump(config, f, allow_unicode=True)

    print(f"已更新版本注册表: {versions_file}")
    print(f"\n新版本 {version} 注册成功！")


def list_versions(models_dir: str = None):
    """列出版本"""
    if models_dir is None:
        models_dir = Path(__file__).parent
    else:
        models_dir = Path(models_dir)

    print("\n" + "=" * 50)
    print("可用模型版本:")
    print("=" * 50)

    versions_file = models_dir / "versions.yaml"
    default_version = None

    if versions_file.exists():
        with open(versions_file, 'r', encoding='utf-8') as f:
            config = yaml.safe_load(f)
            default_version = config.get('default')

    for d in sorted(models_dir.iterdir(), key=lambda x: x.name):
        if d.is_dir() and d.name.startswith('v') and d.name[1:].isdigit():
            info_file = d / "info.yaml"
            info = {}

            if info_file.exists():
                with open(info_file, 'r', encoding='utf-8') as f:
                    info = yaml.safe_load(f)

            is_default = " [默认]" if d.name == default_version else ""
            date = info.get('created_date', '未知')
            notes = info.get('notes', '')

            print(f"  {d.name}{is_default}")
            print(f"    日期: {date}")
            if notes:
                print(f"    备注: {notes}")
            print()

    print("=" * 50 + "\n")


def main():
    parser = argparse.ArgumentParser(description="模型版本注册工具")
    parser.add_argument("--path", "-p", help="模型文件路径 (.pt)")
    parser.add_argument("--version", "-v", help="指定版本号 (如 v2)")
    parser.add_argument("--models-dir", "-d", help="模型目录路径")
    parser.add_argument("--list", "-l", action="store_true", help="列出版本")

    args = parser.parse_args()

    if args.list:
        list_versions(args.models_dir)
    elif args.path:
        register_version(args.path, args.version, args.models_dir)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()

"""
模型版本管理器
用于管理多个版本的模型，支持切换和选择

使用方法:
    from model_manager import ModelManager

    # 获取管理器实例
    manager = ModelManager()

    # 列出所有可用版本
    versions = manager.list_versions()

    # 获取指定版本的模型路径
    model_path = manager.get_model_path("v1")

    # 获取默认版本路径
    model_path = manager.get_default_path()

    # 加载模型
    model = manager.load_model("v1")

    # 切换默认版本
    manager.set_default("v2")
"""

import os
import yaml
from pathlib import Path
from typing import List, Optional, Dict, Any

# 延迟导入YOLO
YOLO = None


def _get_yolo():
    """延迟导入YOLO"""
    global YOLO
    if YOLO is None:
        from ultralytics import YOLO
        YOLO = YOLO
    return YOLO


class ModelManager:
    """模型版本管理器"""

    def __init__(self, models_dir: str = None):
        """
        初始化模型管理器

        Args:
            models_dir: 模型目录路径，默认使用 models/ 目录
        """
        if models_dir is None:
            # 获取当前文件所在目录
            current_dir = Path(__file__).parent
            self.models_dir = current_dir
        else:
            self.models_dir = Path(models_dir)

        self.versions_file = self.models_dir / "versions.yaml"
        self._load_versions()

    def _load_versions(self):
        """加载版本配置"""
        if self.versions_file.exists():
            with open(self.versions_file, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)
                self.versions = config.get('versions', [])
                self.default_version = config.get('default', 'v1')
        else:
            self.versions = []
            self.default_version = None

    def _save_versions(self):
        """保存版本配置"""
        config = {
            'versions': self.versions,
            'default': self.default_version
        }
        with open(self.versions_file, 'w', encoding='utf-8') as f:
            yaml.dump(config, f, allow_unicode=True)

    def list_versions(self) -> List[str]:
        """
        列出所有可用版本

        Returns:
            版本号列表，如 ['v1', 'v2', 'v3']
        """
        return self.versions.copy()

    def get_version_info(self, version: str) -> Optional[Dict[str, Any]]:
        """
        获取指定版本的详细信息

        Args:
            version: 版本号，如 'v1'

        Returns:
            版本信息字典，包含 model_file, created_date 等
        """
        version_dir = self.models_dir / version
        info_file = version_dir / "info.yaml"

        if not info_file.exists():
            return None

        with open(info_file, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f)

    def get_model_path(self, version: str = None) -> Optional[str]:
        """
        获取指定版本的模型文件路径

        Args:
            version: 版本号，如 'v1'。如果为 None，使用默认版本

        Returns:
            模型文件完整路径
        """
        if version is None:
            version = self.default_version

        if version not in self.versions:
            print(f"警告: 版本 '{version}' 不存在")
            return None

        version_dir = self.models_dir / version
        info = self.get_version_info(version)

        if info is None:
            # 尝试默认的 best.pt
            model_file = version_dir / "best.pt"
        else:
            model_file = version_dir / info.get('model_file', 'best.pt')

        if not model_file.exists():
            print(f"警告: 模型文件 '{model_file}' 不存在")
            return None

        return str(model_file)

    def get_default_path(self) -> Optional[str]:
        """
        获取默认版本的模型路径

        Returns:
            默认模型文件完整路径
        """
        return self.get_model_path(self.default_version)

    def get_default_version(self) -> Optional[str]:
        """获取默认版本号"""
        return self.default_version

    def load_model(self, version: str = None) -> Optional[YOLO]:
        """
        加载指定版本的模型

        Args:
            version: 版本号，如 'v1'。如果为 None，使用默认版本

        Returns:
            YOLO 模型对象
        """
        model_path = self.get_model_path(version)

        if model_path is None:
            print(f"无法加载模型: 版本 '{version}' 不存在或模型文件缺失")
            return None

        print(f"加载模型: {model_path}")
        YoloClass = _get_yolo()
        return YoloClass(model_path)

    def register_version(self, version: str, model_file: str = "best.pt",
                       info: Dict[str, Any] = None):
        """
        注册新版本模型

        Args:
            version: 版本号，如 'v2'
            model_file: 模型文件名，如 'best.pt'
            info: 版本信息字典
        """
        if version in self.versions:
            print(f"警告: 版本 '{version}' 已存在，将被覆盖")

        # 创建版本目录
        version_dir = self.models_dir / version
        version_dir.mkdir(exist_ok=True)

        # 保存模型文件（由调用者确保文件存在）
        # info.yaml 由调用者提供或使用默认值
        if info is not None:
            with open(version_dir / "info.yaml", 'w', encoding='utf-8') as f:
                yaml.dump(info, f, allow_unicode=True)

        # 更新版本列表
        if version not in self.versions:
            self.versions.append(version)
            self.versions.sort(key=lambda x: int(x[1:]))  # 按数字排序

        self._save_versions()

    def set_default(self, version: str):
        """
        设置默认版本

        Args:
            version: 版本号，如 'v2'
        """
        if version not in self.versions:
            print(f"错误: 版本 '{version}' 不存在")
            return

        self.default_version = version
        self._save_versions()
        print(f"默认版本已设置为: {version}")

    def print_versions(self):
        """打印所有可用版本信息"""
        print("\n" + "=" * 50)
        print("可用模型版本:")
        print("=" * 50)

        for version in self.versions:
            info = self.get_version_info(version)
            is_default = " [默认]" if version == self.default_version else ""

            if info:
                date = info.get('created_date', '未知')
                desc = info.get('notes', '无描述')
                print(f"  {version}{is_default} - {date} - {desc}")
            else:
                print(f"  {version}{is_default} - (无详细信息)")

        print("=" * 50 + "\n")


# 快捷函数
def get_model_path(version: str = None) -> str:
    """获取模型路径"""
    manager = ModelManager()
    return manager.get_model_path(version)


def load_model(version: str = None):
    """加载模型"""
    manager = ModelManager()
    return manager.load_model(version)


if __name__ == "__main__":
    # 测试
    manager = ModelManager()

    print("当前目录:", manager.models_dir)
    manager.print_versions()

    # 打印默认路径
    default_path = manager.get_default_path()
    print(f"默认模型路径: {default_path}")

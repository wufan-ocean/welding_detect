"""
焊缝缺陷检测 Agent 配置文件

配置说明:
- 所有配置项都有默认值
- 可通过环境变量或config.yaml覆盖
- 配置分为: 模型、LLM、告警、硬件、调度 等模块

使用示例:
    from config import settings, load_config

    # 获取配置
    yolo_path = settings.YOLO_MODEL_PATH
    conf_threshold = settings.CONF_THRESHOLD

    # 加载自定义配置
    load_config("my_config.yaml")
"""

import os
import yaml
from pathlib import Path
from typing import Dict, Any, Optional
from dataclasses import dataclass, field


# 默认配置
DEFAULT_CONFIG = {
    # 模型配置
    "model": {
        "yolo_model_path": None,  # None表示自动查找
        "conf_threshold": 0.25,
        "iou_threshold": 0.45,
        "device": "0",  # 0/1/CPU
    },

    # LLM配置
    "llm": {
        "enabled": True,
        "api_key": None,
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen-vl-max",
        "temperature": 0.1,
    },

    # 告警配置
    "alert": {
        "enabled": True,
        "dingtalk_webhook": None,
        "dingtalk_secret": None,
        "email_smtp_server": None,
        "email_username": None,
        "email_password": None,
        "email_from": None,
        "email_to": [],
        "min_level": "WARNING",  # CRITICAL/WARNING/INFO
    },

    # 硬件接口配置
    "hardware": {
        "enabled": False,
        "connection_type": "tcp",  # tcp/serial/mock
        "host": "192.168.1.100",
        "port": 8080,
        "serial_port": "COM3",
        "baudrate": 115200,
    },

    # 调度配置
    "scheduler": {
        "enabled": True,
        "max_workers": 4,
        "enable_reinspection": True,
        "reinspection_threshold": 0.4,
        "task_timeout": 60,
    },

    # 数据处理配置
    "data_processing": {
        "enable_cleaning": True,
        "remove_glare": True,
        "reduce_oil": True,
        "enhance_contrast": True,
    },

    # 缺陷分级配置
    "grading": {
        "high_conf_threshold": 0.7,
        "medium_conf_threshold": 0.4,
        "low_conf_threshold": 0.25,
        "small_defect_threshold": 0.01,
        "large_defect_threshold": 0.1,
    },

    # 报告配置
    "report": {
        "output_dir": "reports",
        "save_json": True,
        "save_html": True,
    },

    # 路径配置
    "paths": {
        "base_dir": None,  # 自动化设置
        "model_dir": None,
        "output_dir": "output",
        "report_dir": "reports",
        "log_dir": "logs",
    }
}


@dataclass
class Settings:
    """配置管理器"""

    # 模型
    YOLO_MODEL_PATH: Optional[str] = None
    CONF_THRESHOLD: float = 0.25
    IOU_THRESHOLD: float = 0.45
    DEVICE: str = "0"

    # LLM
    LLM_ENABLED: bool = True
    LLM_API_KEY: Optional[str] = None
    LLM_BASE_URL: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    LLM_MODEL: str = "qwen-vl-max"
    LLM_TEMPERATURE: float = 0.1

    # 告警
    ALERT_ENABLED: bool = True
    DINGTALK_WEBHOOK: Optional[str] = None
    DINGTALK_SECRET: Optional[str] = None
    EMAIL_SMTP_SERVER: Optional[str] = None
    EMAIL_USERNAME: Optional[str] = None
    EMAIL_PASSWORD: Optional[str] = None
    EMAIL_FROM: Optional[str] = None
    EMAIL_TO: list = field(default_factory=list)

    # 硬件
    HARDWARE_ENABLED: bool = False
    HARDWARE_CONNECTION_TYPE: str = "tcp"
    HARDWARE_HOST: str = "192.168.1.100"
    HARDWARE_PORT: int = 8080
    SERIAL_PORT: str = "COM3"
    BAUDRATE: int = 115200

    # 调度
    SCHEDULER_ENABLED: bool = True
    MAX_WORKERS: int = 4
    ENABLE_REINSPECTION: bool = True
    REINSPECTION_THRESHOLD: float = 0.4

    # 数据处理
    ENABLE_CLEANING: bool = True
    REMOVE_GLARE: bool = True
    REDUCE_OIL: bool = True
    ENHANCE_CONTRAST: bool = True

    # 报告
    REPORT_OUTPUT_DIR: str = "reports"

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {k: v for k, v in self.__dict__.items() if not k.startswith("_")}


def _get_base_dir() -> Path:
    """获取基础目录"""
    return Path(__file__).parent.parent


def _load_from_env():
    """从环境变量加载配置"""
    config = {}

    # 模型配置
    if os.getenv("YOLO_MODEL_PATH"):
        config["YOLO_MODEL_PATH"] = os.getenv("YOLO_MODEL_PATH")
    if os.getenv("CONF_THRESHOLD"):
        config["CONF_THRESHOLD"] = float(os.getenv("CONF_THRESHOLD"))
    if os.getenv("IOU_THRESHOLD"):
        config["IOU_THRESHOLD"] = float(os.getenv("IOU_THRESHOLD"))
    if os.getenv("DEVICE"):
        config["DEVICE"] = os.getenv("DEVICE")

    # LLM配置
    if os.getenv("LLM_API_KEY"):
        config["LLM_API_KEY"] = os.getenv("LLM_API_KEY")
    if os.getenv("LLM_BASE_URL"):
        config["LLM_BASE_URL"] = os.getenv("LLM_BASE_URL")
    if os.getenv("LLM_ENABLED"):
        config["LLM_ENABLED"] = os.getenv("LLM_ENABLED").lower() == "true"

    # 告警配置
    if os.getenv("DINGTALK_WEBHOOK"):
        config["DINGTALK_WEBHOOK"] = os.getenv("DINGTALK_WEBHOOK")
    if os.getenv("DINGTALK_SECRET"):
        config["DINGTALK_SECRET"] = os.getenv("DINGTALK_SECRET")

    return config


def load_config(config_path: Optional[str] = None) -> Settings:
    """
    加载配置

    Args:
        config_path: 配置文件路径

    Returns:
        配置对象
    """
    base_dir = _get_base_dir()
    config = DEFAULT_CONFIG.copy()

    # 1. 从文件加载
    if config_path is None:
        config_path = base_dir / "config.yaml"

    config_path = Path(config_path)
    if config_path.exists():
        with open(config_path, "r", encoding="utf-8") as f:
            file_config = yaml.safe_load(f)
            if file_config:
                _deep_merge(config, file_config)

    # 2. 从环境变量加载
    env_config = _load_from_env()
    _deep_merge(config, env_config)

    # 3. 设置默认路径
    if config["paths"]["base_dir"] is None:
        config["paths"]["base_dir"] = str(base_dir)
    if config["paths"]["model_dir"] is None:
        config["paths"]["model_dir"] = str(base_dir / "welding_yolo" / "weights")
    if config["paths"]["output_dir"] is None:
        config["paths"]["output_dir"] = str(base_dir / "output")
    if config["paths"]["report_dir"] is None:
        config["paths"]["report_dir"] = str(base_dir / "reports")
    if config["paths"]["log_dir"] is None:
        config["paths"]["log_dir"] = str(base_dir / "logs")

    # 4. 创建配置对象
    settings = Settings(
        # 模型
        YOLO_MODEL_PATH=config["model"].get("yolo_model_path"),
        CONF_THRESHOLD=config["model"].get("conf_threshold", 0.25),
        IOU_THRESHOLD=config["model"].get("iou_threshold", 0.45),
        DEVICE=config["model"].get("device", "0"),

        # LLM
        LLM_ENABLED=config["llm"].get("enabled", True),
        LLM_API_KEY=config["llm"].get("api_key"),
        LLM_BASE_URL=config["llm"].get("base_url"),
        LLM_MODEL=config["llm"].get("model", "qwen-vl-max"),
        LLM_TEMPERATURE=config["llm"].get("temperature", 0.1),

        # 告警
        ALERT_ENABLED=config["alert"].get("enabled", True),
        DINGTALK_WEBHOOK=config["alert"].get("dingtalk_webhook"),
        DINGTALK_SECRET=config["alert"].get("dingtalk_secret"),
        EMAIL_SMTP_SERVER=config["alert"].get("email_smtp_server"),
        EMAIL_USERNAME=config["alert"].get("email_username"),
        EMAIL_PASSWORD=config["alert"].get("email_password"),
        EMAIL_FROM=config["alert"].get("email_from"),
        EMAIL_TO=config["alert"].get("email_to", []),

        # 硬件
        HARDWARE_ENABLED=config["hardware"].get("enabled", False),
        HARDWARE_CONNECTION_TYPE=config["hardware"].get("connection_type", "tcp"),
        HARDWARE_HOST=config["hardware"].get("host", "192.168.1.100"),
        HARDWARE_PORT=config["hardware"].get("port", 8080),
        SERIAL_PORT=config["hardware"].get("serial_port", "COM3"),
        BAUDRATE=config["hardware"].get("baudrate", 115200),

        # 调度
        SCHEDULER_ENABLED=config["scheduler"].get("enabled", True),
        MAX_WORKERS=config["scheduler"].get("max_workers", 4),
        ENABLE_REINSPECTION=config["scheduler"].get("enable_reinspection", True),
        REINSPECTION_THRESHOLD=config["scheduler"].get("reinspection_threshold", 0.4),

        # 数据处理
        ENABLE_CLEANING=config["data_processing"].get("enable_cleaning", True),
        REMOVE_GLARE=config["data_processing"].get("remove_glare", True),
        REDUCE_OIL=config["data_processing"].get("reduce_oil", True),
        ENHANCE_CONTRAST=config["data_processing"].get("enhance_contrast", True),

        # 报告
        REPORT_OUTPUT_DIR=config["report"].get("output_dir", "reports")
    )

    return settings


def _deep_merge(base: Dict, overlay: Dict):
    """深度合并字典"""
    for key, value in overlay.items():
        if key in base and isinstance(base[key], dict) and isinstance(value, dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value


# 全局配置实例
settings = load_config()


def save_default_config(path: Optional[str] = None):
    """保存默认配置文件"""
    if path is None:
        path = _get_base_dir() / "config.yaml"

    path = Path(path)

    # 转换配置为YAML格式
    yaml_content = yaml.dump(DEFAULT_CONFIG, allow_unicode=True, default_flow_style=False)

    with open(path, "w", encoding="utf-8") as f:
        f.write("# 焊缝缺陷检测Agent配置文件\n\n")
        f.write(yaml_content)

    print(f"默认配置已保存到: {path}")


# 示例配置文件内容
EXAMPLE_CONFIG = """
# 焊缝缺陷检测Agent配置示例

model:
  yolo_model_path: null  # 自动查找，或指定路径如 "weights/best.pt"
  conf_threshold: 0.25   # 置信度阈值
  iou_threshold: 0.45     # NMS阈值
  device: "0"            # GPU设备号，或 "cpu"

llm:
  enabled: true
  api_key: "your-api-key-here"  # 阿里云百炼API Key
  base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1"
  model: "qwen-vl-max"
  temperature: 0.1

alert:
  enabled: true
  dingtalk_webhook: "https://oapi.dingtalk.com/robot/send?access_token=xxx"
  dingtalk_secret: ""  # 加签密钥
  email_smtp_server: "smtp.example.com"
  email_username: "alarm@example.com"
  email_password: "password"
  email_from: "alarm@example.com"
  email_to:
    - "manager@example.com"
  min_level: "WARNING"  # CRITICAL/WARNING/INFO

hardware:
  enabled: false
  connection_type: "tcp"  # tcp/serial/mock
  host: "192.168.1.100"
  port: 8080
  serial_port: "COM3"
  baudrate: 115200

scheduler:
  enabled: true
  max_workers: 4
  enable_reinspection: true
  reinspection_threshold: 0.4

data_processing:
  enable_cleaning: true
  remove_glare: true
  reduce_oil: true
  enhance_contrast: true

report:
  output_dir: "reports"
  save_json: true
  save_html: true
"""


if __name__ == "__main__":
    # 生成默认配置文件
    print("生成默认配置文件...")
    save_default_config()

    # 打印当前配置
    print("\n当前配置:")
    print(f"  YOLO模型: {settings.YOLO_MODEL_PATH}")
    print(f"  置信度阈值: {settings.CONF_THRESHOLD}")
    print(f"  LLM启用: {settings.LLM_ENABLED}")
    print(f"  告警启用: {settings.ALERT_ENABLED}")
    print(f"  硬件启用: {settings.HARDWARE_ENABLED}")

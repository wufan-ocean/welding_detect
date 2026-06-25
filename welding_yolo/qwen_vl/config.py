import os
from pathlib import Path

BASE_DIR = Path(__file__).parent

# ====== API 配置 ======
# 阿里云百炼 API Key: https://dashscope.console.aliyun.com/
DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY", "sk-d99e58045d9e49478366064fce02dbe5")

# API 地址 (OpenAI 兼容模式)
API_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
MODEL_NAME = "qwen3-vl-flash"  # 测试用 flash（便宜），效果不够换 "qwen3-vl-plus"

# ====== 路径配置 ======
INPUT_DIR = BASE_DIR / "input"       # 待检测图片
OUTPUT_DIR = BASE_DIR / "output"     # 检测结果（JSON + 标注图）

# ====== 检测参数 ======
MAX_IMAGES = 0          # 0 = 不限制，>0 只处理前N张
REQUEST_DELAY = 1.0     # 每张图之间间隔秒数（避免触发限流）

# ====== 缺陷类别（YOLO 9类映射） ======
DEFECT_CLASSES = {
    0: "裂纹",
    1: "气孔",
    2: "飞溅",
    3: "焊缝",
    4: "焊瘤",
    5: "咬边",
    6: "未熔合",
    7: "夹渣",
    8: "未焊透"
}

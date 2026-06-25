import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).parent.parent

from dotenv import load_dotenv
load_dotenv(BASE_DIR / ".env")

class Settings:
    BASE_DIR = BASE_DIR
    UPLOAD_DIR = BASE_DIR / "uploads"
    STATIC_DIR = BASE_DIR / "static"

    ALLOWED_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.bmp', '.tiff'}
    MAX_FILE_SIZE = 50 * 1024 * 1024  # 50MB

    WELD_RECOGNITION_DIR = Path(os.getenv("WELD_RECOGNITION_DIR", BASE_DIR / "weld_recognition"))
    WELD_RECOGNITION_SCRIPT = WELD_RECOGNITION_DIR / "welding_detector.py"
    WELD_API_KEY = os.getenv("WELD_API_KEY", "")

    # 非管理员删除图片所需的密码
    DELETE_PASSWORD = os.getenv("DELETE_PASSWORD", "")

    YOLO_DATASET_DIR = Path(os.getenv("YOLO_DATASET_DIR", BASE_DIR / "yolo_dataset"))

    LABEL_STUDIO_URL = os.getenv("LABEL_STUDIO_URL", "http://localhost:8080")

    # ========== 新增：数据库配置 ==========
    DATABASE_PATH = Path(os.getenv("DATABASE_PATH", BASE_DIR / "backend" / "data_annotation.db"))

    # ========== 新增：JWT 认证配置 ==========
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "weld-annotation-platform-secret-key-2025")
    JWT_ALGORITHM = "HS256"
    JWT_EXPIRE_HOURS = 24  # token 有效期 24 小时

    # ========== 新增：默认管理员账号 ==========
    DEFAULT_ADMIN_USERNAME = "admin"
    DEFAULT_ADMIN_PASSWORD = "admin123"

    @classmethod
    def ensure_dirs(cls):
        cls.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        cls.STATIC_DIR.mkdir(parents=True, exist_ok=True)


settings = Settings()

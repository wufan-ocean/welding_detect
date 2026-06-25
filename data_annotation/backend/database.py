"""
数据库模型定义 - SQLite + SQLAlchemy
"""

import uuid
from datetime import datetime
from pathlib import Path

from sqlalchemy import create_engine, event, Column, String, Integer, Float, DateTime, ForeignKey, Text, JSON
from sqlalchemy.orm import declarative_base, sessionmaker, relationship

# 数据库文件路径
DB_PATH = Path(__file__).parent / "data_annotation.db"
DATABASE_URL = f"sqlite:///{DB_PATH}"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    echo=False,
    # 连接池优化：支持更多并发连接
    pool_size=10,           # 池大小
    max_overflow=20,        # 超出池大小时允许的最大连接数
    pool_pre_ping=True,     # 连接前检查连接是否有效
    pool_recycle=3600,      # 连接回收时间（秒）
)


# 开启 WAL 模式 + 优化并发参数，支撑多学生同时标注
@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.execute("PRAGMA synchronous=NORMAL;")
    cursor.execute("PRAGMA busy_timeout=5000;")
    cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def gen_id():
    """生成短 UUID"""
    return uuid.uuid4().hex


class User(Base):
    """用户表"""
    __tablename__ = "users"

    id = Column(String(32), primary_key=True, default=gen_id)
    username = Column(String(50), unique=True, nullable=False, index=True)
    password_hash = Column(String(128), nullable=False)
    role = Column(String(20), nullable=False, default="annotator")  # admin / annotator / reviewer
    display_name = Column(String(50), default="")
    created_at = Column(DateTime, default=datetime.now)

    # 关联
    projects = relationship("Project", back_populates="creator")
    annotations = relationship("Annotation", back_populates="creator")
    reviews = relationship("Review", back_populates="reviewer")


class Project(Base):
    """项目表"""
    __tablename__ = "projects"

    id = Column(String(32), primary_key=True, default=gen_id)
    name = Column(String(100), nullable=False)
    description = Column(Text, default="")
    created_by = Column(String(32), ForeignKey("users.id"), nullable=True)
    status = Column(String(20), default="active")  # active / archived / completed
    created_at = Column(DateTime, default=datetime.now)

    # 关联
    creator = relationship("User", back_populates="projects")
    images = relationship("Image", back_populates="project", cascade="all, delete-orphan")
    tasks = relationship("Task", back_populates="project", cascade="all, delete-orphan")


class Image(Base):
    """图片表"""
    __tablename__ = "images"

    id = Column(String(32), primary_key=True, default=gen_id)
    project_id = Column(String(32), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    filename = Column(String(255), nullable=False)  # 存储文件名（含UUID前缀）
    original_name = Column(String(255), default="")  # 原始文件名
    file_size = Column(Integer, default=0)
    width = Column(Integer, default=0)
    height = Column(Integer, default=0)
    assigned_to = Column(String(255), nullable=True, index=True)  # 逗号分隔的用户ID，支持多人分配
    status = Column(String(20), default="pending", index=True)
    # pending / annotated / submitted / approved / rejected
    has_weld_result = Column(Integer, default=0)  # 0=未处理 1=已AI焊缝识别
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    # 关联
    project = relationship("Project", back_populates="images")
    annotations = relationship("Annotation", back_populates="image", cascade="all, delete-orphan")
    reviews = relationship("Review", back_populates="image", cascade="all, delete-orphan")


class Annotation(Base):
    """标注记录表"""
    __tablename__ = "annotations"

    id = Column(String(32), primary_key=True, default=gen_id)
    image_id = Column(String(32), ForeignKey("images.id", ondelete="CASCADE"), nullable=False, index=True)
    defect_type = Column(String(30), nullable=False)  # crack / porosity / spatters / ...
    annotation_type = Column(String(10), default="polygon")  # polygon / bbox / circle
    points = Column(JSON, nullable=False)  # 坐标数据: [{"x":0.5,"y":0.3}, ...] 或 {"x","y","width","height"}
    description = Column(Text, default="")
    created_by = Column(String(32), ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    # 关联
    image = relationship("Image", back_populates="annotations")
    creator = relationship("User", back_populates="annotations")


class Review(Base):
    """审核记录表"""
    __tablename__ = "reviews"

    id = Column(String(32), primary_key=True, default=gen_id)
    image_id = Column(String(32), ForeignKey("images.id", ondelete="CASCADE"), nullable=False, index=True)
    reviewer_id = Column(String(32), ForeignKey("users.id"), nullable=True)
    status = Column(String(20), nullable=False)  # approved / rejected
    comment = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.now)

    # 关联
    image = relationship("Image", back_populates="reviews")
    reviewer = relationship("User", back_populates="reviews")


class Task(Base):
    """AI焊缝识别任务表"""
    __tablename__ = "tasks"

    id = Column(String(32), primary_key=True, default=gen_id)
    project_id = Column(String(32), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(20), default="pending")  # pending / processing / completed / failed / cancelled
    progress = Column(Integer, default=0)
    total = Column(Integer, default=0)
    result = Column(JSON, nullable=True)  # {"success": N, "failed": N, "error": "..."}
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    # 关联
    project = relationship("Project", back_populates="tasks")
    task_images = relationship("TaskImage", back_populates="task", cascade="all, delete-orphan")


class TaskImage(Base):
    """任务中每张图片的处理记录"""
    __tablename__ = "task_images"

    id = Column(String(32), primary_key=True, default=gen_id)
    task_id = Column(String(32), ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    image_id = Column(String(255), nullable=False)
    status = Column(String(20), default="pending")  # pending / success / failed / skipped
    result_path = Column(String(500), nullable=True)
    reason = Column(Text, default="")

    # 关联
    task = relationship("Task", back_populates="task_images")


def init_db():
    """初始化数据库，创建所有表"""
    Base.metadata.create_all(bind=engine)
    print("数据库表初始化完成")


def get_db():
    """获取数据库会话（依赖注入用）"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

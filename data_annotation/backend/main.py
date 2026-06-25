from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from config import settings
from database import init_db, SessionLocal
from routes import upload, projects, annotation, assignment, dashboard
# from routes import task  # 焊缝识别已禁用

# 新增导入
from auth import router as auth_router, hash_password
from database import User


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 启动时：初始化数据库
    init_db()
    _create_default_admin()

    settings.ensure_dirs()
    print("=" * 60)
    print("数据标注平台后端服务启动")
    print("=" * 60)
    print(f"后端地址: http://127.0.0.1:8000")
    print(f"API 文档: http://127.0.0.1:8000/docs")
    print(f"上传目录: {settings.UPLOAD_DIR}")
    print(f"数据库: {settings.DATABASE_PATH}")
    print("=" * 60)
    yield


def _create_default_admin():
    """创建默认管理员账号（如果不存在）"""
    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.username == settings.DEFAULT_ADMIN_USERNAME).first()
        if not existing:
            admin = User(
                username=settings.DEFAULT_ADMIN_USERNAME,
                password_hash=hash_password(settings.DEFAULT_ADMIN_PASSWORD),
                role="admin",
                display_name="系统管理员",
            )
            db.add(admin)
            db.commit()
            print(f"默认管理员已创建: {settings.DEFAULT_ADMIN_USERNAME} / {settings.DEFAULT_ADMIN_PASSWORD}")
    finally:
        db.close()


app = FastAPI(
    title="数据标注平台API",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 静态文件
app.mount("/uploads", StaticFiles(directory=str(settings.UPLOAD_DIR)), name="uploads")

# 注册路由
app.include_router(auth_router, prefix="/api")        # 认证（新增）
app.include_router(upload.router, prefix="/api")
# app.include_router(task.router, prefix="/api")  # 焊缝识别已禁用
app.include_router(projects.router, prefix="/api")
app.include_router(annotation.router, prefix="/api")
app.include_router(assignment.router, prefix="/api")
app.include_router(dashboard.router, prefix="/api")


@app.get("/")
async def root():
    return {
        "message": "数据标注平台API v2.0",
        "version": "2.0.0",
        "docs": "/docs",
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

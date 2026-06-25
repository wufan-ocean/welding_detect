import uuid
import threading
import time
from datetime import datetime
from typing import Dict, List, Optional
from pathlib import Path
from sqlalchemy.orm import Session

from config import settings
from database import SessionLocal, Task, TaskImage, Image
from services.weld_service import WeldRecognitionService


class TaskManager:
    """任务队列管理器 — 持久化到数据库"""

    def __init__(self):
        self.active_tasks: Dict[str, dict] = {}  # 运行中的任务追踪
        self.lock = threading.Lock()
        self.worker_thread = None
        self.running = False

    def create_task(self, project_id: str, image_ids: List[str], api_key: str, db: Session) -> str:
        """创建新任务并写入数据库"""
        task_id = uuid.uuid4().hex

        # 写入数据库
        task = Task(
            id=task_id,
            project_id=project_id,
            status="pending",
            total=len(image_ids),
        )
        db.add(task)
        db.flush()

        # 写入每张图片的任务记录
        for image_id in image_ids:
            ti = TaskImage(
                task_id=task_id,
                image_id=image_id,
                status="pending",
            )
            db.add(ti)

        db.commit()

        # 内存追踪
        with self.lock:
            self.active_tasks[task_id] = {
                "api_key": api_key,
            }

        self._start_worker()
        return task_id

    def cancel_task(self, task_id: str) -> bool:
        """取消任务"""
        db = SessionLocal()
        try:
            task = db.query(Task).filter(Task.id == task_id).first()
            if task and task.status in ("pending", "processing"):
                task.status = "cancelled"
                task.updated_at = datetime.now()
                db.commit()
                return True
            return False
        finally:
            db.close()

    def _start_worker(self):
        """启动工作线程"""
        if self.worker_thread and self.worker_thread.is_alive():
            return

        self.running = True
        self.worker_thread = threading.Thread(target=self._process_queue, daemon=True)
        self.worker_thread.start()

    def _process_queue(self):
        """处理任务队列 — 从数据库拉取 pending 任务"""
        while self.running:
            db = SessionLocal()
            try:
                pending_task = db.query(Task).filter(Task.status == "pending").order_by(Task.created_at).first()
                if not pending_task:
                    time.sleep(1)
                    continue

                self._process_task(pending_task.id, db)
            except Exception as e:
                print(f"任务调度异常: {e}")
                time.sleep(2)
            finally:
                db.close()

    def _process_task(self, task_id: str, db: Session):
        """处理单个任务"""
        task = db.query(Task).filter(Task.id == task_id).first()
        if not task or task.status != "pending":
            return

        # 标记为处理中
        task.status = "processing"
        task.updated_at = datetime.now()
        db.commit()

        try:
            api_key = self.active_tasks.get(task_id, {}).get("api_key", settings.WELD_API_KEY)
            weld_service = WeldRecognitionService(api_key)

            project_dir = settings.UPLOAD_DIR / task.project_id
            original_dir = project_dir / "original_images"
            weld_dir = project_dir / "weld_results"
            weld_dir.mkdir(parents=True, exist_ok=True)

            task_images = db.query(TaskImage).filter(TaskImage.task_id == task_id).order_by(TaskImage.id).all()

            first_error = None
            for idx, ti in enumerate(task_images):
                # 检查是否取消
                updated_task = db.query(Task).filter(Task.id == task_id).first()
                if updated_task and updated_task.status == "cancelled":
                    return

                # 查找图片文件
                image_path = None
                for ext in ['.jpg', '.jpeg', '.png', '.bmp']:
                    potential = original_dir / f"{ti.image_id}{ext}"
                    if potential.exists():
                        image_path = potential
                        break

                if not image_path:
                    ti.status = "skipped"
                    ti.reason = "文件不存在"
                    task.progress = idx + 1
                    task.updated_at = datetime.now()
                    db.commit()
                    continue

                # 调用焊缝识别
                result_path = weld_service.process_image(str(image_path), str(weld_dir))

                # 更新数据库
                ti.status = "success" if result_path else "failed"
                ti.result_path = result_path
                if not result_path and not first_error:
                    first_error = "API调用失败"
                    ti.reason = first_error

                task.progress = idx + 1
                task.updated_at = datetime.now()

                # 更新图片的 has_weld_result
                if result_path:
                    img = db.query(Image).filter(Image.id == ti.image_id).first()
                    if img:
                        img.has_weld_result = 1

                db.commit()

                # 间隔
                if idx < len(task_images) - 1:
                    time.sleep(3)

            # 任务完成
            task = db.query(Task).filter(Task.id == task_id).first()
            task.status = "completed"
            task.updated_at = datetime.now()

            success_count = db.query(TaskImage).filter(
                TaskImage.task_id == task_id, TaskImage.status == "success"
            ).count()
            failed_count = db.query(TaskImage).filter(
                TaskImage.task_id == task_id, TaskImage.status == "failed"
            ).count()

            task.result = {
                "total": task.total,
                "success": success_count,
                "failed": failed_count,
                "error": first_error,
            }
            db.commit()

        except Exception as e:
            print(f"任务处理失败 {task_id}: {e}")
            task = db.query(Task).filter(Task.id == task_id).first()
            if task:
                task.status = "failed"
                task.updated_at = datetime.now()
                task.result = {"error": str(e)}
                db.commit()

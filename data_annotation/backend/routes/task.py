from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime
from sqlalchemy.orm import Session

from database import Task, TaskImage, Image
from dependencies import get_db
from auth import get_current_user, User
from services.task_manager import TaskManager
from config import settings

router = APIRouter(prefix="/tasks", tags=["任务管理"])
task_manager = TaskManager()


class TaskCreate(BaseModel):
    project_id: str
    image_ids: List[str]
    api_key: Optional[str] = None


@router.post("/create")
def create_task(
    task_data: TaskCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """创建焊缝识别任务"""
    api_key = task_data.api_key or settings.WELD_API_KEY
    task_id = task_manager.create_task(
        project_id=task_data.project_id,
        image_ids=task_data.image_ids,
        api_key=api_key,
        db=db,
    )

    return {
        "task_id": task_id,
        "message": "任务已创建",
        "status": "pending",
    }


@router.get("/{task_id}")
def get_task_status(task_id: str, db: Session = Depends(get_db)):
    """获取任务状态"""
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    task_images = db.query(TaskImage).filter(TaskImage.task_id == task_id).all()

    return {
        "task_id": task.id,
        "project_id": task.project_id,
        "status": task.status,
        "progress": task.progress,
        "total": task.total,
        "created_at": task.created_at.isoformat() if task.created_at else "",
        "updated_at": task.updated_at.isoformat() if task.updated_at else "",
        "result": task.result,
        "images": [
            {
                "image_id": ti.image_id,
                "status": ti.status,
                "result": ti.result_path,
                "reason": ti.reason,
            }
            for ti in task_images
        ],
    }


@router.get("/")
def list_tasks(
    project_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """列出所有任务"""
    query = db.query(Task)
    if project_id:
        query = query.filter(Task.project_id == project_id)

    tasks = query.order_by(Task.created_at.desc()).all()

    return {
        "tasks": [
            {
                "task_id": t.id,
                "project_id": t.project_id,
                "status": t.status,
                "progress": t.progress,
                "total": t.total,
                "created_at": t.created_at.isoformat() if t.created_at else "",
                "updated_at": t.updated_at.isoformat() if t.updated_at else "",
                "result": t.result,
            }
            for t in tasks
        ],
        "total": len(tasks),
    }


@router.delete("/{task_id}")
def cancel_task(
    task_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """取消任务"""
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    if task.status not in ("pending", "processing"):
        raise HTTPException(status_code=400, detail="任务已完成或已取消")

    task_manager.cancel_task(task_id)
    task.status = "cancelled"
    task.updated_at = datetime.now()
    db.commit()

    return {"message": "任务已取消"}

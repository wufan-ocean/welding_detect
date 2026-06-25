from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime
from pathlib import Path
from sqlalchemy.orm import Session

from config import settings
from database import Project, Image
from dependencies import get_db
from auth import get_current_user, require_admin, User
from sqlalchemy import func

router = APIRouter(prefix="/projects", tags=["项目管理"])


class ProjectCreate(BaseModel):
    name: str
    description: Optional[str] = ""


class DeleteRequest(BaseModel):
    password: str


class ProjectResponse(BaseModel):
    id: str
    name: str
    description: str
    created_by_name: str = ""
    status: str = "active"
    created_at: str
    image_count: int = 0
    processed_count: int = 0


def get_project_structure(project_id: str) -> Path:
    """获取项目目录结构"""
    project_dir = settings.UPLOAD_DIR / project_id
    original_dir = project_dir / "original_images"
    weld_dir = project_dir / "weld_results"
    annotation_dir = project_dir / "annotation_results"

    original_dir.mkdir(parents=True, exist_ok=True)
    weld_dir.mkdir(parents=True, exist_ok=True)
    annotation_dir.mkdir(parents=True, exist_ok=True)

    return project_dir


def _build_project_response(project: Project, db: Session = None) -> dict:
    """组装项目响应数据"""
    project_dir = get_project_structure(project.id)
    original_dir = project_dir / "original_images"
    weld_dir = project_dir / "weld_results"

    image_count = len(list(original_dir.glob("*"))) if original_dir.exists() else 0
    processed_count = len(list(weld_dir.glob("*"))) if weld_dir.exists() else 0

    result = {
        "id": project.id,
        "name": project.name,
        "description": project.description,
        "created_by_name": project.creator.display_name if project.creator else "",
        "status": project.status,
        "created_at": project.created_at.isoformat() if project.created_at else "",
        "image_count": image_count,
        "processed_count": processed_count,
    }

    # 从数据库查询标注进度
    if db:
        img_total = db.query(func.count(Image.id)).filter(Image.project_id == project.id).scalar() or 0
        annotated = db.query(func.count(Image.id)).filter(
            Image.project_id == project.id,
            Image.status.in_(["annotated", "submitted", "approved"])
        ).scalar() or 0
        unassigned = db.query(func.count(Image.id)).filter(
            Image.project_id == project.id,
            Image.assigned_to.is_(None)
        ).scalar() or 0
        result["db_image_count"] = img_total
        result["annotated_count"] = annotated
        result["unassigned_count"] = unassigned

    return result


@router.post("/")
def create_project(
    project_data: ProjectCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """创建新项目"""
    try:
        from database import gen_id
        project_id = gen_id()

        project = Project(
            id=project_id,
            name=project_data.name,
            description=project_data.description,
            created_by=current_user.id,
        )

        # 创建文件夹
        get_project_structure(project_id)

        db.add(project)
        db.commit()
        db.refresh(project)

        return {
            "id": project.id,
            "name": project.name,
            "message": "项目创建成功",
        }
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/")
def list_projects(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """列出项目 — 管理员看全部，普通用户只看自己参与的项目"""
    if current_user.role == "admin":
        projects = db.query(Project).order_by(Project.created_at.desc()).all()
    else:
        # 标注员/审核员：只看自己被分配了图片的项目
        assigned_project_ids = (
            db.query(Image.project_id)
            .filter(Image.assigned_to.contains(current_user.id))
            .distinct()
            .all()
        )
        ids = [p[0] for p in assigned_project_ids]
        projects = db.query(Project).filter(Project.id.in_(ids)).order_by(Project.created_at.desc()).all() if ids else []

    project_list = [_build_project_response(p, db) for p in projects]
    return {"projects": project_list, "total": len(project_list)}


@router.get("/{project_id}")
def get_project(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """获取项目详情"""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")

    data = _build_project_response(project, db)
    project_dir = get_project_structure(project_id)
    data["folders"] = {
        "original": str(project_dir / "original_images"),
        "weld_results": str(project_dir / "weld_results"),
        "annotation_results": str(project_dir / "annotation_results"),
    }
    return data


@router.delete("/{project_id}")
def delete_project(
    project_id: str,
    body: DeleteRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """删除项目及其所有数据（需验证删除密码）"""
    import shutil

    # 验证删除密码
    delete_password = getattr(settings, 'DELETE_PASSWORD', None)
    if not delete_password or body.password != delete_password:
        raise HTTPException(status_code=403, detail="删除密码错误")

    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")

    project_name = project.name

    # 删除数据库记录（级联删除 images, annotations, reviews, tasks）
    db.delete(project)
    db.commit()

    # 删除文件
    project_dir = get_project_structure(project_id)
    if project_dir.exists():
        shutil.rmtree(project_dir)

    return {"message": f"项目 '{project_name}' 已删除"}

"""
任务分配路由 — 管理员分配图片给标注员
"""

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime
from pathlib import Path
from sqlalchemy.orm import Session
from sqlalchemy import func, case

from config import settings
from database import Image, Project, User
from dependencies import get_db
from auth import get_current_user, require_admin, User as AuthUser

router = APIRouter(prefix="/assignment", tags=["任务分配"])


class AssignRequest(BaseModel):
    project_id: str
    image_ids: List[str]
    assignee_id: str


class BatchAssignRequest(BaseModel):
    """批量分配：按数量或比例"""
    project_id: str
    assignee_id: str
    count: Optional[int] = None
    filter_status: Optional[str] = "pending"


class AutoAssignRequest(BaseModel):
    """一键平摊分配"""
    project_id: str
    annotator_ids: List[str]  # 选择的标注员 ID 列表


class AssignItem(BaseModel):
    annotator_id: str
    count: int


class CustomAssignRequest(BaseModel):
    """手动指定分配数量"""
    project_id: str
    assignments: List[AssignItem]


@router.post("/assign")
def assign_images(
    req: AssignRequest,
    current_user: AuthUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """分配指定图片给标注员（追加模式：已在列表中的不会重复添加）"""
    # 验证标注员存在
    assignee = db.query(User).filter(User.id == req.assignee_id).first()
    if not assignee:
        raise HTTPException(status_code=404, detail="标注员不存在")

    images = (
        db.query(Image)
        .filter(
            Image.project_id == req.project_id,
            Image.id.in_(req.image_ids),
        )
        .all()
    )

    assigned_count = 0
    for img in images:
        current = img.assigned_to or ""
        ids = [x.strip() for x in current.split(",") if x.strip()]
        if req.assignee_id not in ids:
            ids.append(req.assignee_id)
            img.assigned_to = ",".join(ids)
            img.updated_at = datetime.now()
            assigned_count += 1

    db.commit()

    return {
        "success": True,
        "message": f"已分配 {assigned_count} 张图片给 {assignee.display_name}",
        "assigned_count": assigned_count,
    }


@router.post("/batch-assign")
def batch_assign(
    req: BatchAssignRequest,
    current_user: AuthUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """批量分配：自动从未分配的图片中选 N 张分配给标注员"""
    assignee = db.query(User).filter(User.id == req.assignee_id).first()
    if not assignee:
        raise HTTPException(status_code=404, detail="标注员不存在")

    query = db.query(Image).filter(
        Image.project_id == req.project_id,
        Image.assigned_to.is_(None),
        Image.status == (req.filter_status or "pending"),
    )

    if req.count:
        images = query.limit(req.count).all()
    else:
        images = query.all()

    if not images:
        return {"success": False, "message": "没有可分配的图片", "assigned_count": 0}

    ids = [img.id for img in images]
    db.query(Image).filter(Image.id.in_(ids)).update(
        {"assigned_to": req.assignee_id, "updated_at": datetime.now()},
        synchronize_session=False,
    )
    db.commit()

    return {
        "success": True,
        "message": f"已分配 {len(ids)} 张图片给 {assignee.display_name}",
        "assigned_count": len(ids),
        "assigned_image_ids": ids,
    }


@router.post("/auto-assign")
def auto_assign(
    req: AutoAssignRequest,
    current_user: AuthUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """一键平摊：把未分配图片均匀分给选中的标注员"""
    if not req.annotator_ids:
        raise HTTPException(status_code=400, detail="请至少选择一个标注员")

    # 验证标注员都存在
    annotators = db.query(User).filter(User.id.in_(req.annotator_ids)).all()
    if len(annotators) != len(req.annotator_ids):
        raise HTTPException(status_code=404, detail="部分标注员不存在")

    # 先同步：把磁盘上有但数据库没有的图片补录到数据库
    project_dir = settings.UPLOAD_DIR / req.project_id
    original_dir = project_dir / "original_images"
    if original_dir.exists():
        for img_path in original_dir.glob("*"):
            if img_path.suffix.lower() not in settings.ALLOWED_EXTENSIONS:
                continue
            image_id = img_path.stem
            existing = db.query(Image).filter(Image.id == image_id).first()
            if not existing:
                try:
                    db.add(Image(
                        id=image_id,
                        project_id=req.project_id,
                        filename=img_path.name,
                        original_name=img_path.name,
                        file_size=img_path.stat().st_size,
                    ))
                    db.commit()
                except Exception as e:
                    db.rollback()
                    print(f"[auto_assign] 同步失败 {img_path.name}: {e}", flush=True)
            elif existing.project_id != req.project_id:
                # 跨项目文件名碰撞：生成唯一ID，不要抢占其他项目的图片记录
                import uuid as _uuid
                suffix = _uuid.uuid4().hex[:6]
                ext = img_path.suffix
                new_id = f"{image_id}_{suffix}"
                new_filename = f"{new_id}{ext}"
                # 重命名磁盘文件
                new_path = img_path.parent / new_filename
                img_path.rename(new_path)
                db.add(Image(
                    id=new_id,
                    project_id=req.project_id,
                    filename=new_filename,
                    original_name=img_path.name,
                    file_size=img_path.stat().st_size,
                ))
                db.commit()

    # 获取所有未分配图片
    total_in_db = db.query(Image).filter(Image.project_id == req.project_id).count()
    assigned_in_db = db.query(Image).filter(
        Image.project_id == req.project_id, Image.assigned_to.isnot(None)
    ).count()
    print(f"[custom_assign] project={req.project_id}, total={total_in_db}, assigned={assigned_in_db}, unassigned={total_in_db - assigned_in_db}", flush=True)

    unassigned = (
        db.query(Image)
        .filter(
            Image.project_id == req.project_id,
            Image.assigned_to.is_(None),
        )
        .order_by(Image.created_at)
        .all()
    )

    if not unassigned:
        return {
            "success": False,
            "message": f"没有可分配的图片（数据库共 {total_in_db} 张，已分配 {assigned_in_db} 张，未分配 {total_in_db - assigned_in_db} 张）",
            "total": 0,
            "result": [],
        }

    # 均匀分配：轮询分配给每个标注员
    total = len(unassigned)
    count_per = total // len(annotators)
    remainder = total % len(annotators)

    result = []
    img_idx = 0
    for i, annotator in enumerate(annotators):
        count = count_per + (1 if i < remainder else 0)
        assigned_ids = []
        for _ in range(count):
            if img_idx < total:
                img = unassigned[img_idx]
                img.assigned_to = annotator.id
                img.updated_at = datetime.now()
                assigned_ids.append(img.id)
                img_idx += 1

        result.append({
            "user_id": annotator.id,
            "display_name": annotator.display_name,
            "count": count,
            "image_ids": assigned_ids,
        })

    db.commit()

    return {
        "success": True,
        "message": f"已将 {total} 张图片均匀分配给 {len(annotators)} 位标注员",
        "total": total,
        "result": result,
    }


@router.post("/custom-assign")
def custom_assign(
    req: CustomAssignRequest,
    current_user: AuthUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """手动指定：管理员决定每个标注员分配多少张"""
    if not req.assignments:
        raise HTTPException(status_code=400, detail="请至少为一个标注员设置分配数量")

    # 过滤掉 count <= 0 的项
    valid_assignments = [a for a in req.assignments if a.count > 0]
    if not valid_assignments:
        raise HTTPException(status_code=400, detail="分配数量必须大于 0")

    total_requested = sum(a.count for a in valid_assignments)

    # 验证标注员都存在
    annotator_ids = [a.annotator_id for a in valid_assignments]
    annotators = db.query(User).filter(User.id.in_(annotator_ids)).all()
    annotator_map = {u.id: u for u in annotators}
    if len(annotators) != len(set(annotator_ids)):
        missing = set(annotator_ids) - set(annotator_map.keys())
        raise HTTPException(status_code=404, detail=f"标注员不存在: {missing}")

    # 同步：把磁盘上有但数据库没有的图片补录
    project_dir = settings.UPLOAD_DIR / req.project_id
    original_dir = project_dir / "original_images"
    sync_new = 0
    sync_skip = 0
    if original_dir.exists():
        for img_path in original_dir.glob("*"):
            if img_path.suffix.lower() not in settings.ALLOWED_EXTENSIONS:
                continue
            image_id = img_path.stem
            existing = db.query(Image).filter(Image.id == image_id).first()
            if not existing:
                try:
                    db.add(Image(
                        id=image_id,
                        project_id=req.project_id,
                        filename=img_path.name,
                        original_name=img_path.name,
                        file_size=img_path.stat().st_size,
                    ))
                    db.commit()
                    sync_new += 1
                except Exception as e:
                    db.rollback()
                    print(f"[custom_assign] 同步失败 {image_id}: {e}", flush=True)
            elif existing.project_id != req.project_id:
                # 跨项目文件名碰撞：生成唯一ID，不要抢占其他项目的图片记录
                import uuid as _uuid
                suffix = _uuid.uuid4().hex[:6]
                ext = img_path.suffix
                new_id = f"{image_id}_{suffix}"
                new_filename = f"{new_id}{ext}"
                # 重命名磁盘文件
                new_path = img_path.parent / new_filename
                img_path.rename(new_path)
                try:
                    db.add(Image(
                        id=new_id,
                        project_id=req.project_id,
                        filename=new_filename,
                        original_name=img_path.name,
                        file_size=img_path.stat().st_size,
                    ))
                    db.commit()
                    sync_new += 1
                except Exception as e:
                    db.rollback()
                    print(f"[custom_assign] 同步失败 {new_id}: {e}", flush=True)
            else:
                sync_skip += 1
    print(f"[custom_assign] 同步完成: dir_exists={original_dir.exists()}, new={sync_new}, skip={sync_skip}", flush=True)

    # 获取所有未分配图片
    total_in_db = db.query(Image).filter(Image.project_id == req.project_id).count()
    assigned_in_db = db.query(Image).filter(
        Image.project_id == req.project_id, Image.assigned_to.isnot(None)
    ).count()
    print(f"[custom_assign] project={req.project_id}, total={total_in_db}, assigned={assigned_in_db}, unassigned={total_in_db - assigned_in_db}", flush=True)

    unassigned = (
        db.query(Image)
        .filter(
            Image.project_id == req.project_id,
            Image.assigned_to.is_(None),
        )
        .order_by(Image.created_at)
        .all()
    )

    if not unassigned:
        return {
            "success": False,
            "message": f"没有可分配的图片（数据库共 {total_in_db} 张，已分配 {assigned_in_db} 张，未分配 {total_in_db - assigned_in_db} 张）",
            "total": 0,
            "result": [],
        }

    available = len(unassigned)
    if total_requested > available:
        raise HTTPException(
            status_code=400,
            detail=f"分配总数 ({total_requested}) 超过可分配图片数 ({available})",
        )

    # 按指定数量分配
    result = []
    img_idx = 0
    for assign_item in valid_assignments:
        annotator = annotator_map.get(assign_item.annotator_id)
        count = min(assign_item.count, available - img_idx)
        assigned_ids = []
        for _ in range(count):
            img = unassigned[img_idx]
            img.assigned_to = annotator.id
            img.updated_at = datetime.now()
            assigned_ids.append(img.id)
            img_idx += 1

        result.append({
            "user_id": annotator.id,
            "display_name": annotator.display_name,
            "count": count,
            "image_ids": assigned_ids,
        })

    db.commit()

    return {
        "success": True,
        "message": f"已按指定数量分配 {img_idx} 张图片",
        "total": img_idx,
        "result": result,
    }


@router.post("/unassign")
def unassign_images(
    req: AssignRequest,
    current_user: AuthUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """取消分配：从图片的分配列表中移除指定用户"""
    images = (
        db.query(Image)
        .filter(
            Image.project_id == req.project_id,
            Image.id.in_(req.image_ids),
        )
        .all()
    )

    unassigned_count = 0
    for img in images:
        ids = [x.strip() for x in (img.assigned_to or "").split(",") if x.strip()]
        if req.assignee_id in ids:
            ids.remove(req.assignee_id)
            img.assigned_to = ",".join(ids) if ids else None
            img.updated_at = datetime.now()
            unassigned_count += 1

    db.commit()

    return {"success": True, "message": f"已取消 {unassigned_count} 张图片的分配", "unassigned_count": unassigned_count}


@router.get("/my-tasks")
def get_my_tasks(
    project_id: Optional[str] = None,
    status_filter: Optional[str] = None,
    current_user: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """标注员查看自己的任务"""
    query = db.query(Image).filter(Image.assigned_to.contains(current_user.id))

    if project_id:
        query = query.filter(Image.project_id == project_id)
    if status_filter:
        query = query.filter(Image.status == status_filter)

    images = query.order_by(Image.created_at.desc()).all()

    result = []
    for img in images:
        result.append({
            "id": img.id,
            "project_id": img.project_id,
            "filename": img.filename,
            "original_name": img.original_name,
            "status": img.status,
            "created_at": img.created_at.isoformat() if img.created_at else "",
        })

    return {"tasks": result, "total": len(result)}


@router.get("/stats/{project_id}")
def get_assignment_stats(
    project_id: str,
    current_user: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """查看项目的分配统计"""
    total = db.query(Image).filter(Image.project_id == project_id).count()
    assigned = db.query(Image).filter(
        Image.project_id == project_id,
        Image.assigned_to.isnot(None),
    ).count()
    unassigned = total - assigned

    # 每个标注员的统计（assigned_to 是逗号分隔，需展开）
    images = db.query(Image).filter(
        Image.project_id == project_id, Image.assigned_to.isnot(None)
    ).all()

    annotator_counts = {}
    annotator_completed = {}
    for img in images:
        for uid in img.assigned_to.split(","):
            uid = uid.strip()
            if not uid:
                continue
            annotator_counts[uid] = annotator_counts.get(uid, 0) + 1
            if img.status in ("annotated", "submitted", "approved"):
                annotator_completed[uid] = annotator_completed.get(uid, 0) + 1

    annotator_stats = []
    for uid, t in annotator_counts.items():
        user = db.query(User).filter(User.id == uid).first()
        annotator_stats.append({
            "user_id": uid,
            "username": user.username if user else "未知",
            "display_name": user.display_name if user else "未知",
            "assigned": t,
            "completed": annotator_completed.get(uid, 0),
        })

    return {
        "project_id": project_id,
        "total": total,
        "assigned": assigned,
        "unassigned": unassigned,
        "annotators": annotator_stats,
    }

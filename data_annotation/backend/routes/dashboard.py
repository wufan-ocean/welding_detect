"""
数据看板路由 — 管理员全局视图
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func

from database import Project, Image, User, Annotation
from dependencies import get_db
from auth import get_current_user, require_admin, User as AuthUser

router = APIRouter(prefix="/dashboard", tags=["数据看板"])


# 缺陷类型中文映射
DEFECT_CN = {
    "crack": "裂纹",
    "porosity": "气孔",
    "spatters": "飞溅",
    "weld_line": "焊缝",
    "overlap": "焊瘤",
    "undercut": "咬边",
    "incomplete_fusion": "未熔合",
    "slag_inclusion": "夹渣",
    "incomplete_penetration": "未焊透",
    "forming_defect": "成形缺陷",
    "burn_through": "烧穿",
    "sag": "下塌",
    "misalignment": "错边",
    "missing_weld": "漏焊",
    "dimensional_error": "尺寸误差",
    "arc_strike": "弧伤",
    "base_metal_tear": "母材撕裂",
    "grinding_mark": "打磨痕迹",
    "excessive_grinding": "打磨过度",
}


def _build_defect_stats(db: Session, project_id: str = None) -> dict:
    """构建缺陷统计

    project_id 为 None 时统计全部项目，否则只统计指定项目
    返回 {"total_defects": int, "defect_types": [{type, type_cn, count, percentage}, ...]}
    """
    query = (
        db.query(Annotation.defect_type, func.count(Annotation.id))
        .join(Image, Image.id == Annotation.image_id)
    )
    if project_id is not None:
        query = query.filter(Image.project_id == project_id)
    rows = query.group_by(Annotation.defect_type).all()

    total = sum(cnt for _, cnt in rows)
    defect_types = []
    for dtype, cnt in rows:
        defect_types.append({
            "defect_type": dtype,
            "defect_type_cn": DEFECT_CN.get(dtype, dtype),
            "count": cnt,
            "percentage": round(cnt / total * 100, 1) if total else 0,
        })
    defect_types.sort(key=lambda x: x["count"], reverse=True)
    return {
        "total_defects": total,
        "defect_types": defect_types,
    }


@router.get("/")
def get_dashboard(
    current_user: AuthUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """获取全局数据看板（含缺陷统计）"""
    projects = db.query(Project).filter(Project.status == "active").order_by(Project.created_at.desc()).all()

    total_images = 0
    total_annotated = 0
    total_submitted = 0
    total_approved = 0
    project_list = []

    for project in projects:
        images = db.query(Image).filter(Image.project_id == project.id)

        img_total = images.count()
        annotated = images.filter(
            Image.status.in_(["annotated", "submitted", "approved"])
        ).count()
        submitted = images.filter(Image.status == "submitted").count()
        approved = images.filter(Image.status == "approved").count()

        total_images += img_total
        total_annotated += annotated
        total_submitted += submitted
        total_approved += approved

        # 每个标注员的进度（assigned_to 是逗号分隔，需展开统计）
        assigned_images = images.filter(Image.assigned_to.isnot(None)).all()
        annotator_counts = {}
        annotator_completed = {}
        annotator_submitted = {}
        for img in assigned_images:
            for uid in img.assigned_to.split(","):
                uid = uid.strip()
                if not uid:
                    continue
                annotator_counts[uid] = annotator_counts.get(uid, 0) + 1
                if img.status in ("annotated", "submitted", "approved"):
                    annotator_completed[uid] = annotator_completed.get(uid, 0) + 1
                if img.status in ("submitted", "approved"):
                    annotator_submitted[uid] = annotator_submitted.get(uid, 0) + 1

        annotator_detail = []
        for uid, t in annotator_counts.items():
            user = db.query(User).filter(User.id == uid).first()
            if user:
                annotator_detail.append({
                    "user_id": uid,
                    "display_name": user.display_name,
                    "username": user.username,
                    "assigned": t,
                    "completed": annotator_completed.get(uid, 0),
                    "submitted": annotator_submitted.get(uid, 0),
                })

        unassigned = images.filter(Image.assigned_to.is_(None)).count()

        # ========== 该项目的缺陷统计 ==========
        defect_stat = _build_defect_stats(db, project.id)

        project_list.append({
            "project_id": project.id,
            "name": project.name,
            "image_total": img_total,
            "annotated": annotated,
            "submitted": submitted,
            "approved": approved,
            "unassigned": unassigned,
            "annotators": annotator_detail,
            "defect_stats": defect_stat,
            "created_at": project.created_at.isoformat() if project.created_at else "",
        })

    # ========== 全局缺陷统计（汇总所有项目） ==========
    global_defect_stats = _build_defect_stats(db, None)

    return {
        "summary": {
            "projects": len(projects),
            "total_images": total_images,
            "total_annotated": total_annotated,
            "total_submitted": total_submitted,
            "total_approved": total_approved,
            "completion_rate": round(total_annotated / total_images * 100, 1) if total_images else 0,
        },
        "global_defect_stats": global_defect_stats,
        "projects": project_list,
    }

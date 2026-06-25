"""
标注管理路由
"""

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime
from pathlib import Path
import json
import random
from sqlalchemy.orm import Session
from sqlalchemy import func

from config import settings
from database import Annotation, Image, Project
from dependencies import get_db
from auth import get_current_user, require_admin, require_reviewer, User

router = APIRouter(prefix="/annotation", tags=["标注管理"])


class Point(BaseModel):
    x: float
    y: float


class AnnotationItem(BaseModel):
    id: Optional[str] = None
    x: Optional[float] = None
    y: Optional[float] = None
    width: Optional[float] = None
    height: Optional[float] = None
    points: Optional[List[Point]] = None
    defect_type: str
    description: Optional[str] = ""


class AnnotationSave(BaseModel):
    project_id: str
    image_id: str
    annotations: List[AnnotationItem]
    keep_status: bool = False  # 审核模式保存时不改变图片状态


DEFECT_CLASS_MAP = {
    "crack": 0,
    "porosity": 1,
    "spatters": 2,
    "weld_line": 3,
    "overlap": 4,
    "undercut": 5,
    "incomplete_fusion": 6,
    "slag_inclusion": 7,
    "incomplete_penetration": 8,
    "forming_defect": 9,
    "burn_through": 10,
    "sag": 11,
    "misalignment": 12,
    "missing_weld": 13,
    "dimensional_error": 14,
    "arc_strike": 15,
    "base_metal_tear": 16,
    "grinding_mark": 17,
    "excessive_grinding": 18,
}

DEFECT_NAMES = list(DEFECT_CLASS_MAP.keys())


@router.post("/save")
def save_annotations(
    data: AnnotationSave,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """保存标注结果 — 同时写入 JSON 文件和数据库"""
    try:
        project_dir = settings.UPLOAD_DIR / data.project_id
        annotation_dir = project_dir / "annotation_results"
        annotation_dir.mkdir(parents=True, exist_ok=True)

        # 1. 写入 JSON 文件（按用户隔离：每个标注员独立文件）
        annotation_file = annotation_dir / f"{data.image_id}_{current_user.id}.json"
        result = {
            "project_id": data.project_id,
            "image_id": data.image_id,
            "annotator_id": current_user.id,
            "annotator_name": current_user.display_name,
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat(),
            "annotations": [a.model_dump() for a in data.annotations],
        }

        with open(annotation_file, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)

        # 2. 更新数据库：只删除当前用户的旧标注，保留其他人的
        db.query(Image).filter(Image.id == data.image_id).with_for_update().first()
        db.query(Annotation).filter(
            Annotation.image_id == data.image_id,
            Annotation.created_by == current_user.id
        ).delete()

        new_annotations = []
        for ann in data.annotations:
            annotation_type = "polygon"
            points_data = None

            if ann.points:
                annotation_type = "polygon"
                points_data = [{"x": p.x, "y": p.y} for p in ann.points]
            elif ann.width is not None and ann.height is not None:
                annotation_type = "bbox"
                points_data = {"x": ann.x, "y": ann.y, "width": ann.width, "height": ann.height}
            else:
                continue

            new_annotations.append(
                Annotation(
                    image_id=data.image_id,
                    defect_type=ann.defect_type,
                    annotation_type=annotation_type,
                    points=points_data,
                    description=ann.description or "",
                    created_by=current_user.id,
                )
            )

        if new_annotations:
            db.add_all(new_annotations)

        # 3. 更新图片状态
        img = db.query(Image).filter(Image.id == data.image_id).first()
        if img and not data.keep_status:
            img.status = "annotated"
            img.updated_at = datetime.now()

        db.commit()

        return {
            "success": True,
            "message": "标注已保存",
            "count": len(data.annotations),
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/submit")
def submit_annotations(
    project_id: str,
    image_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """提交标注供审核"""
    img = db.query(Image).filter(
        Image.id == image_id,
        Image.project_id == project_id,
    ).first()

    if not img:
        raise HTTPException(status_code=404, detail="图片不存在")

    assigned_ids = (img.assigned_to or "").split(",")
    if current_user.id not in assigned_ids and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="只能提交自己负责的图片")

    img.status = "submitted"
    img.updated_at = datetime.now()
    db.commit()

    return {"success": True, "message": "已提交审核"}


class ReviewRequest(BaseModel):
    project_id: str
    image_id: str
    approve: bool = True
    comment: str = ""
    annotations: Optional[List[AnnotationItem]] = None  # 审核员修改后的标注


@router.post("/review")
def review_annotation(
    data: ReviewRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """审核标注（审核员操作）— 可同时保存修改后的标注"""
    if current_user.role not in ("admin", "reviewer"):
        raise HTTPException(status_code=403, detail="需要审核员权限")

    img = db.query(Image).filter(
        Image.id == data.image_id,
        Image.project_id == data.project_id,
    ).first()

    if not img:
        raise HTTPException(status_code=404, detail="图片不存在")

    # 如果审核员修改了标注，先保存标注
    if data.annotations is not None:
        project_dir = settings.UPLOAD_DIR / data.project_id
        annotation_dir = project_dir / "annotation_results"
        annotation_dir.mkdir(parents=True, exist_ok=True)

        annotation_file = annotation_dir / f"{data.image_id}_{current_user.id}.json"
        result = {
            "project_id": data.project_id,
            "image_id": data.image_id,
            "annotator_id": current_user.id,
            "annotator_name": current_user.display_name,
            "reviewer_save": True,
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat(),
            "annotations": [a.model_dump() for a in data.annotations],
        }
        with open(annotation_file, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)

        db.query(Image).filter(Image.id == data.image_id).with_for_update().first()
        db.query(Annotation).filter(
            Annotation.image_id == data.image_id,
            Annotation.created_by == current_user.id
        ).delete()

        new_annotations = []
        for ann in data.annotations:
            annotation_type = "polygon"
            points_data = None

            if ann.points:
                annotation_type = "polygon"
                points_data = [{"x": p.x, "y": p.y} for p in ann.points]
            elif ann.width is not None and ann.height is not None:
                annotation_type = "bbox"
                points_data = {"x": ann.x, "y": ann.y, "width": ann.width, "height": ann.height}
            else:
                continue

            new_annotations.append(
                Annotation(
                    image_id=data.image_id,
                    defect_type=ann.defect_type,
                    annotation_type=annotation_type,
                    points=points_data,
                    description=ann.description or "",
                    created_by=current_user.id,
                )
            )

        if new_annotations:
            db.add_all(new_annotations)

    # 创建审核记录
    from database import Review
    review = Review(
        image_id=data.image_id,
        reviewer_id=current_user.id,
        status="approved" if data.approve else "rejected",
        comment=data.comment,
    )
    db.add(review)

    img.status = "approved" if data.approve else "rejected"
    img.updated_at = datetime.now()
    db.commit()

    return {
        "success": True,
        "message": "审核已通过" if data.approve else "已驳回",
    }


async def get_annotations(
    project_id: str,
    image_id: str,
    user_id: str = None,
    db: Session = Depends(get_db),
):
    """获取单张图片的标注 — 优先 JSON 文件，不存在时回退数据库
    如果指定 user_id，只加载该用户的标注；否则合并所有用户的标注"""
    try:
        project_dir = settings.UPLOAD_DIR / project_id
        annotation_dir = project_dir / "annotation_results"

        # 合并所有匹配的标注文件
        pattern = f"{image_id}_{user_id}.json" if user_id else f"{image_id}_*.json"
        all_annotations = []
        annotator_id = user_id or ""
        created_at = ""
        updated_at = ""

        for ann_file in annotation_dir.glob(pattern):
            if ann_file.exists():
                with open(ann_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                annotator_id = data.get("annotator_id", annotator_id)
                created_at = data.get("created_at", created_at)
                updated_at = data.get("updated_at", updated_at)
                all_annotations.extend(data.get("annotations", []))

        if all_annotations:
            return {
                "project_id": project_id,
                "image_id": image_id,
                "annotator_id": annotator_id,
                "created_at": created_at,
                "updated_at": updated_at,
                "annotations": all_annotations,
            }

        # JSON 不存在，回退到数据库
        query = db.query(Annotation).filter(Annotation.image_id == image_id)
        if user_id:
            query = query.filter(Annotation.created_by == user_id)
        db_annotations = query.order_by(Annotation.created_at).all()

        if db_annotations:
            result = {
                "project_id": project_id,
                "image_id": image_id,
                "annotator_id": db_annotations[0].created_by if db_annotations else "",
                "created_at": db_annotations[0].created_at.isoformat() if db_annotations else "",
                "updated_at": db_annotations[0].updated_at.isoformat() if db_annotations else "",
                "annotations": [
                    {
                        "id": ann.id,
                        "defect_type": ann.defect_type,
                        "description": ann.description,
                        "annotation_type": ann.annotation_type,
                        "points": ann.points,
                        **({"x": ann.points.get("x"), "y": ann.points.get("y"),
                            "width": ann.points.get("width"), "height": ann.points.get("height")}
                           if isinstance(ann.points, dict) and "x" in ann.points else
                           {}),
                        "points_list": ann.points if isinstance(ann.points, list) else None,
                    }
                    for ann in db_annotations
                ],
            }
            return result

        return {"annotations": [], "count": 0}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/review-list/{project_id}")
def review_list(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """获取待审核的图片列表（审核员使用）"""
    if current_user.role not in ("admin", "reviewer"):
        raise HTTPException(status_code=403, detail="需要审核员权限")

    images = (
        db.query(Image)
        .filter(
            Image.project_id == project_id,
            Image.status == "submitted",
        )
        .order_by(Image.updated_at.desc())
        .all()
    )

    # 预加载标注员名称（assigned_to 现在是逗号分隔的多个ID）
    assignee_ids = set()
    for img in images:
        if img.assigned_to:
            for uid in img.assigned_to.split(","):
                uid = uid.strip()
                if uid:
                    assignee_ids.add(uid)
    assignee_map = {}
    if assignee_ids:
        users = db.query(User).filter(User.id.in_(assignee_ids)).all()
        assignee_map = {u.id: u.display_name or u.username for u in users}

    result = []
    project_dir = settings.UPLOAD_DIR / project_id
    annotation_dir = project_dir / "annotation_results"

    for img in images:
        ann_count = 0
        # 新格式: {image_id}_{user_id}.json，统计所有用户的标注文件
        for ann_file in annotation_dir.glob(f"{img.id}_*.json"):
            try:
                with open(ann_file, "r", encoding="utf-8") as f:
                    ann_data = json.load(f)
                ann_count += len(ann_data.get("annotations", []))
            except Exception as e:
                print(f"[annotation list] 读取标注文件失败 {ann_file.name}: {e}", flush=True)

        # 多人分配时显示所有标注员名称
        assigned_names = []
        if img.assigned_to:
            for uid in img.assigned_to.split(","):
                name = assignee_map.get(uid.strip(), "")
                if name:
                    assigned_names.append(name)
        
        result.append({
            "id": img.id,
            "filename": img.filename,
            "original_name": img.original_name,
            "status": img.status,
            "assigned_to": img.assigned_to,
            "assignee_name": ", ".join(assigned_names),
            "annotation_count": ann_count,
            "original": f"/uploads/{project_id}/original_images/{img.filename}",
            "updated_at": img.updated_at.isoformat() if img.updated_at else "",
        })

    return {"images": result, "total": len(result), "project_id": project_id}


@router.get("/export/{project_id}")
def export_yolo(
    project_id: str,
    split: str = "train",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """导出标注为 YOLO 训练格式"""
    try:
        project_dir = settings.UPLOAD_DIR / project_id
        annotation_dir = project_dir / "annotation_results"

        split_dir = "valid" if split == "val" else split
        images_dir = settings.YOLO_DATASET_DIR / split_dir / "images"
        labels_dir = settings.YOLO_DATASET_DIR / split_dir / "labels"
        images_dir.mkdir(parents=True, exist_ok=True)
        labels_dir.mkdir(parents=True, exist_ok=True)

        if not annotation_dir.exists():
            return {"exported": 0, "export_dir": str(settings.YOLO_DATASET_DIR / split_dir)}

        # 构建 image_id → 磁盘文件名的映射（图片以原始文件名存储，不是 UUID）
        images = db.query(Image).filter(Image.project_id == project_id).all()
        id_to_filename = {img.id: img.filename for img in images}

        # 按 image_id 分组，每张图只取一份标注（优先审核员修改后的，再按时间最新）
        # 关键修复：避免标注员 + 审核员两份标注重复导出
        image_annotations = {}  # image_id -> (mtime, anns)
        processed_files = set()
        for f in annotation_dir.glob("*_*.json"):
            stem = f.stem  # e.g. "img123_user456"
            processed_files.add(f.name)
            # 从文件名中提取 image_id（去掉 _userid 后缀）
            # 文件名格式: {image_id}_{user_id}.json
            parts = stem.rsplit("_", 1)
            if len(parts) == 2:
                image_id = parts[0]
                with open(f, "r", encoding="utf-8") as file:
                    data = json.load(file)
                anns = data.get("annotations", [])
                # 优先用审核员（reviewer_save=True）的，再按 updated_at 时间
                is_reviewer = bool(data.get("reviewer_save", False))
                mtime_str = data.get("updated_at") or data.get("created_at") or ""
                mtime = (1 if is_reviewer else 0, mtime_str)
                # 同一 image_id 多份标注：取优先级最高的（reviewer 优先，再按时间）
                if image_id not in image_annotations:
                    image_annotations[image_id] = (mtime, anns)
                else:
                    cur_mtime, _ = image_annotations[image_id]
                    if mtime > cur_mtime:
                        image_annotations[image_id] = (mtime, anns)

        # 兼容旧格式 {image_id}.json（没有用户后缀）
        for f in annotation_dir.glob("[!_]*.json"):
            if f.name in processed_files:
                continue
            stem = f.stem
            if "_" not in stem or stem in image_annotations:
                continue
            # 旧格式文件，image_id = stem
            image_id = stem
            with open(f, "r", encoding="utf-8") as file:
                data = json.load(file)
            anns = data.get("annotations", [])
            mtime_str = data.get("updated_at") or data.get("created_at") or ""
            image_annotations[image_id] = ((0, mtime_str), anns)

        # 展开为 image_id -> anns（丢弃 mtime）
        image_annotations = {iid: anns for iid, (_, anns) in image_annotations.items()}

        exported_count = 0
        skipped_count = 0
        for image_id, annotations in image_annotations.items():
            if not annotations:
                continue

            label_lines = []
            for ann in annotations:
                # 关键修复2: 未知 defect_type 直接跳过，不再错误归类
                defect_type = ann.get("defect_type")
                if not defect_type or defect_type not in DEFECT_CLASS_MAP:
                    continue
                cls_id = DEFECT_CLASS_MAP[defect_type]

                if "points" in ann and ann["points"]:
                    points = ann["points"]
                    coords = []
                    for pt in points:
                        # 关键修复3: 坐标边界限制，防止越界
                        nx = max(0.0, min(1.0, pt["x"] / 100))
                        ny = max(0.0, min(1.0, pt["y"] / 100))
                        coords.append(f"{nx:.6f}")
                        coords.append(f"{ny:.6f}")
                    label_lines.append(f"{cls_id} {' '.join(coords)}")

            if label_lines:
                actual_filename = id_to_filename.get(image_id)
                label_stem = Path(actual_filename).stem if actual_filename else image_id
                label_file = labels_dir / f"{label_stem}.txt"

                # 检查标签文件是否需要更新
                new_label_content = "\n".join(label_lines)
                need_write_label = True
                if label_file.exists():
                    with open(label_file, "r", encoding="utf-8") as f:
                        existing_content = f.read()
                    if existing_content == new_label_content:
                        need_write_label = False  # 内容相同，跳过

                if need_write_label:
                    with open(label_file, "w", encoding="utf-8") as file:
                        file.write(new_label_content)

                if actual_filename:
                    original_image = project_dir / "original_images" / actual_filename
                else:
                    original_image = project_dir / "original_images" / f"{image_id}.jpg"
                if not original_image.exists():
                    for ext in [".png", ".bmp", ".jpeg"]:
                        alt = project_dir / "original_images" / f"{image_id}{ext}"
                        if alt.exists():
                            original_image = alt
                            break

                if original_image.exists():
                    import shutil
                    dest_image = images_dir / original_image.name
                    # 增量导出：只复制不存在的或文件大小不同的图片
                    need_copy = True
                    if dest_image.exists():
                        src_size = original_image.stat().st_size
                        dst_size = dest_image.stat().st_size
                        if src_size == dst_size:
                            need_copy = False  # 大小相同，认为文件未变，跳过
                            skipped_count += 1

                    if need_copy:
                        shutil.copy(original_image, dest_image)
                        exported_count += 1
                    else:
                        skipped_count += 1

        # 更新 data.yaml
        class_names = DEFECT_NAMES
        data_yaml = settings.YOLO_DATASET_DIR / "data.yaml"
        yaml_path = str(settings.YOLO_DATASET_DIR).replace("\\", "/")
        with open(data_yaml, "w", encoding="utf-8") as f:
            f.write(f"path: {yaml_path}\n")
            f.write(f"train: train/images\n")
            f.write(f"val: valid/images\n")
            f.write(f"test: test/images\n\n")
            f.write(f"nc: {len(DEFECT_CLASS_MAP)}\n")
            f.write(f"names: {class_names}\n")

        return {
            "exported": exported_count,
            "skipped": skipped_count,
            "total": exported_count + skipped_count,
            "export_dir": str(settings.YOLO_DATASET_DIR / split_dir),
            "split": split,
            "classes": DEFECT_CLASS_MAP,
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/export-all/{project_id}")
def export_yolo_all(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """导出全部标注到 YOLO 训练集，自动按 7:2:1 划分 train/val/test"""
    try:
        project_dir = settings.UPLOAD_DIR / project_id
        annotation_dir = project_dir / "annotation_results"

        split_map = {"train": "train", "val": "valid", "test": "test"}
        yolo_root = settings.YOLO_DATASET_DIR
        for split_name, dir_name in split_map.items():
            (yolo_root / dir_name / "images").mkdir(parents=True, exist_ok=True)
            (yolo_root / dir_name / "labels").mkdir(parents=True, exist_ok=True)

        if not annotation_dir.exists():
            return {"exported": 0, "export_dir": str(yolo_root)}

        # 按 image_id 分组，合并多个用户的标注
        image_annotations = {}
        processed_files = set()
        for f in annotation_dir.glob("*_*.json"):
            stem = f.stem
            processed_files.add(f.name)
            parts = stem.rsplit("_", 1)
            if len(parts) == 2:
                image_id = parts[0]
                with open(f, "r", encoding="utf-8") as file:
                    data = json.load(file)
                anns = data.get("annotations", [])
                if image_id not in image_annotations:
                    image_annotations[image_id] = []
                image_annotations[image_id].extend(anns)

        # 兼容旧格式
        for f in annotation_dir.glob("[!_]*.json"):
            if f.name in processed_files:
                continue
            stem = f.stem
            if "_" not in stem or stem in image_annotations:
                continue
            image_id = stem
            with open(f, "r", encoding="utf-8") as file:
                data = json.load(file)
            anns = data.get("annotations", [])
            if image_id not in image_annotations:
                image_annotations[image_id] = []
            image_annotations[image_id].extend(anns)

        # 对 image 级别的条目做 shuffle 和 split（先排序保证可重复）
        all_entries = sorted(image_annotations.items(), key=lambda x: x[0])
        random.seed(42)
        random.shuffle(all_entries)

        total = len(all_entries)
        train_end = int(total * 0.7)
        val_end = train_end + int(total * 0.2)

        split_ranges = {
            "train": (0, train_end),
            "val": (train_end, val_end),
            "test": (val_end, total),
        }

        export_counts = {"train": 0, "val": 0, "test": 0}
        skipped_counts = {"train": 0, "val": 0, "test": 0}

        images = db.query(Image).filter(Image.project_id == project_id).all()
        id_to_filename = {img.id: img.filename for img in images}

        for split_name, (start, end) in split_ranges.items():
            split_dir = split_map[split_name]
            for image_id, annotations in all_entries[start:end]:
                if not annotations:
                    continue

                label_lines = []
                for ann in annotations:
                    defect_type = ann.get("defect_type")
                    if not defect_type or defect_type not in DEFECT_CLASS_MAP:
                        continue
                    cls_id = DEFECT_CLASS_MAP[defect_type]
                    if "points" in ann and ann["points"]:
                        coords = []
                        for pt in ann["points"]:
                            nx = max(0.0, min(1.0, pt["x"] / 100))
                            ny = max(0.0, min(1.0, pt["y"] / 100))
                            coords.append(f"{nx:.6f}")
                            coords.append(f"{ny:.6f}")
                        label_lines.append(f"{cls_id} {' '.join(coords)}")

                if label_lines:
                    labels_dir = yolo_root / split_dir / "labels"
                    actual_filename = id_to_filename.get(image_id)
                    label_stem = Path(actual_filename).stem if actual_filename else image_id
                    label_file = labels_dir / f"{label_stem}.txt"

                    # 增量导出：检查标签文件是否需要更新
                    new_label_content = "\n".join(label_lines)
                    need_write_label = True
                    if label_file.exists():
                        with open(label_file, "r", encoding="utf-8") as f:
                            existing_content = f.read()
                        if existing_content == new_label_content:
                            need_write_label = False

                    if need_write_label:
                        with open(label_file, "w", encoding="utf-8") as file:
                            file.write(new_label_content)

                    if actual_filename:
                        original_image = project_dir / "original_images" / actual_filename
                    else:
                        original_image = project_dir / "original_images" / f"{image_id}.jpg"
                    if not original_image.exists():
                        for ext in [".png", ".bmp", ".jpeg"]:
                            alt = project_dir / "original_images" / f"{image_id}{ext}"
                            if alt.exists():
                                original_image = alt
                                break

                    if original_image.exists():
                        import shutil
                        dest_image = yolo_root / split_dir / "images" / original_image.name
                        # 增量导出：只复制不存在的或文件大小不同的图片
                        need_copy = True
                        if dest_image.exists():
                            src_size = original_image.stat().st_size
                            dst_size = dest_image.stat().st_size
                            if src_size == dst_size:
                                need_copy = False
                                skipped_counts[split_name] += 1

                        if need_copy:
                            shutil.copy(original_image, dest_image)
                            export_counts[split_name] += 1
                        else:
                            skipped_counts[split_name] += 1

        class_names = DEFECT_NAMES
        data_yaml = yolo_root / "data.yaml"
        yaml_path = str(yolo_root).replace("\\", "/")
        with open(data_yaml, "w", encoding="utf-8") as f:
            f.write(f"path: {yaml_path}\n")
            f.write(f"train: train/images\n")
            f.write(f"val: valid/images\n")
            f.write(f"test: test/images\n\n")
            f.write(f"nc: {len(DEFECT_CLASS_MAP)}\n")
            f.write(f"names: {class_names}\n")

        return {
            "exported": sum(export_counts.values()),
            "skipped": sum(skipped_counts.values()),
            "total": sum(export_counts.values()) + sum(skipped_counts.values()),
            "details": {
                "train": {"exported": export_counts["train"], "skipped": skipped_counts["train"]},
                "val": {"exported": export_counts["val"], "skipped": skipped_counts["val"]},
                "test": {"exported": export_counts["test"], "skipped": skipped_counts["test"]},
            },
            "export_dir": str(yolo_root),
            "train": export_counts["train"],
            "val": export_counts["val"],
            "test": export_counts["test"],
            "classes": DEFECT_CLASS_MAP,
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{project_id}/{image_id}")
def get_annotation_by_image(
    project_id: str,
    image_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """获取单张图片的标注 — 当前用户加载自己或管理员的标注"""
    try:
        project_dir = settings.UPLOAD_DIR / project_id
        # 优先加载当前用户的标注文件
        annotation_file = project_dir / "annotation_results" / f"{image_id}_{current_user.id}.json"

        if annotation_file.exists():
            with open(annotation_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data

        # 管理员回退到数据库（能看到所有人的标注）
        if current_user.role == "admin":
            db_annotations = (
                db.query(Annotation)
                .filter(Annotation.image_id == image_id)
                .order_by(Annotation.created_at)
                .all()
            )
        else:
            db_annotations = (
                db.query(Annotation)
                .filter(Annotation.image_id == image_id, Annotation.created_by == current_user.id)
                .order_by(Annotation.created_at)
                .all()
            )

        if db_annotations:
            result = {
                "project_id": project_id,
                "image_id": image_id,
                "annotator_id": db_annotations[0].created_by if db_annotations else "",
                "created_at": db_annotations[0].created_at.isoformat() if db_annotations else "",
                "updated_at": db_annotations[0].updated_at.isoformat() if db_annotations else "",
                "annotations": [
                    {
                        "id": ann.id,
                        "defect_type": ann.defect_type,
                        "description": ann.description,
                        "annotation_type": ann.annotation_type,
                        "points": ann.points,
                        **({"x": ann.points.get("x"), "y": ann.points.get("y"),
                            "width": ann.points.get("width"), "height": ann.points.get("height")}
                           if isinstance(ann.points, dict) and "x" in ann.points else
                           {}),
                        "points_list": ann.points if isinstance(ann.points, list) else None,
                    }
                    for ann in db_annotations
                ],
            }
            return result

        return {"annotations": [], "count": 0}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/defect-stats/{project_id}")
def get_defect_stats(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """项目级缺陷类型统计 — 统计每种缺陷的数量

    返回每个缺陷类型的数量、占比，以及总缺陷数、已标注图片数
    """
    try:
        # 查询该项目下所有标注，按 defect_type 分组统计
        rows = (
            db.query(Annotation.defect_type, func.count(Annotation.id))
            .join(Image, Image.id == Annotation.image_id)
            .filter(Image.project_id == project_id)
            .group_by(Annotation.defect_type)
            .all()
        )

        # 该项目已标注的图片数（去重 image_id）
        annotated_image_count = (
            db.query(func.count(func.distinct(Annotation.image_id)))
            .join(Image, Image.id == Annotation.image_id)
            .filter(Image.project_id == project_id)
            .scalar()
            or 0
        )

        # 总缺陷数
        total_defects = sum(cnt for _, cnt in rows)

        # 缺陷类型中文映射（与前端保持一致）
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

        # 组装结果：每种缺陷的数量、占比
        defect_stats = []
        for defect_type, count in rows:
            percentage = round(count / total_defects * 100, 1) if total_defects else 0
            defect_stats.append({
                "defect_type": defect_type,
                "defect_type_cn": DEFECT_CN.get(defect_type, defect_type),
                "count": count,
                "percentage": percentage,
            })

        # 按数量降序排序
        defect_stats.sort(key=lambda x: x["count"], reverse=True)

        return {
            "project_id": project_id,
            "total_defects": total_defects,
            "annotated_image_count": annotated_image_count,
            "defect_types": defect_stats,
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/stats/{project_id}")
def get_stats(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """获取项目的标注统计信息"""
    total = db.query(Image).filter(Image.project_id == project_id).count()
    annotated = db.query(Image).filter(
        Image.project_id == project_id,
        Image.status.in_(["annotated", "submitted", "approved"]),
    ).count()
    submitted = db.query(Image).filter(
        Image.project_id == project_id,
        Image.status == "submitted",
    ).count()
    approved = db.query(Image).filter(
        Image.project_id == project_id,
        Image.status == "approved",
    ).count()

    # assigned_to 现在是逗号分隔的多人ID，需要展开统计
    images = db.query(Image).filter(
        Image.project_id == project_id, Image.assigned_to.isnot(None)
    ).all()

    annotator_counts = {}  # user_id -> total images assigned
    annotator_completed = {}  # user_id -> completed count
    for img in images:
        for uid in img.assigned_to.split(","):
            uid = uid.strip()
            if not uid:
                continue
            annotator_counts[uid] = annotator_counts.get(uid, 0) + 1
            if img.status in ("annotated", "submitted", "approved"):
                annotator_completed[uid] = annotator_completed.get(uid, 0) + 1

    annotator_stats = []
    for uid, count in annotator_counts.items():
        user = db.query(User).filter(User.id == uid).first()
        annotator_stats.append({
            "user_id": uid,
            "username": user.username if user else "未知",
            "display_name": user.display_name if user else "未知",
            "assigned": count,
            "completed": annotator_completed.get(uid, 0),
        })

    return {
        "total": total,
        "annotated": annotated,
        "submitted": submitted,
        "approved": approved,
        "annotators": annotator_stats,
    }


@router.get("/{project_id}")
def list_annotations(
    project_id: str,
    page: int = 1,
    page_size: int = 500,
    db: Session = Depends(get_db),
):
    """列出项目的所有标注（分页，防止大项目 OOM）"""
    try:
        project_dir = settings.UPLOAD_DIR / project_id
        annotation_dir = project_dir / "annotation_results"

        if not annotation_dir.exists():
            return {"annotations": [], "total": 0, "page": page, "page_size": page_size}

        # 先统计总数
        all_files = sorted(annotation_dir.glob("*.json"))
        total = len(all_files)

        # 分页切片
        start = (page - 1) * page_size
        end = start + page_size
        page_files = all_files[start:end]

        annotations = []
        for f in page_files:
            with open(f, "r", encoding="utf-8") as file:
                data = json.load(file)
                annotations.append(data)

        return {
            "annotations": annotations,
            "total": total,
            "page": page,
            "page_size": page_size,
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))





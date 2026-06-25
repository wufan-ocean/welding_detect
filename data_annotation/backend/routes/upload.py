from fastapi import APIRouter, UploadFile, File, HTTPException, Depends
from pydantic import BaseModel
from typing import List, Optional
from pathlib import Path
from datetime import datetime
from sqlalchemy.orm import Session

from config import settings
from database import Image, Project, User as DBUser
from dependencies import get_db
from auth import get_current_user, User as AuthUser

router = APIRouter(prefix="/upload", tags=["上传"])


def get_project_dirs(project_id: str):
    """确保项目目录存在并返回路径"""
    project_dir = settings.UPLOAD_DIR / project_id
    original_dir = project_dir / "original_images"
    thumbnail_dir = project_dir / "thumbnails"
    weld_result_dir = project_dir / "weld_results"
    annotation_dir = project_dir / "annotation_results"

    original_dir.mkdir(parents=True, exist_ok=True)
    thumbnail_dir.mkdir(parents=True, exist_ok=True)
    weld_result_dir.mkdir(parents=True, exist_ok=True)
    annotation_dir.mkdir(parents=True, exist_ok=True)

    return project_dir, original_dir, thumbnail_dir, weld_result_dir, annotation_dir


def create_thumbnail(image_path: Path, thumbnail_path: Path, max_size: int = 600):
    """生成缩略图

    Args:
        image_path: 原图路径
        thumbnail_path: 缩略图保存路径
        max_size: 最大边长（像素），默认400
    """
    try:
        from PIL import Image
        with Image.open(image_path) as img:
            # 转换为RGB（处理PNG透明通道）
            if img.mode in ('RGBA', 'P'):
                img = img.convert('RGB')
            # 计算缩放比例
            img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
            # 保存缩略图
            img.save(thumbnail_path, 'JPEG', quality=85, optimize=True)
        return True
    except Exception as e:
        print(f"[create_thumbnail] 生成缩略图失败 {image_path}: {e}")
        return False


@router.post("/images/{project_id}")
def upload_images(
    project_id: str,
    files: List[UploadFile] = File(...),
    current_user: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """批量上传图片到指定项目"""
    try:
        # 验证项目存在
        project = db.query(Project).filter(Project.id == project_id).first()
        if not project:
            raise HTTPException(status_code=404, detail="项目不存在")

        _, original_dir, thumbnail_dir, _, _ = get_project_dirs(project_id)

        uploaded_files = []
        errors = []
        new_images = []

        for file in files:
            if not file.filename:
                continue

            ext = Path(file.filename).suffix.lower()
            if ext not in settings.ALLOWED_EXTENSIONS:
                errors.append(f"{file.filename}: 不支持的格式")
                continue

            safe_name = Path(file.filename).name
            unique_filename = f"{safe_name}"
            file_path = original_dir / unique_filename

            # 如果文件已存在，加序号
            counter = 1
            while file_path.exists():
                stem = Path(file.filename).stem
                unique_filename = f"{stem}_{counter}{ext}"
                file_path = original_dir / unique_filename
                counter += 1

            try:
                content = file.file.read()
                with open(file_path, "wb") as buffer:
                    buffer.write(content)

                file_size = file_path.stat().st_size
                image_id = file_path.stem

                # 生成缩略图
                thumbnail_filename = f"{image_id}_thumb.jpg"
                thumbnail_path = thumbnail_dir / thumbnail_filename
                create_thumbnail(file_path, thumbnail_path)

                uploaded_files.append({
                    "filename": file.filename,
                    "saved_as": unique_filename,
                    "path": str(file_path),
                    "size": file_size,
                    "upload_time": datetime.now().isoformat(),
                })

                img = Image(
                    id=image_id,
                    project_id=project_id,
                    filename=unique_filename,
                    original_name=file.filename,
                    file_size=file_size,
                )
                new_images.append(img)

            except Exception as e:
                errors.append(f"{file.filename}: {str(e)}")

        # 原子化写入数据库：全部成功或全部回滚
        db_images_list = []
        for img in new_images:
            existing = db.query(Image).filter(Image.id == img.id).first()
            if not existing:
                db_images_list.append(img)
            elif existing.project_id != project_id:
                # 跨项目文件名碰撞：给新图片生成唯一 ID，避免主键冲突
                import uuid as _uuid
                suffix = _uuid.uuid4().hex[:6]
                ext = Path(img.filename).suffix
                new_id = f"{img.id}_{suffix}"
                new_filename = f"{new_id}{ext}"
                # 重命名磁盘上的文件
                old_path = original_dir / img.filename
                new_path = original_dir / new_filename
                if old_path.exists():
                    old_path.rename(new_path)
                img.id = new_id
                img.filename = new_filename
                db_images_list.append(img)

        if db_images_list:
            try:
                db.add_all(db_images_list)
                db.commit()
            except Exception as e:
                db.rollback()
                errors.append(f"数据库写入失败: {str(e)}")

        return {
            "project_id": project_id,
            "total": len(files),
            "success": len(uploaded_files),
            "failed": len(errors),
            "files": uploaded_files,
            "errors": errors,
        }
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/images/{project_id}")
def list_images(
    project_id: str,
    annotator_id: Optional[str] = None,
    status_filter: Optional[str] = None,
    page: int = 1,
    page_size: int = 50,
    current_user: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """列出项目中的图片 — 按角色过滤，支持分页（优化：先分页后处理）"""
    _, original_dir, thumbnail_dir, weld_dir, annotation_dir = get_project_dirs(project_id)

    if not original_dir.exists():
        return {"images": [], "total": 0, "page": 1, "page_size": page_size, "total_pages": 0}

    # 从数据库查询图片元数据
    query = db.query(Image).filter(Image.project_id == project_id)

    # 管理员可选按标注员筛选
    if current_user.role == "admin" and annotator_id:
        query = query.filter(Image.assigned_to.contains(annotator_id))
    # 标注员只能看分配给自己的
    elif current_user.role == "annotator":
        query = query.filter(Image.assigned_to.contains(current_user.id))

    if status_filter:
        query = query.filter(Image.status == status_filter)

    # 先获取总数（不加载所有数据）
    total = query.count()
    if total == 0:
        return {"images": [], "total": 0, "page": page, "page_size": page_size, "total_pages": 0}

    # 计算分页
    total_pages = (total + page_size - 1) // page_size
    page = max(1, min(page, total_pages))
    offset = (page - 1) * page_size

    # 只查询当前页的数据（数据库分页）
    db_images_page = query.order_by(Image.created_at.desc()).offset(offset).limit(page_size).all()
    db_images = {img.filename: img for img in db_images_page}

    # 如果有图片，预加载标注员名称
    assignee_ids = set()
    for img in db_images_page:
        if img.assigned_to:
            for uid in img.assigned_to.split(","):
                uid = uid.strip()
                if uid:
                    assignee_ids.add(uid)
    assignee_map = {}
    if assignee_ids:
        users = db.query(DBUser).filter(DBUser.id.in_(assignee_ids)).all()
        assignee_map = {u.id: u.display_name for u in users}

    # 只遍历数据库当前页中的图片ID对应的文件（避免遍历整个目录）
    images = []
    for db_img in db_images_page:
        filename = db_img.filename
        img_path = original_dir / filename

        # 检查文件是否存在
        if not img_path.exists():
            continue
        if img_path.suffix.lower() not in settings.ALLOWED_EXTENSIONS:
            continue

        weld_result = None
        weld_path = weld_dir / filename
        if weld_path.exists():
            weld_result = f"/uploads/{project_id}/weld_results/{filename}"

        # 查找标注数量
        annotation_count = 0
        for ann_path in annotation_dir.glob(f"{db_img.id}_*.json"):
            try:
                import json
                with open(ann_path, 'r', encoding='utf-8') as f:
                    ann_data = json.load(f)
                annotation_count += len(ann_data.get("annotations", []))
            except Exception as e:
                print(f"[list_images] 读取标注文件失败 {ann_path.name}: {e}", flush=True)

        # 标注员名称
        assigned_names = []
        if db_img.assigned_to:
            for uid in db_img.assigned_to.split(","):
                name = assignee_map.get(uid.strip(), "")
                if name:
                    assigned_names.append(name)

        # 缩略图
        thumbnail_url = None
        thumbnail_filename = f"{db_img.id}_thumb.jpg"
        if (thumbnail_dir / thumbnail_filename).exists():
            thumbnail_url = f"/uploads/{project_id}/thumbnails/{thumbnail_filename}"

        images.append({
            "id": db_img.id,
            "filename": filename,
            "original": f"/uploads/{project_id}/original_images/{filename}",
            "thumbnail": thumbnail_url,
            "weld_result": weld_result,
            "annotation_count": annotation_count,
            "annotated_count": annotation_count,
            "size": img_path.stat().st_size,
            "status": db_img.status,
            "assigned_to": db_img.assigned_to,
            "assignee_name": ", ".join(assigned_names),
            "has_weld_result": db_img.has_weld_result,
        })

    return {
        "images": images,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


class ImageDeleteRequest(BaseModel):
    image_ids: List[str]
    password: Optional[str] = None


@router.delete("/images/{project_id}")
def delete_images(
    project_id: str,
    req: ImageDeleteRequest,
    current_user: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """删除图片及其关联的焊缝结果和标注"""
    # 非管理员删除需要密码验证
    if current_user.role != "admin":
        delete_pwd = settings.DELETE_PASSWORD or "159753"
        if not req.password or req.password != delete_pwd:
            raise HTTPException(status_code=403, detail="删除密码错误")

    project_dir = settings.UPLOAD_DIR / project_id
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="项目不存在")

    deleted = []
    for image_id in req.image_ids:
        # 删除文件
        for subdir, exts in [
            ("original_images", settings.ALLOWED_EXTENSIONS),
            ("weld_results", settings.ALLOWED_EXTENSIONS),
        ]:
            for ext in exts:
                fp = project_dir / subdir / f"{image_id}{ext}"
                if fp.exists():
                    fp.unlink()

        ann_fp = project_dir / "annotation_results" / f"{image_id}.json"
        if ann_fp.exists():
            ann_fp.unlink()

        # 删除数据库记录（级联 annotations, reviews）
        db_img = db.query(Image).filter(Image.id == image_id).first()
        if db_img:
            db.delete(db_img)

        deleted.append(image_id)

    db.commit()
    return {"deleted": len(deleted), "image_ids": deleted}


@router.post("/video/{project_id}")
async def upload_video(
    project_id: str,
    file: UploadFile = File(...),
    interval: float = 1.0,
    current_user: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """上传视频并提取帧作为图片

    Args:
        project_id: 项目ID
        file: 视频文件
        interval: 帧提取间隔（秒），默认1秒
    """
    import cv2
    import uuid

    # 验证项目存在
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")

    if interval <= 0:
        raise HTTPException(status_code=400, detail="间隔时间必须大于0")

    _, original_dir, _, _ = get_project_dirs(project_id)

    # 保存视频文件到临时位置
    video_ext = Path(file.filename).suffix.lower() if file.filename else '.mp4'
    video_id = uuid.uuid4().hex[:8]
    temp_video_path = original_dir.parent / f"temp_{video_id}{video_ext}"

    try:
        content = await file.read()
        with open(temp_video_path, "wb") as buffer:
            buffer.write(content)

        # 打开视频
        cap = cv2.VideoCapture(str(temp_video_path))
        if not cap.isOpened():
            raise HTTPException(status_code=400, detail="无法打开视频文件")

        fps = cap.get(cv2.CAP_PROP_FPS)
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        duration = total_frames / fps if fps > 0 else 0

        if duration <= 0:
            cap.release()
            raise HTTPException(status_code=400, detail="视频时长无效")

        # 计算提取的帧数
        num_frames = max(1, int(duration / interval))

        uploaded_images = []
        errors = []
        new_images = []
        current_time = 0.0
        frame_count = 0

        while current_time < duration:
            frame_idx = int(current_time * fps)
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)

            ret, frame = cap.read()
            if not ret:
                break

            # 生成文件名：frame_序号_时间戳.jpg
            frame_filename = f"frame_{frame_count:04d}_{int(current_time)}s.jpg"
            frame_path = original_dir / frame_filename

            # 转为RGB并保存为JPEG
            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            import numpy as np
            from PIL import Image as PILImage
            pil_img = PILImage.fromarray(frame_rgb)
            pil_img.save(frame_path, 'JPEG', quality=95)

            file_size = frame_path.stat().st_size
            image_id = frame_path.stem

            uploaded_images.append({
                "filename": frame_filename,
                "original_time": f"{current_time:.1f}s",
                "path": str(frame_path),
                "size": file_size,
            })

            # 添加到数据库
            img = Image(
                id=image_id,
                project_id=project_id,
                filename=frame_filename,
                original_name=frame_filename,
                file_size=file_size,
            )
            new_images.append(img)

            current_time += interval
            frame_count += 1

        cap.release()

        # 写入数据库
        db_images_list = []
        for img in new_images:
            existing = db.query(Image).filter(Image.id == img.id).first()
            if not existing:
                db_images_list.append(img)

        if db_images_list:
            db.add_all(db_images_list)
            db.commit()

        return {
            "project_id": project_id,
            "video_name": file.filename,
            "video_duration": f"{duration:.1f}秒",
            "video_fps": f"{fps:.1f}",
            "interval": f"{interval}秒",
            "total_frames": len(uploaded_images),
            "success": len(uploaded_images),
            "frames": uploaded_images[:10],  # 只返回前10个作为预览
            "errors": errors,
        }

    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        # 删除临时视频文件
        if temp_video_path.exists():
            temp_video_path.unlink()


@router.post("/sync/{project_id}")
def sync_disk_images(
    project_id: str,
    current_user: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """管理员手动同步：将磁盘上的图片同步到数据库（用于修复手动上传的文件）"""
    if current_user.role != "admin":
        raise HTTPException(status_code=403, detail="需要管理员权限")

    _, original_dir, _, _, _ = get_project_dirs(project_id)

    if not original_dir.exists():
        return {"synced": 0, "skipped": 0, "message": "目录不存在"}

    synced = 0
    skipped = 0
    errors = []

    for img_path in sorted(original_dir.glob("*")):
        if img_path.suffix.lower() not in settings.ALLOWED_EXTENSIONS:
            continue

        image_id = img_path.stem
        existing = db.query(Image).filter(Image.id == image_id).first()

        if existing:
            # 已存在，检查是否需要更新状态
            skipped += 1
            continue

        try:
            db.add(Image(
                id=image_id,
                project_id=project_id,
                filename=img_path.name,
                original_name=img_path.name,
                file_size=img_path.stat().st_size,
            ))
            db.commit()
            synced += 1
        except Exception as e:
            db.rollback()
            errors.append(f"{img_path.name}: {str(e)}")

    return {
        "synced": synced,
        "skipped": skipped,
        "errors": errors,
        "message": f"同步完成：新增 {synced} 张，跳过 {skipped} 张"
    }

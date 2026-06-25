"""焊缝缺陷检测展示界面。

使用 Streamlit 构建的 Web 界面，用于焊缝缺陷检测演示。

启动方式:
    streamlit run app.py
"""

import cv2
import numpy as np
import streamlit as st
from pathlib import Path
from io import BytesIO
from ultralytics import YOLO

from utils.visualize import draw_yolo_seg_result, CLASS_NAMES, CLASS_NAMES_CN, CLASS_COLORS
from models.model_manager import ModelManager


st.set_page_config(
    page_title="焊缝缺陷检测系统",
    page_icon="🔍",
    layout="wide",
)


@st.cache_resource
def load_model_manager():
    """加载模型管理器（缓存）。"""
    return ModelManager()


@st.cache_resource
def load_model(version: str = None):
    """加载指定版本的模型（缓存，避免重复加载）。"""
    manager = ModelManager()
    model_path = manager.get_model_path(version)
    if model_path is None:
        # 回退到预训练模型
        model_path = "yolo11n-seg.pt"
    return YOLO(model_path), model_path


def format_class_name(cls_id):
    """获取类别的中英文显示名称。"""
    en = CLASS_NAMES[cls_id] if cls_id < len(CLASS_NAMES) else f"cls_{cls_id}"
    cn = CLASS_NAMES_CN.get(cls_id, en)
    return f"{cn} ({en})"


def get_color(cls_id):
    """获取类别颜色 (RGB)。"""
    color = CLASS_COLORS.get(cls_id, (0, 255, 0))
    return f"rgb{color[::-1]}"  # BGR -> RGB


# ========== 侧边栏 ==========
st.sidebar.title("参数设置")

# 模型版本选择
st.sidebar.subheader("模型版本")
manager = load_model_manager()
available_versions = manager.list_versions()

if not available_versions:
    st.sidebar.warning("未找到已注册的版本模型")
    available_versions = ["(无)"]

selected_version = st.sidebar.selectbox(
    "选择版本",
    options=available_versions,
    index=0 if available_versions[0] == manager.get_default_version() else 0,
)

# 加载模型
if selected_version == "(无)":
    model, model_path = None, None
    st.sidebar.error("请先注册模型版本")
else:
    model, model_path = load_model(selected_version)
    version_info = manager.get_version_info(selected_version)
    st.sidebar.success(f"已加载: {selected_version}")
    if version_info:
        st.sidebar.caption(f"创建日期: {version_info.get('created_date', '未知')}")

conf_threshold = st.sidebar.slider(
    "置信度阈值",
    min_value=0.05,
    max_value=0.95,
    value=0.25,
    step=0.05,
    help="低于此值的结果将被过滤",
)

iou_threshold = st.sidebar.slider(
    "IoU 阈值",
    min_value=0.1,
    max_value=0.9,
    value=0.7,
    step=0.05,
    help="NMS 去重阈值",
)

# ========== 主区域 ==========
st.title("焊缝缺陷检测系统")
st.markdown("基于 YOLO11 的焊缝缺陷分割检测，支持多类别缺陷识别。")

# 检查模型是否加载
if model is None:
    st.error("模型未加载，请检查版本配置")
    st.stop()

# 上传区域
uploaded_files = st.file_uploader(
    "上传图片",
    type=["jpg", "jpeg", "png", "bmp", "webp"],
    accept_multiple_files=True,
)

if not uploaded_files:
    st.info("请上传图片进行缺陷检测", icon="📤")
    st.stop()

# ========== 检测并展示 ==========
for uploaded_file in uploaded_files:
    st.markdown("---")
    st.subheader(f"📷 {uploaded_file.name}")

    # 读取图片
    file_bytes = uploaded_file.read()
    img_array = np.frombuffer(file_bytes, np.uint8)
    img = cv2.imdecode(img_array, cv2.IMREAD_COLOR)
    if img is None:
        st.error("无法读取图片")
        continue

    h, w = img.shape[:2]

    # 推理
    results = model(img, conf=conf_threshold, iou=iou_threshold, verbose=False)
    result = results[0]

    # 绘制结果
    annotated = draw_yolo_seg_result(img, result, conf_threshold=conf_threshold)

    # 转换为 RGB 供 Streamlit 显示
    img_rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    annotated_rgb = cv2.cvtColor(annotated, cv2.COLOR_BGR2RGB)

    # 左右对比展示
    col1, col2 = st.columns(2)
    with col1:
        st.image(img_rgb, caption="原始图片", use_container_width=True)
    with col2:
        st.image(annotated_rgb, caption="检测结果", use_container_width=True)

    # 统计信息
    if result.boxes is not None and len(result.boxes) > 0:
        boxes = result.boxes
        count_map = {}
        details = []
        for i in range(len(boxes)):
            cls_id = int(boxes.cls[i])
            conf_val = float(boxes.conf[i])
            count_map[cls_id] = count_map.get(cls_id, 0) + 1
            details.append((cls_id, conf_val))

        # 总数
        total = len(boxes)
        st.markdown(f"**共检测到 {total} 个缺陷**")

        # 各类别统计
        cols = st.columns(len(count_map))
        for idx, (cls_id, count) in enumerate(sorted(count_map.items())):
            name_cn = CLASS_NAMES_CN.get(cls_id, f"cls_{cls_id}")
            name_en = CLASS_NAMES[cls_id] if cls_id < len(CLASS_NAMES) else ""
            with cols[idx]:
                st.metric(
                    label=f"{name_cn} ({name_en})",
                    value=f"{count} 个",
                )

        # 详细列表
        with st.expander("查看详细检测结果", expanded=False):
            detail_data = []
            for i, (cls_id, conf_val) in enumerate(details):
                name_cn = CLASS_NAMES_CN.get(cls_id, f"cls_{cls_id}")
                name_en = CLASS_NAMES[cls_id] if cls_id < len(CLASS_NAMES) else ""
                detail_data.append({
                    "序号": i + 1,
                    "类别": name_cn,
                    "置信度": f"{conf_val:.3f}",
                })
            st.dataframe(detail_data, use_container_width=True, hide_index=True)

        # 下载按钮
        output_buf = BytesIO()
        cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tofile(
            str(Path("temp.jpg"))
        )
        result_bytes = cv2.imencode(".jpg", annotated)[1].tobytes()
        st.download_button(
            label="下载检测结果",
            data=result_bytes,
            file_name=f"{Path(uploaded_file.name).stem}_detected.jpg",
            mime="image/jpeg",
        )
    else:
        st.success("未检测到缺陷", icon="✅")

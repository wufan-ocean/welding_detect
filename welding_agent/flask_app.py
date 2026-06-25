"""
焊缝缺陷检测 Flask 后端API
匹配简历描述的"基于Flask和Vue技术栈"

接口列表:
- POST /api/detect          单张图片检测
- POST /api/detect/batch    批量检测
- POST /api/trigger         硬件触发检测
- GET  /api/report/<id>     获取报告
- GET  /api/status          系统状态
- GET  /api/history         检测历史
- GET  /api/stream/<task_id> SSE流式推送

使用示例:
    python flask_app.py
    # 访问 http://localhost:5000
"""

import os
import sys
import time
import uuid
import json
import logging
import threading
from pathlib import Path
from datetime import datetime
from functools import wraps

from flask import (
    Flask, request, jsonify, render_template,
    send_file, redirect, url_for, Response
)
import numpy as np

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# ==================== Flask应用 ====================

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024  # 50MB最大上传
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['REPORT_FOLDER'] = 'reports'

# 确保目录存在
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(app.config['REPORT_FOLDER'], exist_ok=True)

# ==================== 全局状态 ====================

class SystemState:
    """系统状态"""
    def __init__(self):
        self.agent = None
        self.start_time = time.time()
        self.total_processed = 0
        self.total_alerts = 0
        self.history = []
        self.max_history = 1000
        self._lock = threading.Lock()

    def add_to_history(self, item):
        with self._lock:
            self.history.append(item)
            if len(self.history) > self.max_history:
                self.history = self.history[-self.max_history:]

    def get_uptime(self):
        return time.time() - self.start_time

state = SystemState()

# ==================== Agent初始化 ====================

def init_agent():
    """初始化Agent系统"""
    try:
        from main import WeldDefectAgentSystem
        state.agent = WeldDefectAgentSystem()
        logger.info("Agent系统初始化成功")
        return True
    except Exception as e:
        logger.error(f"Agent初始化失败: {e}")
        return False

# ==================== 辅助函数 ====================

def allowed_file(filename):
    """检查文件扩展名"""
    ALLOWED_EXTENSIONS = {'jpg', 'jpeg', 'png', 'bmp', 'webp'}
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def save_upload_file(file):
    """保存上传文件"""
    filename = f"{uuid.uuid4().hex}_{file.filename}"
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    file.save(filepath)
    return filepath

def make_response(code=0, message="", data=None):
    """统一响应格式"""
    return jsonify({
        "code": code,
        "message": message,
        "data": data,
        "timestamp": datetime.now().isoformat()
    })

# ==================== 页面路由 ====================

@app.route('/')
def index():
    """首页"""
    return render_template('index.html')

@app.route('/detect')
def detect_page():
    """检测页面"""
    return render_template('detect.html')

@app.route('/history')
def history_page():
    """历史页面"""
    return render_template('history.html')

@app.route('/reports')
def reports_page():
    """报告页面"""
    return render_template('reports.html')

# ==================== API路由 ====================

@app.route('/api/status', methods=['GET'])
def get_status():
    """获取系统状态"""
    if state.agent is None:
        return make_response(1, "Agent未初始化")

    return make_response(0, "成功", {
        "status": "running",
        "uptime_seconds": state.get_uptime(),
        "total_processed": state.total_processed,
        "total_alerts": state.total_alerts,
        "history_count": len(state.history)
    })


@app.route('/api/detect', methods=['POST'])
def detect_single():
    """
    单张图片检测

    参数:
        - image: 图片文件

    返回:
        检测结果JSON
    """
    if 'image' not in request.files:
        return make_response(1, "请上传图片文件")

    file = request.files['image']
    if file.filename == '':
        return make_response(1, "未选择文件")

    if not allowed_file(file.filename):
        return make_response(1, "不支持的文件格式")

    if state.agent is None:
        return make_response(1, "Agent未初始化")

    try:
        # 保存上传文件
        filepath = save_upload_file(file)
        logger.info(f"处理图片: {filepath}")

        # Agent处理
        result = state.agent.process_image(filepath, clean_image=True)

        # 统计
        state.total_processed += 1
        severity = result.get("severity_summary", {})
        if severity.get("critical", 0) > 0:
            state.total_alerts += 1

        # 添加历史
        state.add_to_history({
            "id": str(uuid.uuid4()),
            "filename": file.filename,
            "timestamp": datetime.now().isoformat(),
            "result": result
        })

        # 清理临时文件
        os.remove(filepath)

        return make_response(0, "检测成功", result)

    except Exception as e:
        logger.error(f"检测异常: {e}")
        return make_response(1, f"检测失败: {str(e)}")


@app.route('/api/detect/batch', methods=['POST'])
def detect_batch():
    """
    批量检测

    参数:
        - images: 多张图片文件

    返回:
        任务ID，用于查询进度
    """
    if 'images' not in request.files:
        return make_response(1, "请上传图片文件")

    files = request.files.getlist('images')
    if not files:
        return make_response(1, "未选择文件")

    if state.agent is None:
        return make_response(1, "Agent未初始化")

    job_id = f"JOB-{uuid.uuid4().hex[:8].upper()}"

    def process_batch():
        """后台处理批量任务"""
        results = []
        for i, file in enumerate(files):
            try:
                if allowed_file(file.filename):
                    filepath = save_upload_file(file)
                    result = state.agent.process_image(filepath, clean_image=True)
                    results.append(result)
                    os.remove(filepath)

                    state.total_processed += 1
                    severity = result.get("severity_summary", {})
                    if severity.get("critical", 0) > 0:
                        state.total_alerts += 1

                    logger.info(f"批处理进度: {i+1}/{len(files)}")
            except Exception as e:
                logger.error(f"批量处理异常: {e}")

    # 启动后台线程
    thread = threading.Thread(target=process_batch)
    thread.daemon = True
    thread.start()

    return make_response(0, "批量任务已提交", {
        "job_id": job_id,
        "total_images": len(files)
    })


@app.route('/api/detect/base64', methods=['POST'])
def detect_base64():
    """
    Base64图片检测

    参数:
        - image: Base64编码的图片数据

    返回:
        检测结果JSON
    """
    data = request.get_json()
    if not data or 'image' not in data:
        return make_response(1, "请提供image字段")

    if state.agent is None:
        return make_response(1, "Agent未初始化")

    try:
        import base64
        import cv2

        # 解码Base64
        image_data = base64.b64decode(data['image'])
        nparr = np.frombuffer(image_data, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

        if img is None:
            return make_response(1, "图片解码失败")

        # 保存临时文件
        temp_path = os.path.join(app.config['UPLOAD_FOLDER'], f"{uuid.uuid4().hex}.jpg")
        cv2.imwrite(temp_path, img)

        # Agent处理
        result = state.agent.process_image(temp_path, clean_image=True)

        # 清理
        os.remove(temp_path)

        return make_response(0, "检测成功", result)

    except Exception as e:
        logger.error(f"检测异常: {e}")
        return make_response(1, f"检测失败: {str(e)}")


@app.route('/api/trigger', methods=['POST'])
def trigger_detection():
    """
    硬件触发检测

    参数:
        - image: 触发采集的图片
        - position: 机器人位置
        - timestamp: 触发时间

    返回:
        检测结果
    """
    if 'image' not in request.files:
        return make_response(1, "请上传图片")

    file = request.files['image']
    position = request.form.get('position', '{}')
    timestamp = request.form.get('timestamp', datetime.now().isoformat())

    if state.agent is None:
        return make_response(1, "Agent未初始化")

    try:
        filepath = save_upload_file(file)

        # 处理
        result = state.agent.process_image(filepath, clean_image=True)
        result['trigger_info'] = {
            "position": json.loads(position) if position else {},
            "timestamp": timestamp
        }

        # 统计
        state.total_processed += 1
        severity = result.get("severity_summary", {})
        if severity.get("critical", 0) > 0:
            state.total_alerts += 1
            # 严重缺陷自动告警
            if hasattr(state.agent, 'alert_manager'):
                state.agent.alert_manager.send_alert(result)

        # 添加历史
        state.add_to_history({
            "id": str(uuid.uuid4()),
            "type": "trigger",
            "position": position,
            "timestamp": timestamp,
            "result": result
        })

        os.remove(filepath)

        return make_response(0, "触发检测完成", result)

    except Exception as e:
        logger.error(f"触发检测异常: {e}")
        return make_response(1, f"检测失败: {str(e)}")


@app.route('/api/report/<report_id>', methods=['GET'])
def get_report(report_id):
    """获取报告"""
    json_path = os.path.join(app.config['REPORT_FOLDER'], f"{report_id}.json")
    html_path = os.path.join(app.config['REPORT_FOLDER'], f"{report_id}.html")

    if os.path.exists(json_path):
        with open(json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return make_response(0, "成功", data)

    elif os.path.exists(html_path):
        return send_file(html_path)

    else:
        return make_response(1, "报告不存在")


@app.route('/api/reports/<filename>')
def serve_report_file(filename):
    """服务报告文件"""
    filepath = os.path.join(app.config['REPORT_FOLDER'], filename)
    if os.path.exists(filepath):
        return send_file(filepath)
    return make_response(1, "文件不存在")


@app.route('/api/history', methods=['GET'])
def get_history():
    """获取检测历史"""
    limit = request.args.get('limit', 100, type=int)
    return make_response(0, "成功", {
        "total": len(state.history),
        "items": state.history[-limit:]
    })


@app.route('/api/history/<item_id>', methods=['GET'])
def get_history_item(item_id):
    """获取历史记录详情"""
    for item in reversed(state.history):
        if item.get('id') == item_id:
            return make_response(0, "成功", item)
    return make_response(1, "记录不存在")


# ==================== SSE流式推送 ====================

@app.route('/api/stream/<task_id>')
def stream_events(task_id):
    """
    SSE流式推送检测进度

    用于前端实时显示检测进度
    """
    def generate():
        yield f"data: {json.dumps({'type': 'connected', 'task_id': task_id})}\n\n"

        # 模拟进度推送
        for i in range(100):
            time.sleep(0.5)
            yield f"data: {json.dumps({'type': 'progress', 'progress': i+1})}\n\n"
            if i == 99:
                yield f"data: {json.dumps({'type': 'complete', 'task_id': task_id})}\n\n"

    return Response(generate(), mimetype='text/event-stream')


# ==================== CORS支持 ====================

@app.after_request
def add_cors_headers(response):
    """添加CORS头"""
    response.headers['Access-Control-Allow-Origin'] = '*'
    response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS'
    response.headers['Access-Control-Allow-Headers'] = 'Content-Type'
    return response


# ==================== 错误处理 ====================

@app.errorhandler(404)
def not_found(e):
    return make_response(1, "页面不存在"), 404

@app.errorhandler(500)
def server_error(e):
    return make_response(1, "服务器错误"), 500


# ==================== 启动 ====================

def create_app():
    """创建Flask应用"""
    # 初始化Agent
    init_agent()
    return app


if __name__ == '__main__':
    print("=" * 60)
    print("焊缝缺陷检测 Flask 后端服务")
    print("=" * 60)
    print("启动中...")

    # 初始化Agent
    init_agent()

    print(f"后端地址: http://127.0.0.1:5000")
    print(f"API文档: http://127.0.0.1:5000/api/status")
    print("=" * 60)

    # 启动服务
    app.run(
        host='0.0.0.0',
        port=5000,
        debug=True,
        threaded=True
    )

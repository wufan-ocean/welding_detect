"""
焊缝缺陷检测Agent API服务器
提供REST API接口，与前端Vue界面整合

接口列表:
- POST /api/detect          单张图片检测
- POST /api/detect/batch    批量检测
- POST /api/detect/trigger  硬件触发检测
- GET  /api/report/{id}     获取报告
- GET  /api/status          系统状态
- GET  /api/history          检测历史
- WS   /ws/events           WebSocket实时事件

使用示例:
    # 启动服务
    python api_server.py --port 8080

    # API调用
    curl -X POST http://localhost:8080/api/detect -F "image=@test.jpg"
"""

import os
import sys
import time
import uuid
import json
import logging
import threading
from pathlib import Path
from typing import Dict, Any, Optional, List
from datetime import datetime
from dataclasses import dataclass, asdict
import base64
import io

# Web框架
try:
    from fastapi import FastAPI, UploadFile, File, HTTPException, WebSocket, WebSocketDisconnect, BackgroundTasks
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import JSONResponse, FileResponse
    from pydantic import BaseModel
    STREAMLIT_AVAILABLE = True
except ImportError:
    STREAMLIT_AVAILABLE = False
    print("请先安装: pip install fastapi uvicorn")

# 异步处理
try:
    import asyncio
    ASYNCIO_AVAILABLE = True
except ImportError:
    ASYNCIO_AVAILABLE = False

logger = logging.getLogger(__name__)

# ==================== 数据模型 ====================

@dataclass
class DetectionRequest:
    """检测请求"""
    image_data: Optional[str] = None  # Base64编码的图片
    image_url: Optional[str] = None
    conf_threshold: float = 0.25
    iou_threshold: float = 0.45
    enable_llm: bool = True
    enable_report: bool = True


@dataclass
class DetectionResponse:
    """检测响应"""
    code: int
    message: str
    data: Optional[Dict[str, Any]] = None
    request_id: str = ""


@dataclass
class SystemStatus:
    """系统状态"""
    status: str  # running/idle/error
    model_loaded: bool
    model_version: str
    device: str
    uptime_seconds: float
    total_processed: int
    total_alerts: int


# ==================== API服务器 ====================

class WeldDetectionAPI:
    """
    焊缝检测API服务器

    整合Agent、报告生成、告警等模块
    """

    def __init__(self, config_path: Optional[str] = None):
        """初始化API服务器"""
        # 延迟导入避免不必要的依赖
        self._agent_system = None
        self._config_path = config_path

        # 统计
        self.start_time = time.time()
        self.total_processed = 0
        self.total_alerts = 0

        # 任务队列
        self.task_queue: List[Dict[str, Any]] = []
        self.task_lock = threading.Lock()

        # WebSocket连接管理
        self.active_connections: List[WebSocket] = []

        # 历史记录
        self.history: List[Dict[str, Any]] = []
        self.max_history = 1000

        logger.info("WeldDetectionAPI 初始化完成")

    def _get_agent(self):
        """获取Agent系统（延迟加载）"""
        if self._agent_system is None:
            from main import WeldDefectAgentSystem
            self._agent_system = WeldDetetctionSystem(self._config_path)
        return self._agent_system

    def _broadcast_event(self, event_type: str, data: Dict[str, Any]):
        """广播WebSocket事件"""
        event = {
            "type": event_type,
            "data": data,
            "timestamp": datetime.now().isoformat()
        }

        for connection in self.active_connections:
            try:
                import json
                asyncio.run(connection.send_json(event))
            except:
                pass

    async def detect_single(
        self,
        image: UploadFile,
        conf_threshold: float = 0.25,
        enable_llm: bool = True,
        enable_report: bool = True
    ) -> Dict[str, Any]:
        """
        单张图片检测

        Args:
            image: 上传的图片文件
            conf_threshold: 置信度阈值
            enable_llm: 是否启用LLM分析
            enable_report: 是否生成报告

        Returns:
            检测结果
        """
        request_id = f"REQ-{uuid.uuid4().hex[:8].upper()}"

        try:
            # 读取图片
            contents = await image.read()
            image_data = base64.b64encode(contents).decode()

            # 保存临时文件
            temp_dir = Path("temp")
            temp_dir.mkdir(exist_ok=True)
            temp_path = temp_dir / f"{request_id}.jpg"

            with open(temp_path, "wb") as f:
                f.write(contents)

            # 调用Agent处理
            agent = self._get_agent()
            result = agent.process_image(
                str(temp_path),
                clean_image=True,
                save_report=enable_report
            )

            # 统计
            self.total_processed += 1
            if result.get("severity_summary", {}).get("critical", 0) > 0:
                self.total_alerts += 1

            # 记录历史
            self._add_history({
                "request_id": request_id,
                "image_name": image.filename,
                "result": result
            })

            # 广播事件
            self._broadcast_event("detection_complete", {
                "request_id": request_id,
                "result": result
            })

            # 清理临时文件
            temp_path.unlink(missing_ok=True)

            return {
                "code": 0,
                "message": "检测成功",
                "data": result,
                "request_id": request_id
            }

        except Exception as e:
            logger.error(f"检测异常: {e}")
            return {
                "code": 1,
                "message": f"检测失败: {str(e)}",
                "request_id": request_id
            }

    async def detect_batch(
        self,
        images: List[UploadFile],
        conf_threshold: float = 0.25
    ) -> Dict[str, Any]:
        """
        批量检测

        Args:
            images: 图片列表
            conf_threshold: 置信度阈值

        Returns:
            批量检测结果
        """
        request_id = f"BATCH-{uuid.uuid4().hex[:8].upper()}"
        job_id = f"JOB-{uuid.uuid4().hex[:8].upper()}"

        try:
            # 保存所有图片
            temp_dir = Path("temp") / job_id
            temp_dir.mkdir(parents=True, exist_ok=True)

            image_paths = []
            for i, image in enumerate(images):
                contents = await image.read()
                temp_path = temp_dir / f"img_{i}.jpg"
                with open(temp_path, "wb") as f:
                    f.write(contents)
                image_paths.append(str(temp_path))

            # 后台处理
            def process_background():
                agent = self._get_agent()
                results = []

                for i, path in enumerate(image_paths):
                    result = agent.process_image(path)
                    results.append(result)

                    # 更新进度
                    progress = (i + 1) / len(image_paths) * 100
                    self._broadcast_event("batch_progress", {
                        "job_id": job_id,
                        "progress": progress,
                        "current": i + 1,
                        "total": len(image_paths)
                    })

                # 保存汇总
                summary = {
                    "job_id": job_id,
                    "total": len(image_paths),
                    "success": sum(1 for r in results if r.get("status") == "completed"),
                    "failed": sum(1 for r in results if r.get("status") == "failed"),
                    "total_defects": sum(r.get("total_defects", 0) for r in results),
                    "critical_defects": sum(
                        r.get("severity_summary", {}).get("critical", 0)
                        for r in results
                    )
                }

                self._broadcast_event("batch_complete", {
                    "job_id": job_id,
                    "summary": summary,
                    "results": results
                })

            # 启动后台处理
            thread = threading.Thread(target=process_background)
            thread.start()

            return {
                "code": 0,
                "message": "批量任务已提交",
                "data": {
                    "job_id": job_id,
                    "total_images": len(images)
                },
                "request_id": request_id
            }

        except Exception as e:
            logger.error(f"批量检测异常: {e}")
            return {
                "code": 1,
                "message": f"批量检测失败: {str(e)}",
                "request_id": request_id
            }

    def get_report(self, report_id: str) -> Dict[str, Any]:
        """
        获取报告

        Args:
            report_id: 报告ID

        Returns:
            报告内容
        """
        report_dir = Path("reports")
        json_path = report_dir / f"{report_id}.json"
        html_path = report_dir / f"{report_id}.html"

        if json_path.exists():
            with open(json_path, "r", encoding="utf-8") as f:
                return {
                    "code": 0,
                    "message": "报告获取成功",
                    "data": json.load(f)
                }
        elif html_path.exists():
            return {
                "code": 0,
                "message": "报告获取成功",
                "data": {
                    "report_id": report_id,
                    "html_url": f"/reports/{report_id}.html"
                }
            }
        else:
            return {
                "code": 1,
                "message": "报告不存在"
            }

    def get_status(self) -> Dict[str, Any]:
        """获取系统状态"""
        uptime = time.time() - self.start_time

        return {
            "code": 0,
            "message": "状态获取成功",
            "data": {
                "status": "running",
                "model_loaded": True,
                "model_version": "v1",
                "device": "cuda:0" if self._agent_system else "not_initialized",
                "uptime_seconds": uptime,
                "total_processed": self.total_processed,
                "total_alerts": self.total_alerts
            }
        }

    def get_history(self, limit: int = 100) -> Dict[str, Any]:
        """获取检测历史"""
        history = self.history[-limit:]
        return {
            "code": 0,
            "message": "历史获取成功",
            "data": {
                "total": len(self.history),
                "items": history
            }
        }

    def _add_history(self, item: Dict[str, Any]):
        """添加历史记录"""
        with self.task_lock:
            self.history.append(item)
            if len(self.history) > self.max_history:
                self.history = self.history[-self.max_history:]


def create_app() -> FastAPI:
    """创建FastAPI应用"""
    if not STREAMLIT_AVAILABLE:
        raise ImportError("请先安装: pip install fastapi uvicorn")

    from fastapi import FastAPI
    from fastapi import UploadFile, File, WebSocket, WebSocketDisconnect
    from fastapi.middleware.cors import CORSMiddleware
    from pydantic import BaseModel

    app = FastAPI(
        title="焊缝缺陷检测API",
        description="焊缝缺陷检测Agent系统API接口",
        version="1.0.0"
    )

    # CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"]
    )

    # 创建API实例
    api = WeldDetectionAPI()

    # ==================== API路由 ====================

    @app.get("/")
    async def root():
        return {
            "name": "焊缝缺陷检测API",
            "version": "1.0.0",
            "docs": "/docs"
        }

    @app.get("/api/status")
    async def get_status():
        """获取系统状态"""
        return api.get_status()

    @app.post("/api/detect")
    async def detect(
        image: UploadFile = File(...),
        conf_threshold: float = 0.25,
        enable_llm: bool = True,
        enable_report: bool = True
    ):
        """单张图片检测"""
        if not image.filename:
            raise HTTPException(status_code=400, detail="请上传图片")

        result = await api.detect_single(
            image=image,
            conf_threshold=conf_threshold,
            enable_llm=enable_llm,
            enable_report=enable_report
        )

        return result

    @app.post("/api/detect/base64")
    async def detect_base64(request: Dict[str, Any]):
        """Base64图片检测"""
        if "image" not in request:
            raise HTTPException(status_code=400, detail="请提供image字段")

        try:
            import base64
            import cv2

            # 解码Base64
            image_data = base64.b64decode(request["image"])
            nparr = np.frombuffer(image_data, np.uint8)
            img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

            if img is None:
                raise HTTPException(status_code=400, detail="图片解码失败")

            # 保存临时文件
            temp_dir = Path("temp")
            temp_dir.mkdir(exist_ok=True)
            temp_path = temp_dir / f"{uuid.uuid4().hex}.jpg"
            cv2.imwrite(str(temp_path), img)

            # 处理
            agent = api._get_agent()
            result = agent.process_image(str(temp_path))

            # 清理
            temp_path.unlink(missing_ok=True)

            return {
                "code": 0,
                "message": "检测成功",
                "data": result
            }

        except Exception as e:
            logger.error(f"检测异常: {e}")
            return {
                "code": 1,
                "message": str(e)
            }

    @app.post("/api/detect/batch")
    async def detect_batch(
        images: List[UploadFile] = File(...),
        conf_threshold: float = 0.25
    ):
        """批量检测"""
        result = await api.detect_batch(
            images=images,
            conf_threshold=conf_threshold
        )
        return result

    @app.get("/api/report/{report_id}")
    async def get_report(report_id: str):
        """获取报告"""
        result = api.get_report(report_id)
        return result

    @app.get("/api/history")
    async def get_history(limit: int = 100):
        """获取检测历史"""
        return api.get_history(limit)

    @app.get("/api/reports/{filename}")
    async def get_report_file(filename: str):
        """获取报告文件"""
        report_path = Path("reports") / filename
        if not report_path.exists():
            raise HTTPException(status_code=404, detail="报告不存在")
        return FileResponse(str(report_path))

    # WebSocket
    @app.websocket("/ws/events")
    async def websocket_endpoint(websocket: WebSocket):
        """WebSocket实时事件"""
        await websocket.accept()
        api.active_connections.append(websocket)

        try:
            while True:
                # 保持连接
                data = await websocket.receive_text()
                # 可以处理客户端消息
                if data == "ping":
                    await websocket.send_text("pong")

        except WebSocketDisconnect:
            api.active_connections.remove(websocket)
            logger.info("WebSocket断开")

    return app


# ==================== 主程序 ====================

def main():
    """主入口"""
    import argparse

    parser = argparse.ArgumentParser(description="焊缝缺陷检测API服务器")
    parser.add_argument("--host", default="0.0.0.0", help="监听地址")
    parser.add_argument("--port", type=int, default=8080, help="监听端口")
    parser.add_argument("--reload", action="store_true", help="开发模式")
    parser.add_argument("--config", help="配置文件路径")

    args = parser.parse_args()

    if not STREAMLIT_AVAILABLE:
        print("错误: 请先安装依赖")
        print("  pip install fastapi uvicorn")
        sys.exit(1)

    import uvicorn
    from fastapi import FastAPI

    app = create_app()

    print("=" * 60)
    print("焊缝缺陷检测API服务器")
    print("=" * 60)
    print(f"API地址: http://{args.host}:{args.port}")
    print(f"文档地址: http://{args.host}:{args.port}/docs")
    print("=" * 60)

    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        reload=args.reload
    )


if __name__ == "__main__":
    main()

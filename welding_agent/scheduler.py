"""
自适应调度器模块
管理检测任务调度、二次采集、优先级队列

功能:
1. 任务队列管理
2. 二次采集调度（置信度低的检测结果）
3. 优先级调度（严重缺陷优先处理）
4. 定时任务（周期性巡检）

使用示例:
    from scheduler import TaskScheduler, Task, TaskPriority

    scheduler = TaskScheduler()
    scheduler.add_task(Task(image_path="test.jpg", priority=TaskPriority.HIGH))
    scheduler.start()
"""

import time
import threading
import queue
from typing import Dict, Any, List, Optional, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
import logging
import json

logger = logging.getLogger(__name__)


class TaskPriority(Enum):
    """任务优先级"""
    CRITICAL = 0   # 最高：严重缺陷
    HIGH = 1       # 高：中等缺陷
    NORMAL = 2    # 普通：轻微缺陷或常规检测
    LOW = 3       # 低：后台任务
    IDLE = 4      # 空闲时执行


class TaskStatus(Enum):
    """任务状态"""
    PENDING = "pending"       # 待处理
    RUNNING = "running"       # 执行中
    COMPLETED = "completed"   # 已完成
    FAILED = "failed"         # 失败
    CANCELLED = "cancelled"   # 取消


@dataclass
class Task:
    """检测任务"""
    task_id: str
    image_path: str
    priority: TaskPriority = TaskPriority.NORMAL
    status: TaskStatus = TaskStatus.PENDING
    created_at: str = ""
    started_at: str = ""
    completed_at: str = ""
    retry_count: int = 0
    max_retries: int = 3
    metadata: Dict[str, Any] = field(default_factory=dict)
    result: Dict[str, Any] = field(default_factory=dict)
    error_message: str = ""

    def __post_init__(self):
        if not self.created_at:
            self.created_at = datetime.now().isoformat()
        if not self.task_id:
            self.task_id = f"TASK-{int(time.time() * 1000)}"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "image_path": self.image_path,
            "priority": self.priority.value,
            "status": self.status.value,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "retry_count": self.retry_count,
            "metadata": self.metadata
        }


@dataclass
class ReinspectionTask:
    """二次采集任务"""
    original_image_path: str
    reason: str  # 触发原因
    suggested_angle: Optional[float] = None  # 建议的拍摄角度
    suggested_light: Optional[str] = None   # 建议的光照条件
    created_at: str = ""
    scheduled_at: str = ""

    def __post_init__(self):
        if not self.created_at:
            self.created_at = datetime.now().isoformat()


class TaskScheduler:
    """
    自适应调度器

    特性:
    1. 优先级队列：严重缺陷优先处理
    2. 二次采集调度：自动安排低置信度检测的二次采集
    3. 任务去重：相同图片不重复处理
    4. 失败重试：自动重试失败任务
    """

    def __init__(
        self,
        max_workers: int = 4,
        enable_reinspection: bool = True,
        reinspection_threshold: float = 0.4,
        task_timeout: int = 60
    ):
        """
        初始化调度器

        Args:
            max_workers: 最大并发任务数
            enable_reinspection: 是否启用二次采集
            reinspection_threshold: 触发二次采集的置信度阈值
            task_timeout: 任务超时时间（秒）
        """
        self.max_workers = max_workers
        self.enable_reinspection = enable_reinspection
        self.reinspection_threshold = reinspection_threshold
        self.task_timeout = task_timeout

        # 任务队列
        self.task_queue = queue.PriorityQueue()
        self.pending_tasks: Dict[str, Task] = {}
        self.completed_tasks: Dict[str, Task] = {}
        self.running_tasks: Dict[str, Task] = {}

        # 二次采集队列
        self.reinspection_queue: List[ReinspectionTask] = []
        self._reinspection_lock = threading.Lock()

        # 调度器控制
        self._running = False
        self._worker_threads: List[threading.Thread] = []
        self._lock = threading.Lock()

        # 处理器
        self._processor: Optional[Callable] = None

        # 回调函数
        self._on_task_complete: Optional[Callable] = None
        self._on_reinspection: Optional[Callable] = None

        logger.info(f"TaskScheduler 初始化完成: max_workers={max_workers}, "
                   f"reinspection={enable_reinspection}")

    def set_processor(self, processor: Callable[[str], Dict[str, Any]]):
        """
        设置任务处理器

        Args:
            processor: 处理函数，输入图片路径，返回检测结果
        """
        self._processor = processor

    def set_callbacks(
        self,
        on_task_complete: Optional[Callable] = None,
        on_reinspection: Optional[Callable] = None
    ):
        """设置回调函数"""
        self._on_task_complete = on_task_complete
        self._on_reinspection = on_reinspection

    def add_task(
        self,
        image_path: str,
        priority: TaskPriority = TaskPriority.NORMAL,
        metadata: Optional[Dict[str, Any]] = None
    ) -> str:
        """
        添加检测任务

        Args:
            image_path: 图片路径
            priority: 优先级
            metadata: 附加数据

        Returns:
            任务ID
        """
        task = Task(
            task_id=f"TASK-{int(time.time() * 1000)}",
            image_path=image_path,
            priority=priority,
            metadata=metadata or {}
        )

        with self._lock:
            # 检查是否已存在
            if image_path in [t.image_path for t in self.pending_tasks.values()]:
                logger.info(f"任务已存在，跳过: {image_path}")
                existing = [t for t in self.pending_tasks.values() if t.image_path == image_path]
                if existing:
                    return existing[0].task_id

            self.pending_tasks[task.task_id] = task

        # 添加到队列
        self.task_queue.put((priority.value, task.task_id))
        logger.info(f"任务已添加: {task.task_id}, 路径: {image_path}, 优先级: {priority.name}")

        return task.task_id

    def schedule_reinspection(
        self,
        image_path: str,
        reason: str = "",
        suggested_angle: Optional[float] = None,
        suggested_light: Optional[str] = None
    ):
        """
        安排二次采集

        Args:
            image_path: 原图路径
            reason: 触发原因
            suggested_angle: 建议的拍摄角度
            suggested_light: 建议的光照条件
        """
        if not self.enable_reinspection:
            return

        reinspection = ReinspectionTask(
            original_image_path=image_path,
            reason=reason,
            suggested_angle=suggested_angle,
            suggested_light=suggested_light
        )

        with self._reinspection_lock:
            # 检查是否已存在
            for existing in self.reinspection_queue:
                if existing.original_image_path == image_path:
                    logger.info(f"二次采集任务已存在: {image_path}")
                    return

            self.reinspection_queue.append(reinspection)

        logger.info(f"二次采集任务已安排: {image_path}, 原因: {reason}")

        # 触发回调
        if self._on_reinspection:
            try:
                self._on_reinspection(reinspection)
            except Exception as e:
                logger.error(f"二次采集回调失败: {e}")

    def get_reinspection_tasks(self) -> List[ReinspectionTask]:
        """获取待执行的二次采集任务"""
        with self._reinspection_lock:
            return self.reinspection_queue.copy()

    def acknowledge_reinspection(self, image_path: str):
        """确认二次采集完成，从队列移除"""
        with self._reinspection_lock:
            self.reinspection_queue = [
                t for t in self.reinspection_queue
                if t.original_image_path != image_path
            ]

    def start(self):
        """启动调度器"""
        if self._running:
            logger.warning("调度器已在运行")
            return

        self._running = True

        # 启动工作线程
        for i in range(self.max_workers):
            thread = threading.Thread(target=self._worker, daemon=True)
            thread.start()
            self._worker_threads.append(thread)

        logger.info(f"调度器已启动，{self.max_workers}个工作线程")

    def stop(self):
        """停止调度器"""
        self._running = False

        for thread in self._worker_threads:
            thread.join(timeout=1.0)

        self._worker_threads.clear()
        logger.info("调度器已停止")

    def _worker(self):
        """工作线程"""
        while self._running:
            try:
                # 从队列获取任务（带超时）
                try:
                    priority, task_id = self.task_queue.get(timeout=1.0)
                except queue.Empty:
                    continue

                # 获取任务
                with self._lock:
                    task = self.pending_tasks.get(task_id)
                    if not task:
                        continue

                    task.status = TaskStatus.RUNNING
                    task.started_at = datetime.now().isoformat()
                    self.running_tasks[task_id] = task

                # 执行任务
                logger.info(f"开始处理任务: {task_id}")
                try:
                    if self._processor:
                        result = self._processor(task.image_path)
                        task.result = result

                        # 检查是否需要二次采集
                        if self.enable_reinspection:
                            unclear_count = result.get("severity_summary", {}).get("unclear", 0)
                            if unclear_count > 0:
                                self.schedule_reinspection(
                                    task.image_path,
                                    reason="检测置信度低，需要二次采集确认"
                                )

                        task.status = TaskStatus.COMPLETED
                        task.completed_at = datetime.now().isoformat()
                    else:
                        task.error_message = "未设置处理器"
                        task.status = TaskStatus.FAILED

                except Exception as e:
                    logger.error(f"任务执行失败: {task_id}, 错误: {e}")
                    task.error_message = str(e)
                    task.retry_count += 1

                    if task.retry_count < task.max_retries:
                        # 重新入队
                        task.status = TaskStatus.PENDING
                        self.task_queue.put((priority, task_id))
                        logger.info(f"任务重新入队: {task_id}, 重试次数: {task.retry_count}")
                    else:
                        task.status = TaskStatus.FAILED

                # 更新任务状态
                with self._lock:
                    if task.task_id in self.running_tasks:
                        del self.running_tasks[task.task_id]
                    self.completed_tasks[task_id] = task
                    if task.status == TaskStatus.COMPLETED:
                        del self.pending_tasks[task_id]

                # 触发回调
                if self._on_task_complete and task.status == TaskStatus.COMPLETED:
                    try:
                        self._on_task_complete(task)
                    except Exception as e:
                        logger.error(f"任务完成回调失败: {e}")

                self.task_queue.task_done()

            except Exception as e:
                logger.error(f"工作线程异常: {e}")
                time.sleep(1)

    def get_task_status(self, task_id: str) -> Optional[Dict[str, Any]]:
        """获取任务状态"""
        with self._lock:
            for collection in [self.pending_tasks, self.running_tasks, self.completed_tasks]:
                if task_id in collection:
                    return collection[task_id].to_dict()
        return None

    def get_queue_status(self) -> Dict[str, Any]:
        """获取队列状态"""
        with self._lock:
            return {
                "pending": len(self.pending_tasks),
                "running": len(self.running_tasks),
                "completed": len(self.completed_tasks),
                "reinspection_pending": len(self.reinspection_queue),
                "queue_size": self.task_queue.qsize()
            }

    def cancel_task(self, task_id: str) -> bool:
        """取消任务"""
        with self._lock:
            if task_id in self.pending_tasks:
                task = self.pending_tasks[task_id]
                task.status = TaskStatus.CANCELLED
                del self.pending_tasks[task_id]
                self.completed_tasks[task_id] = task
                logger.info(f"任务已取消: {task_id}")
                return True
        return False

    def clear_completed(self):
        """清理已完成任务"""
        with self._lock:
            count = len(self.completed_tasks)
            self.completed_tasks.clear()
            logger.info(f"已清理 {count} 个已完成任务")


class BatchScheduler:
    """
    批量检测调度器

    用于调度大量图片的检测任务，支持分批处理和进度追踪
    """

    def __init__(
        self,
        batch_size: int = 50,
        enable_parallel: bool = True,
        max_workers: int = 4
    ):
        """
        初始化批量调度器

        Args:
            batch_size: 每批处理的数量
            enable_parallel: 是否启用并行处理
            max_workers: 最大并行数
        """
        self.batch_size = batch_size
        self.enable_parallel = enable_parallel
        self.max_workers = max_workers

        self.task_scheduler = TaskScheduler(
            max_workers=max_workers if enable_parallel else 1,
            enable_reinspection=True
        )

        # 进度追踪
        self.total_images = 0
        self.processed_images = 0
        self.failed_images = 0

        logger.info(f"BatchScheduler 初始化: batch_size={batch_size}, parallel={enable_parallel}")

    def schedule_directory(
        self,
        directory: str,
        extensions: Optional[List[str]] = None,
        recursive: bool = False
    ) -> int:
        """
        调度目录中的所有图片

        Args:
            directory: 目录路径
            extensions: 要处理的文件扩展名
            recursive: 是否递归子目录

        Returns:
            添加的任务数量
        """
        if extensions is None:
            extensions = [".jpg", ".jpeg", ".png", ".bmp", ".webp"]

        dir_path = Path(directory)
        if not dir_path.exists():
            logger.error(f"目录不存在: {directory}")
            return 0

        # 收集图片文件
        image_paths = []
        pattern = "**/*" if recursive else "*"

        for ext in extensions:
            image_paths.extend(dir_path.glob(f"{pattern}{ext}"))
            image_paths.extend(dir_path.glob(f"{pattern}{ext.upper()}"))

        self.total_images = len(image_paths)
        logger.info(f"找到 {self.total_images} 张图片")

        # 添加到调度器
        for img_path in image_paths:
            self.task_scheduler.add_task(
                str(img_path),
                priority=TaskPriority.NORMAL
            )

        return self.total_images

    def start(self, processor: Callable[[str], Dict[str, Any]]):
        """启动批量处理"""
        self.task_scheduler.set_processor(processor)

        def on_complete(task: Task):
            self.processed_images += 1
            if task.status == TaskStatus.FAILED:
                self.failed_images += 1

            progress = self.processed_images / self.total_images * 100 if self.total_images > 0 else 0
            logger.info(f"进度: {self.processed_images}/{self.total_images} ({progress:.1f}%), "
                       f"失败: {self.failed_images}")

        self.task_scheduler.set_callbacks(on_task_complete=on_complete)
        self.task_scheduler.start()

    def wait_completion(self, timeout: Optional[int] = None) -> bool:
        """
        等待所有任务完成

        Args:
            timeout: 超时时间（秒）

        Returns:
            是否全部完成
        """
        start_time = time.time()

        while self.task_scheduler.get_queue_status()["pending"] > 0:
            if timeout and (time.time() - start_time) > timeout:
                logger.warning("等待超时")
                return False
            time.sleep(1)

        self.task_scheduler.stop()
        logger.info(f"批量处理完成: 成功={self.processed_images - self.failed_images}, "
                   f"失败={self.failed_images}")
        return True


# ==================== 快捷函数 ====================

def create_schedule(image_paths: List[str], priority: TaskPriority = TaskPriority.NORMAL) -> List[Task]:
    """
    创建任务列表

    Args:
        image_paths: 图片路径列表
        priority: 优先级

    Returns:
        任务列表
    """
    return [
        Task(
            task_id=f"TASK-{int(time.time() * 1000)}-{i}",
            image_path=path,
            priority=priority
        )
        for i, path in enumerate(image_paths)
    ]


if __name__ == "__main__":
    # 测试代码
    import os

    # 创建测试任务
    tasks = create_schedule(["test1.jpg", "test2.jpg", "test3.jpg"])

    print("创建的任务:")
    for task in tasks:
        print(f"  {task.task_id}: {task.image_path}, 优先级: {task.priority.name}")

    # 测试调度器
    scheduler = TaskScheduler(max_workers=2)

    def mock_processor(image_path: str) -> Dict[str, Any]:
        print(f"处理: {image_path}")
        time.sleep(0.5)
        return {
            "image_path": image_path,
            "total_defects": 0,
            "severity_summary": {"critical": 0, "moderate": 0, "minor": 0}
        }

    scheduler.set_processor(mock_processor)
    scheduler.start()

    # 添加测试任务
    for i in range(5):
        scheduler.add_task(f"test_image_{i}.jpg", priority=TaskPriority.NORMAL)

    # 等待完成
    time.sleep(5)
    scheduler.stop()

    print("\n调度器状态:")
    print(scheduler.get_queue_status())

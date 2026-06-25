"""
硬件触发采集管理器
实现从硬件触发到图像采集的完整链路

功能:
1. 硬件信号监听（IO触发、传感器触发）
2. 图像采集控制
3. 触发链配置
4. 采集状态管理

使用示例:
    from trigger_manager import TriggerManager, TriggerType

    manager = TriggerManager()
    manager.add_trigger(TriggerType.IO_SIGNAL, pin=18)
    manager.start()

    # 或者使用回调
    manager.set_on_trigger_callback(on_image_captured)
"""

import time
import threading
import queue
from typing import Dict, Any, List, Optional, Callable
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
import logging
import json

logger = logging.getLogger(__name__)


class TriggerType(Enum):
    """触发类型"""
    IO_SIGNAL = "io_signal"       # GPIO/IO信号触发
    SENSOR_TRIGGER = "sensor"    # 传感器触发
    TIMER_TRIGGER = "timer"      # 定时触发
    SOFTWARE_TRIGGER = "software" # 软件触发
    MOTION_TRIGGER = "motion"    # 运动触发（到达特定位置）


class TriggerState(Enum):
    """触发器状态"""
    IDLE = "idle"
    ARMED = "armed"       # 待触发
    TRIGGERED = "triggered"  # 已触发
    ACQUIRING = "acquiring"  # 采集中
    ERROR = "error"


@dataclass
class TriggerConfig:
    """触发配置"""
    trigger_type: TriggerType
    enabled: bool = True
    debounce_ms: int = 100  # 防抖时间
    retrigger_delay_ms: int = 500  # 重复触发间隔
    max_rate_hz: float = 10.0  # 最大触发频率

    # IO信号配置
    io_pin: Optional[int] = None
    io_pull: str = "up"  # up/down/none
    io_edge: str = "rising"  # rising/falling/both

    # 传感器配置
    sensor_type: Optional[str] = None  # proximity/distance/color

    # 定时配置
    interval_ms: Optional[int] = None

    # 运动触发配置
    position_trigger: Optional[Dict[str, float]] = None


@dataclass
class TriggerEvent:
    """触发事件"""
    trigger_id: str
    trigger_type: TriggerType
    timestamp: str
    data: Dict[str, Any] = field(default_factory=dict)
    image_path: Optional[str] = None


class IOTrigger:
    """IO信号触发器（树莓派GPIO / 工业IO卡）"""

    def __init__(self, pin: int, pull: str = "up", edge: str = "rising"):
        self.pin = pin
        self.pull = pull
        self.edge = edge
        self.callbacks: List[Callable] = []
        self._running = False
        self._thread: Optional[threading.Thread] = None

        # 尝试导入GPIO库
        self._gpio = None
        try:
            import RPi.GPIO as GPIO
            self._gpio = GPIO
            self._setup_gpio()
        except ImportError:
            logger.warning("RPi.GPIO未安装，使用模拟模式")

    def _setup_gpio(self):
        """设置GPIO"""
        if self._gpio is None:
            return

        mode = self._gpio.BCM if hasattr(self._gpio, 'BCM') else None
        if mode:
            self._gpio.setmode(mode)

        pull_mode = {
            "up": self._gpio.PUD_UP,
            "down": self._gpio.PUD_DOWN,
            "none": self._gpio.PUD_OFF
        }.get(self.pull, self._gpio.PUD_OFF)

        edge_mode = {
            "rising": self._gpio.RISING,
            "falling": self._gpio.FALLING,
            "both": self._gpio.BOTH
        }.get(self.edge, self._gpio.RISING)

        self._gpio.setup(self.pin, self._gpio.IN, pull_up_down=pull_mode)

    def add_callback(self, callback: Callable):
        """添加回调函数"""
        self.callbacks.append(callback)

    def start(self):
        """启动监听"""
        if self._running:
            return

        self._running = True
        self._thread = threading.Thread(target=self._listen_loop, daemon=True)
        self._thread.start()
        logger.info(f"IO触发器启动: Pin {self.pin}")

    def stop(self):
        """停止监听"""
        self._running = False
        if self._thread:
            self._thread.join(timeout=2.0)
        logger.info(f"IO触发器停止: Pin {self.pin}")

    def _listen_loop(self):
        """监听循环"""
        last_trigger = 0

        while self._running:
            try:
                if self._gpio:
                    # 真实GPIO监听
                    # 使用轮询方式避免需要额外依赖
                    state = self._gpio.input(self.pin)

                    current_time = time.time() * 1000
                    if current_time - last_trigger > 100:  # 100ms轮询间隔
                        last_trigger = current_time

                        # 检测边沿
                        should_trigger = False
                        if self.edge == "rising" and state:
                            should_trigger = True
                        elif self.edge == "falling" and not state:
                            should_trigger = True
                        elif self.edge == "both":
                            should_trigger = True

                        if should_trigger:
                            self._on_trigger()

                else:
                    # 模拟模式：检测文件变化
                    time.sleep(0.1)

            except Exception as e:
                logger.error(f"IO监听异常: {e}")
                time.sleep(1)

    def _on_trigger(self):
        """触发回调"""
        for callback in self.callbacks:
            try:
                callback(self.pin)
            except Exception as e:
                logger.error(f"触发回调异常: {e}")


class SoftwareTrigger:
    """软件触发器"""

    def __init__(self):
        self.callbacks: List[Callable] = []

    def add_callback(self, callback: Callable):
        """添加回调函数"""
        self.callbacks.append(callback)

    def trigger(self, data: Optional[Dict[str, Any]] = None):
        """软件触发"""
        logger.info("软件触发")
        for callback in self.callbacks:
            try:
                callback(data or {})
            except Exception as e:
                logger.error(f"触发回调异常: {e}")


class TimerTrigger:
    """定时触发器"""

    def __init__(self, interval_ms: int):
        self.interval_ms = interval_ms
        self.callbacks: List[Callable] = []
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def add_callback(self, callback: Callable):
        """添加回调函数"""
        self.callbacks.append(callback)

    def start(self):
        """启动定时器"""
        if self._running:
            return

        self._running = True
        self._thread = threading.Thread(target=self._timer_loop, daemon=True)
        self._thread.start()
        logger.info(f"定时触发器启动: 间隔 {self.interval_ms}ms")

    def stop(self):
        """停止定时器"""
        self._running = False
        if self._thread:
            self._thread.join(timeout=2.0)
        logger.info("定时触发器停止")

    def _timer_loop(self):
        """定时循环"""
        while self._running:
            try:
                for callback in self.callbacks:
                    callback({"type": "timer", "timestamp": time.time()})

                time.sleep(self.interval_ms / 1000.0)

            except Exception as e:
                logger.error(f"定时触发异常: {e}")


class ImageAcquirer:
    """图像采集器"""

    def __init__(
        self,
        camera_type: str = "usb",
        camera_index: int = 0,
        resolution: tuple = (1920, 1080),
        capture_dir: str = "captures"
    ):
        self.camera_type = camera_type
        self.camera_index = camera_index
        self.resolution = resolution
        self.capture_dir = Path(capture_dir)
        self.capture_dir.mkdir(parents=True, exist_ok=True)

        self._camera = None
        self._initialize_camera()

    def _initialize_camera(self):
        """初始化相机"""
        try:
            if self.camera_type == "usb":
                import cv2
                self._camera = cv2.VideoCapture(self.camera_index)
                if self._camera.isOpened():
                    self._camera.set(cv2.CAP_PROP_FRAME_WIDTH, self.resolution[0])
                    self._camera.set(cv2.CAP_PROP_FRAME_HEIGHT, self.resolution[1])
                    logger.info(f"USB相机初始化成功: {self.resolution}")
                else:
                    logger.warning("USB相机未连接")

            elif self.camera_type == "rtsp":
                import cv2
                self._camera = cv2.VideoCapture(self.camera_index)
                logger.info("RTSP相机初始化成功")

        except ImportError:
            logger.warning("opencv-python未安装")

    def capture(self, metadata: Optional[Dict[str, Any]] = None) -> Optional[str]:
        """
        采集图像

        Args:
            metadata: 采集元数据

        Returns:
            图像保存路径
        """
        import cv2

        if self._camera is None or not self._camera.isOpened():
            logger.error("相机未初始化")
            return None

        try:
            ret, frame = self._camera.read()
            if not ret:
                logger.error("图像采集失败")
                return None

            # 生成文件名
            from datetime import datetime
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            filename = f"capture_{timestamp}.jpg"
            filepath = self.capture_dir / filename

            # 保存图像
            cv2.imwrite(str(filepath), frame, [cv2.IMWRITE_JPEG_QUALITY, 95])

            # 保存元数据
            if metadata:
                meta_path = filepath.with_suffix(".json")
                with open(meta_path, "w", encoding="utf-8") as f:
                    json.dump(metadata, f, ensure_ascii=False, indent=2)

            logger.info(f"图像采集成功: {filepath}")
            return str(filepath)

        except Exception as e:
            logger.error(f"图像采集异常: {e}")
            return None

    def close(self):
        """关闭相机"""
        if self._camera:
            self._camera.release()
            logger.info("相机已关闭")


class TriggerManager:
    """
    硬件触发管理器

    整合各种触发源和图像采集，实现完整的触发采集链路
    """

    def __init__(
        self,
        acquirer: Optional[ImageAcquirer] = None,
        agent_processor: Optional[Callable] = None
    ):
        """
        初始化触发管理器

        Args:
            acquirer: 图像采集器
            agent_processor: Agent处理函数（触发后自动处理）
        """
        self.acquirer = acquirer or ImageAcquirer()
        self.agent_processor = agent_processor

        # 触发器管理
        self.triggers: Dict[str, tuple] = {}  # trigger_id -> (config, trigger_obj)
        self.trigger_queue: queue.Queue = queue.Queue()
        self.event_history: List[TriggerEvent] = []
        self.max_history = 1000

        # 状态
        self._running = False
        self._processor_thread: Optional[threading.Thread] = None

        # 回调
        self._on_trigger_callback: Optional[Callable] = None
        self._on_image_captured_callback: Optional[Callable] = None
        self._on_detection_complete_callback: Optional[Callable] = None

        logger.info("TriggerManager 初始化完成")

    def add_trigger(self, config: TriggerConfig) -> str:
        """
        添加触发器

        Args:
            config: 触发配置

        Returns:
            触发器ID
        """
        trigger_id = f"trigger_{len(self.triggers)}"

        # 根据类型创建触发器
        if config.trigger_type == TriggerType.IO_SIGNAL:
            if config.io_pin is not None:
                trigger = IOTrigger(
                    pin=config.io_pin,
                    pull=config.io_pull,
                    edge=config.io_edge
                )
                trigger.add_callback(lambda d: self._on_trigger(trigger_id))

        elif config.trigger_type == TriggerType.SOFTWARE_TRIGGER:
            trigger = SoftwareTrigger()

        elif config.trigger_type == TriggerType.TIMER_TRIGGER:
            if config.interval_ms:
                trigger = TimerTrigger(config.interval_ms)
                trigger.add_callback(lambda d: self._on_trigger(trigger_id))

        else:
            trigger = SoftwareTrigger()

        self.triggers[trigger_id] = (config, trigger)
        logger.info(f"触发器已添加: {trigger_id}, 类型: {config.trigger_type.value}")

        return trigger_id

    def set_callbacks(
        self,
        on_trigger: Optional[Callable] = None,
        on_image_captured: Optional[Callable] = None,
        on_detection_complete: Optional[Callable] = None
    ):
        """设置回调函数"""
        self._on_trigger_callback = on_trigger
        self._on_image_captured_callback = on_image_captured
        self._on_detection_complete_callback = on_detection_complete

    def start(self):
        """启动触发管理器"""
        if self._running:
            return

        self._running = True

        # 启动所有触发器
        for trigger_id, (config, trigger) in self.triggers.items():
            if config.enabled and hasattr(trigger, 'start'):
                trigger.start()

        # 启动处理器线程
        self._processor_thread = threading.Thread(
            target=self._process_loop,
            daemon=True
        )
        self._processor_thread.start()

        logger.info("触发管理器已启动")

    def stop(self):
        """停止触发管理器"""
        self._running = False

        # 停止所有触发器
        for trigger_id, (config, trigger) in self.triggers.items():
            if hasattr(trigger, 'stop'):
                trigger.stop()

        if self._processor_thread:
            self._processor_thread.join(timeout=2.0)

        self.acquirer.close()
        logger.info("触发管理器已停止")

    def software_trigger(self, data: Optional[Dict] = None):
        """软件触发"""
        for trigger_id, (config, trigger) in self.triggers.items():
            if config.trigger_type == TriggerType.SOFTWARE_TRIGGER:
                if isinstance(trigger, SoftwareTrigger):
                    trigger.trigger(data)

    def _on_trigger(self, trigger_id: str):
        """触发回调"""
        logger.info(f"触发事件: {trigger_id}")

        # 创建触发事件
        event = TriggerEvent(
            trigger_id=trigger_id,
            trigger_type=self.triggers[trigger_id][0].trigger_type,
            timestamp=time.strftime("%Y-%m-%d %H:%M:%S")
        )

        # 记录历史
        self.event_history.append(event)
        if len(self.event_history) > self.max_history:
            self.event_history = self.event_history[-self.max_history:]

        # 放入队列
        self.trigger_queue.put(event)

        # 回调
        if self._on_trigger_callback:
            try:
                self._on_trigger_callback(event)
            except Exception as e:
                logger.error(f"触发回调异常: {e}")

    def _process_loop(self):
        """处理循环"""
        while self._running:
            try:
                # 从队列获取事件
                try:
                    event = self.trigger_queue.get(timeout=0.5)
                except queue.Empty:
                    continue

                # 采集图像
                image_path = self.acquirer.capture({
                    "trigger_id": event.trigger_id,
                    "timestamp": event.timestamp
                })

                if image_path:
                    event.image_path = image_path

                    # 回调：图像已采集
                    if self._on_image_captured_callback:
                        try:
                            self._on_image_captured_callback(event)
                        except Exception as e:
                            logger.error(f"图像采集回调异常: {e}")

                    # Agent处理
                    if self.agent_processor:
                        result = self.agent_processor(image_path)

                        # 回调：检测完成
                        if self._on_detection_complete_callback:
                            try:
                                self._on_detection_complete_callback(event, result)
                            except Exception as e:
                                logger.error(f"检测完成回调异常: {e}")

                self.trigger_queue.task_done()

            except Exception as e:
                logger.error(f"处理循环异常: {e}")
                time.sleep(1)

    def get_status(self) -> Dict[str, Any]:
        """获取状态"""
        return {
            "running": self._running,
            "trigger_count": len(self.triggers),
            "queue_size": self.trigger_queue.qsize(),
            "history_count": len(self.event_history),
            "acquirer_type": self.acquirer.camera_type if self.acquirer else None
        }

    def get_history(self, limit: int = 100) -> List[Dict]:
        """获取历史事件"""
        history = self.event_history[-limit:]
        return [
            {
                "trigger_id": e.trigger_id,
                "trigger_type": e.trigger_type.value,
                "timestamp": e.timestamp,
                "image_path": e.image_path
            }
            for e in history
        ]


# ==================== 快捷函数 ====================

def create_trigger_manager(
    camera_type: str = "usb",
    camera_index: int = 0,
    trigger_type: str = "software"
) -> TriggerManager:
    """
    创建触发管理器

    Args:
        camera_type: 相机类型 (usb/rtsp)
        camera_index: 相机索引
        trigger_type: 触发类型 (software/io/timer)

    Returns:
        触发管理器实例
    """
    acquirer = ImageAcquirer(camera_type=camera_type, camera_index=camera_index)

    manager = TriggerManager(acquirer=acquirer)

    # 添加触发器
    if trigger_type == "software":
        manager.add_trigger(TriggerConfig(
            trigger_type=TriggerType.SOFTWARE_TRIGGER
        ))
    elif trigger_type == "timer":
        manager.add_trigger(TriggerConfig(
            trigger_type=TriggerType.TIMER_TRIGGER,
            interval_ms=1000  # 1秒
        ))
    elif trigger_type == "io":
        manager.add_trigger(TriggerConfig(
            trigger_type=TriggerType.IO_SIGNAL,
            io_pin=18
        ))

    return manager


if __name__ == "__main__":
    # 测试代码
    print("测试触发管理器...")

    # 创建管理器
    manager = create_trigger_manager(camera_type="usb", trigger_type="software")

    # 设置回调
    def on_trigger(event):
        print(f"触发: {event.trigger_id}")

    def on_image(image_path):
        print(f"图像: {image_path}")

    manager.set_callbacks(
        on_trigger=on_trigger,
        on_image_captured=on_image
    )

    # 启动
    manager.start()

    # 软件触发测试
    print("发送软件触发...")
    manager.software_trigger()

    time.sleep(2)

    # 停止
    manager.stop()

    print("\n状态:")
    print(manager.get_status())

"""
边缘算力优化模块
针对边缘设备（Jetson Nano、Jetson Xavier NX、RK3588等）的优化

功能:
1. 设备资源监控
2. 自适应推理策略
3. 低功耗模式
4. 内存优化

使用示例:
    from edge_optimizer import EdgeOptimizer, ResourceMonitor

    optimizer = EdgeOptimizer(device="jetson")
    optimizer.optimize_for_edge()

    # 或使用上下文管理器
    with EdgeOptimizer() as opt:
        result = opt.detect(image)
"""

import os
import sys
import time
import psutil
import logging
from typing import Dict, Any, Optional, List, Callable
from dataclasses import dataclass
from enum import Enum
import threading
import subprocess

logger = logging.getLogger(__name__)


class DeviceType(Enum):
    """设备类型"""
    JETSON_NANO = "jetson_nano"
    JETSON_XAVIER = "jetson_xavier"
    RK3588 = "rk3588"
    RASPBERRY_PI = "raspberry_pi"
    GENERIC_X86 = "generic_x86"
    GENERIC_ARM = "generic_arm"


@dataclass
class ResourceStats:
    """资源统计"""
    cpu_percent: float
    memory_percent: float
    memory_used_mb: float
    memory_total_mb: float
    gpu_percent: Optional[float] = None
    temperature: Optional[float] = None
    timestamp: float = 0.0

    def is_under_pressure(self) -> bool:
        """是否处于资源压力"""
        return (
            self.cpu_percent > 80 or
            self.memory_percent > 85 or
            (self.temperature and self.temperature > 80)
        )

    def can_run_inference(self) -> bool:
        """是否可以运行推理"""
        return (
            self.cpu_percent < 95 and
            self.memory_percent < 90 and
            (not self.temperature or self.temperature < 85)
        )


class ResourceMonitor:
    """
    边缘设备资源监控器

    监控CPU、内存、GPU、温度等资源使用情况
    """

    def __init__(self, device_type: DeviceType = DeviceType.GENERIC_X86):
        self.device_type = device_type
        self.monitoring = False
        self.monitor_thread: Optional[threading.Thread] = None
        self.stats_history: List[ResourceStats] = []
        self.max_history = 1000
        self.callbacks: List[Callable] = []

    def start(self, interval: float = 1.0):
        """启动监控"""
        if self.monitoring:
            return

        self.monitoring = True
        self.monitor_thread = threading.Thread(
            target=self._monitor_loop,
            args=(interval,),
            daemon=True
        )
        self.monitor_thread.start()
        logger.info(f"资源监控已启动, 设备: {self.device_type.value}")

    def stop(self):
        """停止监控"""
        self.monitoring = False
        if self.monitor_thread:
            self.monitor_thread.join(timeout=2.0)
        logger.info("资源监控已停止")

    def add_callback(self, callback: Callable[[ResourceStats], None]):
        """添加监控回调"""
        self.callbacks.append(callback)

    def _monitor_loop(self, interval: float):
        """监控循环"""
        while self.monitoring:
            try:
                stats = self._collect_stats()
                self.stats_history.append(stats)

                if len(self.stats_history) > self.max_history:
                    self.stats_history = self.stats_history[-self.max_history:]

                # 触发回调
                for callback in self.callbacks:
                    try:
                        callback(stats)
                    except Exception as e:
                        logger.error(f"监控回调异常: {e}")

            except Exception as e:
                logger.error(f"资源监控异常: {e}")

            time.sleep(interval)

    def _collect_stats(self) -> ResourceStats:
        """收集资源统计"""
        # CPU使用率
        cpu_percent = psutil.cpu_percent(interval=0.1)

        # 内存使用
        mem = psutil.virtual_memory()
        memory_percent = mem.percent
        memory_used = mem.used / (1024 * 1024)  # MB
        memory_total = mem.total / (1024 * 1024)  # MB

        # GPU使用率（NVIDIA设备）
        gpu_percent = None
        temperature = None

        if self.device_type in [DeviceType.JETSON_NANO, DeviceType.JETSON_XAVIER]:
            gpu_percent, temperature = self._get_jetson_stats()
        elif self._is_nvidia_device():
            gpu_percent = self._get_nvidia_gpu_usage()

        return ResourceStats(
            cpu_percent=cpu_percent,
            memory_percent=memory_percent,
            memory_used_mb=memory_used,
            memory_total_mb=memory_total,
            gpu_percent=gpu_percent,
            temperature=temperature,
            timestamp=time.time()
        )

    def _get_jetson_stats(self) -> tuple:
        """获取Jetson设备统计"""
        try:
            # GPU使用率
            result = subprocess.run(
                ["tegrastats", "--interval", "100"],
                capture_output=True,
                text=True,
                timeout=1
            )

            gpu_percent = 0.0
            temperature = 0.0

            if result.returncode == 0:
                output = result.stdout
                # 解析tegrastats输出
                for line in output.split('\n'):
                    if 'GR3D' in line:
                        parts = line.split()
                        for i, p in enumerate(parts):
                            if 'GR3D' in p and i + 1 < len(parts):
                                gpu_percent = float(parts[i + 1].rstrip('%'))
                    if 'thermal' in line:
                        parts = line.split()
                        for p in parts:
                            if 'C' in p:
                                temperature = float(p.rstrip('C'))

            return gpu_percent, temperature

        except Exception as e:
            logger.debug(f"Jetson stats获取失败: {e}")
            return None, None

    def _get_nvidia_gpu_usage(self) -> Optional[float]:
        """获取NVIDIA GPU使用率"""
        try:
            result = subprocess.run(
                ["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
                capture_output=True,
                text=True,
                timeout=1
            )
            if result.returncode == 0:
                return float(result.stdout.strip())
        except:
            pass
        return None

    def _is_nvidia_device(self) -> bool:
        """检查是否为NVIDIA设备"""
        try:
            result = subprocess.run(
                ["nvidia-smi"],
                capture_output=True,
                timeout=1
            )
            return result.returncode == 0
        except:
            return False

    def get_current_stats(self) -> Optional[ResourceStats]:
        """获取当前资源统计"""
        if self.stats_history:
            return self.stats_history[-1]
        return None

    def get_average_stats(self, duration: float = 60.0) -> ResourceStats:
        """获取平均资源统计"""
        now = time.time()
        recent = [s for s in self.stats_history if now - s.timestamp <= duration]

        if not recent:
            return ResourceStats(
                cpu_percent=0, memory_percent=0,
                memory_used_mb=0, memory_total_mb=0
            )

        return ResourceStats(
            cpu_percent=sum(s.cpu_percent for s in recent) / len(recent),
            memory_percent=sum(s.memory_percent for s in recent) / len(recent),
            memory_used_mb=sum(s.memory_used_mb for s in recent) / len(recent),
            memory_total_mb=recent[-1].memory_total_mb,
            gpu_percent=sum(s.gpu_percent for s in recent) / len(recent)
                if all(s.gpu_percent for s in recent) else None,
            temperature=sum(s.temperature for s in recent) / len(recent)
                if all(s.temperature for s in recent) else None
        )


class EdgeOptimizer:
    """
    边缘推理优化器

    根据设备资源状态自适应调整推理参数
    """

    # 预设的推理配置
    PRESETS = {
        DeviceType.JETSON_NANO: {
            "model_size": "small",  # yolo11n
            "input_size": 416,
            "batch_size": 1,
            "use_fp16": True,
            "use_tensorrt": True,
            "max_workers": 2
        },
        DeviceType.JETSON_XAVIER: {
            "model_size": "medium",  # yolo11m
            "input_size": 640,
            "batch_size": 2,
            "use_fp16": True,
            "use_tensorrt": True,
            "max_workers": 4
        },
        DeviceType.RK3588: {
            "model_size": "small",
            "input_size": 416,
            "batch_size": 1,
            "use_fp16": True,
            "use_tensorrt": False,
            "use_rknn": True,
            "max_workers": 2
        },
        DeviceType.GENERIC_X86: {
            "model_size": "medium",
            "input_size": 640,
            "batch_size": 1,
            "use_fp16": False,
            "use_tensorrt": False,
            "max_workers": 4
        }
    }

    def __init__(
        self,
        device: str = "auto",
        monitor_interval: float = 1.0
    ):
        """
        初始化边缘优化器

        Args:
            device: 设备类型，可选值: jetson_nano, jetson_xavier, rk3588, auto
            monitor_interval: 监控间隔（秒）
        """
        self.device_type = self._detect_device(device)
        self.monitor = ResourceMonitor(self.device_type)
        self.current_config = self.PRESETS.get(self.device_type, self.PRESETS[DeviceType.GENERIC_X86]).copy()

        # 低功耗模式
        self.low_power_mode = False
        self._original_config = self.current_config.copy()

        logger.info(f"EdgeOptimizer 初始化: 设备={self.device_type.value}")

    def _detect_device(self, device: str) -> DeviceType:
        """检测设备类型"""
        if device != "auto":
            device_map = {
                "jetson_nano": DeviceType.JETSON_NANO,
                "jetson_xavier": DeviceType.JETSON_XAVIER,
                "jetson": DeviceType.JETSON_XAVIER,
                "rk3588": DeviceType.RK3588,
                "raspberry_pi": DeviceType.RASPBERRY_PI,
            }
            return device_map.get(device, DeviceType.GENERIC_X86)

        # 自动检测
        if self._is_jetson():
            if "nano" in subprocess.run("cat /proc/device-tree/model", capture_output=True, text=True).stdout.lower():
                return DeviceType.JETSON_NANO
            return DeviceType.JETSON_XAVIER

        if self._is_rk3588():
            return DeviceType.RK3588

        return DeviceType.GENERIC_X86

    def _is_jetson(self) -> bool:
        """检测是否为Jetson设备"""
        return os.path.exists("/proc/device-tree/model") and "jetson" in open("/proc/device-tree/model").read().lower()

    def _is_rk3588(self) -> bool:
        """检测是否为RK3588设备"""
        return os.path.exists("/proc/device-tree/model") and "rk3588" in open("/proc/device-tree/model").read().lower()

    def optimize_for_edge(self):
        """应用边缘优化配置"""
        self.monitor.start()
        logger.info(f"边缘优化已应用: {self.current_config}")
        return self.current_config

    def get_inference_config(self) -> Dict[str, Any]:
        """
        获取当前推理配置

        根据资源状态动态调整配置
        """
        stats = self.monitor.get_current_stats()

        if stats and stats.is_under_pressure():
            logger.warning(f"设备资源压力大: CPU={stats.cpu_percent:.1f}%, MEM={stats.memory_percent:.1f}%")
            return self._get_low_resource_config()
        elif self.low_power_mode:
            return self._get_low_power_config()

        return self.current_config

    def _get_low_resource_config(self) -> Dict[str, Any]:
        """低资源配置"""
        return {
            **self.current_config,
            "input_size": 320,
            "batch_size": 1,
            "use_fp16": True,
            "skip_frames": 2  # 每3帧检测1帧
        }

    def _get_low_power_config(self) -> Dict[str, Any]:
        """低功耗配置"""
        return {
            **self.current_config,
            "input_size": 416,
            "batch_size": 1,
            "use_fp16": True,
            "max_workers": 1
        }

    def enable_low_power_mode(self):
        """启用低功耗模式"""
        self.low_power_mode = True
        logger.info("低功耗模式已启用")

    def disable_low_power_mode(self):
        """禁用低功耗模式"""
        self.low_power_mode = False
        logger.info("低功耗模式已禁用")

    def adjust_confidence_threshold(self, base_threshold: float = 0.25) -> float:
        """
        根据资源状态动态调整置信度阈值

        Args:
            base_threshold: 基础阈值

        Returns:
            调整后的阈值
        """
        stats = self.monitor.get_current_stats()

        if not stats:
            return base_threshold

        # 资源紧张时提高阈值，减少误检
        if stats.cpu_percent > 80:
            return min(base_threshold + 0.1, 0.4)
        elif stats.cpu_percent > 60:
            return min(base_threshold + 0.05, 0.35)

        return base_threshold

    def __enter__(self):
        """上下文管理器入口"""
        self.optimize_for_edge()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """上下文管理器退出"""
        self.monitor.stop()

    def get_status(self) -> Dict[str, Any]:
        """获取优化器状态"""
        stats = self.monitor.get_current_stats()
        return {
            "device_type": self.device_type.value,
            "config": self.current_config,
            "low_power_mode": self.low_power_mode,
            "resources": stats.to_dict() if stats else None
        }


class AdaptiveInferenceController:
    """
    自适应推理控制器

    根据设备状态动态调整推理策略
    """

    def __init__(self, optimizer: EdgeOptimizer):
        self.optimizer = optimizer
        self.frame_count = 0
        self.last_detection_time = 0
        self.skip_counter = 0

    def should_detect(self) -> bool:
        """
        判断当前帧是否应该进行检测

        Returns:
            是否检测
        """
        config = self.optimizer.get_inference_config()

        # 检查是否需要跳帧
        skip_frames = config.get("skip_frames", 0)
        if skip_frames > 0:
            self.skip_counter += 1
            if self.skip_counter >= skip_frames:
                self.skip_counter = 0
                return True
            return False

        return True

    def get_inference_params(self) -> Dict[str, Any]:
        """获取推理参数"""
        config = self.optimizer.get_inference_config()

        return {
            "conf": self.optimizer.adjust_confidence_threshold(),
            "iou": 0.45,
            "imgsz": config.get("input_size", 640),
            "half": config.get("use_fp16", False),
            "device": config.get("device", "0")
        }

    def on_detection_complete(self, processing_time: float):
        """检测完成回调"""
        self.last_detection_time = processing_time
        self.frame_count += 1

        # 如果处理时间过长，下次跳帧
        if processing_time > 0.1:  # 超过100ms
            logger.info(f"推理耗时较长: {processing_time*1000:.1f}ms, 启用跳帧")


# ==================== 快捷函数 ====================

def detect_device() -> str:
    """快速检测设备类型"""
    if os.path.exists("/proc/device-tree/model"):
        model = open("/proc/device-tree/model").read().lower()
        if "jetson" in model:
            return "jetson"
        if "rk3588" in model:
            return "rk3588"

    try:
        subprocess.run(["nvidia-smi"], capture_output=True, timeout=1)
        return "gpu"
    except:
        pass

    return "cpu"


def get_optimal_config(device: str = "auto") -> Dict[str, Any]:
    """获取最优配置"""
    optimizer = EdgeOptimizer(device)
    return optimizer.get_inference_config()


if __name__ == "__main__":
    # 测试代码
    print("设备检测:", detect_device())

    # 创建优化器
    optimizer = EdgeOptimizer()

    print("\n设备类型:", optimizer.device_type.value)
    print("优化配置:", optimizer.current_config)

    # 启动监控
    optimizer.optimize_for_edge()

    # 获取当前状态
    time.sleep(2)
    print("\n当前资源:")
    stats = optimizer.monitor.get_current_stats()
    if stats:
        print(f"  CPU: {stats.cpu_percent:.1f}%")
        print(f"  内存: {stats.memory_percent:.1f}% ({stats.memory_used_mb:.0f}/{stats.memory_total_mb:.0f} MB)")

    optimizer.monitor.stop()

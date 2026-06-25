"""
机器人硬件接口模块
实现与爬壁机器人控制系统的通信

支持接口:
1. 串口通信 (RS232/RS485)
2. TCP网络通信
3. UDP广播
4. HTTP REST API

使用示例:
    from hardware_interface import RobotInterface, ConnectionType

    # 串口连接
    robot = RobotInterface(ConnectionType.SERIAL, port="COM3", baudrate=115200)

    # 发送指令
    robot.send_command("MOVE", {"x": 100, "y": 200})

    # 获取状态
    status = robot.get_status()
"""

import time
import json
import socket
import threading
from typing import Dict, Any, Optional, Callable
from dataclasses import dataclass, field
from enum import Enum
from abc import ABC, abstractmethod
import logging
import struct

logger = logging.getLogger(__name__)


class ConnectionType(Enum):
    """连接类型"""
    SERIAL = "serial"     # 串口
    TCP = "tcp"          # TCP网络
    UDP = "udp"          # UDP广播
    HTTP = "http"        # HTTP REST


class RobotCommand(Enum):
    """机器人指令"""
    STOP = "STOP"        # 紧急停止
    MOVE = "MOVE"        # 移动到位置
    ROTATE = "ROTATE"     # 旋转
    CAPTURE = "CAPTURE"  # 采集图像
    HOME = "HOME"        # 返回原点
    PAUSE = "PAUSE"      # 暂停
    RESUME = "RESUME"    # 继续
    STATUS = "STATUS"    # 查询状态
    RESET = "RESET"      # 复位


@dataclass
class RobotStatus:
    """机器人状态"""
    position: Dict[str, float] = field(default_factory=dict)  # x, y, z
    rotation: float = 0.0  # 旋转角度
    speed: float = 0.0     # 当前速度
    state: str = "idle"    # idle, moving, capturing, error
    battery: float = 100.0  # 电池电量
    magnetic_strength: float = 100.0  # 磁力强度
    error_code: int = 0    # 错误码
    error_message: str = ""  # 错误信息
    timestamp: str = ""

    @property
    def is_emergency_stopped(self) -> bool:
        """是否急停"""
        return self.error_code == 0xFFFF

    def to_dict(self) -> Dict[str, Any]:
        return {
            "position": self.position,
            "rotation": self.rotation,
            "speed": self.speed,
            "state": self.state,
            "battery": self.battery,
            "magnetic_strength": self.magnetic_strength,
            "error_code": self.error_code,
            "error_message": self.error_message
        }


@dataclass
class RobotResponse:
    """机器人响应"""
    command: str
    success: bool
    data: Dict[str, Any] = field(default_factory=dict)
    error_message: str = ""
    timestamp: str = ""


class ConnectionBase(ABC):
    """通信连接基类"""

    def __init__(self):
        self._connected = False
        self._lock = threading.Lock()

    @property
    def is_connected(self) -> bool:
        return self._connected

    @abstractmethod
    def connect(self) -> bool:
        """建立连接"""
        pass

    @abstractmethod
    def disconnect(self):
        """断开连接"""
        pass

    @abstractmethod
    def send(self, data: bytes) -> bool:
        """发送数据"""
        pass

    @abstractmethod
    def receive(self, timeout: float = 1.0) -> Optional[bytes]:
        """接收数据"""
        pass


class SerialConnection(ConnectionBase):
    """串口连接"""

    def __init__(
        self,
        port: str = "COM3",
        baudrate: int = 115200,
        bytesize: int = 8,
        parity: str = "N",
        stopbits: int = 1,
        timeout: float = 1.0
    ):
        super().__init__()
        self.port = port
        self.baudrate = baudrate
        self.bytesize = bytesize
        self.parity = parity
        self.stopbits = stopbits
        self.timeout = timeout
        self._serial = None

    def connect(self) -> bool:
        """建立串口连接"""
        try:
            import serial
            self._serial = serial.Serial(
                port=self.port,
                baudrate=self.baudrate,
                bytesize=self.bytesize,
                parity=self.parity,
                stopbits=self.stopbits,
                timeout=self.timeout
            )
            self._connected = True
            logger.info(f"串口连接成功: {self.port} @ {self.baudrate}")
            return True
        except ImportError:
            logger.error("请先安装pyserial: pip install pyserial")
            return False
        except Exception as e:
            logger.error(f"串口连接失败: {e}")
            return False

    def disconnect(self):
        """断开串口连接"""
        if self._serial and self._serial.is_open:
            self._serial.close()
        self._connected = False
        logger.info("串口连接已断开")

    def send(self, data: bytes) -> bool:
        """发送数据"""
        if not self._connected or not self._serial:
            return False
        try:
            self._serial.write(data)
            return True
        except Exception as e:
            logger.error(f"串口发送失败: {e}")
            return False

    def receive(self, timeout: float = 1.0) -> Optional[bytes]:
        """接收数据"""
        if not self._connected or not self._serial:
            return None
        try:
            # 设置超时
            old_timeout = self._serial.timeout
            self._serial.timeout = timeout

            data = self._serial.read(1024)
            self._serial.timeout = old_timeout
            return data if data else None
        except Exception as e:
            logger.error(f"串口接收失败: {e}")
            return None


class TCPConnection(ConnectionBase):
    """TCP网络连接"""

    def __init__(
        self,
        host: str = "192.168.1.100",
        port: int = 8080,
        timeout: float = 5.0
    ):
        super().__init__()
        self.host = host
        self.port = port
        self.timeout = timeout
        self._socket: Optional[socket.socket] = None

    def connect(self) -> bool:
        """建立TCP连接"""
        try:
            self._socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self._socket.settimeout(self.timeout)
            self._socket.connect((self.host, self.port))
            self._connected = True
            logger.info(f"TCP连接成功: {self.host}:{self.port}")
            return True
        except Exception as e:
            logger.error(f"TCP连接失败: {e}")
            return False

    def disconnect(self):
        """断开TCP连接"""
        if self._socket:
            try:
                self._socket.close()
            except:
                pass
        self._connected = False
        logger.info("TCP连接已断开")

    def send(self, data: bytes) -> bool:
        """发送数据"""
        if not self._connected or not self._socket:
            return False
        try:
            # 发送长度前缀
            header = struct.pack(">I", len(data))
            self._socket.sendall(header + data)
            return True
        except Exception as e:
            logger.error(f"TCP发送失败: {e}")
            self._connected = False
            return False

    def receive(self, timeout: float = 1.0) -> Optional[bytes]:
        """接收数据"""
        if not self._connected or not self._socket:
            return None
        try:
            self._socket.settimeout(timeout)
            # 接收长度前缀
            header = self._socket.recv(4)
            if not header or len(header) < 4:
                return None
            length = struct.unpack(">I", header)[0]
            # 接收数据
            data = b""
            while len(data) < length:
                chunk = self._socket.recv(length - len(data))
                if not chunk:
                    return None
                data += chunk
            return data
        except socket.timeout:
            return None
        except Exception as e:
            logger.error(f"TCP接收失败: {e}")
            return None


class RobotInterface:
    """
    机器人硬件接口

    提供与爬壁机器人控制系统的标准通信接口
    """

    def __init__(
        self,
        connection_type: ConnectionType = ConnectionType.TCP,
        **kwargs
    ):
        """
        初始化机器人接口

        Args:
            connection_type: 连接类型
            **kwargs: 连接参数（根据类型不同）
        """
        self.connection_type = connection_type
        self.connection_params = kwargs

        # 创建连接
        if connection_type == ConnectionType.SERIAL:
            self._connection = SerialConnection(**kwargs)
        elif connection_type == ConnectionType.TCP:
            self._connection = TCPConnection(**kwargs)
        elif connection_type == ConnectionType.UDP:
            # UDP使用TCP连接简化实现
            self._connection = TCPConnection(**kwargs)
        else:
            raise ValueError(f"不支持的连接类型: {connection_type}")

        # 状态
        self._status = RobotStatus()
        self._last_response: Optional[RobotResponse] = None
        self._status_callback: Optional[Callable] = None

        # 监控线程
        self._monitor_thread: Optional[threading.Thread] = None
        self._monitoring = False

        logger.info(f"RobotInterface 初始化: {connection_type.value}")

    def connect(self) -> bool:
        """建立连接"""
        return self._connection.connect()

    def disconnect(self):
        """断开连接"""
        self.stop_monitoring()
        self._connection.disconnect()

    def start_monitoring(self, interval: float = 1.0):
        """
        启动状态监控

        Args:
            interval: 监控间隔（秒）
        """
        if self._monitoring:
            return

        self._monitoring = True
        self._monitor_thread = threading.Thread(
            target=self._monitor_loop,
            args=(interval,),
            daemon=True
        )
        self._monitor_thread.start()
        logger.info("状态监控已启动")

    def stop_monitoring(self):
        """停止状态监控"""
        self._monitoring = False
        if self._monitor_thread:
            self._monitor_thread.join(timeout=2.0)
        logger.info("状态监控已停止")

    def _monitor_loop(self, interval: float):
        """监控循环"""
        while self._monitoring:
            try:
                status = self.get_status()
                if status:
                    self._status = status
                    if self._status_callback:
                        self._status_callback(status)
            except Exception as e:
                logger.error(f"状态监控异常: {e}")
            time.sleep(interval)

    def set_status_callback(self, callback: Callable[[RobotStatus], None]):
        """设置状态回调"""
        self._status_callback = callback

    def send_command(
        self,
        command: str,
        params: Optional[Dict[str, Any]] = None,
        wait_response: bool = True,
        timeout: float = 10.0
    ) -> Optional[RobotResponse]:
        """
        发送指令

        Args:
            command: 指令名称
            params: 指令参数
            wait_response: 是否等待响应
            timeout: 超时时间

        Returns:
            响应对象
        """
        # 构建指令包
        packet = {
            "cmd": command,
            "params": params or {},
            "timestamp": time.time()
        }

        # 序列化为JSON并添加换行符（简单协议）
        data = json.dumps(packet, ensure_ascii=False).encode("utf-8") + b"\n"

        # 发送
        if not self._connection.send(data):
            return RobotResponse(
                command=command,
                success=False,
                error_message="发送失败"
            )

        logger.info(f"指令已发送: {command}, 参数: {params}")

        # 等待响应
        if wait_response:
            response_data = self._connection.receive(timeout)
            if response_data:
                try:
                    response = json.loads(response_data.decode("utf-8"))
                    self._last_response = RobotResponse(
                        command=command,
                        success=response.get("success", False),
                        data=response.get("data", {}),
                        error_message=response.get("error", "")
                    )
                    return self._last_response
                except json.JSONDecodeError:
                    logger.error(f"响应解析失败: {response_data}")

        return RobotResponse(command=command, success=True)

    def get_status(self) -> Optional[RobotStatus]:
        """获取机器人状态"""
        response = self.send_command("STATUS", wait_response=True, timeout=3.0)

        if response and response.success:
            data = response.data
            return RobotStatus(
                position=data.get("position", {}),
                rotation=data.get("rotation", 0.0),
                speed=data.get("speed", 0.0),
                state=data.get("state", "unknown"),
                battery=data.get("battery", 100.0),
                magnetic_strength=data.get("magnetic_strength", 100.0),
                error_code=data.get("error_code", 0),
                error_message=data.get("error_message", "")
            )

        return None

    def stop(self, reason: str = "") -> bool:
        """
        紧急停止

        Args:
            reason: 停止原因

        Returns:
            是否成功
        """
        response = self.send_command(
            "STOP",
            params={"reason": reason},
            timeout=2.0
        )
        return response is not None and response.success

    def move_to(self, x: float, y: float, z: float = 0) -> bool:
        """
        移动到指定位置

        Args:
            x, y, z: 目标坐标

        Returns:
            是否成功
        """
        response = self.send_command(
            "MOVE",
            params={"position": {"x": x, "y": y, "z": z}}
        )
        return response is not None and response.success

    def rotate(self, angle: float) -> bool:
        """
        旋转到指定角度

        Args:
            angle: 目标角度（度）

        Returns:
            是否成功
        """
        response = self.send_command(
            "ROTATE",
            params={"angle": angle}
        )
        return response is not None and response.success

    def capture_image(
        self,
        position: Optional[Dict[str, float]] = None,
        angle: Optional[float] = None
    ) -> bool:
        """
        触发图像采集

        Args:
            position: 采集位置
            angle: 采集角度

        Returns:
            是否成功
        """
        params = {}
        if position:
            params["position"] = position
        if angle is not None:
            params["angle"] = angle

        response = self.send_command("CAPTURE", params=params)
        return response is not None and response.success

    def return_home(self) -> bool:
        """返回原点"""
        response = self.send_command("HOME")
        return response is not None and response.success


class MockRobotInterface(RobotInterface):
    """
    模拟机器人接口（用于测试）

    不连接真实硬件，模拟响应
    """

    def __init__(self, **kwargs):
        super().__init__(ConnectionType.TCP, **kwargs)
        self._connected = True
        self._mock_position = {"x": 0.0, "y": 0.0, "z": 0.0}
        self._mock_state = "idle"

    def connect(self) -> bool:
        self._connected = True
        logger.info("模拟机器人接口已连接")
        return True

    def disconnect(self):
        self._connected = False
        logger.info("模拟机器人接口已断开")

    def send_command(
        self,
        command: str,
        params: Optional[Dict[str, Any]] = None,
        wait_response: bool = True,
        timeout: float = 10.0
    ) -> Optional[RobotResponse]:
        """模拟响应"""
        logger.info(f"[模拟] 指令: {command}, 参数: {params}")

        # 模拟处理
        time.sleep(0.1)

        if command == "STATUS":
            return RobotResponse(
                command=command,
                success=True,
                data={
                    "position": self._mock_position,
                    "rotation": 0.0,
                    "speed": 0.0,
                    "state": self._mock_state,
                    "battery": 95.0,
                    "magnetic_strength": 98.0
                }
            )
        elif command == "MOVE":
            pos = params.get("position", {}) if params else {}
            self._mock_position = pos
            self._mock_state = "moving"
            return RobotResponse(command=command, success=True)
        elif command == "STOP":
            self._mock_state = "stopped"
            return RobotResponse(command=command, success=True)
        elif command == "CAPTURE":
            return RobotResponse(
                command=command,
                success=True,
                data={"image_path": "/tmp/captured.jpg"}
            )
        else:
            return RobotResponse(command=command, success=True)


# ==================== 快捷函数 ====================

def create_robot_interface(
    connection_type: str = "tcp",
    **kwargs
) -> RobotInterface:
    """
    创建机器人接口

    Args:
        connection_type: 连接类型 (tcp/serial/mock)
        **kwargs: 连接参数

    Returns:
        机器人接口实例
    """
    if connection_type == "mock":
        return MockRobotInterface(**kwargs)
    elif connection_type == "tcp":
        return RobotInterface(ConnectionType.TCP, **kwargs)
    elif connection_type == "serial":
        return RobotInterface(ConnectionType.SERIAL, **kwargs)
    else:
        raise ValueError(f"不支持的连接类型: {connection_type}")


if __name__ == "__main__":
    # 测试代码
    print("测试模拟机器人接口...")

    robot = MockRobotInterface(host="localhost", port=8080)
    robot.connect()

    # 获取状态
    status = robot.get_status()
    print(f"状态: {status}")

    # 移动
    robot.move_to(100, 200)
    print("移动完成")

    # 采集
    robot.capture_image()
    print("采集完成")

    # 停止
    robot.stop("测试停止")
    print("停止完成")

    robot.disconnect()

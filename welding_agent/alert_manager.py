"""
告警推送模块
支持多种告警渠道：钉钉、企业微信、邮件、短信、本地日志

告警级别:
- CRITICAL: 严重告警（裂纹、未熔合等），立即通知
- WARNING: 警告（气孔、焊瘤等），需要关注
- INFO: 信息性通知

使用示例:
    from alert_manager import AlertManager, AlertChannel

    manager = AlertManager()
    manager.add_dingtalk(webhook_url="https://oapi.dingtalk.com/...", secret="...")
    manager.send_alert(detection_result)
"""

import time
import json
import hashlib
import hmac
import base64
import urllib.parse
from typing import Dict, Any, List, Optional, Callable
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
import logging
import threading

logger = logging.getLogger(__name__)


class AlertLevel(Enum):
    """告警级别"""
    CRITICAL = "critical"   # 严重，立即通知
    WARNING = "warning"     # 警告，需要关注
    INFO = "info"          # 信息
    SUCCESS = "success"    # 成功/恢复


@dataclass
class AlertMessage:
    """告警消息"""
    level: AlertLevel
    title: str
    content: str
    data: Dict[str, Any] = field(default_factory=dict)
    timestamp: str = ""
    alert_id: str = ""

    def __post_init__(self):
        if not self.timestamp:
            self.timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if not self.alert_id:
            self.alert_id = f"ALT-{int(time.time())}"


@dataclass
class DingTalkConfig:
    """钉钉配置"""
    webhook_url: str
    secret: str = ""  # 加签密钥

    def get_sign(self) -> str:
        """获取签名"""
        if not self.secret:
            return ""
        timestamp = str(round(time.time() * 1000))
        secret_enc = self.secret.encode('utf-8')
        string_to_sign = f'{timestamp}\n{self.secret}'
        string_to_sign_enc = string_to_sign.encode('utf-8')
        hmac_code = hmac.new(secret_enc, string_to_sign_enc, digestmod=hashlib.sha256).digest()
        sign = urllib.parse.quote_plus(base64.b64encode(hmac_code))
        return f"&timestamp={timestamp}&sign={sign}"


@dataclass
class EmailConfig:
    """邮件配置"""
    smtp_server: str
    smtp_port: int = 587
    username: str
    password: str
    from_addr: str
    to_addrs: List[str] = field(default_factory=list)
    use_tls: bool = True


class AlertChannel:
    """告警渠道基类"""

    def __init__(self, name: str):
        self.name = name
        self.enabled = True
        self.min_level = AlertLevel.WARNING  # 默认只发送WARNING及以上

    def set_enabled(self, enabled: bool):
        """设置启用状态"""
        self.enabled = enabled

    def set_min_level(self, level: AlertLevel):
        """设置最小告警级别"""
        self.min_level = level

    def should_send(self, level: AlertLevel) -> bool:
        """检查是否应该发送"""
        if not self.enabled:
            return False

        level_order = [AlertLevel.SUCCESS, AlertLevel.INFO, AlertLevel.WARNING, AlertLevel.CRITICAL]
        return level_order.index(level) >= level_order.index(self.min_level)

    def send(self, message: AlertMessage) -> bool:
        """发送告警（子类实现）"""
        raise NotImplementedError


class DingTalkChannel(AlertChannel):
    """钉钉群机器人"""

    def __init__(self, config: DingTalkConfig):
        super().__init__("钉钉")
        self.config = config

    def send(self, message: AlertMessage) -> bool:
        """发送钉钉消息"""
        try:
            import requests

            # 构建消息内容
            content = self._build_message(message)

            # 发送请求
            url = self.config.webhook_url
            if self.config.secret:
                url += self.config.get_sign()

            response = requests.post(
                url,
                headers={"Content-Type": "application/json"},
                data=json.dumps(content),
                timeout=10
            )

            result = response.json()
            if result.get("errcode") == 0:
                logger.info(f"钉钉告警发送成功: {message.alert_id}")
                return True
            else:
                logger.error(f"钉钉告警发送失败: {result.get('errmsg')}")
                return False

        except ImportError:
            logger.error("请先安装requests: pip install requests")
            return False
        except Exception as e:
            logger.error(f"钉钉告警发送异常: {e}")
            return False

    def _build_message(self, message: AlertMessage) -> Dict[str, Any]:
        """构建钉钉消息"""
        # 根据告警级别选择颜色
        color_map = {
            AlertLevel.CRITICAL: "FF0000",  # 红色
            AlertLevel.WARNING: "FFA500",   # 橙色
            AlertLevel.INFO: "00FF00",       # 绿色
            AlertLevel.SUCCESS: "00FF00"     # 绿色
        }
        color = color_map.get(message.level, "000000")

        # 构建markdown内容
        data = message.data

        defects_text = ""
        if "defects" in data:
            defects = data.get("defects", [])
            for d in defects[:5]:  # 最多显示5个
                if isinstance(d, dict):
                    bbox = d.get("bbox", {})
                    defects_text += f"- **{bbox.get('class_name', '未知')}**\n"
                    defects_text += f"  - 严重程度: {d.get('severity', '未知')}\n"
                    defects_text += f"  - 置信度: {bbox.get('confidence', 0):.2f}\n"

        markdown = f"""### {message.title}

**告警级别**: {'🔴 严重' if message.level == AlertLevel.CRITICAL else '🟡 警告' if message.level == AlertLevel.WARNING else 'ℹ️ 信息'}
**检测时间**: {message.timestamp}
**图片路径**: {data.get('image_path', 'N/A')}

---

**检测摘要**:
- 总缺陷数: {data.get('total_defects', 0)}
- 严重缺陷: {data.get('severity_summary', {}).get('critical', 0)}
- 中等缺陷: {data.get('severity_summary', {}).get('moderate', 0)}
- 轻微缺陷: {data.get('severity_summary', {}).get('minor', 0)}

---

**缺陷详情**:
{defects_text or "无缺陷详情"}

---

> 告警ID: {message.alert_id}
> 系统: 焊缝缺陷检测Agent
"""

        return {
            "msgtype": "markdown",
            "markdown": {
                "title": message.title,
                "text": markdown
            }
        }


class EmailChannel(AlertChannel):
    """邮件告警"""

    def __init__(self, config: EmailConfig):
        super().__init__("邮件")
        self.config = config

    def send(self, message: AlertMessage) -> bool:
        """发送邮件"""
        try:
            import smtplib
            from email.mime.text import MIMEText
            from email.mime.multipart import MIMEMultipart

            # 构建邮件内容
            html_content = self._build_html_content(message)

            msg = MIMEMultipart("alternative")
            msg["Subject"] = f"[{message.level.value.upper()}] {message.title}"
            msg["From"] = self.config.from_addr
            msg["To"] = ", ".join(self.config.to_addrs)

            # 添加HTML内容
            part = MIMEText(html_content, "html", "utf-8")
            msg.attach(part)

            # 发送邮件
            server = smtplib.SMTP(self.config.smtp_server, self.config.smtp_port)
            if self.config.use_tls:
                server.starttls()
            server.login(self.config.username, self.config.password)
            server.sendmail(self.config.from_addr, self.config.to_addrs, msg.as_string())
            server.quit()

            logger.info(f"邮件告警发送成功: {message.alert_id}")
            return True

        except ImportError:
            logger.error("smtplib为Python标准库，无需安装")
            return False
        except Exception as e:
            logger.error(f"邮件告警发送失败: {e}")
            return False

    def _build_html_content(self, message: AlertMessage) -> str:
        """构建HTML邮件内容"""
        data = message.data
        severity = data.get("severity_summary", {})

        level_color = {
            AlertLevel.CRITICAL: "#ff4444",
            AlertLevel.WARNING: "#ffaa00",
            AlertLevel.INFO: "#44aa44"
        }.get(message.level, "#888888")

        html = f"""
        <html>
        <body style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto;">
            <div style="background: {level_color}; color: white; padding: 20px; text-align: center;">
                <h1 style="margin: 0;">{message.title}</h1>
            </div>

            <div style="padding: 20px; background: #f9f9f9;">
                <h2 style="color: #333;">告警详情</h2>
                <table style="width: 100%; border-collapse: collapse;">
                    <tr>
                        <td style="padding: 10px; border: 1px solid #ddd;"><strong>告警级别</strong></td>
                        <td style="padding: 10px; border: 1px solid #ddd;">{message.level.value.upper()}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px; border: 1px solid #ddd;"><strong>检测时间</strong></td>
                        <td style="padding: 10px; border: 1px solid #ddd;">{message.timestamp}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px; border: 1px solid #ddd;"><strong>图片路径</strong></td>
                        <td style="padding: 10px; border: 1px solid #ddd;">{data.get('image_path', 'N/A')}</td>
                    </tr>
                </table>

                <h2 style="color: #333;">检测摘要</h2>
                <ul>
                    <li>总缺陷数: <strong>{data.get('total_defects', 0)}</strong></li>
                    <li>严重缺陷: <strong style="color: #ff4444;">{severity.get('critical', 0)}</strong></li>
                    <li>中等缺陷: <strong style="color: #ffaa00;">{severity.get('moderate', 0)}</strong></li>
                    <li>轻微缺陷: <strong style="color: #44aa44;">{severity.get('minor', 0)}</strong></li>
                </ul>

                <div style="margin-top: 20px; padding: 15px; background: white; border-left: 4px solid {level_color};">
                    <p><strong>告警内容:</strong></p>
                    <p>{message.content}</p>
                </div>
            </div>

            <div style="padding: 20px; text-align: center; color: #888; font-size: 12px;">
                <p>本邮件由焊缝缺陷检测Agent自动发送</p>
                <p>告警ID: {message.alert_id}</p>
            </div>
        </body>
        </html>
        """
        return html


class LogChannel(AlertChannel):
    """本地日志告警"""

    def __init__(self):
        super().__init__("日志")
        self.logger = logging.getLogger("welding_alert")

    def send(self, message: AlertMessage) -> bool:
        """写入日志"""
        log_data = {
            "level": message.level.value,
            "title": message.title,
            "content": message.content,
            "timestamp": message.timestamp,
            "alert_id": message.alert_id,
            "data": message.data
        }

        log_msg = json.dumps(log_data, ensure_ascii=False)

        if message.level == AlertLevel.CRITICAL:
            self.logger.critical(log_msg)
        elif message.level == AlertLevel.WARNING:
            self.logger.warning(log_msg)
        elif message.level == AlertLevel.INFO:
            self.logger.info(log_msg)
        else:
            self.logger.debug(log_msg)

        return True


class CallbackChannel(AlertChannel):
    """HTTP回调告警"""

    def __init__(self, callback_url: str, headers: Optional[Dict[str, str]] = None):
        super().__init__("HTTP回调")
        self.callback_url = callback_url
        self.headers = headers or {}

    def send(self, message: AlertMessage) -> bool:
        """发送HTTP POST请求"""
        try:
            import requests

            payload = {
                "level": message.level.value,
                "title": message.title,
                "content": message.content,
                "timestamp": message.timestamp,
                "alert_id": message.alert_id,
                "data": message.data
            }

            response = requests.post(
                self.callback_url,
                json=payload,
                headers=self.headers,
                timeout=10
            )

            if response.status_code == 200:
                logger.info(f"HTTP回调成功: {message.alert_id}")
                return True
            else:
                logger.error(f"HTTP回调失败: {response.status_code}")
                return False

        except ImportError:
            logger.error("请先安装requests: pip install requests")
            return False
        except Exception as e:
            logger.error(f"HTTP回调异常: {e}")
            return False


class AlertManager:
    """
    告警管理器

    支持多个告警渠道，可配置不同的最小告警级别
    """

    def __init__(self):
        self.channels: List[AlertChannel] = []
        self._lock = threading.Lock()

        # 告警历史（内存缓存）
        self.alert_history: List[AlertMessage] = []
        self.max_history = 1000  # 最多保存1000条

        # 去重：相同内容在一定时间内不重复发送
        self._recent_hashes: Dict[str, float] = {}
        self._dedup_window = 300  # 5分钟内不重复

        logger.info("AlertManager 初始化完成")

    def add_channel(self, channel: AlertChannel):
        """添加告警渠道"""
        with self._lock:
            self.channels.append(channel)
            logger.info(f"添加告警渠道: {channel.name}")

    def add_dingtalk(
        self,
        webhook_url: str,
        secret: str = "",
        min_level: AlertLevel = AlertLevel.WARNING
    ):
        """添加钉钉渠道"""
        config = DingTalkConfig(webhook_url=webhook_url, secret=secret)
        channel = DingTalkChannel(config)
        channel.set_min_level(min_level)
        self.add_channel(channel)

    def add_email(
        self,
        smtp_server: str,
        username: str,
        password: str,
        from_addr: str,
        to_addrs: List[str],
        smtp_port: int = 587,
        min_level: AlertLevel = AlertLevel.CRITICAL
    ):
        """添加邮件渠道"""
        config = EmailConfig(
            smtp_server=smtp_server,
            smtp_port=smtp_port,
            username=username,
            password=password,
            from_addr=from_addr,
            to_addrs=to_addrs
        )
        channel = EmailChannel(config)
        channel.set_min_level(min_level)
        self.add_channel(channel)

    def add_callback(
        self,
        callback_url: str,
        headers: Optional[Dict[str, str]] = None,
        min_level: AlertLevel = AlertLevel.WARNING
    ):
        """添加HTTP回调渠道"""
        channel = CallbackChannel(callback_url, headers)
        channel.set_min_level(min_level)
        self.add_channel(channel)

    def add_log_channel(self, min_level: AlertLevel = AlertLevel.INFO):
        """添加日志渠道"""
        channel = LogChannel()
        channel.set_min_level(min_level)
        self.add_channel(channel)

    def send_alert(
        self,
        detection_result: Dict[str, Any],
        level: Optional[AlertLevel] = None
    ) -> bool:
        """
        发送告警

        Args:
            detection_result: 检测结果
            level: 告警级别，默认根据缺陷严重程度自动判断

        Returns:
            是否发送成功
        """
        # 自动判断告警级别
        if level is None:
            severity = detection_result.get("severity_summary", {})
            if severity.get("critical", 0) > 0:
                level = AlertLevel.CRITICAL
            elif severity.get("moderate", 0) > 0:
                level = AlertLevel.WARNING
            else:
                level = AlertLevel.INFO

        # 构建告警消息
        message = self._build_alert_message(detection_result, level)

        # 去重检查
        if self._is_duplicate(message):
            logger.info(f"告警去重: {message.alert_id}")
            return False

        # 发送到所有渠道
        success_count = 0
        with self._lock:
            for channel in self.channels:
                if channel.should_send(level):
                    try:
                        if channel.send(message):
                            success_count += 1
                    except Exception as e:
                        logger.error(f"渠道 {channel.name} 发送失败: {e}")

            # 保存到历史
            self.alert_history.append(message)
            if len(self.alert_history) > self.max_history:
                self.alert_history = self.alert_history[-self.max_history:]

        logger.info(f"告警发送完成: {message.alert_id}, 成功: {success_count}/{len(self.channels)}")
        return success_count > 0

    def _build_alert_message(
        self,
        detection_result: Dict[str, Any],
        level: AlertLevel
    ) -> AlertMessage:
        """构建告警消息"""
        severity = detection_result.get("severity_summary", {})
        total = detection_result.get("total_defects", 0)

        # 构建标题
        if level == AlertLevel.CRITICAL:
            title = f"【严重告警】检测到 {severity.get('critical', 0)} 个严重缺陷"
        elif level == AlertLevel.WARNING:
            title = f"【警告】检测到 {total} 个缺陷"
        else:
            title = f"【信息】焊缝检测完成"

        # 构建内容
        content = f"图片: {detection_result.get('image_path', 'N/A')}\n"
        content += f"总缺陷数: {total}\n"
        content += f"严重: {severity.get('critical', 0)}, "
        content += f"中等: {severity.get('moderate', 0)}, "
        content += f"轻微: {severity.get('minor', 0)}"

        return AlertMessage(
            level=level,
            title=title,
            content=content,
            data=detection_result
        )

    def _is_duplicate(self, message: AlertMessage) -> bool:
        """检查是否重复告警"""
        # 计算消息摘要
        content_hash = hashlib.md5(
            f"{message.level.value}:{message.data.get('image_path', '')}".encode()
        ).hexdigest()

        current_time = time.time()

        # 清理过期的记录
        expired = [k for k, v in self._recent_hashes.items() if current_time - v > self._dedup_window]
        for k in expired:
            del self._recent_hashes[k]

        # 检查是否重复
        if content_hash in self._recent_hashes:
            return True

        self._recent_hashes[content_hash] = current_time
        return False

    def get_history(
        self,
        level: Optional[AlertLevel] = None,
        limit: int = 100
    ) -> List[AlertMessage]:
        """获取告警历史"""
        history = self.alert_history

        if level:
            history = [m for m in history if m.level == level]

        return history[-limit:]


# ==================== 快捷函数 ====================

# 全局告警管理器实例
_default_manager: Optional[AlertManager] = None


def get_default_manager() -> AlertManager:
    """获取默认告警管理器"""
    global _default_manager
    if _default_manager is None:
        _default_manager = AlertManager()
        _default_manager.add_log_channel()
    return _default_manager


def send_alert(detection_result: Dict[str, Any]) -> bool:
    """快捷发送告警"""
    return get_default_manager().send_alert(detection_result)


if __name__ == "__main__":
    # 测试代码
    test_result = {
        "image_path": "test_weld.jpg",
        "total_defects": 3,
        "severity_summary": {
            "critical": 1,
            "moderate": 1,
            "minor": 1
        },
        "defects": [
            {"bbox": {"class_name": "裂纹", "confidence": 0.85}, "severity": "critical"},
            {"bbox": {"class_name": "气孔", "confidence": 0.72}, "severity": "moderate"},
            {"bbox": {"class_name": "飞溅", "confidence": 0.65}, "severity": "minor"}
        ]
    }

    # 只使用日志渠道测试
    manager = AlertManager()
    manager.add_log_channel(min_level=AlertLevel.INFO)

    print("发送告警测试...")
    manager.send_alert(test_result)

    print("\n告警历史:")
    for msg in manager.get_history(limit=5):
        print(f"  [{msg.level.value}] {msg.title}")

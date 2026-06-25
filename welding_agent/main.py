"""
焊缝缺陷检测 Agent 主入口

整合所有模块，提供完整的检测能力:
- Agent核心调度
- 缺陷分级
- 报告生成
- 告警推送
- 调度器
- 硬件接口

使用示例:
    # 命令行模式
    python main.py --image test.jpg

    # 服务模式
    python main.py --server --port 8080

    # 批量处理
    python main.py --batch --input ./images --output ./results

    # 初始化完整Agent
    from main import create_agent
    agent = create_agent()
    result = agent.process_image("test.jpg")
"""

import argparse
import sys
import os
import time
import logging
from pathlib import Path
from typing import Optional, Dict, Any

# 添加当前目录到路径
sys.path.insert(0, str(Path(__file__).parent))

from config import settings, load_config
from agent_core import WeldDefectAgent, DetectionResult
from defect_grader import DefectGrader
from report_generator import ReportGenerator
from alert_manager import AlertManager, AlertLevel
from scheduler import TaskScheduler, BatchScheduler, TaskPriority
from hardware_interface import RobotInterface, MockRobotInterface, ConnectionType
from data_processor import WeldDataCleaner

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("welding_agent.log", encoding="utf-8")
    ]
)
logger = logging.getLogger(__name__)


class WeldDefectAgentSystem:
    """
    焊缝缺陷检测Agent系统

    整合所有模块的完整系统
    """

    def __init__(self, config_path: Optional[str] = None):
        """
        初始化Agent系统

        Args:
            config_path: 配置文件路径
        """
        # 加载配置
        if config_path:
            global settings
            settings = load_config(config_path)

        self.config = settings

        # 初始化各模块
        self._init_agent()
        self._init_grader()
        self._init_report_generator()
        self._init_alert_manager()
        self._init_hardware()
        self._init_data_cleaner()

        # 连接模块
        self._connect_modules()

        logger.info("=" * 60)
        logger.info("焊缝缺陷检测Agent系统初始化完成")
        logger.info("=" * 60)

    def _init_agent(self):
        """初始化Agent核心"""
        self.agent = WeldDefectAgent(
            yolo_model_path=self.config.YOLO_MODEL_PATH,
            llm_api_key=self.config.LLM_API_KEY,
            llm_base_url=self.config.LLM_BASE_URL,
            conf_threshold=self.config.CONF_THRESHOLD,
            iou_threshold=self.config.IOU_THRESHOLD,
            enable_llm=self.config.LLM_ENABLED,
            enable_alert=self.config.ALERT_ENABLED
        )

    def _init_grader(self):
        """初始化缺陷分级器"""
        self.grader = DefectGrader({
            "high_conf_threshold": 0.7,
            "medium_conf_threshold": 0.4,
            "low_conf_threshold": 0.25,
            "small_defect_threshold": 0.01,
            "large_defect_threshold": 0.1
        })
        self.agent.set_defect_grader(self.grader)

    def _init_report_generator(self):
        """初始化报告生成器"""
        self.report_generator = ReportGenerator(
            output_dir=self.config.REPORT_OUTPUT_DIR
        )
        self.agent.set_report_generator(self.report_generator)

    def _init_alert_manager(self):
        """初始化告警管理器"""
        self.alert_manager = AlertManager()

        # 添加日志渠道
        self.alert_manager.add_log_channel(AlertLevel.INFO)

        # 添加钉钉渠道
        if self.config.DINGTALK_WEBHOOK:
            self.alert_manager.add_dingtalk(
                webhook_url=self.config.DINGTALK_WEBHOOK,
                secret=self.config.DINGTALK_SECRET or "",
                min_level=AlertLevel.WARNING
            )

        self.agent.set_alert_manager(self.alert_manager)

    def _init_hardware(self):
        """初始化硬件接口"""
        if not self.config.HARDWARE_ENABLED:
            self.hardware = None
            return

        try:
            if self.config.HARDWARE_CONNECTION_TYPE == "mock":
                self.hardware = MockRobotInterface()
            elif self.config.HARDWARE_CONNECTION_TYPE == "tcp":
                self.hardware = RobotInterface(
                    ConnectionType.TCP,
                    host=self.config.HARDWARE_HOST,
                    port=self.config.HARDWARE_PORT
                )
            elif self.config.HARDWARE_CONNECTION_TYPE == "serial":
                self.hardware = RobotInterface(
                    ConnectionType.SERIAL,
                    port=self.config.SERIAL_PORT,
                    baudrate=self.config.BAUDRATE
                )
            else:
                self.hardware = None

            if self.hardware:
                self.hardware.connect()
                self.agent.set_hardware_interface(self.hardware)
                logger.info("硬件接口已连接")

        except Exception as e:
            logger.warning(f"硬件接口初始化失败: {e}")
            self.hardware = None

    def _init_data_cleaner(self):
        """初始化数据清洗器"""
        if self.config.ENABLE_CLEANING:
            self.data_cleaner = WeldDataCleaner()
        else:
            self.data_cleaner = None

    def _connect_modules(self):
        """连接各模块"""
        # Agent与报告生成器已在_init中连接
        pass

    def process_image(
        self,
        image_path: str,
        clean_image: bool = True,
        save_report: bool = True
    ) -> Dict[str, Any]:
        """
        处理单张图片

        Args:
            image_path: 图片路径
            clean_image: 是否清洗图像
            save_report: 是否保存报告

        Returns:
            处理结果
        """
        logger.info(f"处理图片: {image_path}")

        # 数据清洗
        processed_path = image_path
        if self.data_cleaner and clean_image:
            import cv2
            image = cv2.imread(image_path)
            if image is not None:
                cleaned = self.data_cleaner.clean_image(image)
                temp_path = image_path.replace(".jpg", "_cleaned.jpg")
                cv2.imwrite(temp_path, cleaned)
                processed_path = temp_path
                logger.info(f"图像已清洗: {processed_path}")

        # Agent处理
        result = self.agent.process_image(processed_path)

        # 生成报告
        if save_report and result.get("status") == "completed":
            report = self.report_generator.generate_report(result)
            result["report"] = report
            logger.info(f"报告已生成: {report.get('report_id')}")

        return result

    def process_batch(
        self,
        image_paths: list,
        clean_images: bool = True
    ) -> list:
        """
        批量处理图片

        Args:
            image_paths: 图片路径列表
            clean_images: 是否清洗图像

        Returns:
            处理结果列表
        """
        results = []
        for i, path in enumerate(image_paths):
            logger.info(f"处理进度: {i+1}/{len(image_paths)}")
            result = self.process_image(path, clean_image=clean_images)
            results.append(result)

        return results

    def process_directory(
        self,
        input_dir: str,
        output_dir: Optional[str] = None,
        extensions: Optional[list] = None
    ) -> Dict[str, Any]:
        """
        处理目录中的所有图片

        Args:
            input_dir: 输入目录
            output_dir: 输出目录
            extensions: 文件扩展名列表

        Returns:
            处理统计
        """
        if extensions is None:
            extensions = [".jpg", ".jpeg", ".png", ".bmp", ".webp"]

        input_path = Path(input_dir)
        image_paths = []

        for ext in extensions:
            image_paths.extend(input_path.glob(f"*{ext}"))
            image_paths.extend(input_path.glob(f"*{ext.upper()}"))

        logger.info(f"找到 {len(image_paths)} 张图片")

        # 创建输出目录
        if output_dir:
            output_path = Path(output_dir)
            output_path.mkdir(parents=True, exist_ok=True)

        # 处理每张图片
        results = []
        for img_path in image_paths:
            result = self.process_image(str(img_path))
            results.append(result)

        # 汇总
        summary = {
            "total": len(image_paths),
            "success": sum(1 for r in results if r.get("status") == "completed"),
            "failed": sum(1 for r in results if r.get("status") == "failed"),
            "critical_defects": sum(
                r.get("severity_summary", {}).get("critical", 0)
                for r in results
            )
        }

        logger.info(f"处理完成: 成功={summary['success']}, 失败={summary['failed']}")
        return summary

    def shutdown(self):
        """关闭系统"""
        logger.info("关闭Agent系统...")

        # 断开硬件连接
        if self.hardware:
            try:
                self.hardware.disconnect()
            except:
                pass

        logger.info("Agent系统已关闭")


def create_agent(config_path: Optional[str] = None) -> WeldDefectAgentSystem:
    """
    创建Agent系统的便捷函数

    Args:
        config_path: 配置文件路径

    Returns:
        Agent系统实例
    """
    return WeldDefectAgentSystem(config_path)


def main():
    """主入口"""
    parser = argparse.ArgumentParser(description="焊缝缺陷检测Agent")

    # 基本模式
    parser.add_argument("--image", "-i", help="单张图片路径")
    parser.add_argument("--batch", "-b", action="store_true", help="批量处理模式")
    parser.add_argument("--input", help="输入目录")
    parser.add_argument("--output", "-o", help="输出目录")

    # 配置
    parser.add_argument("--config", "-c", help="配置文件路径")
    parser.add_argument("--conf", type=float, help="置信度阈值")
    parser.add_argument("--device", default="0", help="GPU设备")

    # 高级选项
    parser.add_argument("--no-clean", action="store_true", help="禁用图像清洗")
    parser.add_argument("--no-llm", action="store_true", help="禁用LLM分析")
    parser.add_argument("--no-alert", action="store_true", help="禁用告警")
    parser.add_argument("--no-report", action="store_true", help="禁用报告生成")

    # 服务模式
    parser.add_argument("--server", action="store_true", help="启动API服务")
    parser.add_argument("--port", type=int, default=8080, help="服务端口")

    args = parser.parse_args()

    # 创建Agent系统
    agent_system = create_agent(args.config)

    # 命令行参数覆盖配置
    if args.conf:
        agent_system.config.CONF_THRESHOLD = args.conf
        agent_system.agent.conf_threshold = args.conf

    if args.no_llm:
        agent_system.config.LLM_ENABLED = False
        agent_system.agent.enable_llm = False

    if args.no_alert:
        agent_system.config.ALERT_ENABLED = False
        agent_system.agent.enable_alert = False

    try:
        if args.server:
            # 启动服务模式（简化实现）
            from flask import Flask, request, jsonify
            import threading

            app = Flask(__name__)

            @app.route("/detect", methods=["POST"])
            def detect():
                """检测接口"""
                image_path = request.json.get("image_path")
                if not image_path:
                    return jsonify({"error": "缺少image_path参数"}), 400

                result = agent_system.process_image(image_path)
                return jsonify(result)

            @app.route("/health", methods=["GET"])
            def health():
                """健康检查"""
                return jsonify({"status": "ok"})

            logger.info(f"启动API服务: http://0.0.0.0:{args.port}")
            app.run(host="0.0.0.0", port=args.port, debug=False)

        elif args.image:
            # 单张图片模式
            result = agent_system.process_image(args.image, clean_image=not args.no_clean)
            print("\n" + "=" * 60)
            print("检测结果:")
            print(f"  图片: {result.get('image_path')}")
            print(f"  状态: {result.get('status')}")
            print(f"  总缺陷数: {result.get('total_defects', 0)}")

            severity = result.get("severity_summary", {})
            print(f"  严重: {severity.get('critical', 0)}")
            print(f"  中等: {severity.get('moderate', 0)}")
            print(f"  轻微: {severity.get('minor', 0)}")
            print(f"  模糊: {severity.get('unclear', 0)}")
            print(f"  处理时间: {result.get('processing_time', 0):.2f}秒")
            print("=" * 60)

            if result.get("report"):
                print(f"\n报告已保存: {result['report'].get('report_id')}")

        elif args.input:
            # 目录模式
            summary = agent_system.process_directory(
                args.input,
                args.output,
                clean_images=not args.no_clean
            )
            print("\n" + "=" * 60)
            print("批量处理完成:")
            print(f"  总数: {summary['total']}")
            print(f"  成功: {summary['success']}")
            print(f"  失败: {summary['failed']}")
            print(f"  严重缺陷总数: {summary['critical_defects']}")
            print("=" * 60)

        else:
            parser.print_help()

    except KeyboardInterrupt:
        logger.info("用户中断")
    except Exception as e:
        logger.error(f"执行出错: {e}")
        raise
    finally:
        agent_system.shutdown()


if __name__ == "__main__":
    main()

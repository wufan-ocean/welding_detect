"""
焊缝缺陷检测 - 完整端到端流程演示

此脚本演示从硬件触发到前端展示的完整闭环：
1. 硬件信号触发
2. 图像采集
3. 数据预处理（清洗）
4. YOLO检测
5. 缺陷分级
6. 决策执行（告警/归档/报告）
7. 机器人联动
8. 结果上报

适用场景：
- 边缘设备部署（Jetson Nano/RK3588）
- 工业现场实时检测
- 批量自动化检测

使用示例:
    # 完整流程
    python full_pipeline.py --mode full

    # 仅Agent处理
    python full_pipeline.py --mode agent

    # 边缘优化模式
    python full_pipeline.py --mode edge

    # 模拟硬件触发流程
    python full_pipeline.py --mode simulation
"""

import os
import sys
import time
import json
import logging
import argparse
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, List, Optional

# 添加当前目录到路径
sys.path.insert(0, str(Path(__file__).parent))

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


class WeldInspectionPipeline:
    """
    焊缝检测完整流水线

    实现从图像采集到报告生成的完整闭环
    """

    def __init__(
        self,
        enable_edge_optimization: bool = False,
        enable_llm: bool = True,
        enable_alerts: bool = True,
        device: str = "auto"
    ):
        """
        初始化流水线

        Args:
            enable_edge_optimization: 启用边缘优化
            enable_llm: 启用LLM分析
            enable_alerts: 启用告警
            device: 设备类型
        """
        self.config = {
            "enable_edge_optimization": enable_edge_optimization,
            "enable_llm": enable_llm,
            "enable_alerts": enable_alerts,
            "device": device
        }

        # 各模块实例
        self.edge_optimizer = None
        self.agent = None
        self.grader = None
        self.archiver = None
        self.report_gen = None
        self.alert_mgr = None
        self.robot = None

        # 统计
        self.stats = {
            "total_processed": 0,
            "critical_found": 0,
            "moderate_found": 0,
            "minor_found": 0,
            "archived": 0,
            "alerts_sent": 0,
            "reports_generated": 0
        }

        # 初始化各模块
        self._initialize_modules()

        logger.info("=" * 60)
        logger.info("焊缝检测流水线初始化完成")
        logger.info(f"边缘优化: {enable_edge_optimization}")
        logger.info(f"LLM分析: {enable_llm}")
        logger.info(f"告警推送: {enable_alerts}")
        logger.info("=" * 60)

    def _initialize_modules(self):
        """初始化各模块"""
        # 1. 边缘优化器
        if self.config["enable_edge_optimization"]:
            try:
                from edge_optimizer import EdgeOptimizer
                self.edge_optimizer = EdgeOptimizer(device=self.config["device"])
                self.edge_optimizer.optimize_for_edge()
                logger.info("边缘优化器初始化成功")
            except ImportError:
                logger.warning("边缘优化模块不可用")

        # 2. Agent核心
        try:
            from agent_core import WeldDefectAgent
            self.agent = WeldDefectAgent(
                enable_llm=self.config["enable_llm"],
                enable_alert=self.config["enable_alerts"]
            )
            logger.info("Agent核心初始化成功")
        except Exception as e:
            logger.error(f"Agent核心初始化失败: {e}")

        # 3. 缺陷分级器
        try:
            from defect_grader import DefectGrader, DefectArchiver
            self.grader = DefectGrader()
            self.archiver = DefectArchiver()
            logger.info("缺陷分级器+归档器初始化成功")
        except Exception as e:
            logger.error(f"缺陷分级器初始化失败: {e}")

        # 4. 报告生成器
        try:
            from report_generator import ReportGenerator
            self.report_gen = ReportGenerator()
            logger.info("报告生成器初始化成功")
        except Exception as e:
            logger.error(f"报告生成器初始化失败: {e}")

        # 5. 告警管理器
        if self.config["enable_alerts"]:
            try:
                from alert_manager import AlertManager, AlertLevel
                self.alert_mgr = AlertManager()
                self.alert_mgr.add_log_channel(AlertLevel.WARNING)
                logger.info("告警管理器初始化成功")
            except Exception as e:
                logger.error(f"告警管理器初始化失败: {e}")

        # 6. 硬件接口（模拟）
        try:
            from hardware_interface import MockRobotInterface
            self.robot = MockRobotInterface()
            self.robot.connect()
            logger.info("机器人接口初始化成功")
        except Exception as e:
            logger.error(f"机器人接口初始化失败: {e}")

    def process(
        self,
        image_path: str,
        source: str = "trigger"
    ) -> Dict[str, Any]:
        """
        处理单张图像的完整流程

        Args:
            image_path: 图像路径
            source: 来源 (trigger/hardware/manual)

        Returns:
            处理结果
        """
        start_time = time.time()
        logger.info(f"\n{'='*60}")
        logger.info(f"开始处理: {image_path}")
        logger.info(f"来源: {source}")
        logger.info(f"{'='*60}")

        result = {
            "image_path": image_path,
            "source": source,
            "timestamp": datetime.now().isoformat(),
            "processing_time": 0,
            "stages": {},
            "defects": [],
            "severity_summary": {},
            "actions_taken": [],
            "status": "pending"
        }

        try:
            # ========== 阶段1: 数据预处理 ==========
            logger.info("[阶段1/5] 数据预处理...")
            stage_start = time.time()

            processed_image = image_path

            # 如果有数据清洗模块
            try:
                import cv2
                from data_processor import WeldDataCleaner
                cleaner = WeldDataCleaner()
                quality = cleaner.assess_quality(cv2.imread(image_path))

                if quality.score < 70:
                    logger.warning(f"图像质量较低: {quality.score:.1f}")
                    result["stages"]["preprocessing"] = {
                        "quality_score": quality.score,
                        "warnings": quality.suggestions
                    }

                # 清洗
                import cv2
                img = cv2.imread(image_path)
                if img is not None:
                    cleaned = cleaner.clean_image(img)
                    temp_path = image_path.replace(".jpg", "_cleaned.jpg")
                    cv2.imwrite(temp_path, cleaned)
                    processed_image = temp_path

            except Exception as e:
                logger.warning(f"预处理失败，使用原图: {e}")

            result["stages"]["preprocessing"] = {
                "duration": time.time() - stage_start,
                "used_cleaning": processed_image != image_path
            }

            # ========== 阶段2: YOLO检测 ==========
            logger.info("[阶段2/5] YOLO检测...")
            stage_start = time.time()

            # 动态获取推理参数
            if self.edge_optimizer:
                from edge_optimizer import AdaptiveInferenceController
                controller = AdaptiveInferenceController(self.edge_optimizer)

                if not controller.should_detect():
                    logger.info("跳帧，跳过本次检测")
                    result["status"] = "skipped"
                    result["processing_time"] = time.time() - start_time
                    return result

                inf_params = controller.get_inference_params()
            else:
                inf_params = {"conf": 0.25, "iou": 0.45, "imgsz": 640}

            # 执行检测
            if self.agent:
                yolo_result = self.agent.perceive(processed_image)
                boxes, metadata = yolo_result
                result["stages"]["detection"] = {
                    "duration": time.time() - stage_start,
                    "boxes_found": len(boxes),
                    "metadata": metadata
                }

                # 转换格式
                yolo_results = [b.to_dict() for b in boxes]
            else:
                yolo_results = []

            # ========== 阶段3: 缺陷分级 ==========
            logger.info("[阶段3/5] 缺陷分级...")
            stage_start = time.time()

            defects = []
            severity_counts = {"critical": 0, "moderate": 0, "minor": 0, "unclear": 0}

            if self.grader and yolo_results:
                defects = self.grader.grade_defects(yolo_results)

                for d in defects:
                    severity_counts[d.severity.value] += 1

                result["defects"] = [d.to_dict() for d in defects]

            result["severity_summary"] = severity_counts
            result["stages"]["grading"] = {
                "duration": time.time() - stage_start,
                "total_defects": len(defects)
            }

            # ========== 阶段4: 决策执行 ==========
            logger.info("[阶段4/5] 决策执行...")
            stage_start = time.time()

            actions = []

            # 4.1 严重缺陷处理
            if severity_counts["critical"] > 0:
                logger.warning(f"🚨 检测到 {severity_counts['critical']} 个严重缺陷!")

                # 发送告警
                if self.alert_mgr:
                    self.alert_mgr.send_alert({
                        "image_path": image_path,
                        "total_defects": len(defects),
                        "severity_summary": severity_counts,
                        "defects": result["defects"]
                    })
                    actions.append("alert_sent")
                    self.stats["alerts_sent"] += 1

                # 生成报告
                if self.report_gen:
                    report = self.report_gen.generate_report({
                        "image_path": image_path,
                        "total_defects": len(defects),
                        "severity_summary": severity_counts,
                        "defects": result["defects"],
                        "processing_time": time.time() - start_time,
                        "yolo_results": result["stages"].get("detection", {})
                    })
                    actions.append(f"report_generated:{report['report_id']}")
                    self.stats["reports_generated"] += 1

                # 机器人联动
                if self.robot:
                    self.robot.stop("检测到严重缺陷")
                    actions.append("robot_stopped")
                    logger.info("已发送机器人停止指令")

            # 4.2 轻微缺陷静默归档
            minor_defects = [d for d in defects if d.severity.value == "minor"]
            if minor_defects and self.archiver:
                for d in minor_defects:
                    self.archiver.archive(d, image_path)
                actions.append(f"archived:{len(minor_defects)}")
                self.stats["archived"] += len(minor_defects)
                logger.info(f"已静默归档 {len(minor_defects)} 个轻微缺陷")

            # 4.3 中等缺陷记录
            if severity_counts["moderate"] > 0:
                logger.info(f"检测到 {severity_counts['moderate']} 个中等缺陷，需要关注")
                actions.append(f"moderate_logged:{severity_counts['moderate']}")

            # 4.4 模糊结果安排二次采集
            if severity_counts["unclear"] > 0:
                logger.info(f"检测到 {severity_counts['unclear']} 个模糊结果，安排二次采集")
                actions.append(f"reinspection_scheduled:{severity_counts['unclear']}")

            result["actions_taken"] = actions
            result["stages"]["execution"] = {
                "duration": time.time() - stage_start,
                "actions": actions
            }

            # ========== 阶段5: 结果汇总 ==========
            logger.info("[阶段5/5] 结果汇总...")
            result["status"] = "completed"
            result["processing_time"] = time.time() - start_time

            # 更新统计
            self.stats["total_processed"] += 1
            self.stats["critical_found"] += severity_counts["critical"]
            self.stats["moderate_found"] += severity_counts["moderate"]
            self.stats["minor_found"] += severity_counts["minor"]

            # 打印结果
            self._print_result(result)

            # 清理临时文件
            if processed_image != image_path:
                Path(processed_image).unlink(missing_ok=True)

            return result

        except Exception as e:
            logger.error(f"处理异常: {e}")
            result["status"] = "failed"
            result["error"] = str(e)
            result["processing_time"] = time.time() - start_time
            return result

    def _print_result(self, result: Dict[str, Any]):
        """打印结果"""
        severity = result.get("severity_summary", {})

        print("\n" + "=" * 50)
        print("检测结果汇总")
        print("=" * 50)
        print(f"状态: {result['status']}")
        print(f"处理时间: {result['processing_time']:.3f}s")
        print(f"总缺陷数: {len(result.get('defects', []))}")
        print(f"  - 严重: {severity.get('critical', 0)}")
        print(f"  - 中等: {severity.get('moderate', 0)}")
        print(f"  - 轻微: {severity.get('minor', 0)}")
        print(f"  - 模糊: {severity.get('unclear', 0)}")

        actions = result.get("actions_taken", [])
        if actions:
            print(f"执行动作: {', '.join(actions)}")

        print("=" * 50)

    def process_batch(
        self,
        image_paths: List[str],
        show_progress: bool = True
    ) -> List[Dict[str, Any]]:
        """
        批量处理

        Args:
            image_paths: 图像路径列表
            show_progress: 显示进度

        Returns:
            处理结果列表
        """
        results = []

        for i, path in enumerate(image_paths):
            if show_progress:
                logger.info(f"\n处理进度: {i+1}/{len(image_paths)}")

            result = self.process(path, source="batch")
            results.append(result)

        # 打印汇总
        self._print_batch_summary(results)

        return results

    def _print_batch_summary(self, results: List[Dict[str, Any]]):
        """打印批量处理汇总"""
        total = len(results)
        success = sum(1 for r in results if r["status"] == "completed")
        failed = sum(1 for r in results if r["status"] == "failed")

        total_defects = sum(len(r.get("defects", [])) for r in results)
        critical_total = sum(r.get("severity_summary", {}).get("critical", 0) for r in results)

        avg_time = sum(r.get("processing_time", 0) for r in results) / total if total > 0 else 0

        print("\n" + "=" * 60)
        print("批量处理汇总")
        print("=" * 60)
        print(f"总处理数: {total}")
        print(f"成功: {success}, 失败: {failed}")
        print(f"总缺陷数: {total_defects}")
        print(f"严重缺陷: {critical_total}")
        print(f"平均耗时: {avg_time:.3f}s")
        print(f"归档数: {self.stats['archived']}")
        print(f"告警数: {self.stats['alerts_sent']}")
        print(f"报告数: {self.stats['reports_generated']}")
        print("=" * 60)

    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            **self.stats,
            "edge_optimization": self.edge_optimizer is not None,
            "device": self.config["device"]
        }

    def shutdown(self):
        """关闭流水线"""
        logger.info("关闭流水线...")

        if self.robot:
            self.robot.disconnect()

        if self.edge_optimizer:
            self.edge_optimizer.monitor.stop()

        logger.info("流水线已关闭")


# ==================== 模拟硬件触发流程 ====================

class HardwareTriggerSimulation:
    """
    硬件触发模拟

    模拟机器人触发检测的完整流程
    """

    def __init__(self, pipeline: WeldInspectionPipeline):
        self.pipeline = pipeline
        self.is_running = False

    def simulate_detection_cycle(
        self,
        num_positions: int = 5
    ):
        """
        模拟检测循环

        Args:
            num_positions: 检测点数量
        """
        logger.info(f"\n开始模拟检测循环: {num_positions} 个检测点")
        logger.info("=" * 60)

        results = []

        for i in range(num_positions):
            logger.info(f"\n--- 检测点 {i+1}/{num_positions} ---")

            # 1. 机器人移动到检测位置（模拟）
            logger.info("1. 移动到检测位置...")
            time.sleep(0.5)

            # 2. 采集图像（模拟）
            logger.info("2. 采集图像...")
            # 实际使用时，这里会从相机获取图像
            # 这里使用一个占位符
            image_path = f"simulated_capture_{i}.jpg"

            # 3. 处理检测
            logger.info("3. 执行检测...")
            result = self.pipeline.process(image_path, source="simulation")
            results.append(result)

            # 4. 根据结果决定下一步
            if result["status"] == "completed":
                severity = result.get("severity_summary", {})

                if severity.get("critical", 0) > 0:
                    logger.warning("严重缺陷! 停止并等待人工处理...")
                    break

                if severity.get("unclear", 0) > 0:
                    logger.info("有模糊结果，执行二次采集...")
                    # 实际实现中，这里会控制机器人重新采集

            # 5. 移动到下一个位置
            logger.info("4. 移动到下一个位置...")
            time.sleep(0.3)

        # 汇总
        self.pipeline._print_batch_summary(results)

        return results


# ==================== 主程序 ====================

def main():
    parser = argparse.ArgumentParser(description="焊缝检测完整流水线")
    parser.add_argument(
        "--mode",
        choices=["full", "agent", "edge", "simulation"],
        default="full",
        help="运行模式"
    )
    parser.add_argument(
        "--device",
        default="auto",
        help="设备类型 (auto/jetson_nano/jetson_xavier/rk3588)"
    )
    parser.add_argument(
        "--image",
        help="单张图像路径"
    )
    parser.add_argument(
        "--input-dir",
        help="批量处理目录"
    )
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help="禁用LLM分析"
    )
    parser.add_argument(
        "--no-alerts",
        action="store_true",
        help="禁用告警"
    )

    args = parser.parse_args()

    # 创建流水线
    pipeline = WeldInspectionPipeline(
        enable_edge_optimization=(args.mode == "edge"),
        enable_llm=not args.no_llm,
        enable_alerts=not args.no_alerts,
        device=args.device
    )

    try:
        if args.mode == "simulation":
            # 模拟硬件触发
            simulator = HardwareTriggerSimulation(pipeline)
            simulator.simulate_detection_cycle(num_positions=5)

        elif args.image:
            # 单张处理
            result = pipeline.process(args.image)
            print(json.dumps(result, indent=2, ensure_ascii=False))

        elif args.input_dir:
            # 批量处理
            from pathlib import Path
            image_dir = Path(args.input_dir)
            image_paths = list(image_dir.glob("*.jpg")) + list(image_dir.glob("*.png"))

            if not image_paths:
                logger.error(f"目录中没有图像: {args.input_dir}")
                return 1

            logger.info(f"找到 {len(image_paths)} 张图像")
            results = pipeline.process_batch([str(p) for p in image_paths])

        else:
            # 使用示例数据测试
            logger.info("使用示例数据测试...")
            mock_result = {
                "image_path": "test.jpg",
                "total_defects": 3,
                "severity_summary": {"critical": 1, "moderate": 1, "minor": 1},
                "defects": [
                    {"severity": "critical", "description": "裂纹"},
                    {"severity": "moderate", "description": "气孔"},
                    {"severity": "minor", "description": "飞溅"}
                ]
            }

            # 模拟执行
            print("\n模拟检测结果:")
            print(json.dumps(mock_result, indent=2, ensure_ascii=False))

            print("\n流水线统计:")
            print(json.dumps(pipeline.get_statistics(), indent=2))

    finally:
        pipeline.shutdown()

    return 0


if __name__ == "__main__":
    sys.exit(main())

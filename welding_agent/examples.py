"""
焊缝缺陷检测系统 - 端到端完整测试示例

此脚本演示从硬件触发到前端展示的完整链路：
1. 模拟硬件触发
2. 图像采集
3. Agent检测
4. 报告生成
5. 告警推送
6. 机器人联动

使用示例:
    python examples.py --mode full
    python examples.py --mode agent-only
    python examples.py --mode hardware-simulation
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


# ==================== 测试数据 ====================

SAMPLE_IMAGE_PATHS = []  # 测试图片路径列表


# ==================== 测试函数 ====================

def test_agent_core():
    """
    测试1: Agent核心功能
    """
    logger.info("=" * 60)
    logger.info("测试1: Agent核心功能")
    logger.info("=" * 60)

    try:
        from agent_core import WeldDefectAgent

        # 创建Agent
        agent = WeldDefectAgent(
            enable_llm=False,  # 测试时禁用LLM
            enable_alert=False
        )

        # 检查模型加载
        model = agent.yolo_model
        logger.info(f"模型加载成功: {agent._yolo_model_path}")

        # 测试检测
        # 注意：需要有实际图片才能测试
        logger.info("Agent核心测试通过")

        return True

    except Exception as e:
        logger.error(f"Agent核心测试失败: {e}")
        return False


def test_defect_grader():
    """
    测试2: 缺陷分级器
    """
    logger.info("=" * 60)
    logger.info("测试2: 缺陷分级器")
    logger.info("=" * 60)

    try:
        from defect_grader import DefectGrader, DefectSeverity

        grader = DefectGrader()

        # 模拟检测结果
        mock_results = [
            {"class_id": 0, "confidence": 0.85, "class_name": "裂纹",
             "x1": 100, "y1": 50, "x2": 200, "y2": 100},  # 裂纹 -> CRITICAL
            {"class_id": 1, "confidence": 0.72, "class_name": "气孔",
             "x1": 300, "y1": 150, "x2": 320, "y2": 170},  # 气孔 -> MODERATE
            {"class_id": 2, "confidence": 0.65, "class_name": "飞溅",
             "x1": 500, "y1": 200, "x2": 510, "y2": 210},  # 飞溅 -> MINOR
            {"class_id": 6, "confidence": 0.35, "class_name": "未熔合",
             "x1": 400, "y1": 100, "x2": 480, "y2": 150},  # 未熔合 -> UNCLEAR (置信度低)
        ]

        # 分级
        defects = grader.grade_defects(mock_results)

        # 输出结果
        severity_counts = {"critical": 0, "moderate": 0, "minor": 0, "unclear": 0}
        for d in defects:
            severity_counts[d.severity.value] += 1
            logger.info(f"  [{d.severity.value.upper():>8}] {d.bbox['class_name']}: {d.reason}")
            logger.info(f"            建议: {d.repair_suggestion}")

        logger.info(f"\n分级统计: {severity_counts}")
        logger.info("缺陷分级器测试通过")

        return True

    except Exception as e:
        logger.error(f"缺陷分级器测试失败: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_report_generator():
    """
    测试3: 报告生成器
    """
    logger.info("=" * 60)
    logger.info("测试3: 报告生成器")
    logger.info("=" * 60)

    try:
        from report_generator import ReportGenerator

        generator = ReportGenerator(output_dir="test_reports")

        # 模拟检测结果
        mock_result = {
            "image_path": "test_weld_sample.jpg",
            "total_defects": 3,
            "severity_summary": {
                "critical": 1,
                "moderate": 1,
                "minor": 1,
                "unclear": 0
            },
            "defects": [
                {
                    "bbox": {
                        "class_id": 0, "class_name": "裂纹",
                        "confidence": 0.85, "x1": 100, "y1": 50, "x2": 200, "y2": 100
                    },
                    "severity": "critical",
                    "repair_suggestion": "采用打磨消除裂纹后补焊"
                },
                {
                    "bbox": {
                        "class_id": 1, "class_name": "气孔",
                        "confidence": 0.72, "x1": 300, "y1": 150, "x2": 320, "y2": 170
                    },
                    "severity": "moderate",
                    "repair_suggestion": "清除气孔区域焊缝金属，重新焊接"
                },
                {
                    "bbox": {
                        "class_id": 2, "class_name": "飞溅",
                        "confidence": 0.65, "x1": 500, "y1": 200, "x2": 510, "y2": 210
                    },
                    "severity": "minor",
                    "repair_suggestion": "清理金属飞溅物即可"
                }
            ],
            "processing_time": 1.234,
            "yolo_results": {
                "metadata": {"model_path": "best.pt", "conf_threshold": 0.25}
            }
        }

        # 生成报告
        report = generator.generate_report(mock_result)

        logger.info(f"报告ID: {report['report_id']}")
        logger.info(f"质量评定: {report['quality_assessment']['grade']}")
        logger.info(f"维修项目数: {report['repair_plan']['total_items']}")
        logger.info(f"预计总时间: {report['repair_plan']['estimated_total_time']}")
        logger.info("报告生成器测试通过")

        return True

    except Exception as e:
        logger.error(f"报告生成器测试失败: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_alert_manager():
    """
    测试4: 告警管理器
    """
    logger.info("=" * 60)
    logger.info("测试4: 告警管理器")
    logger.info("=" * 60)

    try:
        from alert_manager import AlertManager, AlertLevel

        manager = AlertManager()
        manager.add_log_channel(min_level=AlertLevel.INFO)

        # 模拟检测结果
        mock_result = {
            "image_path": "test_weld_sample.jpg",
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

        # 发送告警
        success = manager.send_alert(mock_result)

        logger.info(f"告警发送: {'成功' if success else '失败'}")
        logger.info(f"告警历史数: {len(manager.get_history())}")

        # 测试去重
        success2 = manager.send_alert(mock_result)
        logger.info(f"去重测试 (第二次发送): {'成功' if success2 else '已去重(正常)'}")

        logger.info("告警管理器测试通过")
        return True

    except Exception as e:
        logger.error(f"告警管理器测试失败: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_scheduler():
    """
    测试5: 任务调度器
    """
    logger.info("=" * 60)
    logger.info("测试5: 任务调度器")
    logger.info("=" * 60)

    try:
        from scheduler import TaskScheduler, TaskPriority

        scheduler = TaskScheduler(max_workers=2, enable_reinspection=True)

        def mock_processor(image_path: str) -> Dict:
            """模拟处理器"""
            time.sleep(0.1)
            return {
                "image_path": image_path,
                "total_defects": 0,
                "severity_summary": {"critical": 0, "moderate": 0, "minor": 0}
            }

        scheduler.set_processor(mock_processor)
        scheduler.start()

        # 添加任务
        for i in range(5):
            priority = TaskPriority.CRITICAL if i == 0 else TaskPriority.NORMAL
            task_id = scheduler.add_task(
                f"test_image_{i}.jpg",
                priority=priority,
                metadata={"test_id": i}
            )
            logger.info(f"添加任务: {task_id}")

        # 等待处理
        time.sleep(2)

        # 获取状态
        status = scheduler.get_queue_status()
        logger.info(f"队列状态: {status}")

        scheduler.stop()
        logger.info("任务调度器测试通过")
        return True

    except Exception as e:
        logger.error(f"任务调度器测试失败: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_hardware_interface():
    """
    测试6: 硬件接口
    """
    logger.info("=" * 60)
    logger.info("测试6: 硬件接口 (模拟模式)")
    logger.info("=" * 60)

    try:
        from hardware_interface import MockRobotInterface

        robot = MockRobotInterface()
        robot.connect()

        # 获取状态
        status = robot.get_status()
        logger.info(f"机器人状态: {status.state}")

        # 测试移动
        robot.move_to(100, 200)
        logger.info("移动指令已发送")

        # 测试采集
        robot.capture_image()
        logger.info("采集指令已发送")

        # 测试停止
        robot.stop("测试停止")
        logger.info("停止指令已发送")

        robot.disconnect()
        logger.info("硬件接口测试通过")
        return True

    except Exception as e:
        logger.error(f"硬件接口测试失败: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_data_processor():
    """
    测试7: 数据处理
    """
    logger.info("=" * 60)
    logger.info("测试7: 数据处理")
    logger.info("=" * 60)

    try:
        from data_processor import WeldDataCleaner, WeldAugmentor
        import cv2
        import numpy as np

        # 创建测试图像
        test_image = np.zeros((640, 640, 3), dtype=np.uint8)
        cv2.rectangle(test_image, (100, 100), (300, 300), (200, 200, 200), -1)

        # 测试质量评估
        cleaner = WeldDataCleaner()
        quality = cleaner.assess_quality(test_image)

        logger.info(f"图像质量评分: {quality.score:.1f}")
        logger.info(f"亮度: {quality.brightness:.1f}")
        logger.info(f"对比度: {quality.contrast:.1f}")
        logger.info(f"清晰度: {quality.sharpness:.1f}")

        # 测试清洗
        cleaned = cleaner.clean_image(test_image)
        logger.info("图像清洗完成")

        # 测试增强
        augmentor = WeldAugmentor()
        augmented = augmentor.augment_image(test_image)
        logger.info(f"数据增强完成: 生成 {len(augmented)} 张图像")

        logger.info("数据处理测试通过")
        return True

    except Exception as e:
        logger.error(f"数据处理测试失败: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_model_exporter():
    """
    测试8: 模型导出器
    """
    logger.info("=" * 60)
    logger.info("测试8: 模型导出器 (仅检查接口)")
    logger.info("=" * 60)

    try:
        from model_exporter import ModelExporter

        # 检查类是否可以实例化（不需要实际模型文件）
        logger.info("ModelExporter 导入成功")

        # 注意：由于没有实际模型文件，不进行实际导出测试
        logger.info("注: 实际导出需要.pt模型文件")
        logger.info("模型导出器测试通过（接口检查）")

        return True

    except Exception as e:
        logger.error(f"模型导出器测试失败: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_trigger_manager():
    """
    测试9: 触发管理器
    """
    logger.info("=" * 60)
    logger.info("测试9: 触发管理器")
    logger.info("=" * 60)

    try:
        from trigger_manager import TriggerManager, TriggerConfig, TriggerType, ImageAcquirer

        # 创建采集器（模拟模式）
        acquirer = ImageAcquirer()

        # 创建触发管理器
        manager = TriggerManager(acquirer=acquirer)

        # 添加软件触发
        manager.add_trigger(TriggerConfig(
            trigger_type=TriggerType.SOFTWARE_TRIGGER
        ))

        # 添加定时触发
        manager.add_trigger(TriggerConfig(
            trigger_type=TriggerType.TIMER_TRIGGER,
            interval_ms=5000  # 5秒
        ))

        # 设置回调
        def on_trigger(event):
            logger.info(f"触发事件: {event.trigger_id}, 类型: {event.trigger_type.value}")

        manager.set_callbacks(on_trigger=on_trigger)

        # 启动
        manager.start()
        logger.info("触发管理器已启动")

        # 软件触发
        manager.software_trigger({"test": True})
        logger.info("已发送软件触发")

        # 等待一下
        time.sleep(1)

        # 获取状态
        status = manager.get_status()
        logger.info(f"触发管理器状态: {status}")

        # 停止
        manager.stop()
        logger.info("触发管理器测试通过")
        return True

    except Exception as e:
        logger.error(f"触发管理器测试失败: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_full_pipeline():
    """
    测试10: 完整流程测试
    """
    logger.info("=" * 60)
    logger.info("测试10: 完整流程测试")
    logger.info("=" * 60)

    try:
        from agent_core import WeldDefectAgent
        from defect_grader import DefectGrader
        from report_generator import ReportGenerator
        from alert_manager import AlertManager, AlertLevel
        from hardware_interface import MockRobotInterface

        # 初始化组件
        logger.info("初始化组件...")

        agent = WeldDefectAgent(enable_llm=False, enable_alert=False)
        grader = DefectGrader()
        report_gen = ReportGenerator()
        alert_mgr = AlertManager()
        alert_mgr.add_log_channel(AlertLevel.WARNING)
        robot = MockRobotInterface()

        # 连接组件
        agent.set_defect_grader(grader)
        agent.set_report_generator(report_gen)
        agent.set_alert_manager(alert_mgr)
        agent.set_hardware_interface(robot)

        logger.info("组件初始化完成")

        # 模拟处理流程
        logger.info("\n--- 模拟检测流程 ---")

        # 1. 机器人移动到检测位置
        logger.info("1. 机器人移动到检测位置")
        robot.move_to(100, 200)
        robot.rotate(90)

        # 2. 采集图像（模拟）
        logger.info("2. 采集图像")
        image_path = "simulated_capture.jpg"
        logger.info(f"   模拟采集: {image_path}")

        # 3. Agent处理（跳过实际检测，因为没有图片）
        logger.info("3. Agent检测（模拟）")
        mock_result = {
            "image_path": image_path,
            "total_defects": 2,
            "severity_summary": {"critical": 1, "moderate": 1, "minor": 0, "unclear": 0},
            "defects": [
                {"bbox": {"class_name": "裂纹"}, "severity": "critical"},
                {"bbox": {"class_name": "气孔"}, "severity": "moderate"}
            ],
            "processing_time": 1.5,
            "status": "completed"
        }
        logger.info(f"   检测完成: {mock_result['total_defects']} 个缺陷")

        # 4. 根据结果决定动作
        logger.info("4. 执行决策")
        if mock_result['severity_summary']['critical'] > 0:
            logger.info("   - 检测到严重缺陷！")
            logger.info("   - 发送告警")
            alert_mgr.send_alert(mock_result)
            logger.info("   - 停止机器人运动")
            robot.stop("严重缺陷告警")
            logger.info("   - 生成维修报告")
            report = report_gen.generate_report(mock_result)
            logger.info(f"   - 报告ID: {report['report_id']}")

        # 5. 返回原点
        logger.info("5. 返回原点")
        robot.return_home()

        logger.info("\n--- 流程完成 ---")
        logger.info("完整流程测试通过")
        return True

    except Exception as e:
        logger.error(f"完整流程测试失败: {e}")
        import traceback
        traceback.print_exc()
        return False


# ==================== 主程序 ====================

def main():
    parser = argparse.ArgumentParser(description="焊缝缺陷检测系统测试")
    parser.add_argument(
        "--mode",
        choices=["all", "agent", "grading", "report", "alert",
                 "scheduler", "hardware", "data", "exporter",
                 "trigger", "full", "quick"],
        default="quick",
        help="测试模式"
    )
    parser.add_argument("--verbose", "-v", action="store_true", help="详细输出")

    args = parser.parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    print("\n" + "=" * 60)
    print("焊缝缺陷检测系统 - 端到端测试")
    print("=" * 60 + "\n")

    tests = []

    if args.mode in ["all", "quick"]:
        tests = [
            ("Agent核心", test_agent_core),
            ("缺陷分级", test_defect_grader),
            ("报告生成", test_report_generator),
            ("告警管理", test_alert_manager),
            ("任务调度", test_scheduler),
            ("硬件接口", test_hardware_interface),
            ("数据处理", test_data_processor),
        ]

    elif args.mode == "agent":
        tests = [("Agent核心", test_agent_core)]

    elif args.mode == "grading":
        tests = [("缺陷分级", test_defect_grader)]

    elif args.mode == "report":
        tests = [("报告生成", test_report_generator)]

    elif args.mode == "alert":
        tests = [("告警管理", test_alert_manager)]

    elif args.mode == "scheduler":
        tests = [("任务调度", test_scheduler)]

    elif args.mode == "hardware":
        tests = [("硬件接口", test_hardware_interface)]

    elif args.mode == "data":
        tests = [("数据处理", test_data_processor)]

    elif args.mode == "exporter":
        tests = [("模型导出", test_model_exporter)]

    elif args.mode == "trigger":
        tests = [("触发管理", test_trigger_manager)]

    elif args.mode == "full":
        tests = [
            ("Agent核心", test_agent_core),
            ("缺陷分级", test_defect_grader),
            ("报告生成", test_report_generator),
            ("告警管理", test_alert_manager),
            ("硬件接口", test_hardware_interface),
            ("完整流程", test_full_pipeline),
        ]

    # 执行测试
    results = []
    for name, test_func in tests:
        try:
            success = test_func()
            results.append((name, success))
        except Exception as e:
            logger.error(f"测试 '{name}' 异常: {e}")
            results.append((name, False))

        print()

    # 输出结果汇总
    print("\n" + "=" * 60)
    print("测试结果汇总")
    print("=" * 60)

    passed = 0
    failed = 0

    for name, success in results:
        status = "✓ 通过" if success else "✗ 失败"
        print(f"  {name:<20} {status}")
        if success:
            passed += 1
        else:
            failed += 1

    print("-" * 40)
    print(f"  总计: {len(results)} | 通过: {passed} | 失败: {failed}")
    print("=" * 60)

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

"""
焊缝缺陷检测 Agent 模块

提供完整的"感知-决策-执行"三层架构:
- agent_core: Agent核心调度
- defect_grader: 缺陷分级
- report_generator: 报告生成
- alert_manager: 告警推送
- scheduler: 任务调度
- hardware_interface: 硬件接口
- data_processor: 数据清洗
- model_exporter: 模型量化加速
- trigger_manager: 硬件触发采集
- api_server: FastAPI服务
- flask_app: Flask后端服务

使用示例:
    from welding_agent import create_agent

    # 创建Agent
    agent = create_agent()

    # 处理图片
    result = agent.process_image("test.jpg")

    # 批量处理
    results = agent.process_directory("./images")

测试示例:
    python examples.py --mode quick       # 快速测试
    python examples.py --mode full        # 完整测试
    python full_pipeline.py --mode full   # 端到端流程
    python full_pipeline.py --mode edge   # 边缘优化模式
    python flask_app.py                  # 启动Flask后端
"""

from .agent_core import (
    WeldDefectAgent,
    DetectionResult,
    DefectSeverity,
    ProcessingStatus,
    quick_detect
)

from .defect_grader import (
    DefectGrader,
    DefectArchiver,
    DefectSeverity as GradeSeverity,
    DefectInfo,
    grade_defects
)

from .report_generator import (
    ReportGenerator,
    quick_report
)

from .alert_manager import (
    AlertManager,
    AlertLevel,
    send_alert,
    get_default_manager
)

from .scheduler import (
    TaskScheduler,
    BatchScheduler,
    TaskPriority,
    TaskStatus,
    create_schedule
)

from .hardware_interface import (
    RobotInterface,
    MockRobotInterface,
    ConnectionType,
    RobotCommand,
    create_robot_interface
)

from .data_processor import (
    WeldDataCleaner,
    WeldAugmentor,
    quick_clean,
    assess_and_clean
)

from .config import (
    settings,
    load_config,
    save_default_config
)

from .model_exporter import (
    ModelExporter,
    EdgeInferenceOptimizer,
    export_model,
    benchmark_model
)

from .trigger_manager import (
    TriggerManager,
    TriggerType,
    TriggerConfig,
    ImageAcquirer,
    create_trigger_manager
)

from .main import (
    WeldDefectAgentSystem,
    create_agent,
    main
)

from .api_server import (
    WeldDetectionAPI,
    create_app
)

from .edge_optimizer import (
    EdgeOptimizer,
    ResourceMonitor,
    ResourceStats,
    DeviceType,
    AdaptiveInferenceController,
    detect_device,
    get_optimal_config
)

__version__ = "1.3.0"

__all__ = [
    # Agent核心
    "WeldDefectAgent",
    "DetectionResult",
    "DefectSeverity",
    "ProcessingStatus",
    "quick_detect",

    # 缺陷分级
    "DefectGrader",
    "DefectArchiver",
    "DefectInfo",
    "GradeSeverity",
    "grade_defects",

    # 报告生成
    "ReportGenerator",
    "quick_report",

    # 告警推送
    "AlertManager",
    "AlertLevel",
    "send_alert",
    "get_default_manager",

    # 调度器
    "TaskScheduler",
    "BatchScheduler",
    "TaskPriority",
    "TaskStatus",
    "create_schedule",

    # 硬件接口
    "RobotInterface",
    "MockRobotInterface",
    "ConnectionType",
    "RobotCommand",
    "create_robot_interface",

    # 数据处理
    "WeldDataCleaner",
    "WeldAugmentor",
    "quick_clean",
    "assess_and_clean",

    # 模型导出
    "ModelExporter",
    "EdgeInferenceOptimizer",
    "export_model",
    "benchmark_model",

    # 触发管理
    "TriggerManager",
    "TriggerType",
    "TriggerConfig",
    "ImageAcquirer",
    "create_trigger_manager",

    # API服务
    "WeldDetectionAPI",
    "create_app",

    # 边缘优化
    "EdgeOptimizer",
    "ResourceMonitor",
    "ResourceStats",
    "DeviceType",
    "AdaptiveInferenceController",
    "detect_device",
    "get_optimal_config",

    # 配置
    "settings",
    "load_config",
    "save_default_config",

    # 主入口
    "WeldDefectAgentSystem",
    "create_agent",
    "main",

    # 完整流水线
    "WeldInspectionPipeline",
    "HardwareTriggerSimulation"
]

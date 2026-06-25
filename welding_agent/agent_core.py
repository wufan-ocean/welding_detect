"""
焊缝缺陷检测 Agent 核心模块
实现"感知-决策-执行"三层架构

架构说明:
- 感知层(Perception): YOLO视觉模型检测，获取缺陷位置和类别
- 决策层(Decision): LLM语义理解，缺陷分级，维修建议生成
- 执行层(Execution): 报告生成，告警推送，指令下发

使用示例:
    from agent_core import WeldDefectAgent

    agent = WeldDefectAgent()
    result = agent.process_image("test.jpg")
    print(result)
"""

import time
import json
import logging
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass, field
from enum import Enum
from datetime import datetime

# 配置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class DefectSeverity(Enum):
    """缺陷严重等级"""
    CRITICAL = "critical"      # 严重：裂纹、未熔合等，立即告警
    MODERATE = "moderate"      # 中等：气孔、夹渣等，需要关注
    MINOR = "minor"           # 轻微：飞溅等，静默归档
    UNCLEAR = "unclear"       # 模糊：置信度低，需二次采集


class ProcessingStatus(Enum):
    """处理状态"""
    PENDING = "pending"        # 待处理
    PROCESSING = "processing"  # 处理中
    COMPLETED = "completed"    # 完成
    FAILED = "failed"          # 失败
    RETRY = "retry"           # 重试


@dataclass
class BoundingBox:
    """检测框"""
    x1: float          # 左上角x
    y1: float          # 左上角y
    x2: float          # 右下角x
    y2: float          # 右下角y
    confidence: float  # 置信度
    class_id: int      # 类别ID
    class_name: str    # 类别名称

    @property
    def area(self) -> float:
        """计算框面积"""
        return (self.x2 - self.x1) * (self.y2 - self.y1)

    @property
    def center(self) -> Tuple[float, float]:
        """计算中心点"""
        return ((self.x1 + self.x2) / 2, (self.y1 + self.y2) / 2)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "x1": self.x1, "y1": self.y1,
            "x2": self.x2, "y2": self.y2,
            "confidence": self.confidence,
            "class_id": self.class_id,
            "class_name": self.class_name
        }


@dataclass
class DefectInfo:
    """缺陷信息"""
    bbox: BoundingBox
    severity: DefectSeverity
    description: str = ""
    repair_suggestion: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bbox": self.bbox.to_dict(),
            "severity": self.severity.value,
            "description": self.description,
            "repair_suggestion": self.repair_suggestion
        }


@dataclass
class DetectionResult:
    """检测结果"""
    image_path: str
    timestamp: str
    total_defects: int
    critical_count: int = 0
    moderate_count: int = 0
    minor_count: int = 0
    unclear_count: int = 0
    defects: List[DefectInfo] = field(default_factory=list)
    yolo_results: Dict[str, Any] = field(default_factory=dict)
    llm_analysis: Dict[str, Any] = field(default_factory=dict)
    status: ProcessingStatus = ProcessingStatus.PENDING
    processing_time: float = 0.0
    error_message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "image_path": self.image_path,
            "timestamp": self.timestamp,
            "total_defects": self.total_defects,
            "severity_summary": {
                "critical": self.critical_count,
                "moderate": self.moderate_count,
                "minor": self.minor_count,
                "unclear": self.unclear_count
            },
            "defects": [d.to_dict() for d in self.defects],
            "yolo_results": self.yolo_results,
            "llm_analysis": self.llm_analysis,
            "status": self.status.value,
            "processing_time": self.processing_time,
            "error_message": self.error_message
        }

    @property
    def has_critical(self) -> bool:
        """是否有严重缺陷"""
        return self.critical_count > 0

    @property
    def needs_reinspection(self) -> bool:
        """是否需要二次采集"""
        return self.unclear_count > 0


class WeldDefectAgent:
    """
    焊缝缺陷检测 Agent

    三层架构:
    1. 感知层: YOLO模型检测缺陷
    2. 决策层: 缺陷分级 + LLM语义分析
    3. 执行层: 报告生成 + 告警推送 + 系统联动
    """

    def __init__(
        self,
        yolo_model_path: Optional[str] = None,
        llm_api_key: Optional[str] = None,
        llm_base_url: Optional[str] = None,
        conf_threshold: float = 0.25,
        iou_threshold: float = 0.45,
        enable_llm: bool = True,
        enable_alert: bool = True
    ):
        """
        初始化 Agent

        Args:
            yolo_model_path: YOLO模型路径
            llm_api_key: LLM API密钥
            llm_base_url: LLM API地址
            conf_threshold: YOLO置信度阈值
            iou_threshold: YOLO NMS阈值
            enable_llm: 是否启用LLM分析
            enable_alert: 是否启用告警
        """
        self.conf_threshold = conf_threshold
        self.iou_threshold = iou_threshold
        self.enable_llm = enable_llm
        self.enable_alert = enable_alert

        # 延迟导入，避免不需要时也加载torch
        self._yolo_model = None
        self._yolo_model_path = yolo_model_path
        self._llm_client = None
        self._llm_api_key = llm_api_key
        self._llm_base_url = llm_base_url

        # 子模块占位（后续注入）
        self._defect_grader = None
        self._report_generator = None
        self._alert_manager = None
        self._scheduler = None
        self._hardware_interface = None

        logger.info("WeldDefectAgent 初始化完成")
        logger.info(f"  - LLM启用: {enable_llm}")
        logger.info(f"  - 告警启用: {enable_alert}")
        logger.info(f"  - 置信度阈值: {conf_threshold}")

    # ==================== 感知层 ====================

    def _load_yolo_model(self):
        """延迟加载YOLO模型"""
        if self._yolo_model is not None:
            return

        logger.info("加载YOLO模型...")
        try:
            from ultralytics import YOLO

            # 如果没有指定模型，尝试从welding_yolo目录查找
            if self._yolo_model_path is None:
                base_dir = Path(__file__).parent.parent / "welding_yolo"
                model_paths = [
                    base_dir / "weights" / "best.pt",
                    base_dir / "runs" / "segment" / "weights" / "best.pt",
                ]
                for path in model_paths:
                    if path.exists():
                        self._yolo_model_path = str(path)
                        break

                if self._yolo_model_path is None:
                    logger.warning("未找到本地模型，使用预训练模型")
                    self._yolo_model_path = "yolo11n-seg.pt"

            self._yolo_model = YOLO(self._yolo_model_path)
            logger.info(f"YOLO模型加载成功: {self._yolo_model_path}")

        except ImportError as e:
            logger.error(f"请先安装ultralytics: pip install ultralytics")
            raise e
        except Exception as e:
            logger.error(f"YOLO模型加载失败: {e}")
            raise

    def _load_llm_client(self):
        """延迟加载LLM客户端"""
        if self._llm_client is not None:
            return

        if not self.enable_llm:
            return

        logger.info("初始化LLM客户端...")
        try:
            from openai import OpenAI

            # 如果没有配置，尝试从qwen_vl的config读取
            if self._llm_api_key is None:
                config_path = Path(__file__).parent.parent / "welding_yolo" / "qwen_vl" / "config.py"
                if config_path.exists():
                    with open(config_path, 'r', encoding='utf-8') as f:
                        content = f.read()
                        # 简单解析API Key
                        for line in content.split('\n'):
                            if 'DASHSCOPE_API_KEY' in line and '=' in line:
                                parts = line.split('=')
                                if len(parts) >= 2:
                                    key = parts[1].strip().strip('"\'')
                                    if key and key != "your-api-key-here":
                                        self._llm_api_key = key
                                        break

            if self._llm_api_key is None or self._llm_api_key == "your-api-key-here":
                logger.warning("未配置LLM API Key，跳过LLM分析")
                self.enable_llm = False
                return

            if self._llm_base_url is None:
                self._llm_base_url = "https://dashscope.aliyuncs.com/compatible-mode/v1"

            self._llm_client = OpenAI(
                api_key=self._llm_api_key,
                base_url=self._llm_base_url
            )
            logger.info("LLM客户端初始化成功")

        except ImportError:
            logger.warning("请先安装openai: pip install openai")
            self.enable_llm = False
        except Exception as e:
            logger.warning(f"LLM客户端初始化失败: {e}")
            self.enable_llm = False

    @property
    def yolo_model(self):
        """获取YOLO模型（延迟加载）"""
        if self._yolo_model is None:
            self._load_yolo_model()
        return self._yolo_model

    def perceive(self, image_path: str) -> Tuple[List[BoundingBox], Dict[str, Any]]:
        """
        感知层: YOLO模型检测

        Args:
            image_path: 图片路径

        Returns:
            检测到的缺陷框列表，元数据字典
        """
        logger.info(f"感知层处理: {image_path}")

        import cv2
        img = cv2.imread(image_path)
        if img is None:
            raise ValueError(f"无法读取图片: {image_path}")

        # YOLO推理
        results = self.yolo_model(
            img,
            conf=self.conf_threshold,
            iou=self.iou_threshold,
            verbose=False
        )

        result = results[0]
        boxes = []

        # 解析检测结果
        if result.boxes is not None and len(result.boxes) > 0:
            # 获取类别名称映射
            class_names = self._get_class_names()

            for i in range(len(result.boxes)):
                box = result.boxes[i]
                xyxy = box.xyxy[0].cpu().numpy()

                bbox = BoundingBox(
                    x1=float(xyxy[0]),
                    y1=float(xyxy[1]),
                    x2=float(xyxy[2]),
                    y2=float(xyxy[3]),
                    confidence=float(box.conf[0]),
                    class_id=int(box.cls[0]),
                    class_name=class_names.get(int(box.cls[0]), f"class_{int(box.cls[0])}")
                )
                boxes.append(bbox)

        metadata = {
            "image_shape": img.shape,
            "detection_count": len(boxes),
            "model_path": self._yolo_model_path,
            "conf_threshold": self.conf_threshold
        }

        logger.info(f"感知层完成: 检测到 {len(boxes)} 个目标")
        return boxes, metadata

    def _get_class_names(self) -> Dict[int, str]:
        """获取类别名称映射"""
        try:
            from utils.visualize import CLASS_NAMES
            return {i: name for i, name in enumerate(CLASS_NAMES)}
        except ImportError:
            # 备用默认类别
            return {
                0: "裂纹", 1: "气孔", 2: "飞溅", 3: "焊缝",
                4: "焊瘤", 5: "咬边", 6: "未熔合", 7: "夹渣",
                8: "未焊透", 9: "成形不良", 10: "烧穿"
            }

    # ==================== 决策层 ====================

    def decide(self, detection_result: DetectionResult) -> DetectionResult:
        """
        决策层: 缺陷分级 + LLM分析

        Args:
            detection_result: 检测结果

        Returns:
            更新后的检测结果
        """
        logger.info("决策层处理...")

        # 1. 缺陷分级
        if self._defect_grader:
            defects = self._defect_grader.grade_defects(
                detection_result.yolo_results.get("boxes", [])
            )
            detection_result.defects = defects

            # 统计各级别数量
            for d in defects:
                if d.severity == DefectSeverity.CRITICAL:
                    detection_result.critical_count += 1
                elif d.severity == DefectSeverity.MODERATE:
                    detection_result.moderate_count += 1
                elif d.severity == DefectSeverity.MINOR:
                    detection_result.minor_count += 1
                elif d.severity == DefectSeverity.UNCLEAR:
                    detection_result.unclear_count += 1
        else:
            # 使用默认分级逻辑
            self._default_grading(detection_result)

        # 2. LLM语义分析（仅对严重缺陷）
        if self.enable_llm and detection_result.has_critical:
            llm_analysis = self._analyze_with_llm(detection_result)
            detection_result.llm_analysis = llm_analysis

        detection_result.status = ProcessingStatus.COMPLETED
        logger.info(f"决策层完成: critical={detection_result.critical_count}, "
                   f"moderate={detection_result.moderate_count}, "
                   f"minor={detection_result.minor_count}")

        return detection_result

    def _default_grading(self, result: DetectionResult):
        """默认缺陷分级逻辑"""
        # 严重缺陷类别
        critical_classes = {0, 6, 7, 8}  # 裂纹、未熔合、夹渣、未焊透

        for bbox in result.yolo_results.get("boxes", []):
            severity = DefectSeverity.MINOR

            if bbox.class_id in critical_classes:
                severity = DefectSeverity.CRITICAL
            elif bbox.confidence < 0.4:
                severity = DefectSeverity.UNCLEAR
            elif bbox.class_id in {1, 4, 5}:  # 气孔、焊瘤、咬边
                severity = DefectSeverity.MODERATE

            defect = DefectInfo(
                bbox=bbox,
                severity=severity,
                description=f"检测到{bbox.class_name}，置信度{bbox.confidence:.2f}"
            )
            result.defects.append(defect)

            # 统计
            if severity == DefectSeverity.CRITICAL:
                result.critical_count += 1
            elif severity == DefectSeverity.MODERATE:
                result.moderate_count += 1
            elif severity == DefectSeverity.UNCLEAR:
                result.unclear_count += 1
            else:
                result.minor_count += 1

    def _analyze_with_llm(self, result: DetectionResult) -> Dict[str, Any]:
        """
        使用LLM进行语义分析

        Args:
            result: 检测结果

        Returns:
            LLM分析结果
        """
        if not self._llm_client:
            self._load_llm_client()

        if self._llm_client is None:
            return {"error": "LLM客户端未初始化"}

        # 构建分析prompt
        prompt = self._build_analysis_prompt(result)

        try:
            response = self._llm_client.chat.completions.create(
                model="qwen-vl-max",
                messages=[
                    {"role": "system", "content": "你是一位专业的焊缝检测工程师。"},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.1,
                max_tokens=2048
            )

            content = response.choices[0].message.content

            # 尝试解析JSON
            try:
                # 提取JSON部分
                if "```json" in content:
                    content = content.split("```json")[1].split("```")[0]
                elif "```" in content:
                    content = content.split("```")[1].split("```")[0]

                return {"analysis": json.loads(content.strip()), "raw": content}
            except json.JSONDecodeError:
                return {"analysis": {"text": content}, "raw": content}

        except Exception as e:
            logger.error(f"LLM分析失败: {e}")
            return {"error": str(e)}

    def _build_analysis_prompt(self, result: DetectionResult) -> str:
        """构建LLM分析prompt"""
        defects_text = []
        for d in result.defects:
            if d.severity == DefectSeverity.CRITICAL:
                defects_text.append(
                    f"- {d.bbox.class_name}: 置信度{d.bbox.confidence:.2f}, "
                    f"位置({d.bbox.x1:.0f},{d.bbox.y1:.0f})"
                )

        prompt = f"""分析以下焊缝缺陷检测结果，生成维修建议：

检测到 {result.critical_count} 个严重缺陷:
{chr(10).join(defects_text)}

请以JSON格式返回分析结果:
{{
    "defect_analysis": "缺陷成因分析",
    "repair_priority": "维修优先级: 高/中/低",
    "repair_suggestions": [
        {{
            "defect_type": "缺陷类型",
            "action": "维修措施",
            "tools_needed": ["所需工具"],
            "estimated_time": "预计时间"
        }}
    ],
    "safety_check": "安全注意事项",
    "quality_standard": "相关质量标准"
}}
"""
        return prompt

    # ==================== 执行层 ====================

    def execute(self, result: DetectionResult) -> DetectionResult:
        """
        执行层: 报告生成 + 告警推送 + 系统联动

        Args:
            result: 检测结果

        Returns:
            更新后的检测结果
        """
        logger.info("执行层处理...")

        # 1. 生成维修报告
        if self._report_generator and result.has_critical:
            report = self._report_generator.generate_report(result)
            logger.info(f"维修报告已生成: {report.get('report_id', 'N/A')}")

        # 2. 发送告警
        if self.enable_alert and result.has_critical:
            if self._alert_manager:
                self._alert_manager.send_alert(result)
                logger.info("告警已推送")

        # 3. 系统联动（硬件指令）
        if self._hardware_interface and result.has_critical:
            self._hardware_interface.send_command("STOP", {
                "reason": "检测到严重缺陷",
                "defect_count": result.critical_count
            })
            logger.info("机器人控制指令已发送")

        # 4. 需要二次采集
        if result.needs_reinspection:
            if self._scheduler:
                self._scheduler.schedule_reinspection(result.image_path)
                logger.info("已安排二次采集")

        result.status = ProcessingStatus.COMPLETED
        logger.info("执行层完成")
        return result

    # ==================== 公开接口 ====================

    def process_image(self, image_path: str) -> Dict[str, Any]:
        """
        处理单张图片的完整流程

        Args:
            image_path: 图片路径

        Returns:
            检测结果字典
        """
        start_time = time.time()
        result = DetectionResult(
            image_path=image_path,
            timestamp=datetime.now().isoformat(),
            total_defects=0,
            status=ProcessingStatus.PROCESSING
        )

        try:
            # 感知层
            boxes, metadata = self.perceive(image_path)
            result.yolo_results = {
                "boxes": [b.to_dict() for b in boxes],
                "metadata": metadata
            }
            result.total_defects = len(boxes)

            if len(boxes) == 0:
                logger.info("未检测到缺陷")
                result.status = ProcessingStatus.COMPLETED
                return result.to_dict()

            # 决策层
            result = self.decide(result)

            # 执行层
            result = self.execute(result)

        except Exception as e:
            logger.error(f"处理失败: {e}")
            result.status = ProcessingStatus.FAILED
            result.error_message = str(e)

        result.processing_time = time.time() - start_time
        return result.to_dict()

    def process_batch(self, image_paths: List[str]) -> List[Dict[str, Any]]:
        """
        批量处理图片

        Args:
            image_paths: 图片路径列表

        Returns:
            检测结果列表
        """
        results = []
        for path in image_paths:
            logger.info(f"处理图片 {len(results)+1}/{len(image_paths)}: {path}")
            result = self.process_image(path)
            results.append(result)
        return results

    # ==================== 模块注入 ====================

    def set_defect_grader(self, grader):
        """设置缺陷分级器"""
        self._defect_grader = grader

    def set_report_generator(self, generator):
        """设置报告生成器"""
        self._report_generator = generator

    def set_alert_manager(self, manager):
        """设置告警管理器"""
        self._alert_manager = manager

    def set_scheduler(self, scheduler):
        """设置调度器"""
        self._scheduler = scheduler

    def set_hardware_interface(self, interface):
        """设置硬件接口"""
        self._hardware_interface = interface


# ==================== 快捷函数 ====================

def quick_detect(
    image_path: str,
    yolo_model_path: Optional[str] = None,
    conf_threshold: float = 0.25
) -> Dict[str, Any]:
    """
    快速检测接口

    Args:
        image_path: 图片路径
        yolo_model_path: YOLO模型路径
        conf_threshold: 置信度阈值

    Returns:
        检测结果
    """
    agent = WeldDefectAgent(
        yolo_model_path=yolo_model_path,
        conf_threshold=conf_threshold,
        enable_llm=False,
        enable_alert=False
    )
    return agent.process_image(image_path)


if __name__ == "__main__":
    # 测试代码
    import sys

    if len(sys.argv) > 1:
        image_path = sys.argv[1]
        print(f"检测图片: {image_path}")

        result = quick_detect(image_path)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print("用法: python agent_core.py <image_path>")

"""
缺陷分级器模块
根据缺陷类型、置信度、位置、尺寸等因素进行综合分级

分级策略:
1. 严重缺陷 (CRITICAL): 裂纹、未熔合、夹渣、未焊透等，需立即告警
2. 中等缺陷 (MODERATE): 气孔、焊瘤、咬边等，需关注
3. 轻微缺陷 (MINOR): 飞溅、磨凿痕等，静默归档
4. 模糊缺陷 (UNCLEAR): 置信度低，需二次采集确认

使用示例:
    from defect_grader import DefectGrader

    grader = DefectGrader()
    defects = grader.grade_defects(yolo_results)
"""

from typing import List, Dict, Any, Optional
from dataclasses import dataclass, asdict
from enum import Enum
from pathlib import Path
from datetime import datetime
import time
import json
import logging

logger = logging.getLogger(__name__)


class DefectSeverity(Enum):
    """缺陷严重等级"""
    CRITICAL = "critical"      # 严重
    MODERATE = "moderate"     # 中等
    MINOR = "minor"           # 轻微
    UNCLEAR = "unclear"       # 模糊，需二次采集


@dataclass
class GradingRule:
    """分级规则"""
    severity: DefectSeverity
    conditions: List[Dict[str, Any]]  # 满足任一条件即触发

    def matches(self, defect: Dict[str, Any]) -> bool:
        """检查缺陷是否匹配此规则"""
        for condition in self.conditions:
            if self._check_condition(defect, condition):
                return True
        return False

    def _check_condition(self, defect: Dict, condition: Dict) -> bool:
        """检查单个条件"""
        field = condition.get("field")
        operator = condition.get("op")
        value = condition.get("value")

        if field not in defect:
            return False

        defect_value = defect[field]

        if operator == "eq":
            return defect_value == value
        elif operator == "ne":
            return defect_value != value
        elif operator == "gt":
            return defect_value > value
        elif operator == "gte":
            return defect_value >= value
        elif operator == "lt":
            return defect_value < value
        elif operator == "lte":
            return defect_value <= value
        elif operator == "in":
            return defect_value in value
        elif operator == "contains":
            return value in str(defect_value)

        return False


@dataclass
class DefectInfo:
    """缺陷信息"""
    bbox: Dict[str, Any]
    severity: DefectSeverity
    reason: str = ""           # 分级原因
    description: str = ""
    repair_suggestion: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bbox": self.bbox,
            "severity": self.severity.value,
            "reason": self.reason,
            "description": self.description,
            "repair_suggestion": self.repair_suggestion
        }


class DefectGrader:
    """
    缺陷分级器

    支持多种分级策略:
    1. 基于缺陷类型
    2. 基于置信度
    3. 基于缺陷尺寸
    4. 基于缺陷位置
    5. 基于缺陷数量
    """

    # 缺陷类型定义
    DEFECT_TYPES = {
        0: {"name": "裂纹", "severity": "critical", "description": "焊缝表面细长裂缝"},
        1: {"name": "气孔", "severity": "moderate", "description": "焊缝表面孔洞或凹坑"},
        2: {"name": "飞溅", "severity": "minor", "description": "焊缝周围金属颗粒"},
        3: {"name": "焊缝", "severity": "info", "description": "正常焊缝区域"},
        4: {"name": "焊瘤", "severity": "moderate", "description": "焊缝边缘多余金属堆积"},
        5: {"name": "咬边", "severity": "moderate", "description": "焊缝边缘凹陷或缺口"},
        6: {"name": "未熔合", "severity": "critical", "description": "焊缝与母材未完全融合"},
        7: {"name": "夹渣", "severity": "critical", "description": "焊缝内部非金属夹杂物"},
        8: {"name": "未焊透", "severity": "critical", "description": "焊缝根部未完全穿透"},
        9: {"name": "成形不良", "severity": "minor", "description": "焊缝表面成形不符合要求"},
        10: {"name": "烧穿", "severity": "critical", "description": "焊接时金属烧穿"},
        11: {"name": "下榻", "severity": "moderate", "description": "焊缝金属下坠"},
        12: {"name": "错边", "severity": "moderate", "description": "焊缝两侧不对齐"},
        13: {"name": "漏焊", "severity": "critical", "description": "应焊区域未焊接"},
        14: {"name": "尺寸不合格", "severity": "minor", "description": "焊缝尺寸超出允许范围"},
        15: {"name": "电弧擦伤", "severity": "minor", "description": "电弧引燃造成的表面损伤"},
        16: {"name": "母材撕裂", "severity": "critical", "description": "母材表面撕裂"},
        17: {"name": "磨凿痕", "severity": "minor", "description": "打磨或凿击留下的痕迹"},
        18: {"name": "打磨过量", "severity": "minor", "description": "过度打磨导致焊缝过薄"},
    }

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """
        初始化分级器

        Args:
            config: 分级配置
        """
        self.config = config or {}

        # 置信度阈值
        self.high_conf_threshold = self.config.get("high_conf_threshold", 0.7)
        self.medium_conf_threshold = self.config.get("medium_conf_threshold", 0.4)
        self.low_conf_threshold = self.config.get("low_conf_threshold", 0.25)

        # 缺陷尺寸阈值（相对于图像尺寸的百分比）
        self.small_defect_threshold = self.config.get("small_defect_threshold", 0.01)  # 1%
        self.large_defect_threshold = self.config.get("large_defect_threshold", 0.1)  # 10%

        # 是否启用高级分级
        self.enable_advanced_grading = self.config.get("enable_advanced_grading", True)

        # 初始化分级规则
        self._init_grading_rules()

        logger.info("DefectGrader 初始化完成")
        logger.info(f"  - 高置信度阈值: {self.high_conf_threshold}")
        logger.info(f"  - 中置信度阈值: {self.medium_conf_threshold}")
        logger.info(f"  - 低置信度阈值: {self.low_conf_threshold}")

    def _init_grading_rules(self):
        """初始化分级规则"""
        self.grading_rules = []

        # 规则1: 严重缺陷类型 + 高置信度 → CRITICAL
        critical_types = [0, 6, 7, 8, 10, 13, 16]  # 裂纹、未熔合、夹渣、未焊透、烧穿、漏焊、母材撕裂
        self.grading_rules.append(GradingRule(
            severity=DefectSeverity.CRITICAL,
            conditions=[
                {"field": "class_id", "op": "in", "value": critical_types},
                {"field": "confidence", "op": "gte", "value": self.medium_conf_threshold}
            ]
        ))

        # 规则2: 中等缺陷类型 + 高置信度 → MODERATE
        moderate_types = [1, 4, 5, 11, 12]  # 气孔、焊瘤、咬边、下榻、错边
        self.grading_rules.append(GradingRule(
            severity=DefectSeverity.MODERATE,
            conditions=[
                {"field": "class_id", "op": "in", "value": moderate_types},
                {"field": "confidence", "op": "gte", "value": self.medium_conf_threshold}
            ]
        ))

        # 规则3: 低置信度 → UNCLEAR (需要二次采集)
        self.grading_rules.append(GradingRule(
            severity=DefectSeverity.UNCLEAR,
            conditions=[
                {"field": "confidence", "op": "lt", "value": self.low_conf_threshold}
            ]
        ))

        # 规则4: 轻微缺陷类型 → MINOR
        minor_types = [2, 9, 14, 15, 17, 18]  # 飞溅、成形不良、尺寸不合格、电弧擦伤、磨凿痕、打磨过量
        self.grading_rules.append(GradingRule(
            severity=DefectSeverity.MINOR,
            conditions=[
                {"field": "class_id", "op": "in", "value": minor_types}
            ]
        ))

    def grade_defects(self, yolo_results: List[Dict[str, Any]]) -> List[DefectInfo]:
        """
        对YOLO检测结果进行分级

        Args:
            yolo_results: YOLO检测结果列表，每项包含bbox信息

        Returns:
            分级后的缺陷信息列表
        """
        defects = []

        for result in yolo_results:
            defect_info = self._grade_single_defect(result)
            if defect_info:
                defects.append(defect_info)

        # 按严重程度排序
        severity_order = {
            DefectSeverity.CRITICAL: 0,
            DefectSeverity.MODERATE: 1,
            DefectSeverity.UNCLEAR: 2,
            DefectSeverity.MINOR: 3
        }
        defects.sort(key=lambda x: severity_order[x.severity])

        logger.info(f"分级完成: {len(defects)} 个缺陷, "
                   f"严重={sum(1 for d in defects if d.severity==DefectSeverity.CRITICAL)}, "
                   f"中等={sum(1 for d in defects if d.severity==DefectSeverity.MODERATE)}, "
                   f"轻微={sum(1 for d in defects if d.severity==DefectSeverity.MINOR)}, "
                   f"模糊={sum(1 for d in defects if d.severity==DefectSeverity.UNCLEAR)}")

        return defects

    def _grade_single_defect(self, result: Dict[str, Any]) -> Optional[DefectInfo]:
        """对单个缺陷进行分级"""
        class_id = result.get("class_id")
        confidence = result.get("confidence", 0)
        bbox = result  # bbox信息在result中

        # 跳过焊缝（仅作为参考）
        if class_id == 3:
            return None

        # 获取缺陷类型信息
        defect_type = self.DEFECT_TYPES.get(class_id, {
            "name": f"未知类型{class_id}",
            "severity": "minor",
            "description": ""
        })

        # 应用分级规则
        severity = self._apply_grading_rules(result, defect_type, confidence)

        # 生成原因
        reason = self._generate_reason(class_id, confidence, defect_type, severity)

        # 生成维修建议
        suggestion = self._generate_suggestion(class_id, severity)

        return DefectInfo(
            bbox=bbox,
            severity=severity,
            reason=reason,
            description=defect_type.get("description", ""),
            repair_suggestion=suggestion
        )

    def _apply_grading_rules(
        self,
        result: Dict[str, Any],
        defect_type: Dict[str, Any],
        confidence: float
    ) -> DefectSeverity:
        """应用分级规则确定严重程度"""
        # 高级分级：考虑尺寸和位置
        if self.enable_advanced_grading:
            area_ratio = self._calculate_area_ratio(result)
            if area_ratio > self.large_defect_threshold:
                # 大尺寸缺陷，提升严重程度
                base_severity = defect_type.get("severity", "minor")
                if base_severity == "minor":
                    return DefectSeverity.MODERATE
                elif base_severity == "moderate":
                    return DefectSeverity.CRITICAL

            elif area_ratio < self.small_defect_threshold:
                # 小尺寸缺陷 + 低置信度 → 模糊
                if confidence < self.medium_conf_threshold:
                    return DefectSeverity.UNCLEAR

        # 基于缺陷类型的基本分级
        base_severity = defect_type.get("severity", "minor")

        if base_severity == "critical":
            if confidence >= self.high_conf_threshold:
                return DefectSeverity.CRITICAL
            elif confidence >= self.medium_conf_threshold:
                return DefectSeverity.MODERATE
            else:
                return DefectSeverity.UNCLEAR

        elif base_severity == "moderate":
            if confidence >= self.medium_conf_threshold:
                return DefectSeverity.MODERATE
            elif confidence >= self.low_conf_threshold:
                return DefectSeverity.MINOR
            else:
                return DefectSeverity.UNCLEAR

        elif base_severity == "minor":
            if confidence >= self.medium_conf_threshold:
                return DefectSeverity.MINOR
            else:
                return DefectSeverity.UNCLEAR

        return DefectSeverity.MINOR

    def _calculate_area_ratio(self, bbox: Dict[str, Any]) -> float:
        """计算缺陷面积占图像的比例"""
        if all(k in bbox for k in ["x1", "y1", "x2", "y2"]):
            width = bbox["x2"] - bbox["x1"]
            height = bbox["y2"] - bbox["y1"]
            # 假设图像尺寸为1000x1000，可根据实际调整
            area_ratio = (width * height) / (1000 * 1000)
            return area_ratio
        return 0.0

    def _generate_reason(
        self,
        class_id: int,
        confidence: float,
        defect_type: Dict[str, Any],
        severity: DefectSeverity
    ) -> str:
        """生成分级原因"""
        type_name = defect_type.get("name", f"类型{class_id}")

        reasons = {
            DefectSeverity.CRITICAL: [
                f"检测到{type_name}，置信度{confidence:.2f}，属于严重缺陷类型",
                f"{type_name}是高危缺陷，需要立即处理"
            ],
            DefectSeverity.MODERATE: [
                f"检测到{type_name}，置信度{confidence:.2f}，属于中等缺陷",
                f"{type_name}需要关注，建议近期安排维修"
            ],
            DefectSeverity.MINOR: [
                f"检测到{type_name}，属于轻微缺陷",
                f"轻微{type_name}，可纳入后续维护计划"
            ],
            DefectSeverity.UNCLEAR: [
                f"检测结果置信度较低({confidence:.2f})，需要二次采集确认",
                f"缺陷类型不明确，建议重新采集图像进行复核"
            ]
        }

        import random
        return random.choice(reasons.get(severity, reasons[DefectSeverity.MINOR]))

    def _generate_suggestion(self, class_id: int, severity: DefectSeverity) -> str:
        """生成维修建议"""
        suggestions = {
            0: "裂纹：采用打磨消除裂纹后补焊，必要时进行无损检测验证",
            1: "气孔：清除气孔区域焊缝金属，重新焊接",
            2: "飞溅：清理金属飞溅物即可",
            4: "焊瘤：采用打磨或碳弧气刨清除多余金属",
            5: "咬边：填充焊缝金属修复咬边区域",
            6: "未熔合：清除未熔合区域，重新焊接",
            7: "夹渣：清除夹杂物，重新焊接",
            8: "未焊透：清除后重新焊接确保熔透",
            10: "烧穿：清除烧穿区域，补焊修复",
            13: "漏焊：补焊缺失区域",
            16: "母材撕裂：评估撕裂程度，严重时需更换母材",
        }

        base_suggestion = suggestions.get(class_id, "评估后进行相应修复")

        if severity == DefectSeverity.CRITICAL:
            return f"【紧急】{base_suggestion}"
        elif severity == DefectSeverity.MODERATE:
            return f"【建议】{base_suggestion}"
        elif severity == DefectSeverity.MINOR:
            return f"【记录】{base_suggestion}"
        else:
            return "【待确认】建议重新采集图像复核"

    def get_summary(self, defects: List[DefectInfo]) -> Dict[str, Any]:
        """获取分级汇总信息"""
        summary = {
            "total": len(defects),
            "by_severity": {
                "critical": 0,
                "moderate": 0,
                "minor": 0,
                "unclear": 0
            },
            "by_type": {},
            "requires_immediate_action": False,
            "requires_reinspection": False
        }

        for defect in defects:
            sev = defect.severity.value
            summary["by_severity"][sev] += 1

            class_name = defect.bbox.get("class_name", "unknown")
            if class_name not in summary["by_type"]:
                summary["by_type"][class_name] = 0
            summary["by_type"][class_name] += 1

            if defect.severity == DefectSeverity.CRITICAL:
                summary["requires_immediate_action"] = True
            if defect.severity == DefectSeverity.UNCLEAR:
                summary["requires_reinspection"] = True

        return summary


# ==================== 静默归档器 ====================

class DefectArchiver:
    """
    缺陷静默归档器

    功能:
    - 轻微缺陷自动归档，不推送告警
    - 归档记录持久化存储
    - 支持归档查询和统计
    """

    def __init__(self, archive_dir: str = "archives"):
        """
        初始化归档器

        Args:
            archive_dir: 归档存储目录
        """
        self.archive_dir = Path(archive_dir)
        self.archive_dir.mkdir(parents=True, exist_ok=True)

        # 归档索引文件
        self.index_file = self.archive_dir / "archive_index.json"
        self.index = self._load_index()

        logger.info(f"DefectArchiver 初始化完成, 归档目录: {self.archive_dir}")

    def _load_index(self) -> Dict[str, Any]:
        """加载归档索引"""
        if self.index_file.exists():
            with open(self.index_file, "r", encoding="utf-8") as f:
                return json.load(f)
        return {
            "total_archived": 0,
            "by_severity": {"critical": 0, "moderate": 0, "minor": 0},
            "by_type": {},
            "archives": []
        }

    def _save_index(self):
        """保存归档索引"""
        with open(self.index_file, "w", encoding="utf-8") as f:
            json.dump(self.index, f, ensure_ascii=False, indent=2)

    def archive(self, defect_info: DefectInfo, image_path: str, metadata: Optional[Dict] = None) -> str:
        """
        归档单个缺陷

        Args:
            defect_info: 缺陷信息
            image_path: 关联的图片路径
            metadata: 附加元数据

        Returns:
            归档ID
        """
        archive_id = f"ARCH-{int(time.time() * 1000)}"

        # 构建归档记录
        record = {
            "archive_id": archive_id,
            "timestamp": datetime.now().isoformat(),
            "image_path": image_path,
            "defect": defect_info.to_dict(),
            "metadata": metadata or {}
        }

        # 保存归档文件
        archive_file = self.archive_dir / f"{archive_id}.json"
        with open(archive_file, "w", encoding="utf-8") as f:
            json.dump(record, f, ensure_ascii=False, indent=2)

        # 更新索引
        self.index["total_archived"] += 1

        sev = defect_info.severity.value
        self.index["by_severity"][sev] = self.index["by_severity"].get(sev, 0) + 1

        class_name = defect_info.bbox.get("class_name", "unknown")
        self.index["by_type"][class_name] = self.index["by_type"].get(class_name, 0) + 1

        self.index["archives"].append({
            "archive_id": archive_id,
            "timestamp": record["timestamp"],
            "severity": sev,
            "type": class_name
        })

        # 只保留最近1000条索引
        if len(self.index["archives"]) > 1000:
            self.index["archives"] = self.index["archives"][-1000:]

        self._save_index()

        logger.info(f"缺陷已静默归档: {archive_id}, 类型: {class_name}, 严重程度: {sev}")

        return archive_id

    def archive_batch(self, defects: List[DefectInfo], image_path: str, metadata: Optional[Dict] = None) -> List[str]:
        """
        批量归档缺陷

        Args:
            defects: 缺陷列表
            image_path: 关联的图片路径
            metadata: 附加元数据

        Returns:
            归档ID列表
        """
        archive_ids = []
        for defect in defects:
            if defect.severity == DefectSeverity.MINOR:
                archive_id = self.archive(defect, image_path, metadata)
                archive_ids.append(archive_id)

        logger.info(f"批量归档完成: {len(archive_ids)} 个轻微缺陷")
        return archive_ids

    def get_statistics(self) -> Dict[str, Any]:
        """获取归档统计"""
        return {
            "total_archived": self.index["total_archived"],
            "by_severity": self.index["by_severity"],
            "by_type": self.index["by_type"]
        }

    def query(self, severity: Optional[str] = None, defect_type: Optional[str] = None, limit: int = 100) -> List[Dict]:
        """
        查询归档记录

        Args:
            severity: 按严重程度筛选
            defect_type: 按缺陷类型筛选
            limit: 返回数量限制

        Returns:
            归档记录列表
        """
        archives = self.index["archives"][-limit:]

        if severity:
            archives = [a for a in archives if a.get("severity") == severity]

        if defect_type:
            archives = [a for a in archives if a.get("type") == defect_type]

        return archives

    def export_report(self, output_path: Optional[str] = None) -> str:
        """
        导出归档报告

        Args:
            output_path: 输出路径

        Returns:
            报告文件路径
        """
        if output_path is None:
            output_path = self.archive_dir / f"archive_report_{datetime.now().strftime('%Y%m%d')}.json"

        report = {
            "generated_at": datetime.now().isoformat(),
            "statistics": self.get_statistics(),
            "recent_archives": self.index["archives"][-100:]
        }

        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)

        logger.info(f"归档报告已导出: {output_path}")
        return str(output_path)


# ==================== 快捷函数 ====================

def grade_defects(yolo_results: List[Dict], config: Optional[Dict] = None) -> List[DefectInfo]:
    """
    快速分级接口

    Args:
        yolo_results: YOLO检测结果
        config: 分级配置

    Returns:
        分级后的缺陷列表
    """
    grader = DefectGrader(config)
    return grader.grade_defects(yolo_results)


if __name__ == "__main__":
    # 测试代码
    test_results = [
        {"class_id": 0, "confidence": 0.85, "x1": 100, "y1": 50, "x2": 200, "y2": 100, "class_name": "裂纹"},
        {"class_id": 1, "confidence": 0.72, "x1": 300, "y1": 150, "x2": 320, "y2": 170, "class_name": "气孔"},
        {"class_id": 2, "confidence": 0.65, "x1": 500, "y1": 200, "x2": 510, "y2": 210, "class_name": "飞溅"},
        {"class_id": 6, "confidence": 0.35, "x1": 400, "y1": 100, "x2": 480, "y2": 150, "class_name": "未熔合"},
    ]

    grader = DefectGrader()
    defects = grader.grade_defects(test_results)

    print("分级结果:")
    for d in defects:
        print(f"  [{d.severity.value}] {d.bbox.get('class_name')}: {d.reason}")
        print(f"    建议: {d.repair_suggestion}")

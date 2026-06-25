"""
维修报告生成器模块
生成结构化的焊缝缺陷检测报告和维修建议

报告内容:
1. 基本信息：检测时间、图片、模型版本
2. 缺陷统计：类型、数量、位置、置信度
3. 维修建议：按优先级排序的处理措施
4. 质量评估：是否符合标准

使用示例:
    from report_generator import ReportGenerator

    generator = ReportGenerator()
    report = generator.generate_report(detection_result)
"""

import json
import uuid
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, List, Optional
from dataclasses import dataclass, field, asdict
import logging

logger = logging.getLogger(__name__)


@dataclass
class RepairItem:
    """维修项目"""
    defect_type: str
    defect_id: int
    location: str
    severity: str
    action: str
    tools_needed: List[str] = field(default_factory=list)
    estimated_time: str = ""
    priority: int = 0  # 优先级：0最高

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class QualityAssessment:
    """质量评估"""
    grade: str  # 合格/不合格/待定
    score: float  # 0-100
    issues: List[str] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class ReportGenerator:
    """
    维修报告生成器

    支持:
    1. 自动生成缺陷统计
    2. 生成维修建议（基于规则或LLM）
    3. 生成质量评估
    4. 导出JSON/HTML格式报告
    """

    # 维修措施模板
    REPAIR_TEMPLATES = {
        0: {  # 裂纹
            "action": "采用打磨消除裂纹后补焊，焊后进行无损检测验证",
            "tools": ["角磨机", "焊机", "砂轮", "探伤设备"],
            "time": "30-60分钟/处"
        },
        1: {  # 气孔
            "action": "清除气孔区域焊缝金属，重新焊接，控制焊接参数防止气孔",
            "tools": ["角磨机", "焊机", "钢丝刷"],
            "time": "20-40分钟/处"
        },
        2: {  # 飞溅
            "action": "使用钢丝刷或角磨机清理金属飞溅物",
            "tools": ["钢丝刷", "角磨机"],
            "time": "5-10分钟/处"
        },
        4: {  # 焊瘤
            "action": "采用打磨或碳弧气刨清除多余金属，必要时补焊",
            "tools": ["角磨机", "碳弧气刨设备", "焊机"],
            "time": "20-30分钟/处"
        },
        5: {  # 咬边
            "action": "填充焊缝金属修复咬边区域，调整焊接参数",
            "tools": ["焊机", "角磨机"],
            "time": "15-25分钟/处"
        },
        6: {  # 未熔合
            "action": "彻底清除未熔合区域，重新焊接确保完全熔合",
            "tools": ["角磨机", "碳弧气刨", "焊机"],
            "time": "40-60分钟/处"
        },
        7: {  # 夹渣
            "action": "清除夹杂物，重新焊接",
            "tools": ["角磨机", "碳弧气刨", "焊机"],
            "time": "30-50分钟/处"
        },
        8: {  # 未焊透
            "action": "清除后重新焊接，确保电流参数足够保证熔透",
            "tools": ["焊机", "角磨机"],
            "time": "30-45分钟/处"
        },
        10: {  # 烧穿
            "action": "清除烧穿区域，必要时加设垫板后补焊",
            "tools": ["角磨机", "焊机", "垫板"],
            "time": "45-60分钟/处"
        },
        13: {  # 漏焊
            "action": "补焊缺失区域",
            "tools": ["焊机", "角磨机"],
            "time": "15-30分钟/处"
        },
        16: {  # 母材撕裂
            "action": "评估撕裂程度，轻微时打磨修复，严重时更换母材",
            "tools": ["角磨机", "焊机", "切割设备"],
            "time": "60分钟以上"
        }
    }

    def __init__(
        self,
        output_dir: Optional[str] = None,
        template_dir: Optional[str] = None,
        llm_client=None
    ):
        """
        初始化报告生成器

        Args:
            output_dir: 报告输出目录
            template_dir: 模板目录
            llm_client: LLM客户端（用于生成详细建议）
        """
        self.output_dir = Path(output_dir) if output_dir else Path("reports")
        self.template_dir = Path(template_dir) if template_dir else None
        self.llm_client = llm_client

        # 创建输出目录
        self.output_dir.mkdir(parents=True, exist_ok=True)

        logger.info(f"ReportGenerator 初始化完成, 输出目录: {self.output_dir}")

    def generate_report(
        self,
        detection_result: Dict[str, Any],
        include_image: bool = True
    ) -> Dict[str, Any]:
        """
        生成检测报告

        Args:
            detection_result: 检测结果（来自agent_core的DetectionResult.to_dict()）
            include_image: 是否包含图像信息

        Returns:
            报告字典
        """
        report_id = self._generate_report_id()
        timestamp = datetime.now().isoformat()

        # 提取检测信息
        defects = detection_result.get("defects", [])
        severity_summary = detection_result.get("severity_summary", {})
        llm_analysis = detection_result.get("llm_analysis", {})

        # 生成维修项目列表
        repair_items = self._generate_repair_items(defects)

        # 质量评估
        quality = self._assess_quality(severity_summary, defects)

        # 构建报告
        report = {
            "report_id": report_id,
            "timestamp": timestamp,
            "image_path": detection_result.get("image_path", ""),
            "processing_time": detection_result.get("processing_time", 0),

            "summary": {
                "total_defects": detection_result.get("total_defects", 0),
                "severity_breakdown": severity_summary,
                "has_critical": severity_summary.get("critical", 0) > 0,
                "needs_reinspection": severity_summary.get("unclear", 0) > 0
            },

            "defects": defects,

            "repair_plan": {
                "items": [item.to_dict() for item in repair_items],
                "total_items": len(repair_items),
                "estimated_total_time": self._estimate_total_time(repair_items)
            },

            "quality_assessment": quality.to_dict(),

            "metadata": {
                "model_version": detection_result.get("yolo_results", {}).get("metadata", {}).get("model_path"),
                "conf_threshold": detection_result.get("yolo_results", {}).get("metadata", {}).get("conf_threshold"),
                "llm_enabled": bool(llm_analysis) and "error" not in llm_analysis
            }
        }

        # 如果有LLM分析结果，合并到报告中
        if llm_analysis and "analysis" in llm_analysis:
            report["llm_analysis"] = llm_analysis["analysis"]
            if "repair_suggestions" in llm_analysis["analysis"]:
                # 合并LLM生成的维修建议
                self._merge_llm_suggestions(report, llm_analysis["analysis"])

        # 保存报告
        self._save_report(report, report_id)

        logger.info(f"报告生成完成: {report_id}, 缺陷数: {len(defects)}, 维修项目: {len(repair_items)}")

        return report

    def _generate_report_id(self) -> str:
        """生成报告ID"""
        now = datetime.now()
        return f"WR-{now.strftime('%Y%m%d')}-{uuid.uuid4().hex[:8].upper()}"

    def _generate_repair_items(self, defects: List[Dict[str, Any]]) -> List[RepairItem]:
        """生成维修项目列表"""
        items = []

        for idx, defect in enumerate(defects):
            bbox = defect.get("bbox", {})
            class_id = bbox.get("class_id")
            class_name = bbox.get("class_name", f"类型{class_id}")
            severity = defect.get("severity", "minor")

            # 获取维修模板
            template = self.REPAIR_TEMPLATES.get(class_id, {
                "action": defect.get("repair_suggestion", "评估后进行相应处理"),
                "tools": ["基础工具"],
                "time": "待评估"
            })

            # 计算位置描述
            location = self._describe_location(bbox)

            # 确定优先级
            priority_map = {"critical": 0, "moderate": 1, "minor": 2, "unclear": 3}
            priority = priority_map.get(severity, 3)

            item = RepairItem(
                defect_type=class_name,
                defect_id=idx + 1,
                location=location,
                severity=severity,
                action=template["action"],
                tools_needed=template["tools"],
                estimated_time=template["time"],
                priority=priority
            )
            items.append(item)

        # 按优先级排序
        items.sort(key=lambda x: x.priority)

        return items

    def _describe_location(self, bbox: Dict[str, Any]) -> str:
        """描述缺陷位置"""
        x1, y1 = bbox.get("x1", 0), bbox.get("y1", 0)
        x2, y2 = bbox.get("x2", 0), bbox.get("y2", 0)

        # 计算位置
        center_x = (x1 + x2) / 2
        center_y = (y1 + y2) / 2

        # 假设图像尺寸为1000x1000进行相对位置判断
        if center_x < 333:
            h_pos = "左侧"
        elif center_x < 666:
            h_pos = "中部"
        else:
            h_pos = "右侧"

        if center_y < 333:
            v_pos = "上部"
        elif center_y < 666:
            v_pos = "中部"
        else:
            v_pos = "下部"

        size_w = x2 - x1
        size_h = y2 - y1

        return f"{h_pos}{v_pos}，尺寸约{size_w:.0f}x{size_h:.0f}像素"

    def _assess_quality(
        self,
        severity_summary: Dict[str, int],
        defects: List[Dict[str, Any]]
    ) -> QualityAssessment:
        """评估焊缝质量"""
        critical = severity_summary.get("critical", 0)
        moderate = severity_summary.get("moderate", 0)
        minor = severity_summary.get("minor", 0)
        total = critical + moderate + minor

        issues = []
        score = 100.0

        # 扣分规则
        if critical > 0:
            score -= critical * 30
            issues.append(f"存在{critical}个严重缺陷，不合格")

        if moderate > 0:
            score -= moderate * 10
            issues.append(f"存在{moderate}个中等缺陷")

        if minor > 0:
            score -= minor * 2
            issues.append(f"存在{minor}个轻微缺陷")

        score = max(0, min(100, score))

        # 评定等级
        if critical > 0:
            grade = "不合格"
        elif moderate > 0:
            grade = "待定" if moderate >= 3 else "合格(需关注)"
        elif minor > 0:
            grade = "合格"
        else:
            grade = "合格"

        # 建议
        recommendations = []
        if grade == "不合格":
            recommendations.append("必须返修后重新检测")
            recommendations.append("建议使用LLM生成详细维修方案")
        elif grade == "待定":
            recommendations.append("建议进行专家复核")
        elif minor > 0:
            recommendations.append("轻微缺陷可纳入下次维护计划处理")

        return QualityAssessment(
            grade=grade,
            score=score,
            issues=issues,
            recommendations=recommendations
        )

    def _estimate_total_time(self, items: List[RepairItem]) -> str:
        """估算总维修时间"""
        if not items:
            return "无需维修"

        total_minutes = 0
        for item in items:
            time_str = item.estimated_time
            # 简单解析时间
            if "分钟" in time_str:
                parts = time_str.split("-")
                if len(parts) == 2:
                    try:
                        total_minutes += (int(parts[0]) + int(parts[1].replace("分钟/处", ""))) / 2
                    except:
                        total_minutes += 30
                else:
                    try:
                        total_minutes += int(time_str.replace("分钟/处", ""))
                    except:
                        total_minutes += 30
            elif "小时" in time_str:
                total_minutes += 60

        if total_minutes == 0:
            return "快速处理"
        elif total_minutes < 60:
            return f"约{total_minutes:.0f}分钟"
        else:
            hours = total_minutes / 60
            return f"约{hours:.1f}小时"

    def _merge_llm_suggestions(self, report: Dict, llm_analysis: Dict):
        """合并LLM生成的维修建议到报告中"""
        if "repair_suggestions" in llm_analysis:
            for suggestion in llm_analysis["repair_suggestions"]:
                defect_type = suggestion.get("defect_type")
                # 找到对应的维修项目，更新其action
                for item in report["repair_plan"]["items"]:
                    if item["defect_type"] == defect_type:
                        item["action"] = suggestion.get("action", item["action"])
                        if "tools_needed" in suggestion:
                            item["tools_needed"] = suggestion["tools_needed"]
                        if "estimated_time" in suggestion:
                            item["estimated_time"] = suggestion["estimated_time"]

    def _save_report(self, report: Dict, report_id: str):
        """保存报告到文件"""
        # 保存JSON格式
        json_path = self.output_dir / f"{report_id}.json"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)

        # 同时保存为HTML格式（可读性更好）
        html_path = self.output_dir / f"{report_id}.html"
        html_content = self._generate_html_report(report)
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(html_content)

        logger.info(f"报告已保存: {json_path}, {html_path}")

    def _generate_html_report(self, report: Dict) -> str:
        """生成HTML格式报告"""
        summary = report.get("summary", {})
        severity = summary.get("severity_breakdown", {})

        defects_html = ""
        for item in report.get("repair_plan", {}).get("items", []):
            severity_color = {
                "critical": "#ff4444",
                "moderate": "#ffaa00",
                "minor": "#44aa44",
                "unclear": "#888888"
            }.get(item["severity"], "#888888")

            defects_html += f"""
            <tr>
                <td style="color: {severity_color}; font-weight: bold;">{item['defect_type']}</td>
                <td>{item['location']}</td>
                <td>{item['action']}</td>
                <td>{', '.join(item['tools_needed'])}</td>
                <td>{item['estimated_time']}</td>
            </tr>
            """

        quality = report.get("quality_assessment", {})
        quality_color = {
            "合格": "#44aa44",
            "不合格": "#ff4444",
            "待定": "#ffaa00"
        }.get(quality.get("grade", ""), "#888888")

        html = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>焊缝缺陷检测报告 - {report['report_id']}</title>
    <style>
        body {{ font-family: Arial, sans-serif; margin: 40px; background: #f5f5f5; }}
        .container {{ max-width: 1000px; margin: 0 auto; background: white; padding: 30px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); }}
        h1 {{ color: #333; border-bottom: 3px solid #4a90d9; padding-bottom: 10px; }}
        h2 {{ color: #4a90d9; margin-top: 30px; }}
        table {{ width: 100%; border-collapse: collapse; margin: 20px 0; }}
        th, td {{ border: 1px solid #ddd; padding: 12px; text-align: left; }}
        th {{ background: #4a90d9; color: white; }}
        tr:nth-child(even) {{ background: #f9f9f9; }}
        .summary {{ display: flex; gap: 20px; margin: 20px 0; }}
        .summary-card {{ flex: 1; padding: 20px; background: #f0f7ff; border-radius: 8px; text-align: center; }}
        .summary-card .number {{ font-size: 36px; font-weight: bold; color: #4a90d9; }}
        .summary-card .label {{ color: #666; }}
        .quality {{ padding: 20px; border-radius: 8px; margin: 20px 0; }}
        .quality-pass {{ background: #e8f5e9; border: 2px solid #4caf50; }}
        .quality-fail {{ background: #ffebee; border: 2px solid #f44336; }}
        .quality-pending {{ background: #fff8e1; border: 2px solid #ffc107; }}
        .severity-critical {{ color: #ff4444; }}
        .severity-moderate {{ color: #ffaa00; }}
        .severity-minor {{ color: #44aa44; }}
        .footer {{ margin-top: 40px; text-align: center; color: #888; font-size: 12px; }}
    </style>
</head>
<body>
    <div class="container">
        <h1>焊缝缺陷检测报告</h1>

        <p><strong>报告编号:</strong> {report['report_id']}</p>
        <p><strong>检测时间:</strong> {report['timestamp']}</p>
        <p><strong>图片路径:</strong> {report['image_path']}</p>

        <h2>检测摘要</h2>
        <div class="summary">
            <div class="summary-card">
                <div class="number">{summary.get('total_defects', 0)}</div>
                <div class="label">总缺陷数</div>
            </div>
            <div class="summary-card">
                <div class="number severity-critical">{severity.get('critical', 0)}</div>
                <div class="label">严重缺陷</div>
            </div>
            <div class="summary-card">
                <div class="number severity-moderate">{severity.get('moderate', 0)}</div>
                <div class="label">中等缺陷</div>
            </div>
            <div class="summary-card">
                <div class="number severity-minor">{severity.get('minor', 0)}</div>
                <div class="label">轻微缺陷</div>
            </div>
        </div>

        <h2>质量评估</h2>
        <div class="quality {'quality-pass' if quality.get('grade') == '合格' else 'quality-fail' if quality.get('grade') == '不合格' else 'quality-pending'}">
            <h3 style="margin-top: 0;">评定等级: <span style="color: {quality_color};">{quality.get('grade', '未知')}</span></h3>
            <p><strong>评分:</strong> {quality.get('score', 0)}/100</p>
            <p><strong>问题:</strong> {'; '.join(quality.get('issues', ['无']) )}</p>
            <p><strong>建议:</strong></p>
            <ul>
                {"".join(f"<li>{r}</li>" for r in quality.get('recommendations', []))}
            </ul>
        </div>

        <h2>维修计划</h2>
        <p><strong>预计总时间:</strong> {report.get('repair_plan', {}).get('estimated_total_time', 'N/A')}</p>

        <table>
            <thead>
                <tr>
                    <th>缺陷类型</th>
                    <th>位置</th>
                    <th>维修措施</th>
                    <th>所需工具</th>
                    <th>预计时间</th>
                </tr>
            </thead>
            <tbody>
                {defects_html or '<tr><td colspan="5">无维修项目</td></tr>'}
            </tbody>
        </table>

        <div class="footer">
            <p>本报告由焊缝缺陷检测Agent自动生成</p>
            <p>处理时间: {report.get('processing_time', 0):.2f}秒</p>
        </div>
    </div>
</body>
</html>
"""
        return html

    def generate_summary_report(self, results: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        生成批量检测的汇总报告

        Args:
            results: 检测结果列表

        Returns:
            汇总报告
        """
        total_images = len(results)
        total_defects = sum(r.get("total_defects", 0) for r in results)

        severity_totals = {"critical": 0, "moderate": 0, "minor": 0, "unclear": 0}
        for r in results:
            summary = r.get("severity_summary", {})
            for k, v in summary.items():
                if k in severity_totals:
                    severity_totals[k] += v

        failed_images = [r for r in results if r.get("status") == "failed"]
        reinspection_needed = [r for r in results if r.get("needs_reinspection")]

        return {
            "summary_report_id": self._generate_report_id(),
            "timestamp": datetime.now().isoformat(),
            "total_images": total_images,
            "total_defects": total_defects,
            "severity_totals": severity_totals,
            "failed_count": len(failed_images),
            "reinspection_count": len(reinspection_needed),
            "pass_rate": (total_images - len(failed_images)) / total_images * 100 if total_images > 0 else 0,
            "failed_images": [r["image_path"] for r in failed_images],
            "reinspection_images": [r["image_path"] for r in reinspection_needed]
        }


# ==================== 快捷函数 ====================

def quick_report(detection_result: Dict[str, Any]) -> Dict[str, Any]:
    """
    快速生成报告

    Args:
        detection_result: 检测结果

    Returns:
        报告字典
    """
    generator = ReportGenerator()
    return generator.generate_report(detection_result)


if __name__ == "__main__":
    # 测试代码
    test_result = {
        "report_id": "TEST-001",
        "image_path": "test.jpg",
        "total_defects": 3,
        "severity_summary": {
            "critical": 1,
            "moderate": 1,
            "minor": 1,
            "unclear": 0
        },
        "defects": [
            {
                "bbox": {"class_id": 0, "class_name": "裂纹", "confidence": 0.85, "x1": 100, "y1": 50, "x2": 200, "y2": 100},
                "severity": "critical"
            },
            {
                "bbox": {"class_id": 1, "class_name": "气孔", "confidence": 0.72, "x1": 300, "y1": 150, "x2": 320, "y2": 170},
                "severity": "moderate"
            },
            {
                "bbox": {"class_id": 2, "class_name": "飞溅", "confidence": 0.65, "x1": 500, "y1": 200, "x2": 510, "y2": 210},
                "severity": "minor"
            }
        ],
        "processing_time": 1.5
    }

    generator = ReportGenerator()
    report = generator.generate_report(test_result)

    print(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"\n报告已保存到: reports/")

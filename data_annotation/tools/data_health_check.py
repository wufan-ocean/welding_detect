"""
数据体检脚本 — 在云服务器上跑，检查已有标注数据的健康状况

用法:
    python data_health_check.py [项目目录]

    项目目录默认是: ./uploads/
    也可以指定具体项目: python data_health_check.py ./uploads/xxxxxxxxx/

体检项目:
    1. 检查多人标注导致的重复缺陷
    2. 检查未知的 defect_type
    3. 检查坐标越界
    4. 统计各类缺陷数量
    5. 检查每个图片的标注来源（哪个用户标的）
"""
import json
import sys
from pathlib import Path
from collections import defaultdict, Counter

# 与后端保持一致的缺陷类型映射
DEFECT_CLASS_MAP = {
    "crack": 0,
    "porosity": 1,
    "spatters": 2,
    "weld_line": 3,
    "overlap": 4,
    "undercut": 5,
    "incomplete_fusion": 6,
    "slag_inclusion": 7,
    "incomplete_penetration": 8,
    "forming_defect": 9,
    "burn_through": 10,
    "sag": 11,
    "misalignment": 12,
    "angular_deformation": 13,
    "dimensional_error": 14,
    "arc_strike": 15,
    "base_metal_tear": 16,
    "grinding_mark": 17,
    "excessive_grinding": 18,
}

VALID_TYPES = set(DEFECT_CLASS_MAP.keys())


def check_project(project_dir: Path) -> dict:
    """检查单个项目的标注数据"""
    annotation_dir = project_dir / "annotation_results"
    if not annotation_dir.exists():
        return {"error": f"标注目录不存在: {annotation_dir}"}

    # 按 image_id 收集所有标注
    image_annotations = defaultdict(list)  # image_id -> [(user_id, ann_dict), ...]
    file_count = 0
    empty_count = 0

    for f in annotation_dir.glob("*_*.json"):
        file_count += 1
        try:
            with open(f, "r", encoding="utf-8") as fp:
                data = json.load(fp)
        except Exception as e:
            print(f"  [!] JSON 解析失败: {f.name}: {e}")
            continue

        # 文件名格式: {image_id}_{user_id}.json
        stem = f.stem
        parts = stem.rsplit("_", 1)
        if len(parts) != 2:
            continue
        image_id, user_id = parts[0], parts[1]

        anns = data.get("annotations", [])
        if not anns:
            empty_count += 1
            continue

        for ann in anns:
            image_annotations[image_id].append((user_id, ann))

    # 体检项目
    issues = {
        "duplicate_annotations": [],   # 问题1: 多人标注重复
        "invalid_defect_types": [],    # 问题2: 未知 defect_type
        "out_of_bounds_points": [],    # 问题3: 坐标越界
    }
    defect_counter = Counter()         # 统计
    user_counter = Counter()           # 每个标注员标了多少
    multi_user_images = 0             # 多人标注的图片数

    for image_id, user_anns in image_annotations.items():
        users = set(uid for uid, _ in user_anns)
        if len(users) > 1:
            multi_user_images += 1

        # 检查坐标
        for user_id, ann in user_anns:
            defect_type = ann.get("defect_type", "<missing>")
            defect_counter[defect_type] += 1
            user_counter[user_id] += 1

            # 问题2: 未知 defect_type
            if defect_type not in VALID_TYPES:
                issues["invalid_defect_types"].append({
                    "image_id": image_id,
                    "user_id": user_id,
                    "defect_type": defect_type,
                    "would_be_mapped_to": len(DEFECT_CLASS_MAP) - 1,  # 18 = excessive_grinding
                })

            # 问题3: 坐标越界
            pts = ann.get("points") or []
            for pt in pts:
                if not isinstance(pt, dict):
                    continue
                x = pt.get("x")
                y = pt.get("y")
                if x is None or y is None:
                    continue
                if x < -0.01 or x > 100.01 or y < -0.01 or y > 100.01:
                    issues["out_of_bounds_points"].append({
                        "image_id": image_id,
                        "user_id": user_id,
                        "defect_type": defect_type,
                        "x": x,
                        "y": y,
                    })

        # 问题1: 多人标注重复（如果同一图片的标注数 > 唯一图片数）
        if len(users) > 1:
            issues["duplicate_annotations"].append({
                "image_id": image_id,
                "user_count": len(users),
                "users": list(users),
                "annotation_count": len(user_anns),
            })

    return {
        "project": str(project_dir),
        "file_count": file_count,
        "empty_files": empty_count,
        "image_count": len(image_annotations),
        "total_annotations": sum(defect_counter.values()),
        "defect_distribution": dict(defect_counter.most_common()),
        "user_distribution": dict(user_counter.most_common()),
        "multi_user_image_count": multi_user_images,
        "issues": issues,
    }


def print_report(report: dict):
    """打印体检报告"""
    if "error" in report:
        print(f"  ✗ {report['error']}")
        return

    print(f"  文件数: {report['file_count']}")
    print(f"  空标注文件数: {report['empty_files']}")
    print(f"  涉及图片数: {report['image_count']}")
    print(f"  标注总数: {report['total_annotations']}")
    print(f"  多人标注图片数: {report['multi_user_image_count']}")
    print()

    print("  缺陷类型分布:")
    for dtype, cnt in report["defect_distribution"].items():
        marker = " ⚠️" if dtype not in VALID_TYPES else ""
        print(f"    {dtype}: {cnt}{marker}")
    print()

    print("  标注员分布:")
    for uid, cnt in report["user_distribution"].items():
        print(f"    {uid[:12]}...: {cnt}")
    print()

    issues = report["issues"]

    # 问题1: 多人标注重复
    n1 = len(issues["duplicate_annotations"])
    print(f"  [问题1: 多人标注重复] {'❌ 发现 ' + str(n1) + ' 张' if n1 else '✅ 无'}")
    if n1:
        print(f"    这些图片导出的YOLO数据会包含重复标注")
        for item in issues["duplicate_annotations"][:5]:
            print(f"    - {item['image_id']}: {item['user_count']}人标了{item['annotation_count']}个")
        if n1 > 5:
            print(f"    ... 还有 {n1 - 5} 张")
    print()

    # 问题2: 未知 defect_type
    n2 = len(issues["invalid_defect_types"])
    print(f"  [问题2: 未知 defect_type] {'❌ 发现 ' + str(n2) + ' 个' if n2 else '✅ 无'}")
    if n2:
        print(f"    这些会被错误归类为 excessive_grinding (id=18)")
        bad_types = Counter()
        for item in issues["invalid_defect_types"]:
            bad_types[item["defect_type"]] += 1
        for bt, cnt in bad_types.most_common():
            print(f"    - defect_type='{bt}': {cnt}个")
    print()

    # 问题3: 坐标越界
    n3 = len(issues["out_of_bounds_points"])
    print(f"  [问题3: 坐标越界] {'❌ 发现 ' + str(n3) + ' 个' if n3 else '✅ 无'}")
    if n3:
        print(f"    归一化后会超出 [0, 1]，YOLO训练会报错")
        for item in issues["out_of_bounds_points"][:5]:
            print(f"    - {item['image_id']}: ({item['x']:.2f}, {item['y']:.2f})")
        if n3 > 5:
            print(f"    ... 还有 {n3 - 5} 个")
    print()

    # 总结
    print("  === 总结 ===")
    if n1 == 0 and n2 == 0 and n3 == 0:
        print("  ✅ 数据完全健康，可以直接导出YOLO训练")
    else:
        print("  ⚠️ 存在数据问题，需要修复导出代码后重新导出")
        if n2 > 0:
            print("     重点: 问题2的标注数据可能已经被错误归类")


def main():
    if len(sys.argv) > 1:
        base = Path(sys.argv[1])
    else:
        base = Path("./uploads")

    if not base.exists():
        print(f"目录不存在: {base}")
        print("用法: python data_health_check.py [项目目录]")
        sys.exit(1)

    # 统计所有项目
    project_dirs = []
    if (base / "annotation_results").exists():
        project_dirs.append(base)
    else:
        for p in base.iterdir():
            if p.is_dir() and (p / "annotation_results").exists():
                project_dirs.append(p)

    if not project_dirs:
        print(f"未发现标注数据目录: {base}")
        sys.exit(1)

    print(f"开始体检 {len(project_dirs)} 个项目")
    print("=" * 60)

    for pd in project_dirs:
        print(f"\n📁 项目: {pd.name}")
        report = check_project(pd)
        print_report(report)
        print("-" * 60)


if __name__ == "__main__":
    main()

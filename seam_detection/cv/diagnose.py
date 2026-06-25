"""
焊缝检测 - 系统诊断脚本
========================
自动摸清当前 YOLO 和 CV 两条线的状态，定位"效果差"的根因。

检查项：
1. YOLO 数据集完整性 (data.yaml / 图像-标签配对 / 类别分布)
2. YOLO 模型可加载性 + 训练收敛状态 (results.csv)
3. YOLO 在测试图上的实际表现 (有无 weld_line 检出、置信度分布)
4. CV 流程在同一批图上的表现 (是否有 mask、置信度)
5. 漏检/误检分析 + 可视化对比图

输出：
- 终端汇总表
- 标注对比图: c:\\焊缝\\seam_detection\\cv\\diagnose_output\\
- JSON 报告: c:\\焊缝\\seam_detection\\cv\\diagnose_output\\report.json
"""

import os
import sys
import json
import time
import traceback
from pathlib import Path

# 路径配置
CV_DIR = Path(__file__).resolve().parent
SEAM_DIR = CV_DIR.parent
PROJECT_ROOT = SEAM_DIR.parent
sys.path.insert(0, str(CV_DIR))

YOLO_DIR = PROJECT_ROOT.parent / "焊缝yolo"
DATA_DIR = PROJECT_ROOT.parent / "焊缝数据集"
TEST_IMG_DIR = YOLO_DIR / "testimage"
OUTPUT_DIR = CV_DIR / "diagnose_output"
OUTPUT_DIR.mkdir(exist_ok=True)

# 尝试定位 best.pt
CANDIDATE_PT = list(YOLO_DIR.glob("runs/**/weld_defect_*/weights/best.pt"))
YOLO_BEST_PT = CANDIDATE_PT[-1] if CANDIDATE_PT else None
WELD_LINE_CLASS_ID = 3  # data.yaml: names[3] = 'weld_line'
CLASS_NAMES = ['crack', 'porosity', 'spatters', 'weld_line', 'overlap',
               'undercut', 'incomplete_fusion', 'slag_inclusion', 'incomplete_penetration']

# 延迟导入重型库
cv2 = None
np = None
YOLO = None  # ultralytics.YOLO
YoloModel = None


def _ensure_heavy_imports():
    global cv2, np, YOLO, YoloModel
    import cv2 as _cv2
    import numpy as _np
    cv2 = _cv2
    np = _np
    try:
        from ultralytics import YOLO as _YOLO
        YOLO = _YOLO
    except Exception as e:
        print(f"[warn] ultralytics 不可用: {e}")


# =============================================================================
# 1. YOLO 数据集完整性
# =============================================================================
def check_data_integrity():
    print("\n" + "=" * 70)
    print("  [1] YOLO 数据集完整性")
    print("=" * 70)
    report = {"data_yaml": {}, "splits": {}, "class_dist": {}, "label_format_ok": None}

    # data.yaml
    yml = DATA_DIR / "yolo数据集" / "data.yaml"
    report["data_yaml"]["path"] = str(yml)
    report["data_yaml"]["exists"] = yml.exists()
    if yml.exists():
        with open(yml, "r", encoding="utf-8") as f:
            content = f.read()
        report["data_yaml"]["raw_content"] = content
        # 检查 path 字段是否含乱码
        report["data_yaml"]["path_field_garbled"] = "鐒" in content or "闆" in content
        print(f"  data.yaml 存在, 路径字段乱码: {report['data_yaml']['path_field_garbled']}")
        if report['data_yaml']['path_field_garbled']:
            print(f"  !!! 警告: data.yaml 里的 path 是 GBK↔UTF-8 互转的乱码")
            print(f"      实际正确路径: C:/焊缝数据集/yolo数据集/")
    else:
        print("  !!! data.yaml 不存在")
        return report

    # 各 split 统计
    for split in ["train", "valid", "test"]:
        split_dir = DATA_DIR / "yolo数据集" / split
        if not split_dir.exists():
            report["splits"][split] = {"exists": False}
            print(f"  [{split}] 不存在")
            continue
        img_dir = split_dir / "images"
        lab_dir = split_dir / "labels"
        imgs = set(p.stem for p in img_dir.glob("*.*")) if img_dir.exists() else set()
        labs = set(p.stem for p in lab_dir.glob("*.txt")) if lab_dir.exists() else set()
        orphans_i = imgs - labs
        orphans_l = labs - imgs
        report["splits"][split] = {
            "exists": True,
            "images": len(imgs),
            "labels": len(labs),
            "orphan_images": len(orphans_i),
            "orphan_labels": len(orphans_l),
            "empty_labels": sum(1 for p in (lab_dir.glob("*.txt") if lab_dir.exists() else [])
                                if p.stat().st_size == 0),
        }
        s = report["splits"][split]
        print(f"  [{split}] 图={s['images']} 标签={s['labels']} "
              f"孤儿图={s['orphan_images']} 孤儿标签={s['orphan_labels']} 空标签={s['empty_labels']}")

    # 类别分布 (从 train labels)
    train_lab = DATA_DIR / "yolo数据集" / "train" / "labels"
    cls_count = {i: 0 for i in range(len(CLASS_NAMES))}
    sample_lines = []
    if train_lab.exists():
        for txt in list(train_lab.glob("*.txt"))[:2000]:  # 抽样
            with open(txt, "r", encoding="utf-8") as f:
                for line in f:
                    parts = line.strip().split()
                    if not parts:
                        continue
                    try:
                        cid = int(parts[0])
                        cls_count[cid] = cls_count.get(cid, 0) + 1
                    except ValueError:
                        pass
                    if len(sample_lines) < 3:
                        sample_lines.append(line.strip()[:100])
    report["class_dist"] = cls_count
    print(f"  类别分布 (train 抽样 2000 文件):")
    for cid, cnt in cls_count.items():
        nm = CLASS_NAMES[cid] if cid < len(CLASS_NAMES) else f"cls_{cid}"
        marker = "  <-- 目标类别" if cid == WELD_LINE_CLASS_ID else ""
        print(f"    {cid:>2} {nm:<25} {cnt:>6}{marker}")
    print(f"  标签样例: {sample_lines[:2]}")

    return report


# =============================================================================
# 2. YOLO 模型状态
# =============================================================================
def check_yolo_model():
    print("\n" + "=" * 70)
    print("  [2] YOLO 模型状态")
    print("=" * 70)
    report = {"best_pt": str(YOLO_BEST_PT) if YOLO_BEST_PT else None, "exists": False}

    if YOLO_BEST_PT is None or not YOLO_BEST_PT.exists():
        print("  !!! 未找到 best.pt")
        return report
    report["exists"] = True
    print(f"  best.pt: {YOLO_BEST_PT}")
    print(f"  大小: {YOLO_BEST_PT.stat().st_size / 1024 / 1024:.2f} MB")

    # 读 results.csv 看训练曲线
    run_dir = YOLO_BEST_PT.parent.parent.parent
    results_csv = run_dir / "results.csv"
    if results_csv.exists():
        import csv
        with open(results_csv, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
        # 取最后一行的关键指标
        if rows:
            last = rows[-1]
            keys_of_interest = [k for k in last.keys()
                                if any(s in k for s in ["map50", "map", "precision", "recall", "lr"])]
            print(f"  训练步数: {len(rows)} (最后一行的 epoch 段: {last.get('epoch', '?')})")
            print(f"  最终指标:")
            for k in keys_of_interest:
                if last.get(k) and last[k] not in ["", "0.0", "0"]:
                    try:
                        v = float(last[k])
                        print(f"    {k:<30} = {v:.4f}")
                        report[f"final_{k}"] = v
                    except ValueError:
                        pass
            # 找最佳的 epoch
            best_idx = -1
            best_map = -1
            for i, r in enumerate(rows):
                try:
                    m = float(r.get("metrics/mAP50(M)", r.get("metrics/mAP50(B)", 0)))
                    if m > best_map:
                        best_map = m
                        best_idx = i
                except (ValueError, TypeError):
                    pass
            if best_idx >= 0:
                print(f"  最佳 mAP50 行: #{best_idx}, mAP50={best_map:.4f}")
                report["best_mAP50_row"] = best_idx
                report["best_mAP50"] = best_map
    return report


# =============================================================================
# 3. YOLO 在测试图上的推理
# =============================================================================
def run_yolo_on_tests():
    print("\n" + "=" * 70)
    print("  [3] YOLO 推理 (测试图集)")
    print("=" * 70)
    results = {}

    if YOLO_BEST_PT is None or not YOLO_BEST_PT.exists():
        print("  !!! 跳过 YOLO: 无模型")
        return results

    try:
        model = YOLO(str(YOLO_BEST_PT))
        print(f"  模型已加载, 类别: {model.names}")
    except Exception as e:
        print(f"  !!! 加载失败: {e}")
        return results

    # 收集测试图
    if not TEST_IMG_DIR.exists():
        print(f"  !!! 测试目录不存在: {TEST_IMG_DIR}")
        return results
    exts = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
    test_imgs = sorted([p for p in TEST_IMG_DIR.iterdir() if p.suffix.lower() in exts])
    print(f"  共 {len(test_imgs)} 张测试图")

    # 用较低 conf 抓全
    t0 = time.time()
    for i, p in enumerate(test_imgs):
        try:
            outs = model(str(p), conf=0.15, iou=0.5, verbose=False, imgsz=640)
            r = outs[0]
            weld_info = []
            other_info = []
            if r.boxes is not None and len(r.boxes) > 0:
                for j in range(len(r.boxes)):
                    cid = int(r.boxes.cls[j])
                    cf = float(r.boxes.conf[j])
                    xyxy = r.boxes.xyxy[j].tolist()
                    if cid == WELD_LINE_CLASS_ID:
                        weld_info.append({"conf": cf, "bbox": xyxy})
                    else:
                        other_info.append({"cls": cid, "conf": cf})
            results[p.name] = {
                "weld_count": len(weld_info),
                "weld_max_conf": max((w["conf"] for w in weld_info), default=0.0),
                "weld_bboxes": weld_info,
                "other_count": len(other_info),
            }
            status = "✓" if weld_info else "✗"
            top_other = f" 其他={other_info[:2]}" if other_info else ""
            print(f"  [{i+1:>3}/{len(test_imgs)}] {status} {p.name:<60} "
                  f"weld_count={len(weld_info)} max_conf={results[p.name]['weld_max_conf']:.2f}{top_other}")
        except Exception as e:
            results[p.name] = {"error": str(e)}
            print(f"  [{i+1:>3}/{len(test_imgs)}] ! {p.name} 错误: {e}")
    dt = time.time() - t0
    print(f"  推理总耗时: {dt:.1f}s, 平均 {dt / max(1, len(test_imgs)) * 1000:.0f} ms/张")

    # 汇总
    n_weld = sum(1 for v in results.values() if v.get("weld_count", 0) > 0)
    n_miss = len(results) - n_weld
    avg_conf = np.mean([v.get("weld_max_conf", 0) for v in results.values() if v.get("weld_max_conf", 0) > 0]) if n_weld > 0 else 0
    print(f"  检出: {n_weld}/{len(results)}  漏检: {n_miss}  平均置信度 (检出): {avg_conf:.3f}")

    return results


# =============================================================================
# 4. CV 推理
# =============================================================================
def run_cv_on_tests():
    print("\n" + "=" * 70)
    print("  [4] CV 流程推理 (测试图集)")
    print("=" * 70)
    results = {}

    try:
        from cv_detector import CVDetector
        from centerline import CenterlineExtractor
        from seam_detector import imread
    except Exception as e:
        print(f"  !!! 导入 CV 模块失败: {e}")
        traceback.print_exc()
        return results

    if not TEST_IMG_DIR.exists():
        return results
    exts = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
    test_imgs = sorted([p for p in TEST_IMG_DIR.iterdir() if p.suffix.lower() in exts])
    print(f"  共 {len(test_imgs)} 张测试图")

    det = CVDetector()
    cli = CenterlineExtractor()

    t0 = time.time()
    for i, p in enumerate(test_imgs):
        try:
            img = imread(str(p))
            if img is None:
                results[p.name] = {"error": "imread failed"}
                continue
            r = det.detect(img)
            mask_n = int(np.sum(r["mask"] > 0))
            confidence = r.get("confidence", 0)
            results[p.name] = {
                "mask_pixels": mask_n,
                "confidence": float(confidence),
                "n_components": len(r.get("components", [])),
            }
            status = "✓" if mask_n > 100 else "✗"
            print(f"  [{i+1:>3}/{len(test_imgs)}] {status} {p.name:<60} "
                  f"mask_px={mask_n:>7} conf={confidence:.2f} comps={results[p.name]['n_components']}")
        except Exception as e:
            results[p.name] = {"error": str(e)}
            print(f"  [{i+1:>3}/{len(test_imgs)}] ! {p.name} 错误: {e}")
    dt = time.time() - t0
    print(f"  推理总耗时: {dt:.1f}s, 平均 {dt / max(1, len(test_imgs)) * 1000:.0f} ms/张")

    n_hit = sum(1 for v in results.values() if v.get("mask_pixels", 0) > 100)
    print(f"  检出 (mask>100px): {n_hit}/{len(results)}")
    return results


# =============================================================================
# 5. 对比 + 可视化
# =============================================================================
def compare_and_visualize(yolo_res, cv_res):
    print("\n" + "=" * 70)
    print("  [5] 对比 + 可视化")
    print("=" * 70)

    if not TEST_IMG_DIR.exists():
        return
    exts = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
    test_imgs = sorted([p for p in TEST_IMG_DIR.iterdir() if p.suffix.lower() in exts])

    # 加载 YOLO 模型一次用于可视化
    yolo_model = None
    if YOLO_BEST_PT and YOLO_BEST_PT.exists() and YOLO is not None:
        try:
            yolo_model = YOLO(str(YOLO_BEST_PT))
        except Exception:
            yolo_model = None

    n_yolo_hit = 0
    n_cv_hit = 0
    n_both = 0
    n_yolo_only = 0
    n_cv_only = 0
    n_neither = 0

    # 先收集可视化样本 (优先选有差异的)
    sample_for_vis = []
    for p in test_imgs:
        y = yolo_res.get(p.name, {})
        c = cv_res.get(p.name, {})
        yh = (y.get("weld_count", 0) > 0)
        ch = (c.get("mask_pixels", 0) > 100)
        if yh: n_yolo_hit += 1
        if ch: n_cv_hit += 1
        if yh and ch: n_both += 1
        elif yh: n_yolo_only += 1
        elif ch: n_cv_only += 1
        else: n_neither += 1
        if len(sample_for_vis) < 12:
            sample_for_vis.append((p, yh, ch))

    print(f"  YOLO 检出: {n_yolo_hit}/{len(test_imgs)}")
    print(f"  CV   检出: {n_cv_hit}/{len(test_imgs)}")
    print(f"  双方都检出: {n_both}")
    print(f"  仅 YOLO 检出: {n_yolo_only}")
    print(f"  仅 CV 检出: {n_cv_only}")
    print(f"  双方都漏: {n_neither}  <-- 这是 CV 单独解决不了的问题")

    # 可视化前 12 张
    try:
        from cv_detector import CVDetector
    except Exception:
        CVDetector = None

    for p, yh, ch in sample_for_vis:
        img = cv2.imread(str(p))
        if img is None:
            continue
        h, w = img.shape[:2]

        # 拼成 3 图: 原图 | YOLO | CV
        yolo_vis = img.copy()
        cv_vis = img.copy()
        if yolo_model is not None:
            try:
                outs = yolo_model(str(p), conf=0.15, iou=0.5, verbose=False, imgsz=640)
                rr = outs[0]
                if rr.boxes is not None and len(rr.boxes) > 0:
                    for j in range(len(rr.boxes)):
                        cid = int(rr.boxes.cls[j])
                        cf = float(rr.boxes.conf[j])
                        x1, y1, x2, y2 = [int(v) for v in rr.boxes.xyxy[j].tolist()]
                        color = (0, 255, 0) if cid == WELD_LINE_CLASS_ID else (200, 200, 0)
                        cv2.rectangle(yolo_vis, (x1, y1), (x2, y2), color, 2)
                        cv2.putText(yolo_vis, f"{CLASS_NAMES[cid] if cid < len(CLASS_NAMES) else cid} {cf:.2f}",
                                    (x1, max(0, y1 - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1)
            except Exception:
                pass
        if CVDetector is not None:
            try:
                det = CVDetector()
                r = det.detect(img)
                m = r["mask"]
                if np.sum(m > 0) > 0:
                    overlay = cv_vis.copy()
                    overlay[m > 0] = (0, 255, 0)
                    cv2.addWeighted(overlay, 0.4, cv_vis, 0.6, 0, cv_vis)
                # 画一个框
                ys, xs = np.where(m > 0)
                if len(xs) > 0:
                    cv2.rectangle(cv_vis, (int(xs.min()), int(ys.min())),
                                  (int(xs.max()), int(ys.max())), (0, 255, 255), 2)
                cv2.putText(cv_vis, f"CV conf={r.get('confidence', 0):.2f}",
                            (4, h - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
            except Exception:
                pass

        # 拼接
        panel = np.zeros((h, w * 3, 3), dtype=np.uint8)
        panel[:, :w] = img
        panel[:, w:2*w] = yolo_vis
        panel[:, 2*w:] = cv_vis
        # 顶部加文字
        tag = ("YOLO✓" if yh else "YOLO✗") + " " + ("CV✓" if ch else "CV✗")
        cv2.putText(panel, tag, (4, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
        cv2.putText(panel, "Original", (4, h - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
        cv2.putText(panel, "YOLO", (w + 4, h - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
        cv2.putText(panel, "CV", (2 * w + 4, h - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)

        # 缩小
        scale = 800 / panel.shape[1]
        if scale < 1:
            panel = cv2.resize(panel, (800, int(panel.shape[0] * scale)))
        out_path = OUTPUT_DIR / f"cmp_{p.stem}.jpg"
        cv2.imwrite(str(out_path), panel)

    print(f"  写出 {len(sample_for_vis)} 张对比图到 {OUTPUT_DIR}")


# =============================================================================
# main
# =============================================================================
def main():
    print("=" * 70)
    print("  焊缝检测系统 - 自动诊断")
    print("=" * 70)
    print(f"  CV_DIR:       {CV_DIR}")
    print(f"  YOLO_DIR:     {YOLO_DIR}")
    print(f"  DATA_DIR:     {DATA_DIR}")
    print(f"  TEST_IMG_DIR: {TEST_IMG_DIR}")
    print(f"  YOLO_BEST_PT: {YOLO_BEST_PT}")
    print(f"  OUTPUT_DIR:   {OUTPUT_DIR}")

    _ensure_heavy_imports()

    data_report = check_data_integrity()
    model_report = check_yolo_model()
    yolo_results = run_yolo_on_tests()
    cv_results = run_cv_on_tests()
    compare_and_visualize(yolo_results, cv_results)

    # JSON 汇总
    final = {
        "data": data_report,
        "model": model_report,
        "yolo_results": yolo_results,
        "cv_results": cv_results,
    }
    out_json = OUTPUT_DIR / "report.json"
    try:
        with open(out_json, "w", encoding="utf-8") as f:
            json.dump(final, f, indent=2, ensure_ascii=False, default=str)
        print(f"\n  完整报告已写入: {out_json}")
    except Exception as e:
        print(f"  写 report.json 失败: {e}")

    print("\n" + "=" * 70)
    print("  诊断完成")
    print("=" * 70)


if __name__ == "__main__":
    main()

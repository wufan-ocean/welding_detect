"""
焊缝区域检测 — 极简版
Weld Seam Detection — Minimal

核心思路：高亮金属条 + 细长形 = 焊缝
1. 灰度 Otsu（正+反）+ 阈值滑条 → 二值 mask
2. 轮廓 → minAreaRect → 长宽比筛选
3. 选最优的细长条
"""
import cv2
import numpy as np
from typing import List, Dict, Any
from config import CVConfig, default_config


class CVDetector:

    def __init__(self, config=None):
        self.config = config or default_config

    def detect(self, image: np.ndarray) -> Dict[str, Any]:
        orig_h, orig_w = image.shape[:2]
        scale = 1.0
        if max(orig_h, orig_w) > 1024:
            scale = 1024 / max(orig_h, orig_w)
            image = cv2.resize(image, (int(orig_w * scale), int(orig_h * scale)))

        processed = self._preprocess(image)
        h, w = processed.shape[:2]
        gray = cv2.cvtColor(processed, cv2.COLOR_BGR2GRAY)
        total = h * w

        # === 二值化：Otsu 正反都试 + 手动阈值模式 ===
        masks = []
        if self.config.manual_threshold >= 0:
            thresh = self.config.manual_threshold
            for tag, mode in [('正', cv2.THRESH_BINARY), ('反', cv2.THRESH_BINARY_INV)]:
                _, m = cv2.threshold(gray, thresh, 255, mode)
                masks.append((m, tag, thresh))
        else:
            for tag, mode in [('正', cv2.THRESH_BINARY + cv2.THRESH_OTSU),
                              ('反', cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)]:
                t, m = cv2.threshold(gray, 0, 255, mode)
                masks.append((m, tag, t))

        # === 形态学清理 → 找轮廓 → minAreaRect 筛选 ===
        best = None
        best_score = 0
        all_candidates = []

        for raw_mask, tag, thresh in masks:
            ratio = np.sum(raw_mask > 0) / total
            if ratio < 0.01 or ratio > 0.99:
                continue  # 太极端跳过
            print(f"[Otsu] {tag}向 阈值={thresh} 占比={ratio:.1%}")

            cleaned = self._morphology_clean(raw_mask)
            contours, _ = cv2.findContours(cleaned, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

            for cnt in contours:
                area = cv2.contourArea(cnt)
                if area < self.config.min_area or len(cnt) < 5:
                    continue

                rect = cv2.minAreaRect(cnt)
                rw, rh = rect[1]
                if min(rw, rh) <= 1:
                    continue
                aspect = max(rw, rh) / min(rw, rh)
                short = min(rw, rh)
                if aspect < self.config.min_aspect_ratio or short < 2 or short > 300:
                    continue

                cnt_mask = np.zeros((h, w), dtype=np.uint8)
                cv2.drawContours(cnt_mask, [cnt], 0, 255, -1)
                mask_area = cv2.countNonZero(cnt_mask)

                box = cv2.boxPoints(rect)
                box = np.int32(box)
                box_mask = np.zeros((h, w), dtype=np.uint8)
                cv2.drawContours(box_mask, [box], 0, 255, -1)
                overlap = cv2.countNonZero(cv2.bitwise_and(cnt_mask, box_mask))
                fill = overlap / max(1, mask_area)
                if fill < 0.25:
                    continue

                # 综合评分
                score = aspect * np.log1p(area) * fill

                cand = {
                    'rect': rect, 'box': box, 'area': int(area),
                    'aspect': float(aspect), 'short_side': float(short),
                    'fill': float(fill), 'score': float(score), 'cnt_mask': cnt_mask,
                }
                all_candidates.append(cand)

                if score > best_score:
                    best_score = score
                    best = cand

        all_candidates.sort(key=lambda x: x['score'], reverse=True)

        if best is None:
            print("[结果] 未找到合格焊缝")
            return self._empty(processed)

        print(f"[结果] 长宽比={best['aspect']:.1f}  "
              f"填充度={best['fill']:.2f}  "
              f"焊缝宽度={best['short_side']:.0f}px  "
              f"得分={best['score']:.0f}")

        weld_mask = best['cnt_mask']
        viz = self._draw_result(processed, best, weld_mask, all_candidates[:10])

        if scale < 1.0:
            weld_mask = cv2.resize(weld_mask, (orig_w, orig_h), interpolation=cv2.INTER_NEAREST)

        confidence = min(best['fill'] * min(best['aspect'] / 20, 1.0), 1.0)

        components = [{
            'area': c['area'],
            'aspect_ratio': c['aspect'],
            'aspect_bb': c['aspect'],
            'eccentricity': c['score'],
            'score': c['score'],
        } for c in all_candidates[:20]]

        # 返回灰度图作为热力图参考
        return {
            'mask': weld_mask,
            'vesselness': viz,
            'metal_heatmap': gray,
            'components': components,
            'confidence': float(confidence),
        }

    def _draw_result(self, image, best, mask, all_candidates):
        viz = image.copy()
        for c in all_candidates:
            cv2.drawContours(viz, [c['box']], 0, (255, 128, 0), 1)
        cv2.drawContours(viz, [best['box']], 0, (0, 255, 0), 2)
        overlay = viz.copy()
        overlay[mask > 0] = (0, 255, 0)
        cv2.addWeighted(overlay, 0.35, viz, 0.65, 0, viz)
        rect = best['rect']
        center = (int(rect[0][0]), int(rect[0][1]))
        angle_rad = np.deg2rad(rect[2])
        long_side = max(rect[1])
        dx = np.cos(angle_rad) * long_side / 2
        dy = np.sin(angle_rad) * long_side / 2
        cv2.line(viz, (int(center[0] - dx), int(center[1] - dy)),
                 (int(center[0] + dx), int(center[1] + dy)), (0, 255, 255), 2)
        box = best['box']
        x, y = box[:, 0].min(), box[:, 1].min()
        cv2.putText(viz, f"Asp={best['aspect']:.1f} Fill={best['fill']:.2f}",
                    (int(x), int(y) - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1)
        return viz

    def _morphology_clean(self, mask: np.ndarray) -> np.ndarray:
        ks = self.config.morphology_kernel_size
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ks, ks))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel,
                                iterations=self.config.morphology_close_iterations)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel,
                                iterations=self.config.morphology_open_iterations)
        return mask

    def _preprocess(self, image: np.ndarray) -> np.ndarray:
        ksize = self.config.gaussian_blur_size
        if ksize % 2 == 0:
            ksize += 1
        return cv2.GaussianBlur(image, (ksize, ksize), 0)

    def _empty(self, image: np.ndarray) -> Dict[str, Any]:
        return {
            'mask': np.zeros(image.shape[:2], dtype=np.uint8),
            'vesselness': image,
            'metal_heatmap': np.zeros(image.shape[:2], dtype=np.uint8),
            'components': [],
            'confidence': 0.0,
        }

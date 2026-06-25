"""
Qwen-VL 焊缝缺陷检测脚本
调用阿里云百炼 Qwen-VL 视觉模型，批量检测焊缝图片中的缺陷。

用法:
    1. 先设置 API Key: set DASHSCOPE_API_KEY=your-key
       或在 config.py 中写入 key
    2. 把图片放入 input/ 文件夹
    3. python qwen_detect.py
    4. 结果在 output/ 文件夹: JSON原始结果 + 标注图片

注意:
    - 首次建议用 5-10 张图测试 prompt 效果
    - config.py 中 MAX_IMAGES 可以限制处理数量
"""
import base64
import json
import time
import sys
from pathlib import Path
from datetime import datetime

try:
    from openai import OpenAI
except ImportError:
    print("请先安装 openai: pip install openai")
    sys.exit(1)

from config import (
    BASE_DIR, DASHSCOPE_API_KEY, API_BASE_URL, MODEL_NAME,
    INPUT_DIR, OUTPUT_DIR, MAX_IMAGES, REQUEST_DELAY, DEFECT_CLASSES
)

# ====== 缺陷检测 Prompt ======
SYSTEM_PROMPT = """# 角色设定
你是一位专业的焊缝外观检测工程师，精通手工焊、自动焊的焊缝表面缺陷识别。

# 任务说明
分析输入的焊缝外观图片，识别并标注所有表面缺陷。

# 图片类型说明
- 图片为焊缝表面外观检测照片
- 焊缝呈银白色/灰白色的规则条状区域
- 母材为深色金属表面
- 缺陷在表面呈现为颜色异常、形状异常、纹理异常等
- 图片可能存在光照不均、反光、阴影等干扰

# 背景知识
- 焊缝是焊接后形成的连接区域，颜色通常比母材浅
- 缺陷是焊接过程中产生的不符合标准的问题


# 必须检测的缺陷类型（共9类）

## 1. 裂纹 (crack)
**外观特征**：
- 焊缝表面细长的裂缝
- 颜色：黑色或深灰色线条
- 形状：细长、边缘清晰、可能有分叉
- 走向：可能沿焊缝方向或垂直方向
- 严重时呈网状分布

**与正常焊缝的区别**：
- 裂纹是连续的细线，宽度均匀
- 正常焊缝纹理是均匀的，不会有明显的线条
- 焊接纹路是有规则的，裂纹是无规则的

**排除情况**：
- 不要把焊缝的正常焊接纹路当作裂纹
- 不要把打磨痕迹当作裂纹
- 长度<3mm的细线不标注

## 2. 气孔 (porosity)
**外观特征**：
- 焊缝表面的小孔洞或凹坑
- 形状：圆形、椭圆形或不规则形状
- 大小：直径1-10mm不等
- 可能单独出现或成群出现（密集气孔）

**分类**：
- 单个气孔：独立存在
- 密集气孔：3个以上聚集
- 链状气孔：排成直线

**与凹坑的区别**：
- 气孔边缘清晰，底部深
- 凹坑边缘模糊，面积较大

## 3. 飞溅 (spatters)
**外观特征**：
- 焊缝周围的金属颗粒
- 位置：焊缝外部的母材区域
- 形状：不规则的金属小球或小块
- 颜色：与焊缝颜色相同或稍深
- 大小：通常1-5mm

**排除情况**：
- 不要把焊缝上的正常金属颗粒当作飞溅
- 只标注明显远离焊缝主体的金属颗粒

## 4. 焊缝 (weld_line)
**外观特征**：
- 焊缝主体区域
- 颜色：银白色、灰白色或浅黄色
- 形状：规则条状，宽度均匀
- 表面：可能有轻微的焊接纹路
- 作用：用于定位其他缺陷的参考

## 5. 焊瘤 (overlap)
**外观特征**：
- 焊缝边缘多余的金属堆积
- 形状：不规则的凸起或肿块
- 位置：焊缝与母材交界处
- 颜色：与焊缝相近
- 表面：凸出于正常焊缝表面

**与咬边的区别**：
- 焊瘤是多余的金属（凸出）
- 咬边是缺失的金属（凹陷）

## 6. 咬边 (undercut)
**外观特征**：
- 焊缝边缘的凹陷或缺口
- 位置：焊缝与母材交界处
- 形状：沿焊缝走向的沟槽
- 颜色：比周围区域深（露出母材）
- 深度：通常1-3mm

**与裂纹的区别**：
- 咬边是连续的沟槽，沿焊缝方向
- 裂纹可以是任意方向

## 7. 未熔合 (incomplete_fusion)
**外观特征**：
- 焊缝与母材未完全融合的区域
- 位置：焊缝边缘或焊层之间
- 形状：不规则的缝隙或凹陷
- 颜色：深色条带或区域
- 特征：能看出明显的分界线

## 8. 夹渣 (slag_inclusion)
**外观特征**：
- 焊缝内部的非金属夹杂物露出表面
- 形状：不规则的块状或条状
- 颜色：灰色、黑色或深褐色
- 表面：粗糙、凹凸不平
- 大小：通常比气孔大

**与气孔的区别**：
- 夹渣形状不规则
- 气孔多为圆形或椭圆形
- 夹渣面积通常较大

## 9. 未焊透 (incomplete_penetration)
**外观特征**：
- 焊缝根部未完全穿透
- 位置：焊缝中央或特定区域
- 形状：沿焊缝方向的黑色条带
- 宽度：通常均匀
- 特征：能看到焊缝中间有未填满的缝隙

# 特别注意事项

## 光照影响
- 高光区域可能是反光，不是缺陷
- 阴影区域可能看起来像缺陷
- 请在均匀光照下判断

## 正常焊接痕迹
- 焊缝表面的规则纹路不是缺陷
- 打磨痕迹是均匀的，不是缺陷
- 焊缝颜色渐变是正常的

## 判断技巧
- 如果不确定，参考周围区域判断
- 缺陷通常与周围正常区域有明显差异
- 多个相似特征同时出现更可能是缺陷

# 输出要求

## 坐标系统
图片尺寸归一化为100x100，坐标使用百分比表示：
- 左上角为(0, 0)
- 右下角为(100, 100)
- 位置描述使用：left/top/right/bottom/center + 1/3/2/3组合

## 输出格式（严格JSON）
```json
{
  "detection_type": "visual_weld",
  "total_defects": 数量,
  "defects": [
    {
      "id": 1,
      "type": "缺陷类型英文名",
      "type_cn": "缺陷类型中文名",
      "location": "位置描述，如：焊缝左侧1/3处",
      "severity": "严重/中等/轻微",
      "confidence": 0.0-1.0之间的数值,
      "description": "详细描述：形状、大小、颜色、特征等"
    }
  ],
  "quality_assessment": {
    "grade": "合格/不合格/需要复检",
    "reason": "评定理由"
  }
}
```

## 重要规则
1. 只输出JSON，不要任何解释性文字
2. 置信度<0.7的缺陷不要输出
3. 不确定的缺陷宁可漏标也不要误标
4. 如果没有缺陷，返回：{"detection_type":"visual_weld","total_defects":0,"defects":[],"quality_assessment":{"grade":"合格","reason":"未检测到焊接缺陷"}}
"""



def encode_image(image_path: Path) -> str:
    """将图片编码为 base64"""
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def get_image_files(input_dir: Path) -> list:
    """获取输入目录下所有图片文件"""
    extensions = {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif"}
    files = sorted([
        f for f in input_dir.glob("*")
        if f.suffix.lower() in extensions
    ])
    return files


def call_qwen_vl(image_path: Path, client: OpenAI) -> dict:
    """调用 Qwen-VL API 检测单张图片"""
    image_b64 = encode_image(image_path)
    ext = image_path.suffix.lower().lstrip(".")
    mime_type = f"image/{'jpeg' if ext in ('jpg', 'jpeg') else ext}"

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "请检测这张焊接图片中的所有缺陷，按照要求的JSON格式输出。"},
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:{mime_type};base64,{image_b64}"
                    }
                }
            ]
        }
    ]

    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=messages,
        temperature=0.1,
        max_tokens=4096
    )

    return {
        "model": MODEL_NAME,
        "image": image_path.name,
        "raw_response": response.choices[0].message.content,
        "usage": {
            "prompt_tokens": response.usage.prompt_tokens,
            "completion_tokens": response.usage.completion_tokens,
            "total_tokens": response.usage.total_tokens
        }
    }


def parse_json_response(raw_text: str) -> dict:
    """尝试从模型回复中提取 JSON"""
    text = raw_text.strip()
    if text.startswith("```json"):
        text = text[7:]
    if text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    try:
        return json.loads(text.strip())
    except json.JSONDecodeError:
        return {"parse_error": True, "raw": raw_text}


def draw_annotations(image_path: Path, detection: dict, output_path: Path):
    """在图片上绘制检测到的缺陷（仅画框+标签），保存到输出目录"""
    try:
        import cv2
    except ImportError:
        print("  [跳过绘制] 未安装 opencv-python")
        return

    img = cv2.imread(str(image_path))
    if img is None:
        return

    h, w = img.shape[:2]

    colors = {
        "裂纹": (0, 0, 255),
        "气孔": (255, 0, 0),
        "飞溅": (0, 255, 255),
        "焊缝": (0, 255, 0),
        "焊瘤": (255, 0, 255),
        "咬边": (255, 255, 0),
        "未熔合": (128, 0, 128),
        "夹渣": (128, 128, 0),
        "未焊透": (0, 128, 128),
    }

    parsed = detection.get("parsed", {})
    defects = parsed.get("defects", [])

    if not defects:
        cv2.putText(img, "No defects detected by Qwen-VL", (10, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (128, 128, 128), 2)
    else:
        y_offset = 30
        for i, d in enumerate(defects):
            dtype = d.get("type", "未知")
            desc = d.get("description", "")
            conf = d.get("confidence", "medium")
            color = colors.get(dtype, (200, 200, 200))

            label = f"#{i+1} {dtype} [{conf}]"
            cv2.putText(img, label, (10, y_offset),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2)
            y_offset += 22
            if len(desc) > 60:
                desc = desc[:57] + "..."
            cv2.putText(img, f"  {desc}", (10, y_offset),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (180, 180, 180), 1)
            y_offset += 20

        summary = parsed.get("summary", "")
        if summary:
            cv2.putText(img, f"Summary: {summary[:80]}", (10, y_offset + 10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (200, 200, 200), 1)

    cv2.imwrite(str(output_path), img)


def main():
    print("=" * 60)
    print("Qwen-VL 焊缝缺陷检测")
    print("=" * 60)

    if DASHSCOPE_API_KEY == "your-api-key-here":
        print("\n错误: 请先设置 API Key!")
        print("  方法1: set DASHSCOPE_API_KEY=your-key (终端环境变量)")
        print("  方法2: 直接编辑 config.py 中的 DASHSCOPE_API_KEY")
        print("\n获取 Key: https://dashscope.console.aliyun.com/")
        sys.exit(1)

    INPUT_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    image_files = get_image_files(INPUT_DIR)
    if not image_files:
        print(f"\n错误: {INPUT_DIR} 目录下没有图片文件!")
        print("请把待检测图片放入 input/ 文件夹后再运行。")
        sys.exit(1)

    if MAX_IMAGES > 0:
        image_files = image_files[:MAX_IMAGES]

    print(f"\n模型: {MODEL_NAME}")
    print(f"输入目录: {INPUT_DIR} ({len(image_files)} 张图片)")
    print(f"输出目录: {OUTPUT_DIR}")
    if MAX_IMAGES > 0:
        print(f"限制: 只处理前 {MAX_IMAGES} 张")
    print()

    client = OpenAI(api_key=DASHSCOPE_API_KEY, base_url=API_BASE_URL)

    results = []
    total_defects = 0

    for idx, img_path in enumerate(image_files, 1):
        print(f"[{idx}/{len(image_files)}] 检测: {img_path.name}")
        try:
            result = call_qwen_vl(img_path, client)

            parsed = parse_json_response(result["raw_response"])
            result["parsed"] = parsed

            defect_count = len(parsed.get("defects", [])) if isinstance(parsed, dict) else 0
            total_defects += defect_count
            print(f"  → 检测到 {defect_count} 个缺陷")

            img_stem = img_path.stem
            json_path = OUTPUT_DIR / f"{img_stem}_result.json"
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)

            anno_path = OUTPUT_DIR / f"{img_stem}_annotated.jpg"
            draw_annotations(img_path, result, anno_path)

            results.append(result)

        except Exception as e:
            print(f"  → 失败: {e}")
            results.append({"image": img_path.name, "error": str(e)})

        if idx < len(image_files):
            time.sleep(REQUEST_DELAY)

    summary_path = OUTPUT_DIR / f"_summary_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    summary = {
        "model": MODEL_NAME,
        "total_images": len(image_files),
        "total_defects": total_defects,
        "processed_at": datetime.now().isoformat(),
        "results": [
            {
                "image": r.get("image", ""),
                "defects": r.get("parsed", {}).get("defects", []) if isinstance(r.get("parsed"), dict) else [],
                "summary": r.get("parsed", {}).get("summary", "") if isinstance(r.get("parsed"), dict) else "",
                "tokens": r.get("usage", {}),
                "error": r.get("error", "")
            }
            for r in results
        ]
    }
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print(f"\n{'=' * 60}")
    print(f"完成! {len(image_files)} 张图片, 共检测到 {total_defects} 个缺陷")
    print(f"汇总文件: {summary_path}")
    print(f"{'=' * 60}")


if __name__ == "__main__":
    main()

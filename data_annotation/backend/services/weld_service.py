import sys
from pathlib import Path
from typing import Optional
import base64
import json
import time
import urllib.request
import urllib.error

sys.path.insert(0, str(Path(__file__).parent.parent))
from config import settings

class WeldRecognitionService:
    """焊缝识别服务 - 调用焊缝识别模块"""

    def __init__(self, api_key: str):
        self.api_key = api_key
        self.weld_dir = settings.WELD_RECOGNITION_DIR
        self.max_retries = 3
        self.retry_interval = 2

    def process_image(self, image_path: str, output_dir: str) -> Optional[str]:
        """
        处理单张图片，返回标注后的图片路径
        """
        try:
            ext = Path(image_path).suffix.lower()
            mime_map = {'.jpg': 'jpeg', '.jpeg': 'jpeg', '.png': 'png', '.bmp': 'bmp'}
            mime = mime_map.get(ext, 'jpeg')
            with open(image_path, 'rb') as f:
                image_data = f"data:image/{mime};base64," + base64.b64encode(f.read()).decode('utf-8')

            prompt = """这是一个钢板的焊接图，必须精确识别图片中的已经焊接完成的焊缝位置（排除还未焊接的部分），并使用不规则的红色边框框起来，边框内部不涂色不填充，要求边框可以与识别的焊缝的边缘完全重合。"""

            result_url = self._call_api_with_retry(image_data, prompt)

            if result_url:
                return self._download_result(result_url, output_dir, image_path)

            return None

        except Exception as e:
            print(f"处理图片失败 {image_path}: {str(e)}")
            return None

    def _call_api_with_retry(self, image_data: str, prompt: str) -> Optional[str]:
        """带重试的API调用"""
        api_url = "https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation"

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }

        payload = {
            "model": "qwen-image-2.0",
            "input": {
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"image": image_data},
                            {"text": prompt}
                        ]
                    }
                ]
            },
            "parameters": {"n": 1}
        }

        for attempt in range(1, self.max_retries + 1):
            try:
                data = json.dumps(payload).encode('utf-8')
                req = urllib.request.Request(api_url, data=data, headers=headers, method='POST')

                with urllib.request.urlopen(req, timeout=60) as response:
                    result = json.loads(response.read().decode('utf-8'))

                    if 'output' in result and 'choices' in result['output']:
                        output_url = result['output']['choices'][0]['message']['content'][0]['image']
                        print(f"API调用成功")
                        return output_url

            except urllib.error.HTTPError as e:
                error_body = e.read().decode('utf-8') if e.fp else str(e)
                print(f"第 {attempt}/{self.max_retries} 次尝试 - HTTP错误: {e.code}")
                print(f"错误详情: {error_body}")

                if e.code == 429:
                    if attempt < self.max_retries:
                        wait_time = min(5 * (2 ** (attempt - 1)), 30)
                        print(f"API请求频率限制，将在 {wait_time} 秒后重试...")
                        time.sleep(wait_time)
                    else:
                        print(f"已达到最大重试次数")
                        return None
                else:
                    if attempt < self.max_retries:
                        wait_time = min(3 * (2 ** (attempt - 1)), 15)
                        print(f"将在 {wait_time} 秒后重试...")
                        time.sleep(wait_time)

            except Exception as e:
                print(f"API调用异常: {str(e)}")
                if attempt < self.max_retries:
                    time.sleep(self.retry_interval * attempt)

        return None

    def _download_result(self, url: str, output_dir: str, original_path: str) -> Optional[str]:
        """下载标注结果"""
        try:
            output_path = Path(output_dir) / Path(original_path).name

            req = urllib.request.Request(url)
            with urllib.request.urlopen(req, timeout=30) as response:
                with open(output_path, 'wb') as f:
                    f.write(response.read())

            print(f"已保存标注图像: {output_path}")
            return str(output_path)

        except Exception as e:
            print(f"下载结果失败: {str(e)}")
            return None
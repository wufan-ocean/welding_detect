"""
焊缝检测Flask服务器
"""

from flask import Flask, request, jsonify, send_from_directory
import cv2
import numpy as np
import os
import tempfile
import base64
from flask_cors import CORS

from cv_detector import CVDetector
from centerline import CenterlineExtractor
from seam_detector import SeamDetector, imread

app = Flask(__name__)
CORS(app)

current_dir = os.path.dirname(os.path.abspath(__file__))
detector = SeamDetector()


def _to_json_safe(obj):
    """将 numpy 类型转换为 JSON 可序列化的 Python 原生类型"""
    if obj is None:
        return None
    if isinstance(obj, dict):
        return {k: _to_json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_json_safe(item) for item in obj]
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return float(obj)
    return obj


@app.route('/')
def index():
    """返回前端页面"""
    return send_from_directory(os.path.join(current_dir, 'web'), 'index.html')


@app.route('/detect', methods=['POST'])
def detect():
    """接收图片，返回检测结果"""
    if 'image' not in request.files:
        return jsonify({'error': 'No image provided'}), 400

    file = request.files['image']
    if file.filename == '':
        return jsonify({'error': 'Empty filename'}), 400

    with tempfile.NamedTemporaryFile(delete=False, suffix='.jpg') as tmp:
        file.save(tmp.name)
        tmp_path = tmp.name

    try:
        image = imread(tmp_path)
        if image is None:
            return jsonify({'error': 'Failed to read image'}), 400

        print(f"[检测] 图片尺寸={image.shape} hash={hash(image.tobytes())&0xFFFF}")

        result = detector.detect(image)

        # 将 mask 编码为 base64 PNG
        mask = result['mask']
        mask_b64 = ''
        if mask is not None and np.sum(mask > 0) > 0:
            _, buf = cv2.imencode('.png', mask)
            mask_b64 = base64.b64encode(buf.tobytes()).decode('utf-8')

        # 骨架图
        skeleton_b64 = ''
        skeleton = result.get('skeleton')
        if skeleton is not None and np.sum(skeleton > 0) > 0:
            _, buf = cv2.imencode('.png', skeleton)
            skeleton_b64 = base64.b64encode(buf.tobytes()).decode('utf-8')

        # vesselness 热力图
        vesselness_b64 = ''
        vesselness = result.get('vesselness')
        if vesselness is not None and np.sum(vesselness > 0) > 0:
            _, buf = cv2.imencode('.png', vesselness)
            vesselness_b64 = base64.b64encode(buf.tobytes()).decode('utf-8')

        # 金属分热力图
        metal_b64 = ''
        metal_hm = result.get('metal_heatmap')
        if metal_hm is not None and np.sum(metal_hm > 0) > 0:
            _, buf = cv2.imencode('.png', metal_hm)
            metal_b64 = base64.b64encode(buf.tobytes()).decode('utf-8')
            print(f"[检测] metal_heatmap shape={metal_hm.shape} nonzero={np.sum(metal_hm > 0)} b64_len={len(metal_b64)}")
        else:
            print(f"[检测] metal_heatmap 为空或全黑")

        return jsonify({
            'confidence': float(result['confidence']),
            'valid': bool(result['valid']),
            'reason': str(result['reason']),
            'components_count': int(len(result.get('components', []))),
            'best_component': _to_json_safe(result['components'][0]) if result.get('components') else None,
            'mask': mask_b64,
            'vesselness': vesselness_b64,
            'metal_heatmap': metal_b64,
            'skeleton': skeleton_b64,
            'centerline': [[float(x), float(y)] for x, y in result.get('centerline', [])],
            'smoothed_centerline': [[float(x), float(y)] for x, y in result.get('smoothed_centerline', [])],
        })
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


@app.route('/config', methods=['GET', 'POST'])
def config():
    """获取或设置检测参数"""
    if request.method == 'GET':
        return jsonify({
            'gaussian_blur_size': detector.config.gaussian_blur_size,
            'manual_threshold': detector.config.manual_threshold,
            'morphology_kernel_size': detector.config.morphology_kernel_size,
            'morphology_close_iterations': detector.config.morphology_close_iterations,
            'min_area': detector.config.min_area,
            'min_aspect_ratio': detector.config.min_aspect_ratio,
        })
    else:
        data = request.json
        params = {}
        for key in ['gaussian_blur_size', 'manual_threshold',
                    'morphology_kernel_size', 'morphology_close_iterations',
                    'min_area', 'min_aspect_ratio']:
            if key in data:
                v = data[key]
                if key == 'min_aspect_ratio':
                    params[key] = float(v)
                else:
                    params[key] = int(v)
        if params:
            detector.set_params(**params)
        print(f"[CONFIG] Updated params: {params}")
        return jsonify({'status': 'ok', 'updated': params})


@app.route('/health', methods=['GET'])
def health():
    return jsonify({'status': 'ok'})


if __name__ == '__main__':
    import os
    # 关闭 debug 模式避免自动重载
    os.environ['FLASK_DEBUG'] = '0'

    print("=" * 50)
    print("焊缝检测服务器")
    print("=" * 50)
    print("前端地址: http://localhost:5000")
    print("检测接口: POST http://localhost:5000/detect")
    print("=" * 50)

    app.run(host='0.0.0.0', port=5000, debug=False, use_reloader=False)

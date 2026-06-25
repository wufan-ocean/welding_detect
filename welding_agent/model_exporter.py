"""
模型量化与加速导出工具
支持ONNX、TensorRT、OpenVINO等多种格式的模型导出

导出格式:
1. ONNX: 跨平台，通用性好
2. TensorRT: NVIDIA GPU优化，推理速度最快
3. OpenVINO: Intel CPU/GPU优化
4. TorchScript: PyTorch原生优化

使用示例:
    from model_exporter import ModelExporter

    exporter = ModelExporter("best.pt")
    exporter.export_onnx("best.onnx")
    exporter.export_tensorrt("best.engine")
"""

import os
import logging
from pathlib import Path
from typing import Optional, Dict, Any, List
from dataclasses import dataclass
import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class ExportConfig:
    """导出配置"""
    input_shape: tuple = (1, 3, 640, 640)  # NCHW
    opset_version: int = 12
    simplify: bool = True  # 简化ONNX模型
    half_precision: bool = False  # FP16
    dynamic_batch: bool = True  # 动态Batch


class ModelExporter:
    """
    模型导出器

    支持多种推理引擎的模型导出和优化
    """

    def __init__(self, model_path: str):
        """
        初始化导出器

        Args:
            model_path: YOLO模型路径
        """
        self.model_path = Path(model_path)
        if not self.model_path.exists():
            raise FileNotFoundError(f"模型文件不存在: {model_path}")

        self.model = None
        self._load_model()

        logger.info(f"ModelExporter 初始化: {model_path}")

    def _load_model(self):
        """加载YOLO模型"""
        try:
            from ultralytics import YOLO
            self.model = YOLO(str(self.model_path))
            logger.info("YOLO模型加载成功")
        except ImportError:
            logger.error("请先安装ultralytics: pip install ultralytics")
            raise

    def export_onnx(
        self,
        output_path: Optional[str] = None,
        config: Optional[ExportConfig] = None
    ) -> str:
        """
        导出ONNX模型

        Args:
            output_path: 输出路径，默认与模型同名
            config: 导出配置

        Returns:
            导出的ONNX模型路径
        """
        if config is None:
            config = ExportConfig()

        if output_path is None:
            output_path = str(self.model_path.with_suffix(".onnx"))

        logger.info(f"导出ONNX模型: {output_path}")

        try:
            # 使用ultralytics的export功能
            self.model.export(
                format="onnx",
                imgsz=config.input_shape[2:],  # 640
                opset=config.opset_version,
                simplify=config.simplify,
                half=config.half_precision,
                dynamic_batch=config.dynamic_batch
            )

            # ultralytics会自动将.pt导出为.onnx
            onnx_path = str(self.model_path.with_suffix(".onnx"))

            if os.path.exists(onnx_path):
                logger.info(f"ONNX导出成功: {onnx_path}")

                # 获取文件大小
                size_mb = os.path.getsize(onnx_path) / (1024 * 1024)
                logger.info(f"ONNX模型大小: {size_mb:.2f} MB")

                return onnx_path
            else:
                logger.error("ONNX导出失败")
                return ""

        except Exception as e:
            logger.error(f"ONNX导出异常: {e}")
            raise

    def export_torchscript(
        self,
        output_path: Optional[str] = None
    ) -> str:
        """
        导出TorchScript模型

        Args:
            output_path: 输出路径

        Returns:
            导出的TorchScript模型路径
        """
        if output_path is None:
            output_path = str(self.model_path.with_suffix(".torchscript"))

        logger.info(f"导出TorchScript模型: {output_path}")

        try:
            self.model.export(format="torchscript")
            logger.info("TorchScript导出成功")
            return str(self.model_path.with_suffix(".torchscript"))
        except Exception as e:
            logger.error(f"TorchScript导出异常: {e}")
            raise

    def export_openvino(
        self,
        output_dir: Optional[str] = None,
        config: Optional[ExportConfig] = None
    ) -> str:
        """
        导出OpenVINO模型

        Args:
            output_dir: 输出目录
            config: 导出配置

        Returns:
            OpenVINO模型目录
        """
        if config is None:
            config = ExportConfig()

        logger.info("导出OpenVINO模型...")

        try:
            # 先导出ONNX
            self.model.export(
                format="onnx",
                imgsz=config.input_shape[2:],
                opset=config.opset_version,
                simplify=config.simplify
            )

            # 转换为OpenVINO
            # 注意：需要安装openvino-dev
            try:
                from openvino.tools import mo
                from openvino.runtime import Core

                onnx_path = str(self.model_path.with_suffix(".onnx"))
                if output_dir is None:
                    output_dir = str(self.model_path.parent / "openvino_model")

                # 转换命令
                cmd = f'mo --input_model "{onnx_path}" --output_dir "{output_dir}"'
                if config.half_precision:
                    cmd += " --data_type FP16"

                logger.info(f"执行OpenVINO转换: {cmd}")

                # 简化实现：使用Python API
                ov_model = mo.convert_model(onnx_path)

                # 保存模型
                from openvino.runtime import Core
                core = Core()
                serialize_model = core.compile_model(ov_model, "CPU")
                serialize_model.export_model(output_dir)

                logger.info(f"OpenVINO导出成功: {output_dir}")
                return output_dir

            except ImportError:
                logger.warning("请先安装openvino-dev: pip install openvino-dev")
                logger.info("建议手动转换: mo --input_model model.onnx --output_dir openvino_model")
                return ""

        except Exception as e:
            logger.error(f"OpenVINO导出异常: {e}")
            raise

    def benchmark(
        self,
        model_path: str,
        input_shape: tuple = (1, 3, 640, 640),
        warmup: int = 10,
        runs: int = 100,
        device: str = "0"
    ) -> Dict[str, Any]:
        """
        基准测试

        Args:
            model_path: 模型路径
            input_shape: 输入形状
            warmup: 预热次数
            runs: 测试次数
            device: 设备

        Returns:
            基准测试结果
        """
        import torch
        import time

        logger.info(f"基准测试: {model_path}")

        results = {
            "model_path": model_path,
            "input_shape": input_shape,
            "device": device,
            "runs": runs
        }

        # 生成随机测试数据
        dummy_input = torch.randn(input_shape)

        if device != "cpu" and torch.cuda.is_available():
            dummy_input = dummy_input.to(f"cuda:{device}")
            results["backend"] = "CUDA"
        else:
            results["backend"] = "CPU"

        try:
            # 尝试加载模型
            if model_path.endswith(".onnx"):
                results["backend"] = "ONNXRuntime"
                import onnxruntime as ort

                sess_options = ort.SessionOptions()
                sess_options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

                providers = ["CUDAExecutionProvider", "CPUExecutionProvider"] if results["backend"] == "ONNXRuntime" and device != "cpu" else ["CPUExecutionProvider"]
                session = ort.InferenceSession(model_path, sess_options, providers=providers)

                input_name = session.get_inputs()[0].name

                # 预热
                for _ in range(warmup):
                    session.run(None, {input_name: dummy_input.numpy() if isinstance(dummy_input, torch.Tensor) else dummy_input})

                # 测试
                times = []
                for _ in range(runs):
                    start = time.time()
                    session.run(None, {input_name: dummy_input.numpy() if isinstance(dummy_input, torch.Tensor) else dummy_input})
                    times.append((time.time() - start) * 1000)  # ms

            else:
                results["backend"] = "PyTorch"
                model = self.model.model
                model.eval()

                if device != "cpu" and torch.cuda.is_available():
                    model = model.to(f"cuda:{device}")
                    dummy_input = dummy_input.to(f"cuda:{device}")

                # 预热
                with torch.no_grad():
                    for _ in range(warmup):
                        _ = model(dummy_input)

                    if torch.cuda.is_available():
                        torch.cuda.synchronize()

                    # 测试
                    times = []
                    for _ in range(runs):
                        start = time.time()
                        with torch.no_grad():
                            _ = model(dummy_input)
                        if torch.cuda.is_available():
                            torch.cuda.synchronize()
                        times.append((time.time() - start) * 1000)  # ms

            # 统计结果
            times = np.array(times)
            results.update({
                "avg_time_ms": float(np.mean(times)),
                "std_time_ms": float(np.std(times)),
                "min_time_ms": float(np.min(times)),
                "max_time_ms": float(np.max(times)),
                "fps": 1000.0 / float(np.mean(times))
            })

            logger.info(f"基准测试完成:")
            logger.info(f"  平均耗时: {results['avg_time_ms']:.2f} ms")
            logger.info(f"  FPS: {results['fps']:.1f}")

        except ImportError as e:
            logger.warning(f"缺少依赖: {e}")
            logger.info("建议安装: pip install onnxruntime-gpu")
        except Exception as e:
            logger.error(f"基准测试异常: {e}")
            results["error"] = str(e)

        return results

    def compare_formats(
        self,
        test_image: str,
        output_dir: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        比较不同格式的性能

        Args:
            test_image: 测试图片路径
            output_dir: 输出目录

        Returns:
            比较结果
        """
        if output_dir is None:
            output_dir = self.model_path.parent / "exports"
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        results = {}

        # 1. 原始PT格式
        logger.info("测试原始PT格式...")
        results["pt"] = self.benchmark(str(self.model_path))

        # 2. 导出ONNX并测试
        logger.info("测试ONNX格式...")
        onnx_path = self.export_onnx(str(output_dir / "model.onnx"))
        if onnx_path:
            results["onnx"] = self.benchmark(onnx_path)

        # 3. TorchScript
        logger.info("测试TorchScript格式...")
        ts_path = self.export_torchscript(str(output_dir / "model.torchscript"))
        if ts_path:
            results["torchscript"] = self.benchmark(ts_path)

        # 输出比较表
        logger.info("\n" + "=" * 60)
        logger.info("模型格式性能比较:")
        logger.info("=" * 60)
        logger.info(f"{'格式':<15} {'平均耗时(ms)':<15} {'FPS':<10} {'后端':<15}")
        logger.info("-" * 60)

        for fmt, res in results.items():
            if "error" not in res:
                logger.info(f"{fmt:<15} {res['avg_time_ms']:<15.2f} {res['fps']:<10.1f} {res['backend']:<15}")

        logger.info("=" * 60)

        return results


class EdgeInferenceOptimizer:
    """
    边缘推理优化器

    针对边缘设备的模型优化:
    1. INT8量化
    2. 模型剪枝
    3. 知识蒸馏
    """

    def __init__(self):
        self.calibration_data = []

    def prepare_calibration_data(
        self,
        image_dir: str,
        num_samples: int = 100
    ):
        """
        准备校准数据

        Args:
            image_dir: 图像目录
            num_samples: 采样数量
        """
        import cv2
        from pathlib import Path

        logger.info(f"准备校准数据: {image_dir}")

        image_dir = Path(image_dir)
        images = list(image_dir.glob("*.jpg")) + list(image_dir.glob("*.png"))

        import random
        samples = random.sample(images, min(num_samples, len(images)))

        for img_path in samples:
            img = cv2.imread(str(img_path))
            if img is not None:
                # 预处理
                img = cv2.resize(img, (640, 640))
                img = img.astype(np.float32) / 255.0
                img = img.transpose(2, 0, 1)  # HWC -> CHW
                self.calibration_data.append(img)

        logger.info(f"准备完成: {len(self.calibration_data)} 张图像")

    def quantize_int8(self, model_path: str, output_path: str) -> str:
        """
        INT8量化

        Args:
            model_path: 模型路径
            output_path: 输出路径

        Returns:
            量化后的模型路径
        """
        logger.info(f"INT8量化: {model_path}")

        try:
            import torch
            from ultralytics import YOLO

            # 加载模型
            model = YOLO(model_path)
            model.eval()

            # 准备量化器
            from torch.quantization import quantize_dynamic_jit

            # INT8量化（PyTorch动态量化）
            quantized_model = quantize_dynamic_jit(
                model.model,
                {torch.nn.Linear, torch.nn.Conv2d},
                dtype=torch.qint8
            )

            # 保存
            torch.jit.save(quantized_model, output_path)

            logger.info(f"INT8量化完成: {output_path}")

            # 文件大小比较
            import os
            original_size = os.path.getsize(model_path) / (1024 * 1024)
            quantized_size = os.path.getsize(output_path) / (1024 * 1024)
            logger.info(f"压缩比: {original_size:.1f}MB -> {quantized_size:.1f}MB ({quantized_size/original_size*100:.1f}%)")

            return output_path

        except Exception as e:
            logger.error(f"INT8量化失败: {e}")
            raise


# ==================== 快捷函数 ====================

def export_model(
    model_path: str,
    format: str = "onnx",
    output_path: Optional[str] = None
) -> str:
    """
    快速导出模型

    Args:
        model_path: 模型路径
        format: 导出格式 (onnx/torchscript/openvino)
        output_path: 输出路径

    Returns:
        导出后的模型路径
    """
    exporter = ModelExporter(model_path)

    if format == "onnx":
        return exporter.export_onnx(output_path)
    elif format == "torchscript":
        return exporter.export_torchscript(output_path)
    elif format == "openvino":
        return exporter.export_openvino(output_path)
    else:
        raise ValueError(f"不支持的格式: {format}")


def benchmark_model(
    model_path: str,
    warmup: int = 10,
    runs: int = 100
) -> Dict[str, Any]:
    """
    快速基准测试

    Args:
        model_path: 模型路径
        warmup: 预热次数
        runs: 测试次数

    Returns:
        测试结果
    """
    exporter = ModelExporter(model_path)
    return exporter.benchmark(model_path, warmup=warmup, runs=runs)


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("用法:")
        print("  导出ONNX: python model_exporter.py export model.pt onnx")
        print("  基准测试: python model_exporter.py benchmark model.pt")
        print("  格式比较: python model_exporter.py compare model.pt test_image.jpg")
        sys.exit(1)

    command = sys.argv[1]
    model_path = sys.argv[2]

    if not Path(model_path).exists():
        print(f"错误: 模型文件不存在: {model_path}")
        sys.exit(1)

    exporter = ModelExporter(model_path)

    if command == "export":
        fmt = sys.argv[3] if len(sys.argv) > 3 else "onnx"
        result = export_model(model_path, fmt)
        print(f"导出成功: {result}")

    elif command == "benchmark":
        result = exporter.benchmark(model_path)
        print(f"平均耗时: {result['avg_time_ms']:.2f} ms")
        print(f"FPS: {result['fps']:.1f}")

    elif command == "compare":
        test_image = sys.argv[3] if len(sys.argv) > 3 else "test.jpg"
        exporter.compare_formats(test_image)

# 焊缝缺陷检测 Agent Docker 配置
# 支持边缘设备部署（Jetson Nano/Xavier NX/RK3588）

FROM python:3.10-slim

# 设置工作目录
WORKDIR /app

# 安装系统依赖
RUN apt-get update && apt-get install -y \
    libgl1-mesa-glx \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender-dev \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# 复制依赖文件
COPY requirements.txt .

# 安装Python依赖
RUN pip install --no-cache-dir -r requirements.txt

# 复制应用代码
COPY . .

# 创建必要的目录
RUN mkdir -p /app/archives /app/reports /app/logs /app/outputs

# 设置环境变量
ENV PYTHONUNBUFFERED=1
ENV DEVICE=cpu

# 暴露端口
EXPOSE 5000

# 启动命令
CMD ["python", "flask_app.py"]

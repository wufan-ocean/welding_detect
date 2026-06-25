FROM python:3.11-slim

WORKDIR /app

# 安装依赖（使用清华镜像加速）
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# 复制后端代码和配置文件
COPY backend/ ./backend/
COPY .env .

# 创建数据目录
RUN mkdir -p uploads yolo_dataset

WORKDIR /app/backend

EXPOSE 8001

CMD ["python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001"]

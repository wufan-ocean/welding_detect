# 数据标注平台 - 第一阶段

## 项目结构

```
data_annotation/
├── backend/                    # FastAPI后端
│   ├── main.py                # 主应用入口
│   ├── config.py              # 配置文件
│   ├── requirements.txt       # Python依赖
│   ├── routes/                # API路由
│   │   ├── upload.py         # 图片上传接口
│   │   ├── task.py          # 任务管理接口
│   │   └── projects.py      # 项目管理接口
│   ├── services/              # 业务服务
│   │   ├── weld_service.py  # 焊缝识别服务（调用焊缝识别模块）
│   │   └── task_manager.py  # 任务队列管理
│   └── uploads/              # 上传文件存储（自动创建）
│       └── {project_id}/
│           ├── original_images/      # 原始图片
│           ├── weld_results/        # 焊缝识别结果
│           └── annotation_results/  # 标注结果
│
└── frontend/                   # Vue前端
    ├── package.json          # 前端依赖
    ├── vite.config.js        # Vite配置
    └── src/
        ├── main.js           # 入口文件
        ├── App.vue           # 根组件
        ├── router/           # 路由配置
        ├── api/              # API调用
        └── views/            # 页面组件
```

## 功能特点

### 已实现
1. ✅ 项目管理（创建、查看、删除）
2. ✅ 批量图片上传（自动保存到各自文件夹）
3. ✅ 焊缝识别调用（自动调用焊缝识别模块）
4. ✅ 任务队列管理（后台异步处理）
5. ✅ 进度实时显示
6. ✅ 图片查看和标注入口

### 待集成
- ⏳ Label Studio集成（独立部署）
- ⏳ 标注区域限制功能
- ⏳ 标注结果保存

## 启动方法

### 1. 启动后端

```bash
# 进入后端目录
cd c:\焊缝\data_annotation\backend

# 安装依赖
pip install -r requirements.txt

# 启动服务
python main.py
```

后端地址: http://localhost:8000

### 2. 启动前端

```bash
# 新开一个终端，进入前端目录
cd c:\焊缝\data_annotation\frontend

# 安装依赖
npm install

# 启动开发服务器
npm run dev
```

前端地址: http://localhost:3000

### 3. 启动Label Studio（可选）

```bash
# 安装Label Studio
pip install label-studio

# 启动Label Studio
label-studio
```

Label Studio地址: http://localhost:8080

## 环境要求

- Python 3.8+
- Node.js 16+
- 阿里云DashScope API Key

## API Key配置

在项目详情页面输入阿里云API Key，或者设置环境变量：

```bash
# Windows
set WELD_API_KEY=your-api-key

# Linux/Mac
export WELD_API_KEY=your-api-key
```

## 数据保存位置

所有上传的图片和识别结果都会保存在：

```
c:\焊缝\data_annotation\backend\uploads\
└── {项目ID}\
    ├── original_images\      # 原始图片
    ├── weld_results\          # 焊缝识别结果
    └── annotation_results\    # 标注结果（待实现）
```

## 注意事项

1. 图片会按照项目自动分类存储，不会混乱
2. 批量处理时会有API限流保护（自动重试）
3. 任务在后台异步执行，页面可以关闭
4. Label Studio需要单独启动并配置项目

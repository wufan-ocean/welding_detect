# 部署方案说明

## 当前问题
- 依赖物理电脑一直开着
- 电脑关机后第三方无法继续标注

## 解决方案

### 方案1：Docker 部署（推荐）✅

**优点：**
- 自动重启，服务器重启后自动恢复
- 环境隔离，不会互相干扰
- 一键部署，易于管理

**步骤：**

1. **安装 Docker Desktop**
   - 下载地址：https://www.docker.com/products/docker-desktop
   - 安装后启动 Docker Desktop

2. **启动服务**
   - 双击运行 `start.bat`
   - 等待容器构建和启动完成

3. **验证服务**
   - 打开浏览器访问 http://localhost
   - 或直接访问 https://你的域名

**常用命令：**
```powershell
# 查看服务状态
docker-compose ps

# 查看日志
docker-compose logs -f

# 重启服务
docker-compose restart

# 停止服务
docker-compose down
```

**自动恢复：**
- 电脑重启后，Docker Desktop 会自动启动（需要在Docker Desktop设置中勾选）
- 容器配置了 `restart: unless-stopped`，会自动重启
- 完全不需要手动干预

---

### 方案2：Windows 服务部署（备选）

**优点：**
- 不需要安装 Docker
- 系统级别自动启动

**步骤：**

1. **安装 Nginx（如果还没有）**
   - 已安装在 `c:\nginx\nginx-1.24.0\nginx-1.24.0`

2. **启动所有服务**
   - 双击运行 `start-services.bat`

3. **验证服务**
   - 打开浏览器访问 http://localhost

**自动恢复：**
- 后端已注册为 Windows 任务计划程序
- 开机自动启动
- Nginx 设为自动启动（在nginx.conf中配置）

---

### 方案3：云服务器部署（最稳定）⭐

**优点：**
- 不依赖任何物理设备
- 真正的7x24小时运行
- 任何地方都可以访问

**推荐配置：**
- 云服务器：阿里云/腾讯云 2核4G
- 操作系统：Ubuntu 22.04 或 CentOS 8
- 预估费用：约30-50元/月

**部署步骤：**

1. **购买云服务器**
   - 阿里云：https://www.aliyun.com
   - 腾讯云：https://cloud.tencent.com

2. **连接服务器**
   ```bash
   ssh root@你的服务器IP
   ```

3. **安装 Docker**
   ```bash
   curl -fsSL https://get.docker.com | sh
   systemctl enable docker
   ```

4. **上传代码并启动**
   - 使用 scp 或 git 复制代码到服务器
   - 运行 `docker-compose up -d`

**推荐指数：⭐⭐⭐⭐⭐**

---

## 快速对比

| 方案 | 稳定性 | 维护难度 | 成本 | 推荐指数 |
|------|--------|----------|------|----------|
| Docker | ⭐⭐⭐⭐ | 低 | 免费 | ⭐⭐⭐⭐ |
| Windows服务 | ⭐⭐⭐ | 中 | 免费 | ⭐⭐⭐ |
| 云服务器 | ⭐⭐⭐⭐⭐ | 低 | 30-50元/月 | ⭐⭐⭐⭐⭐ |

---

## 推荐行动

**短期方案（立即实施）：**
1. 安装 Docker Desktop
2. 使用 `start.bat` 启动服务
3. 设置 Docker Desktop 开机自启

**长期方案：**
- 购买云服务器，将服务迁移到云端
- 完全摆脱物理电脑依赖

---

## 故障排查

### Docker 容器启动失败
```powershell
# 查看详细错误
docker-compose logs

# 重新构建
docker-compose up -d --build
```

### 端口被占用
```powershell
# 查看端口占用
netstat -ano | findstr :8001

# 结束占用进程
taskkill /PID 进程ID /F
```

### Nginx 启动失败
```powershell
# 检查nginx配置
cd c:\nginx\nginx-1.24.0\nginx-1.24.0
nginx -t

# 查看错误日志
type logs\error.log
```

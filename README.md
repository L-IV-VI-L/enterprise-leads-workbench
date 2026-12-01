# 企业线索工作台

企业检索、线索库、AI 写作与邮件发送设置。前端由 FastAPI 同源提供，浏览器登录后可访问业务页面、企业数据和接口。

## 项目结构

| 路径 | 用途 |
| --- | --- |
| `frontend/` | HTML、CSS、JavaScript 与企业档案 |
| `backend/` | FastAPI 接口、登录会话、账号命令与 AI 写作 |
| `deploy/Caddyfile` | HTTPS 证书与反向代理 |
| `Dockerfile`、`compose.yaml` | 应用镜像、运行服务和持久化卷 |
| `.env.example` | 服务器域名、DeepSeek 密钥的配置模板 |
| `requirements.txt` | Python 3.14 的锁定依赖 |
| `start-workbench.cmd` | Windows 本地启动入口 |
| `tests/` | 部署相关的身份验证和数据持久化测试 |

源码与配置使用 UTF-8。常规文件使用 LF，Windows 启动脚本使用 CRLF。Python 缩进 4 个空格，HTML、CSS、JavaScript、YAML 缩进 2 个空格。编辑器和 Git 可读取 `.editorconfig` 与 `.gitattributes`。

## Linux 服务器部署

使用单台 Linux 服务器，安装 Docker Engine 和 Docker Compose 插件。将域名解析到服务器，允许公网访问 TCP 80 和 443。Caddy 使用域名自动申请和续期证书。[Caddy HTTPS 文档](https://caddyserver.com/docs/automatic-https)

上传并解压项目，在解压出的项目目录执行。

```bash
cp .env.example .env
chmod 600 .env
```

在 `.env` 中填写以下字段。

| 字段 | 填写方式 |
| --- | --- |
| `WORKBENCH_DOMAIN` | 必填，填写域名，例如 `leads.example.com` |
| `DEEPSEEK_API_KEY` | 使用 AI 写作时填写，部署后在服务端生效 |

```bash
docker compose config --quiet
docker compose build
docker compose run --rm --no-deps -T app python -m backend.manage create-account
docker compose up -d --wait
docker compose ps
```

账号命令默认创建 `workbench`，随机密码会在执行时显示一次。可追加 `--username` 指定账号。使用终端显示的账号、密码登录 `https://你的域名/login`。

### 检查和更新

```bash
curl -fsS -o /dev/null -w '%{http_code}\n' https://leads.example.com/healthz
docker compose logs --tail=100 app caddy
```

将命令中的域名换成实际域名。健康检查返回 `204`。浏览器登录后可进入企业检索和 AI 写作。更新代码或配置后执行 `docker compose up -d --build --wait`。

更换密码时运行以下命令。新密码会显示一次，原有会话随即失效。自定义账号使用相同的 `--username`。

```bash
docker compose exec app python -m backend.manage reset-account
```

### 保存与迁移数据

应用将账号、会话、我方企业资料和 AI 文稿写入 `workbench-data` 卷。Caddy 证书保存在独立数据卷。重建容器沿用同名卷，日常停服使用 `docker compose stop`。[Docker 数据卷文档](https://docs.docker.com/engine/storage/volumes/)

备份工作台数据时，先暂停应用，再把数据卷打包保存到服务器。

```bash
mkdir -p backups
docker compose stop app
(umask 077; docker compose run --rm --no-deps -T app \
  tar -czf - -C /var/lib/workbench . > "backups/workbench-$(date +%Y%m%d-%H%M%S).tar.gz")
docker compose start app
```

若要沿用旧版 AI 文稿，先停止旧服务并复制其 `.data/ai-writing.sqlite3`。将副本放到服务器项目目录，在首次启动应用前导入。导入命令要求目标库尚未创建。

```bash
docker compose run --rm --no-deps -T app sh -ec \
  'cd /var/lib/workbench; test ! -e ai-writing.sqlite3; umask 077; cat > ai-writing.sqlite3' \
  < ai-writing.sqlite3
```

线索库、触达记录和发送设置按浏览器与访问地址保存。已有工作台导出文件（JSON）可在新地址登录后，从「AI 写作 → 导入本地数据」导入。

## Windows 本地运行

安装 `uv`，从项目目录运行以下命令。需要使用 AI 写作时，先复制 `.env.example` 为 `.env` 并填写 DeepSeek 密钥。

```powershell
.\start-workbench.cmd
```

首次启动时另开终端，在项目目录执行 `.\.venv\Scripts\python.exe -m backend.manage create-account`。打开 [本地登录页](http://127.0.0.1:8765/login)。本地账号、会话及 AI 写作数据默认保存在 `.data/`。

## 本地验证

安装 `requirements.txt` 中的依赖后，在项目目录执行 `python -m unittest discover -s tests`。测试使用临时数据库，覆盖 HTTPS 反代场景的登录、接口权限和重启后的文稿读取。

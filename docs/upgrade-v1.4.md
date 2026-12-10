# Type Center v1.4.0 命名迁移

本次统一产品名称为 Type Center，仓库已正式重命名为 `hctty27/type-center`，Go Module 为 `github.com/hctty27/type-center`。保留 `type-registry` CLI、Skill 名称、HTTP 路由、全部 `TYPE_REGISTRY_*` 环境变量和最低兼容 Skill 版本 1.1.0。数据库 schema 不因重命名变化。

## 升级前

备份原 MySQL 数据库（确认实际 DSN）、服务配置、二进制、Skill ZIP。下载同一 Release 的架构对应包和 `type-registry-skill.zip`，使用对应 sha256 文件校验。不要修改现有数据库名或域名，不要删除旧数据库、卷或服务账号。

## 方式 A：原部署原地升级（最少变更）

Release 同时包含标准 `type-center-*.tar.gz`（内部二进制 type-center）与过渡兼容 `x-type-center-*.tar.gz`（内部二进制 x-type-center），两者二进制内容完全相同。可以直接沿用旧部署脚本、服务名、配置、数据库和 ZIP 路径。

以原 systemd 默认路径为例，解压旧名兼容包后：
```bash
sudo systemctl stop x-type-center
sudo install -m 0755 x-type-center /usr/local/bin/x-type-center
sudo install -m 0644 type-registry-skill.zip /var/lib/x-type-center/type-registry-skill.zip
sudo systemctl start x-type-center
sudo systemctl status x-type-center --no-pager
/usr/local/bin/x-type-center version
```

如果使用自定义路径，替换为实际配置；保留原 `TYPE_REGISTRY_DSN` 和 `TYPE_REGISTRY_PUBLIC_URL`。标准包也可以将其中的 type-center 安装到旧二进制路径。版本输出统一为 type-center。

## 方式 B：切换为标准名称（可选）

以下假设旧 unit 和配置路径为仓库原始默认值，新标准二进制已解压，仓库在当前目录。

```bash
sudo systemctl stop x-type-center
sudo install -m 0755 type-center /usr/local/bin/type-center
getent passwd type-center >/dev/null || sudo useradd --system --no-create-home --shell /usr/sbin/nologin type-center
sudo mkdir -p /etc/type-center /var/lib/type-center
sudo install -m 0600 /etc/x-type-center/x-type-center.env /etc/type-center/type-center.env
sudo install -m 0644 type-registry-skill.zip /var/lib/type-center/type-registry-skill.zip
sudoedit /etc/type-center/type-center.env
```

在新配置中保留原 DSN 和公开 URL，明确将 `TYPE_REGISTRY_SKILL_PACKAGE_PATH` 改为 `/var/lib/type-center/type-registry-skill.zip`。确认新服务账户可读取实际 Skill ZIP 和其他自定义文件。新 unit 的 Conflicts 禁止与旧 unit 同时运行。

```bash
sudo install -m 0644 deploy/systemd/type-center.service /etc/systemd/system/type-center.service
sudo systemctl daemon-reload
sudo systemctl disable x-type-center
sudo systemctl enable --now type-center
sudo systemctl status type-center --no-pager
sudo journalctl -u type-center -n 100 --no-pager
```

保留旧 unit 和目录直至验收完成；不要使用删除数据库的命令。若需要恢复旧服务，先停止并禁用新 unit，恢复已备份且匹配的二进制及 Skill ZIP，再启用旧 unit。不要并行启动两个实例。

## Docker Compose

旧部署继续使用原 Compose 项目名和原数据库名。先通过 docker compose ls / docker volume ls 确认实际项目名和卷；重命名 checkout 目录可能改变 Compose 默认项目名，导致新建空卷。不要执行 down -v。

例如原项目名为 x-type-center：
```bash
TYPE_CENTER_DB_NAME=x_type_center docker compose -p x-type-center up -d --build
```

新部署显式指定新项目及数据库：
```bash
TYPE_CENTER_DB_NAME=type_center docker compose -p type-center up -d --build
```

Compose 和无显式 DSN 的服务仍保留旧数据库默认名以防误连空库。新 systemd 示例及 .env.example 显式使用 type_center。MySQL 初始化环境变量不会自动重命名已有数据库。

## 验收

检查 `/healthz`、`/api/v1/version`、`/api/v1/skill-version`（已配置匹配版本的 Skill ZIP 时，`packageReady` 应为 true），并核对各系列历史数据及类型申请记录。已有 Skill 先升级服务端，再执行 update 和 doctor；保持原系列和项目配置。原 User-Agent 仍被识别。

## GitHub 仓库重命名

GitHub 仓库已重命名为 `hctty27/type-center`。已有本地克隆更新 remote：

```bash
git remote set-url origin https://github.com/hctty27/type-center.git
git remote -v
```

GitHub 通常重定向旧仓库及 Git URL，但仍应更新部署脚本、书签、外部 CI 和 API 地址；不要重新创建旧同名仓库。域名和生产服务不因 GitHub 改名自动迁移。

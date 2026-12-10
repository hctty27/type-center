# 部署与运维

[返回首页](../README.md) · [已有部署升级](upgrade-v1.4.md)

## 部署选择

| 方式 | 用途 |
| --- | --- |
| Release 二进制 + systemd + 外部 MySQL 8 | 推荐生产部署 |
| Docker Compose | 本地开发或受控环境 |
| Go 源码 | 开发与调试 |

Web 资源与 SQL migration 内嵌在服务端二进制中。生产服务器不需要 Go、Node 或 Docker（单二进制方式）。Skill ZIP 为独立模板文件。

## 新安装（Linux systemd）

以下示例仅用于新部署；已有服务先读[兼容升级文档](upgrade-v1.4.md)。

### 1. 准备数据库

在 MySQL 8 创建数据库 `type_center`，创建专用数据库账号并授予该数据库所需权限（包括启动时的 DDL）。不要复用示例明文密码或开放 MySQL 公网访问。

```sql
CREATE DATABASE type_center CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
```

### 2. 下载与校验

从[最新 Release](https://github.com/hctty27/type-center/releases/latest) 下载适配架构的标准安装包、Skill ZIP 及两份对应 SHA256 文件，将它们放在同一目录。

```bash
uname -m
# x86_64 -> amd64；aarch64 -> arm64
sha256sum -c type-center-*-linux-*.tar.gz.sha256
sha256sum -c type-registry-skill.zip.sha256
tar -xzf type-center-*-linux-*.tar.gz
./type-center version
```

目录中只保留本次所选架构和版本的标准 tar 包，避免通配符同时匹配多份。校验失败则停止安装。

### 3. 安装并配置

以下命令假设当前目录含解压后的二进制、Skill ZIP 和仓库的 deploy/systemd 模板（也可以单独从仓库取得模板）。

```bash
sudo install -m 0755 type-center /usr/local/bin/type-center
getent passwd type-center >/dev/null || sudo useradd --system --no-create-home --shell /usr/sbin/nologin type-center
sudo mkdir -p /etc/type-center /var/lib/type-center
sudo install -m 0600 deploy/systemd/type-center.env.example /etc/type-center/type-center.env
sudoedit /etc/type-center/type-center.env
sudo install -m 0644 type-registry-skill.zip /var/lib/type-center/type-registry-skill.zip
sudo install -m 0644 deploy/systemd/type-center.service /etc/systemd/system/type-center.service
sudo systemctl daemon-reload
sudo systemctl enable --now type-center
sudo systemctl status type-center --no-pager
```

环境文件中的 DSN、地址和可信代理必须按实际环境调整。示例：

```dotenv
TYPE_REGISTRY_ADDR=:8080
TYPE_REGISTRY_DSN=type_center:REPLACE_ME@tcp(mysql.internal:3306)/type_center?charset=utf8mb4&parseTime=true&loc=UTC
TYPE_REGISTRY_SKILL_PACKAGE_PATH=/var/lib/type-center/type-registry-skill.zip
TYPE_REGISTRY_PUBLIC_URL=https://type-center.internal
TYPE_REGISTRY_TRUSTED_PROXIES=127.0.0.1/32
```

反向代理示例只适用于代理确实从本机连接的场景；直连不需要可信代理配置。密码包含特殊字符时须符合 MySQL DSN 和 systemd EnvironmentFile 语法。不要把实际生产密码提交到 Git。

### 4. 验收

```bash
/usr/local/bin/type-center version
curl -fsS http://127.0.0.1:8080/healthz
curl -fsS http://127.0.0.1:8080/api/v1/version
curl -fsS http://127.0.0.1:8080/api/v1/skill-version
curl -fsS http://127.0.0.1:8080/api/v1/series
sudo journalctl -u type-center -n 100 --no-pager
```

核对 product version、Skill packageVersion、packageReady、系列列表及已有记录。按实际监听端口访问；新库需先登记真实 Namespace 和历史占用，再开始分配。

## 配置参考

| 环境变量 | 默认值或说明 |
| --- | --- |
| TYPE_REGISTRY_ADDR | :8080 |
| TYPE_REGISTRY_DSN | 默认连接本机旧数据库 x_type_center（兼容）；新部署务必显式填写 |
| TYPE_REGISTRY_SKILL_PACKAGE_PATH | 空；本地 ZIP 模板绝对路径 |
| TYPE_REGISTRY_PUBLIC_URL | 空；下载包时使用请求协议和 Host |
| TYPE_REGISTRY_TRUSTED_PROXIES | 空；逗号分隔的可信 IP/CIDR |
| TYPE_REGISTRY_READ_TIMEOUT | 10s |
| TYPE_REGISTRY_WRITE_TIMEOUT | 15s |
| TYPE_REGISTRY_IDLE_TIMEOUT | 60s |
| TYPE_REGISTRY_SHUTDOWN_TIMEOUT | 10s |
| TYPE_REGISTRY_DB_MAX_OPEN_CONNS | 20 |
| TYPE_REGISTRY_DB_MAX_IDLE_CONNS | 10 |
| TYPE_REGISTRY_DB_CONN_MAX_LIFETIME | 30m |
| TYPE_REGISTRY_URL | Go CLI 服务地址，默认 http://127.0.0.1:8080 |
| TYPE_REGISTRY_SERIES | Go CLI 系列，默认 x |

生产反向代理或 HTTPS 终止场景应明确设置 PUBLIC_URL；否则下载的 Skill 可能指向错误的协议或内部地址。默认不信任 X-Forwarded-For；只有直接连接来源命中可信代理列表时，才从链右侧向左跳过可信代理并选择客户端地址。

## Skill ZIP 发布与下载

Web 按所选系列下载 `/api/v1/series/{series}/skill-package`，服务端会从模板 ZIP 生成绑定当前服务器和系列的 config.json。未配置模板、ZIP 无效、缺少文件或版本不匹配可能导致下载不可用。

```bash
make skill-package
```

本地生成 `dist/type-registry-skill.zip` 和 SHA256；生产使用同一 Release 的模板即可。服务端与 Skill 产品版本保持一致，先升级服务端及模板，再更新项目内 Skill。

## 源码与 Compose

新本地 Compose 环境：

```bash
TYPE_CENTER_DB_NAME=type_center docker compose -p type-center up -d --build
```

Compose 默认数据库仍是 x_type_center，以免旧部署误连新库；新部署显式指定 type_center。旧部署必须保留实际项目名、卷和数据库名，不要执行 down -v。开发默认账号仅供本地使用。

已有 MySQL 的本地开发：

```bash
export TYPE_REGISTRY_DSN='type_center:REPLACE_ME@tcp(127.0.0.1:3306)/type_center?charset=utf8mb4&parseTime=true&loc=UTC'
go run ./cmd/type-center server
```

```bash
make build
make build-linux
make cli
make skill-package
```

产物分别为 bin/type-center、dist/type-center-linux-amd64、bin/type-registry、dist/type-registry-skill.zip。构建标识可使用 VERSION 参数，不改变产品语义版本。

## 运维与排查

| 现象 | 检查 |
| --- | --- |
| 启动失败 | systemctl status、journalctl；检查 DSN、数据库权限及 migration 错误 |
| 历史数据为空 | 核实原数据库名、Compose 项目/卷、当前系列，不要重新分配 |
| 技能包不可下载 | ZIP 路径、读取权限、版本一致性、文件完整性 |
| 下载包地址不正确 | PUBLIC_URL、反向代理转发配置 |
| 请求结果未知 | 使用原 Skill 目录执行 recover；不重新申请 |
| 端口冲突 | 确认旧服务已停止，新旧 unit 不并行启动 |

服务端命令：`type-center server`（启动并自动迁移）、`type-center migrate`（显式迁移）、`type-center version`（版本和构建信息）。

升级前备份 MySQL、原配置、二进制及 Skill ZIP；涉及旧库 schema 迁移时先在副本验证。当前没有应用层鉴权，生产应限制网络访问并由外部网关控制权限。

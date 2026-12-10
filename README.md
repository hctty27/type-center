# Type Center · 全局类型中心

[![CI](https://github.com/hctty27/type-center/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/hctty27/type-center/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/hctty27/type-center?label=build)](https://github.com/hctty27/type-center/releases/latest)

**面向多系列、多项目和 AI 辅助开发的全局数值类型注册与治理中心。**

统一管理 `ActivityType`、`RankType`、`SceneType`、`ItemAddType`、`ItemRemoveType`、各类 ServerCode 等，避免多人或 AI 根据代码中的最大值直接 +1 而产生冲突。

> Registry 是类型值分配的唯一事实源。禁止根据代码最大值、历史空洞或撤回号码自行分配。

[快速启动](#快速启动) · [生产部署](docs/deployment.md) · [AI-接入](#ai-接入) · [HTTP API](docs/api.md) · [架构与数据模型](docs/architecture.md) · [v1.4.0 升级](docs/upgrade-v1.4.md)

## 核心能力

| 模块 | 能力 |
| --- | --- |
| 系列 | 独立 Namespace、项目候选、预留区间、类型值与分配游标；预置 X 系列和封神系列 |
| Namespace | 标准编码、名称、别名、范围限制、当前最大值及下一可用值 |
| 类型登记 | 查询、单个/批量申请、校验、撤回及历史保留 |
| 分配安全 | MySQL 事务、行锁、有效值/常量名唯一约束；支持 requestId 幂等申请 |
| Web | 系列切换、Namespace 管理、申请类型、下载对应系列 Skill |
| AI Skill | ensure 智能复用/申请、recover 异常恢复、批量校验、Java 常量审计、自更新 |
| 工程交付 | Go 单二进制、内嵌 Web 和迁移 SQL、AMD64/ARM64 Release、自动化测试 |

## 系统架构

```mermaid
flowchart LR
    Web["Web 管理后台"] --> API["Type Center · HTTP API"]
    AI["AI Agent / type-registry Skill"] --> API
    CLI["type-registry CLI"] --> API
    API --> Service["Go Registry Service"]
    Service --> DB[("MySQL 8")]
    DB --- X["X 系列"]
    DB --- FS["封神系列"]
    DB --- Other["其他系列"]
```

一套服务、一套数据库支持多个系列。系列是数值空间的隔离边界，Project 是系列内部的业务归属；跨项目共享同一协议数值空间时应使用同一系列。

系列隔离不等于权限隔离。当前 API 不提供应用层认证，生产环境须通过内网、VPN 或可信网关限制访问。

## 快速启动

### Docker Compose（新部署）

```bash
git clone https://github.com/hctty27/type-center.git
cd type-center
TYPE_CENTER_DB_NAME=type_center docker compose -p type-center up -d --build
curl -fsS http://127.0.0.1:8080/healthz
```

浏览器访问 http://127.0.0.1:8080 。

默认 Compose 凭据仅适合本地开发；直接启动未配置 Skill ZIP，因此 Web 技能包下载默认不可用。生产安装及 Skill ZIP 配置见[部署指南](docs/deployment.md)。

### 已有部署

原 `x-type-center` 服务、数据库、环境变量和 Skill 均可继续使用。不要直接改数据库名、Compose 项目名或删除旧数据卷；先阅读 [v1.4.0 兼容升级](docs/upgrade-v1.4.md)。

## 生产部署

从 [GitHub Releases](https://github.com/hctty27/type-center/releases/latest) 下载同一版本的：

- `type-center-*-linux-amd64.tar.gz` 或 `type-center-*-linux-arm64.tar.gz`
- `type-registry-skill.zip`
- 对应的 `.sha256` 校验文件

现有旧名部署可选用同一 Release 的 `x-type-center-*` 兼容包。服务端二进制与 Skill ZIP 分开发布，升级时应同步替换。

标准路径、MySQL 配置、systemd 安装、健康检查及故障排查见[部署指南](docs/deployment.md)。

## AI 接入

1. 在 Web 中切换到目标系列，下载 AI 技能包。
2. 解压整个 `type-registry` 目录，放入 AI 客户端支持的 Skill 目录。
3. 检查 `config.json` 的服务器、系列及可选项目；执行 `doctor`。
4. 按 Skill 的规则申请或复用已登记值，修改代码后校验。

Skill 自带 Python 3.9+ 标准库客户端，无需 MCP、Go CLI 或 Token。从已安装的 `type-registry` 目录执行：

```bash
python3 scripts/type_registry.py doctor
python3 scripts/type_registry.py ensure --namespace RankType \
  --symbol CHAOS_REALM_RANK --description '混沌灵域排行榜'
```

`ensure` 仅在严格匹配时复用，返回 ALLOCATED 或 REUSED 才能使用结果；遇到 CONFLICT/BLOCKED 停止并确认。出现 UNKNOWN 或请求结果不明时执行 `recover`，禁止更换 requestId 或重复申请。

修改代码后，使用实际返回的值执行 `validate`。批量申请前先 resolve/search/status，申请后用 `validate-batch` 校验；Java audit 只检查支持的简单显式 int/long 常量，不是完整 Java 解析器。

升级顺序：先更新服务端和服务端 Skill ZIP，再在项目内执行：

```bash
python3 scripts/type_registry.py update
python3 scripts/type_registry.py doctor
```

详细规则：[SKILL.md](skills/type-registry/SKILL.md) · [命令参考](skills/type-registry/references/commands.md) · [安全与恢复](skills/type-registry/references/safety.md)

## CLI 与 API

Go CLI 适合人工操作；推荐 AI 使用内置 Python Skill 获得完整的幂等恢复流程。

```bash
make cli
export TYPE_REGISTRY_URL=http://127.0.0.1:8080
export TYPE_REGISTRY_SERIES=x
bin/type-registry namespaces
bin/type-registry status RankType
bin/type-registry search --namespace RankType '混沌灵域'
```

业务 API 使用 `/api/v1/series/{series}/...`；旧的无系列接口固定访问 X 系列，不随 Web 当前选择变化。完整请求、幂等规则和 CLI 命令见 [API 与 CLI 参考](docs/api.md)。

## 数据与一致性

当前正式 schema 包含 5 张业务表：`series`、`type_namespaces`、`type_entries`、`projects`、`allocation_requests`。

同一 Namespace 的申请通过事务和行锁串行化，有效 value/symbol 由唯一索引兜底。带 requestId 的请求在同一事务记录请求指纹与 allocationId；原请求仍有效时，使用相同 ID 和相同参数重放返回原分配，不会产生新分配。

撤回会保留历史并释放有效值和常量名占用；DEPRECATED 仍占用。数据只能由 Registry 再分配，不能由代码或人工直接认领历史空洞。

详见[架构与数据模型](docs/architecture.md)。

## 开发与测试

```bash
go mod download
make test
node --check web/app.js
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests/skill -v
make build
make skill-package
```

MySQL 集成测试需要配置测试 DSN；CI 使用独立 MySQL 实例及历史 schema fixture，执行真实迁移、系列隔离、幂等申请测试。完整流程见 [ci.yml](.github/workflows/ci.yml)，包括 Docker、双架构打包和新旧产物兼容校验。

```text
cmd/type-center/        服务端
cmd/type-registry/      Go CLI
internal/               配置、HTTP API、业务服务、存储与迁移
web/                    内嵌 Web 页面
skills/type-registry/   AI Skill 与 Python 客户端
deploy/systemd/        标准部署模板
tests/skill/            Skill 单元测试
docs/                   部署、API、数据模型及升级文档
```

## 文档索引

| 文档 | 说明 |
| --- | --- |
| [部署指南](docs/deployment.md) | 新安装、配置、运行、检查与排障 |
| [HTTP API 与 CLI](docs/api.md) | 系列路由、申请、校验、撤回、请求幂等 |
| [架构与数据模型](docs/architecture.md) | 五张表、一致性保证、历史迁移及边界 |
| [v1.4.0 兼容升级](docs/upgrade-v1.4.md) | 旧名称原地升级、标准名称迁移、Compose 数据卷保护 |
| [AI Skill](skills/type-registry/SKILL.md) | AI 使用的强制规则和命令入口 |

产品版本以服务端 `type-center version`、`/api/v1/version` 和 Skill `manifest.json` 为准；Release 标签是构建标识。最低兼容 Skill 版本当前为 1.1.0。旧客户端仍可访问，但不会自动获得新版的幂等恢复能力。

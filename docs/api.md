# HTTP API 与 CLI 参考

[返回首页](../README.md) · [架构与数据模型](architecture.md)

## 路由约定

全局管理路由使用 /api/v1；系列业务路由统一使用 /api/v1/series/{series}。例如 `/api/v1/series/fengshen/namespaces`。

下表中的 `{scope}` 代表 `/api/v1/series/{series}`；旧接口把 scope 替换为 /api/v1，固定访问 x。响应带 X-Type-Registry-Series 时可用于核实实际系列。停用系列拒绝业务操作；默认 X 系列不允许停用。

API 没有应用层 Token。必须通过受控网络或网关访问；不要将系列当成权限边界。

### 全局接口

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | /healthz | 健康检查 |
| GET | /api/v1/version | 产品及构建版本、Skill 包状态 |
| GET | /api/v1/skill-version | Skill 最新/最低版本、幂等能力 |
| GET | /api/v1/series | 系列列表 |
| POST | /api/v1/series | 创建系列（code/name/description） |
| PUT | /api/v1/series/{series} | 更新系列（name/description/status） |

### 系列接口

| 方法 | 路径（相对 scope） | 用途 |
| --- | --- | --- |
| GET | /namespaces | Namespace 列表 |
| POST | /namespaces | 新增 Namespace |
| GET | /namespaces/resolve?q=关键词 | 标准名称或别名解析 |
| GET | /namespaces/{code} | Namespace 详情 |
| PUT | /namespaces/{code} | 更新 Namespace |
| GET | /namespaces/{code}/aliases | 别名列表 |
| POST | /namespaces/{code}/aliases | 新增别名 |
| DELETE | /namespaces/{code}/aliases/{id} | 删除别名 |
| GET | /projects | 项目候选 |
| GET | /types/search | 类型搜索 |
| POST | /types/allocate | 单个申请 |
| POST | /types/allocate-batch | 批量申请 |
| POST | /types/{id}/revoke | 单条撤回 |
| POST | /allocations/{allocationId}/revoke | 整批撤回 |
| POST | /types/validate | 类型校验 |
| GET / HEAD | /skill-package | 下载或检查系列 Skill 包 |

## 查询与申请

示例使用 X 系列，执行前确认系列和 Namespace 正确。

```bash
BASE=http://127.0.0.1:8080/api/v1/series/x
curl -fsS "$BASE/namespaces"
curl -fsS "$BASE/namespaces/RankType"
curl -fsSG "$BASE/types/search" \
  --data-urlencode 'namespace=RankType' \
  --data-urlencode 'q=混沌灵域' \
  --data-urlencode 'project=XH2' \
  --data-urlencode 'page=1' \
  --data-urlencode 'pageSize=10'
```

下方是实际写操作示例，仅在确认需要登记后执行；requestId 使用为本次业务申请生成并持久保存的唯一 ID。示例 ID 不可用于不同申请。重试必须保持原 ID、系列和参数。

```bash
curl -fsS -X POST "$BASE/types/allocate" \
  -H 'Content-Type: application/json' \
  -d '{
    "namespace": "RankType",
    "requestId": "rank-xh2-3124-example-001",
    "project": "XH2",
    "symbol": "CHAOS_REALM_RANK",
    "description": "混沌灵域排行榜",
    "requirement": "XH2-3124",
    "requester": "cheng"
  }'
```

namespace 必需，其他业务元数据可选；新项目会在申请事务中自动登记到项目候选表。批量申请 count 为 1–100，多条时不传 symbol。

## 幂等与校验

- 新客户端可从 /api/v1/skill-version 检查 allocationRequestId 是否为 true。
- requestId 在同一系列内唯一；相同 ID、相同参数且原分配有效时返回原结果，参数不同或原分配不再有效时拒绝。
- 客户端若未提供 requestId，仍兼容旧行为，但没有该请求的重放保证。Go CLI 当前不提供 requestId 参数；推荐使用 Skill 的 allocate/ensure/recover。
- 网络超时不代表申请失败。不要更换 ID 重试；先恢复原申请并核对 Registry。
- 使用实际返回的 value 执行 validate；检查 valid 字段，不能只看 HTTP 200。

撤回单条使用 entry ID，撤回整批使用 allocationId。撤回后保留 REVOKED 历史并释放唯一占用；重复撤回不应产生新记录。已经被代码使用的类型不能随意撤回。

## Go CLI

```bash
make cli
export TYPE_REGISTRY_URL=http://127.0.0.1:8080
export TYPE_REGISTRY_SERIES=x
bin/type-registry namespaces
bin/type-registry resolve '排行榜类型'
bin/type-registry status RankType
bin/type-registry search --namespace RankType '混沌灵域'
```

| 命令 | 参数 |
| --- | --- |
| allocate | --namespace N，--project P，--symbol S，--description TEXT，--requirement REF，--requester USER |
| validate | --namespace N，--value V，--symbol S，--project P |
| revoke | --id ID 或 --allocation ALLOCATION_ID；--reason TEXT，--requester USER |

CLI 写操作必须人工确认，且当前仅输出服务端响应；validate 要检查 JSON 的 valid，不保证用退出码区分无效登记。批量申请、安全恢复、项目绑定及 Java 审计使用 [AI Skill 客户端](../skills/type-registry/references/commands.md)。

## Skill 版本与请求

当前最低兼容版本 1.1.0。服务端识别旧、新 User-Agent 及 Skill 版本头；低于最低版本的查询可能附带更新提示，受限写入返回 HTTP 426。已有旧版客户端不自动获得 requestId 保证。

Skill 配置的服务器和 series 固定业务范围；下载、更新和申请应使用同一绑定，不要猜测切换。详见[安全与异常处理](../skills/type-registry/references/safety.md)。

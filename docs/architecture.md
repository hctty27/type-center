# 架构与数据模型

[返回首页](../README.md) · [HTTP API](api.md) · [部署指南](deployment.md)

## 系列与项目

系统预置 x（X 系列）和 fengshen（封神系列）。封神系列初始没有 Namespace，应先登记真实定义及历史占用，再分配。

每个系列具有独立 Namespace、别名、预留区间、分配游标、类型记录和项目候选。Project 是可选业务归属，不创建独立数值空间；共享协议的项目应选择同一系列。

## 当前 schema

正式 schema 见 [001_init.sql](../internal/store/migrations/001_init.sql)，共 5 张表。

```mermaid
erDiagram
    series ||--o{ type_namespaces : contains
    series ||--o{ projects : contains
    series ||--o{ allocation_requests : scopes
    type_namespaces ||--o{ type_entries : registers
    series {
        BIGINT id PK
        VARCHAR code UK
        VARCHAR status
    }
    type_namespaces {
        BIGINT id PK
        BIGINT series_id FK
        VARCHAR code
        JSON aliases
        JSON reserved_ranges
        BIGINT next_value
    }
    type_entries {
        BIGINT id PK
        BIGINT namespace_id FK
        BIGINT value
        VARCHAR symbol
        VARCHAR project
        VARCHAR allocation_id
        VARCHAR status
    }
    projects {
        BIGINT id PK
        BIGINT series_id FK
        VARCHAR name
    }
    allocation_requests {
        BIGINT series_id PK,FK
        VARCHAR request_id PK
        CHAR fingerprint
        VARCHAR allocation_id
    }
```

| 表 | 职责 | 关键约束 |
| --- | --- | --- |
| series | 系列及状态 | code 唯一 |
| type_namespaces | 分配空间、别名、预留区间、范围及游标 | (series_id, code) 唯一 |
| type_entries | 类型值、常量、项目、批次、申请及撤回历史 | (namespace_id, active_value)、(namespace_id, active_symbol) 唯一 |
| projects | 系列内项目候选 | (series_id, name) 唯一 |
| allocation_requests | 幂等键、请求指纹及原批次 | (series_id, request_id) 联合主键 |

allocation_requests 通过 allocation_id 与 type_entries 逻辑关联，并非物理外键。项目名称仍直接保存在 type_entries.project；projects 用于候选列表，不强制 entry 绑定 project 外键。

## 分配一致性

同一 Namespace 的申请在 MySQL 事务中获取行锁。不同 Namespace 可独立分配；最终通过数据库有效值及有效常量名唯一索引兜底。

带 requestId 的申请先在同一事务锁定系列内幂等记录，比较归一化请求的 SHA-256 指纹，再分配并写入 allocationId。事务失败不应留下已提交的半批数据；原批次仍有效时，相同请求返回原分配。不同 payload、已撤回或不完整的原分配拒绝重放。

旧客户端、Web 和 Go CLI 若未发送 requestId，不具备新 Skill 的请求恢复保证。ensure 是保守文本匹配，不是语义去重；并发下有效 symbol 约束仍是最后防线。

## 撤回与历史

- ACTIVE 为有效登记；REVOKED 为撤回历史；DEPRECATED 仍占用值与常量名。
- active_value/active_symbol 是生成列，REVOKED 时为 NULL，释放对应唯一键。
- allocation_id 表示一次分配批次，request_ip 保存申请来源；撤回保存 revoked_by、revoke_ip、revoke_reason、revoked_at。
- 撤回后游标可回退，后续由 Registry 重新分配。禁止手工认领空洞或删除已使用类型。

## 历史库迁移

服务端启动及 migrate 命令执行幂等迁移。历史版本已支持将 namespace_aliases 和 reserved_ranges 合并进 type_namespaces JSON，迁移 allocation_id 与撤回信息、从旧 audit_logs 回填 IP、补齐项目候选、重建有效值唯一索引并重新计算游标。旧辅助表在迁移校验完成后清理。

v1.2.0 引入多系列，现有记录归入 X 系列，保持已有 ID、数值及历史；v1.3.0 新增 allocation_requests；v1.4.0 统一工程名称，不引入新 schema 变更。

旧库升级前必须备份并在副本验证。迁移不保证所有 DDL 在一个可整体回滚的事务中；如果失败，检查错误和数据，必要时从备份恢复。不要把回滚旧二进制当作数据库回滚。

## 安全边界

- 当前没有应用层鉴权；系列是业务隔离而非安全权限隔离。
- 仅信任明确配置的直接反向代理提供的客户端 IP。
- Skill 的 pending 记录需要保留直到确认原请求，不应手工删除绕过恢复。
- Java audit 只处理有限的显式十进制常量，不保证发现所有 Java 声明。
- 服务端与 Skill 版本同步，旧客户端仍受最低兼容版本约束。

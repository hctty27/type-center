---
name: type-registry
description: 跨项目全局类型查询、申请、校验及审计。修改 ActivityType、RankType、SceneType、ItemAddType、ItemRemoveType、GameServerCode、ClientResCode 等全局类型时必须使用。
---

# Type Registry

## 强制规则

- 所有操作仅限本 Skill 的 config.json 绑定的服务器与 series；不得根据业务名称猜测或切换系列。旧配置未写 series 时默认为 x。
- 不得根据代码最大值、历史空洞或撤回号码自行分配。只能使用已确认的 Registry 登记或本次申请返回的值。
- 单个业务常量优先 ensure：自动精确解析 Namespace、搜索常量名及描述，只有严格匹配才复用；存在候选冲突时停止，请用户确认。语义等价不能仅凭文本判断。
- 批量申请前先 resolve、search 和 status，确认不存在等价业务；count 1–100，批量不传 symbol。保存 allocationId。
- UNKNOWN 或网络异常：禁止新申请，先运行 recover，使用原 requestId 恢复。不得删除 pending 文件或换 ID 绕过。
- 修改代码后必须 validate；批量无 symbol 的登记用 validate-batch。非零退出码或 valid=false 均不通过。
- 仅在用户明确要求或能够确定是本轮错误申请时撤回；REUSED 记录不得当作本轮申请撤回。
- 版本过旧时先 update，再重新读取 SKILL.md；服务端不支持 requestId 时停止新申请并要求升级。
- 无需 Token，不发送 Authorization Header。服务不可用或解析失败时停止，不猜测。

## 使用

先定位当前 SKILL.md 所在目录，再执行该目录的 scripts/type_registry.py。Python 3.9+，无第三方依赖。

```bash
python3 <skill-dir>/scripts/type_registry.py doctor
python3 <skill-dir>/scripts/type_registry.py ensure --namespace RankType --symbol CHAOS_REALM_RANK --description "混沌灵域排行榜"
python3 <skill-dir>/scripts/type_registry.py validate --namespace RankType --value 447 --symbol CHAOS_REALM_RANK
```

ensure 返回 ALLOCATED（本次申请）、REUSED（复用已有登记）或 CONFLICT/BLOCKED；UNKNOWN 时 recover，不得盲目重试。若用户意图与已有候选不同，需要人工确认后才考虑使用 allocate。所有操作以实际响应为准。

批量、撤回、项目绑定、Java 审计及升级细节按需阅读 [命令参考](references/commands.md) 和 [安全与异常处理](references/safety.md)。

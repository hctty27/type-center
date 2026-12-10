
# Commands

All commands use the installed config.json server and series. Project and requester default to local configuration; explicit flags override defaults.

```bash
python3 scripts/type_registry.py doctor
python3 scripts/type_registry.py version
python3 scripts/type_registry.py update
python3 scripts/type_registry.py namespaces
python3 scripts/type_registry.py resolve "排行榜类型"
python3 scripts/type_registry.py status RankType
python3 scripts/type_registry.py search --namespace RankType "混沌灵域"
python3 scripts/type_registry.py search --namespace RankType CHAOS_REALM_RANK
python3 scripts/type_registry.py ensure --namespace RankType --symbol CHAOS_REALM_RANK --description "混沌灵域排行榜"
python3 scripts/type_registry.py allocate --namespace ActivityType --count 5 --project XH2
python3 scripts/type_registry.py recover
python3 scripts/type_registry.py validate --namespace RankType --value 447 --symbol CHAOS_REALM_RANK
python3 scripts/type_registry.py validate-batch --namespace ActivityType --values 501,502,503
python3 scripts/type_registry.py audit --namespace RankType --file RankType.java
python3 scripts/type_registry.py revoke --allocation alloc_xxx --reason "取消错误申请"
python3 scripts/type_registry.py revoke --id 123
```

allocate accepts optional --request-id (same ID and same payload only), --project, --symbol, --description, --requirement, --requester. For count > 1 omit --symbol. Old commands and response fields are retained; validate now exits 2 when invalid.

audit handles simple explicit static final int/long decimal literals only. Expressions, hexadecimal values and other unsupported forms require manual review; no automatic import, allocation, or source modification. It is not a full Java parser and cannot guarantee complete coverage.


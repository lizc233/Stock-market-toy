# A1–A3验证补充与A4–A5交付记录

## 已完成

本轮仅交付NDX数据基础、归档和展示，没有新增三维评分、回测、政策资金模块或基础设施。原有研究功能和API保留；未修改本机`.env`，未提交或推送Git。

### 官方日历

实际读取Nasdaq官方假日页面，核对2026/2027全年常规交易日、休市和提前收盘：每年251个交易日，差异零。详见[nasdaq-calendar-comparison.md](nasdaq-calendar-comparison.md)。证据抓取时间为执行环境记录的`2026-12-23T06:00:20.912908+00:00`，不是行情日期或读者当前日期。

`scripts/verify_nasdaq_calendar.py`生成报告及`calendar_verification.json`证据；`trading_calendar.py`仅在日历库版本匹配证据时声明对应年份已核验。NYSE别名继续明示，不能据此宣称所有历史年份均获官方确认。

### A4数据库

先创建并验证独立库`stock_market_toy_test_a4_718195872c`，测试库保留。随后应用已验证的增量迁移到现有业务库。迁移前后原4张业务表结构及检查时行数一致。

新增`research_schema_migrations`、`research_instruments`、`research_data_batches`、`research_daily_bars`。迁移版本`001_history_quality.sql`，已应用；脚本校验和：

```text
1a9fa713ffc63d6d179d99e81ab7b93d0ae913369881c5268438136a31128e82
```

`migrations.py`与显式迁移脚本负责锁、版本校验及失败步骤记录，普通质量请求不执行DDL。MySQL DDL隐式提交，失败不能声称整段自动回滚。

`history_repository.py`与`history.py`保存不可覆盖的采集批次、日线、当时的标的元数据、原始候选来源CSV、来源尝试、完整审计和参数。读取时验证payload哈希。全部来源失败也可归档失败事实，但不写假价格。持久化失败不冒充已保存；缓存只复用满足日期、配置、质量/日历版本和TTL条件的批次。

### A5接口与页面

新增接口：

| 接口 | 用途 |
| --- | --- |
| `GET /api/research/capabilities` | 开关、日历、存储就绪及Yahoo核验状态 |
| `GET /api/research/market/history` | 指定日期区间的NDX/IXIC日线及审计 |
| `GET /api/research/market/data-quality` | 同一历史结果的质量与来源摘要 |
| `GET /api/research/market/history/batches/{batch_id}` | 固定归档，不触发抓取 |

前端新增`DataQuality.tsx`、请求工具和类型，在研究页展示实际/期待日期、采集/计算时间、来源、降级、缺口、重复冲突、连续历史和MA120就绪状态。参数、失败来源、版本及成交量口径可展开；归档明确提示不是当前最新行情。质量面板初始仅查询能力，行情审计由点击触发，不调用AI。

模块职责、调用关系、门禁位置、缓存与切源、逐文件修改原因见[development-guide.md](development-guide.md)。

## 已测试

- 后端最终执行`pytest tests -k test_research`：124项通过，1244项未选，包含独立MySQL集成测试。覆盖质量边界、来源降级、API参数/失败响应、迁移幂等/冲突/部分失败、事务回滚、版本不覆盖、哈希损坏拒绝、跨实例缓存和旧业务兼容。
- 前端`npm run typecheck`通过；使用`.next-quality-build`独立目录的生产构建通过。
- 真实新浪NDX独立库读写：501根日线，质量通过、覆盖501/501；读回数据与审计指纹一致，保留1份原始来源快照。测试批次`dea46ddbfcc1405cb49ebd77e23e3eb1`。
- 真实业务API批次`5e8a67604f604426a6eae798b7c7b4e1`：501/501，通过；重复请求命中同批次，归档接口返回501根。此为本轮采集快照，不保证日后仍为最新批次；日期以批次字段为准。
- Chrome实测查询、展开来源、固定批次查看；390px宽移动布局文档宽度也是390px，无横向溢出；本轮操作无新增控制台错误。截图位于本机`output/playwright/quality-desktop.png`和`quality-mobile.png`。

后端复核（项目根目录，测试库必须独立）：

```powershell
Push-Location services/api
$env:RESEARCH_TEST_DATABASE = 'stock_market_toy_test_a4_718195872c'
.\.venv\Scripts\python.exe -m pytest tests -k test_research -q -p no:cacheprovider
Remove-Item Env:RESEARCH_TEST_DATABASE
Pop-Location
```

## 未测试与暂时无法验证

- Yahoo仍为`not_verified`，本轮未重试，不能标为真实成功；模拟来源测试仅证明程序行为。
- 2020–2025未获得Nasdaq官方历史日历的独立逐日核验；2026/2027一致不能外推为历史全部一致。
- 未在真实盘中逐个观察所有临界收市/DST事件，相关处理由离线边界测试验证。
- 浏览器未逐个注入断网、备用源失效或数据库故障；相应后端响应已有测试，不能宣称全部UI故障状态均实测。
- 未验证可交易ETF总回报、策略胜率或预测能力；指数成交量不等于成分总成交量，更不代表资金净流入。缺口不填补，MA120只使用满足真实连续交易日预热的数据。

## 如何使用与后续维护

当前本机后端已通过临时进程开关启用质量和持久化；配置文件默认值不变。今后停止旧服务后，执行：

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1 -ResearchV2 -HistoryPersistence
```

新环境不要直接照搬业务库DDL：先创建独立测试库，验证当前迁移版本，再显式执行迁移脚本；本机现有库无需重复建表。固定批次允许日后复核，不能将旧归档当实时行情。测试库未删除；本轮未引入自动清理历史批次，长期使用需关注MySQL占用。

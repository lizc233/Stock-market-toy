# 开发知识文档：NDX数据链路（随实现维护）

本文用于接手开发和排障，记录实际实现，不把规划中的评分/回测写成已有功能。源码改动后应同步更新“修改记录”和验证边界。

## 模块职责

- `instruments.py`：NDX/IXIC身份、供应商符号、纽约时区、价格指数与成交量口径。禁止用QQQ替代NDX。
- `config.py`：校验功能开关、来源顺序、缓存/冷却、日历缓冲和质量阈值；生成配置指纹。只读取环境，不写`.env`。
- `providers.py`：薄适配器调用现有AKShare/yfinance下载；保留原始行与来源参数。不补价，不计算评分。
- `trading_calendar.py`：交易日轴、常规收市、提前收市、DST、发布缓冲；元数据说明库的NYSE别名及官方核验范围。
- `calendar_verification.json`：官方日历核验快照与来源哈希。当前只核验2026/2027，历史未核验年份不能冒充已确认。
- `data_quality.py`：纯计算质量门禁，检测缺口/重复冲突/OHLC/盘中/异常值，保留缺失轴及连续预热长度。
- `history.py`：来源编排、质量审计、整段换源、内存/数据库缓存和归档调用。`get_complete_history`拒绝质量未通过的历史。
- `history_repository.py`：在已有MySQL连接上事务保存批次、日线、原始CSV、来源尝试、审计报告和参数；按批次读回并核验payload哈希。
- `migrations.py`：显式编号SQL迁移，记录校验和/状态/已完成步骤，使用数据库锁；从不在普通行情请求中偷偷执行DDL。
- `radar.py`：在开关开启时为NDX/IXIC调用新历史服务，兼容旧雷达字段；原有其他市场、板块和生命周期仍走原路径。
- `routes.py`：旧自选/资讯API保持兼容。
- `history_routes.py`：能力、历史、质量和固定批次接口，由`web/server.py`挂载；参数错误422、模块/来源/存储不可用503。
- `apps/web/lib/research/types.ts`与`api.ts`：质量接口类型与结构化错误解析。
- `apps/web/components/research/DataQuality.tsx`：能力检查、人工查询、质量展开和归档查看；`ResearchDashboard.tsx`接入面板及雷达来源详情。

## 调用关系与NDX请求流程

```text
前端研究页/质量面板
  → FastAPI研究路由（参数、开关校验）
  → get_history_service(config)
      → 若启用持久化，只读检查已应用迁移；不执行DDL
  → HistoryService.get_history(^NDX, start, end)
      → instruments：解析为US_INDEX:NDX
      → trading_calendar：期待完整交易日、收盘缓冲
      → 内存缓存命中（仍核对期待末日）→ 返回原批次
      → MySQL同区间、新鲜、同配置/质量/日历版本的合格归档 → 返回原批次
      → 未命中：providers按sina,yahoo顺序读取
          → 新浪 .NDX（AKShare现有解码/HTTP）或Yahoo ^NDX
          → data_quality.audit_history（质量门禁就在这里）
          → 主源不合格或失败则整段试备用源，不逐行拼接
      → 选择来源；若明确请求跨源核验，则比较同口径完整日收盘
      → MySQL事务归档：批次 + 日线 + 审计/来源/原始证据
      → 失败不能标“已保存”；默认历史API拒绝未能按要求归档的结果
      → 返回日期、来源、质量、参数、批次ID、缓存与交叉验证状态
  → 前端显示来源/日期/质量，展开后显示缺口、阈值、降级与版本
```

质量面板加载时只请求`GET /api/research/capabilities`。点击查询后，前端按纽约日期选择近两年，调用`GET /api/research/market/data-quality?symbol=%5ENDX&start=YYYY-MM-DD&end=YYYY-MM-DD`，经过上图质量门禁与归档后显示结果，不调用AI。

`GET /api/research/market/history`使用相同日期参数，附带日线，支持`complete_only`及仅`price_index`的`price_basis`。质量接口复用同一历史缓存。`GET /api/research/market/history/batches/{batch_id}`只读取固定MySQL批次，不访问供应商，不把归档时间改成当前时间。全部来源失败的批次显示失败事实，不产生伪日线。

页面区分期待日期、实际末日、采集时间和计算时间，显示有效/预期交易日、缺口、冲突、未完成日线、连续预热及MA120就绪状态。来源尝试、参数、版本指纹、日历验证范围及成交量口径可展开查看。`pass`仅代表通过当前质量规则，不代表跨源价格确认或预测能力。

## 缓存、降级和源切换

- 内存缓存键含证券、区间、价格基准、质量版本、配置摘要及是否请求跨源核验。缓存保存副本，调用方不能修改缓存对象。
- 正常TTL1800秒，质量降级TTL60秒。期待完整交易日变了，即使TTL未到也不复用旧日截止结果。
- MySQL重启后缓存只复用同区间、同期待末日、同配置/质量/日历元数据，且源采集时间未过TTL的`pass`批次。旧批次仍可按ID查看，但不当新行情。
- 单个源失败进入60秒冷却；错误和来源尝试原样结构化记录。Yahoo真实核验仍为未验证，单元测试成功不能更新为生产成功。
- 整段换源优先当前且质量合格的来源。双源价格分歧仅标为待复核并降级，不平均成新价格。
- 当前新浪仍沿用AKShare HTTP超时，Yahoo超时单独配置；不要为统一超时修改全局第三方HTTP状态。

## 持久化与版本设计

使用现有MySQL，不引入Redis、MQ或新守护进程。

- `research_schema_migrations`：编号、脚本校验和、状态、已完成DDL步骤、错误类型。
- `research_instruments`：当前注册元信息；每个行情批次同时保存当时完整标的元信息，避免后来更新覆盖历史证据。
- `research_data_batches`：不可变批次UUID、数据集ID、数据修订指纹、源、请求区间、数据日期、配置、完整JSON payload与payload哈希。
- `research_daily_bars`：按批次+交易日保存归一化日线与行级质量，便于查询。来源/价格基准/修订由父批次唯一确定。

相同内容再次获取也可有不同采集批次，原批次不覆盖；版本内容与采集时间是不同概念。批次payload保留每个成功取得原始数据的候选来源CSV、质量报告与所有失败尝试，归一化后被隔离的重复冲突仍能在raw CSV检查。

持久化不是把历史首次可得时间回填为旧交易日。`fetched_at/first_seen_at`为本次真实取得时间；`published_at`未知保持null；历史可得性只能标“收盘加缓冲”的假设。

MySQL DDL会隐式提交。失败脚本记录已完成步骤，保留表和错误，不能承诺整个迁移自动回滚。已应用脚本不得修改后重跑；修复需要新版本脚本或经核对的同脚本故障恢复。

## 真实验证与限制

- 独立测试库：`stock_market_toy_test_a4_718195872c`，测试数据明确为fixture，不作真实行情展示。测试库保留用于复核，本轮不删除。
- 官方Nasdaq页面实际提供2026/2027：各251个常规交易日、逐日与库一致；2020–2025未完成官方独立核对。证据见`calendar_verification.json`和`docs/nasdaq-calendar-comparison.md`。
- Yahoo保持`not_verified`，没有在本轮重试或伪造成功；历史质量规则通过不等于跨源价格确认。
- 长周期预热按缺口后的连续有效交易日；空缺不前填/后填，指数成交量不解释为成分股总量或资金净流入。

## 修改记录（本轮）

1. 新增官方核验脚本和证据JSON，修改日历metadata：解决先前“官网超时、别名未独立确认”的记录缺口，限定已核验年份。
2. 新增迁移器、SQL和历史仓储：让源数据、质量与版本可跨进程读回；复用原MySQL连接，不改原4张业务表。
3. 修改history/config：区分内容版本与采集批次，保存候选来源raw CSV；按需启用持久化，写入失败不返回伪成功。
4. 新增MySQL集成测试：迁移幂等、校验和冲突、DDL部分失败记录、两版历史独立、事务回滚与原表兼容。
5. 新增`history_routes.py`及API测试并在`web/server.py`挂载，提供独立质量/归档入口，保留原API兼容。
6. 新增前端类型、请求工具、质量面板，修改研究页：使来源、降级与批次可直接检查。
7. 修改`start.ps1`增加进程开关，`.env.example`补充持久化配置；本机`.env`不变。`next.config.ts`支持独立构建目录，`.gitignore`排除该构建产物，避免验证构建干扰开发服务。
8. 补充README、官方日历报告及`stage-a4-a5-delivery.md`。未新增三维评分、回测或政策资金模块。

## 启动与排障

已有迁移时，在项目根目录执行`powershell -ExecutionPolicy Bypass -File .\start.ps1 -ResearchV2 -HistoryPersistence`。先停止本项目旧服务再启动，避免端口冲突。参数仅修改进程环境；普通启动仍默认关闭新功能。

新环境需显式运行`services/api/scripts/migrate_research_history.py`，传入相同的`--database`和`--confirm-database`，以及独立库验证版本的`--expected-checksum`。脚本读取现有连接配置，不创建数据库。集成测试用`RESEARCH_TEST_DATABASE`指定以`stock_market_toy_test_`开头的独立库，禁止指向业务库。

能力接口显示`migration_required`时核对迁移记录，不在请求路径补DDL。来源不可用时展开attempts检查冷却、日期与日历范围。归档payload哈希不符会拒绝返回，不能忽略校验。原始CSV在库中保留，日常页面不直接输出全部源响应。

## 验证记录维护

后端按`pytest tests -k test_research`最终复核124项通过（1244项未选），含独立MySQL集成测试；前端typecheck和独立目录构建通过。浏览器验证查询、归档及390px布局；尚未逐个进行浏览器故障注入。故意篡改payload的测试批次使用独立配置指纹，避免被下一轮测试误选为正常缓存，生产仍拒绝损坏归档。

后续修改按“文件 → 原因 → 验证结果 → 未验证边界”追加记录。接口或缓存改变时同步调用图；日历证据只能在真实抓取与逐日比较后更新，不能用fixture测试替代来源验证。完整本轮结果见交付记录。

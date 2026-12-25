# 开发知识文档：NDX数据链路（随实现维护）

本文用于接手开发和排障，记录实际实现，不把规划中的评分/回测写成已有功能。源码改动后应同步更新“修改记录”和验证边界。

## 最终冻结交接

本阶段现已冻结；最终入口为[ndx-research-phase-closure.md](ndx-research-phase-closure.md)。本次仅文档整理与离线核验，业务基线仍485f6c9；报告ID及五个结果文件复跑逐字节一致，136项原文件/受保护配置和数据库批次指纹无变化。旧文档中的后续建议是方向记录，不代表继续开发授权；证据缺口及十二项未完成事项按最终登记保留。

## 历史扩展审计与独立金融验证

本轮先写[审计及方法方案](ndx-extension-audit-and-validation-plan.md)，再新增独立`effectiveness.py`及两个scripts（审计/验证），没有改原study、评分、数据库或页面。验证器只读经内容哈希和归档源码校验的旧研究包，按年度、同年无条件/年度构成匹配、全部非重叠偏移、配对移动区块、标签purge时间切分及Spearman输出新结果。完整同时间轴抽样不先拼组内日期，样本/状态段不足不出区间；近期数据已观察过，分段不是未见样本外。

本次五年新浪候选1255日程序pass，十年缺2019-11-08；官方小窗口有该日，未自动拼补。历史官方日历仍未完成，长候选不升格为生产批次。正式253评分日中高Trend未优于全样本，极高Risk无样本，不能证明长期预测关系。真实结果、报告ID、逐文件职责、复跑命令及未验证项见[阶段总结](ndx-validation-results-and-closeout.md)；宏观只交付[来源可行性](macro-source-feasibility.md)，未接入评分。

## 历史研究首版（已实现有限样本）

首版已归档；供外部AI审核的范围、证据及待办汇总见[historical-research-closeout.md](historical-research-closeout.md)。后续应先补长历史数据资格，再验证长期统计关系，不能将首版近邻结果当作预测能力。

用户确认后新增`study.py`纯计算/分组/距离检索、`study_store.py`只读批次选择和本地不可变gzip包、`study_routes.py`新路由；`HistoricalStudy.tsx`在NDX分区手动运行，加载只读已有档案。数据库无新DDL，原250日指标/评分函数原样复用；特征与后验分区，历史日期检索只用此前标准化参数和已成熟窗口。

当前502日合格批次产生253评分日，3个60日间隔近邻样本；经典案例仅待核验入口，十年缺口仍未解决。研究目录`output/history-studies`不推Git，一个包约316KB，不逐日复制完整批次。完整来源、计算口径、调用图、接口、测试与未实现的长期统计内容见[historical-research-first-delivery.md](historical-research-first-delivery.md)。旧P0文档为当时审查/计划，不能将本轮部分实现当成完整长期研究已完成。

## P0历史研究可行性审查（仅方案，待确认）

新增[p0-feasibility-and-history-plan.md](p0-feasibility-and-history-plan.md)。本轮未修改业务逻辑：只读数据库发现最长正式pass批次为502日；原始响应含2014年以来数据，但对其中十年的内存重审为degraded，缺2019-11-08。官方历史日历仍需补证，不能把原始CSV范围当成已合格研究范围。

历史原指标函数可以截断到T计算；但现有生产AnalysisService面向最近完整日，AnalysisRepository要求分析日与输入批次目标日一致，不能简单复用它们伪造数千个当时快照。方案拟新增研究专用前缀视图和轻量不可变研究包，特征与未来结果分开，250日种子及现有评分保持原样。典型区段仅作解释，不替代全样本统计；待用户确认后才实施。

## 统一启动与广度生产边界

当前统一用`start.bat`，`start.ps1`三个分析/历史开关默认开启，删除重复`start-analysis.bat`；这是功能启用，不自动计算或调用AI，不执行DDL、不改.env。旧阶段记录中两个入口的描述为当时交付状态，现以此为准。

核对生产链路后明确：`breadth_analysis.py`已有纯算法，但`analysis.py`尚未连接成分采集。新增能力字段分别报告算法/采集/验证状态，覆盖率未知为null；前端移除仅改变状态却不采集的勾选项，运行只请求指数趋势/风险。能力接口不探测网络，历史`include_breadth`API保留。

真实补证：本次Nasdaq当前101证券名单HTTP200恢复，Yahoo NVDA单次小窗口仍被库报告限流。不能把名单成功当成完整广度成功；未下载全市场、未放宽拆股或日历门禁。启动模拟、状态接口及浏览器验证和逐文件原因见[unified-start-and-breadth-status.md](unified-start-and-breadth-status.md)。

## 境内纳指ETF产品样板

新增`products.py`负责两个固定样本的公开资料/净值读取、身份及数值日期门禁、来源哈希和10分钟进程缓存；`routes.py`新增独立GET端点。`NasdaqProducts.tsx`只在产品分区挂载且由按钮请求，前端不计算金融结论、不调用AI。原有数据库/NDX行情与评分链路不变。

```text
产品页按钮 → researchApi → GET products/nasdaq-etfs
  → ProductService锁/缓存 → 两产品并行，每产品资料/净值顺序请求
  → parse_profile / parse_nav门禁 → 按来源返回状态与证据
  → 摘要卡片、日期、费率原文、来源详情
```

一次未命中缓存最多4个应用GET，无重试。部分失败保留其他来源；全部失败明确unavailable，缓存到期失败不将旧数据标新。缓存不落库、重启清空，没有自动跨供应商切换。两来源同属东方财富，雪球403未绕过。Yahoo状态保持原样。

本次只读取资料和净值；币种/份额、汇率、IOPV、场内实时价格及实时溢价未知，不从净值高低生成买卖结论。资料页省略闭合标签的真实解析问题已修正，并用离线和真实请求分别验证。完整逐文件原因、真实来源记录、契约和测试边界见[nasdaq-products-prototype.md](nasdaq-products-prototype.md)。

## 模块职责

B1新增纯计算模块：`analysis_config.py`负责冻结并验证分组权重、饱和尺度和250日种子窗口，产生配置哈希；`dimension_indicators.py`在显式交易日轴上计算原始指标、逐项就绪和MACD观察字段；`dimensions.py`检查指数身份、质量/日期/版本门禁后分别评分，并记录算法源码哈希。它们尚未接入API或研究页，不替换旧`market.py`/`assessment.py`。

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
- A4–A5交付时Yahoo保持`not_verified`，当时未重试；后续B0真实小样本尝试返回空结果，仍为未验证。历史质量规则通过不等于跨源价格确认，分阶段证据见交付记录。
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

## B0增补：成分来源可行性（仅验证工具）

`scripts/verify_breadth_sources.py`是独立CLI，不被行情API、前端或缓存服务导入；它不读写数据库，不调用AI，也不注册任何新评分。

```text
CLI（固定3个样本：NVDA/AAPL/GOOG）
  → 一份Nasdaq当前名单（原始响应与数量检查，发行人ID未知）
  → 原始新浪编码日线 → 复用已安装AKShare解码器 → 原始CSV
  → 原始新浪f/c因子 → 官方拆股公告对照（仅核验，不生成研究价格）
  → 交易日标签/日期轴/重复/OHLC/缺口/异常观察
  → 一次Yahoo NVDA尝试（真实空结果，仍未验证）
  → 本机output/b0目录中的证据、哈希和审计

可选supplement模式
  → Apple/Alphabet官方文档尝试
  → 现有HistoryService（仅新浪NDX，repository=None）
  → 原有质量门禁 → 只读审计与原始快照文件，不写MySQL
```

没有绕过质量门禁，也没有把CLI证据自动提升为业务来源已批准。原有运行时缓存/降级路径不变。`--review-evidence`仅从已保存原始CSV离线重审，不联网；当前审计显式使用exchange_date标签，避免把解码器的UTC午夜日期转为纽约前一天。初版日期语义错误的主报告保留，修正另存review，不能把错误缺口归咎数据源。

本阶段修改文件及原因：新增验证脚本以隔离真实小样本检查；新增`test_research_b0_contract.py`覆盖日期/缺口/重复及未知发行人语义；修改`three-dimensional-analysis-plan.md`收录用户四项补充，新增`stage-b0-delivery.md`记录真实请求和阻断项。未修改业务模块、SQL或本机.env，B1–B4未实施。

B0及相关回归52项通过，其中新契约7项。真实结果：官方名单101证券；三个新浪样本日期664/664；NDX501/501且250日预热满足；qfq包含非拆股调整及填充行为，不予直接接入；Yahoo空结果、Alphabet官方页403、NVDA额外31.48%涨幅待复核。详情、证据哈希及后续实施建议见[stage-b0-delivery.md](stage-b0-delivery.md)。80%覆盖仅是工程可用性门槛，Risk不是未来亏损概率，发行人未知时不得用证券数量代替。

## B1增补：Trend/Risk纯计算

新增`analysis_config.py`、`dimension_indicators.py`、`dimensions.py`及对应指标/评分测试，原因是旧简单均值RSI/ATR与新Wilder口径不同，不能在旧接口中静默替换。新增`scripts/analyze_index_dimensions.py`和离线读入测试，让真实B0输入能够在无网络、无MySQL情况下复算。

```text
B0已保存NDX快照 + 人工指定的预期文件SHA256
  → 离线CLI：校验文件哈希、标的元数据、日历版本
  → 复用HistoryResult / AuditedHistory（不重新抓取、不写数据库）
  → calculate_dimensions：目标T、价格指数身份、质量pass与质量版本门禁
  → calculate_indicators：按审计交易日轴重新对齐，不填缺口
      → 仅完整且未拒绝的日线；T之后行不参与
      → 连续尾段取最后250日；SMA种子EMA / Wilder RSI和ATR
      → 原始值、窗口/就绪、指标公式、MACD观察及输入哈希
  → 独立Trend/Risk分组评分；质量或预热不足则score=null
  → 结果JSON + 三个算法模块源码副本；Breadth仍blocked
```

纯函数不判断“现在是否最新”：调用方必须提供明确T，且与输入批次期待日期/实际末日相符。离线复算旧批次仍标原数据日期，不能被当作实时结果。B3服务未来负责按当前日历取得T。MACD/RSI/ATR在不足250日时原始值可作`provisional_seed`观察，不能生成维度分数。

输出保留实际输入batch_id（没有则null）、源及原始批次provenance、质量版本、配置/输入哈希、算法版本、源码哈希、Python/pandas版本和计算时间。B1只写用户指定的本机结果文件，`analysis_id=null`、`persistence_status=not_persisted_b1`，不能声称已完成B3数据库分析快照。离线CLI拒绝覆盖旧结果，先保留匹配源码再写结果；缓存、换源及旧请求路径未修改。

验证过程：纯指标18项通过 → 指标/评分38项通过 → 加入离线契约后41项通过；整体研究回归结果见[B1交付记录](stage-b1-delivery.md)。真实B0快照离线复算日期2026-12-22，Trend33.52、Risk52.96；规则分未验证预测能力。B1未新增HTTP入口和页面，浏览器故障及B2来源问题仍按原待办保留。

## B2增补：当前广度及样本证据

新增`breadth_analysis.py`负责纯计算、每指标覆盖与排除、当前名单约束、发行人统计和NDX收益比较；新增`constituent_history.py`负责将原始新浪行和生效因子对齐，不使用现金调整项、不填价格、隔离坏点并保留质量版本。未知口径或质量版本不能进入计算；partial必须已完成逐行审计，窗口仍须连续有效。

```text
有限补证脚本verify_breadth_events.py（仅同三个证券/官方公告/小区间报价）
  → 保存原始HTTP响应及业务状态，包括HTTP200但数据失败/空表
  → analyze_breadth_samples.py固定证据锚点校验（之后全离线）
      → 复用B1 load_history_snapshot取得NDX质量输入
      → 新浪raw × f[交易日] / f[T]，不用c，不填OHLC
      → Yahoo Close历史比对（不使用Adj Close；目标日仍缺失）
      → 逐证券保留来源、日期、调整依据、质量与输入哈希
      → calculate_current_breadth在完整101成员分母上逐窗口计算
      → MA20/60/120各自80%门禁；不满足则score=null
      → 本机结果及对应源码副本；不写数据库、不调用AI
```

本轮新增三份B2测试、来源补证与样本复算脚本；仅对B1离线脚本提取公共`load_history_snapshot`，保留旧调用接口，未改B1算法、旧breadth接口或页面。模块不自行联网，未增加缓存/任务服务，原运行时降级路径保持不变；B3再接入明确按需任务与缓存，不能把离线工具说成现有HTTP功能。

来源知识更新：Yahoo直接chart的三个历史样本本轮实际可读，但全部缺目标2026-12-22收盘；与先前未成功的yfinance指数路径区分，不能全局标为已验证。AAPL/GOOG历史比较通过严格样本预检，NVDA仍有0.103%价差待解释。11-23异常涨幅获跨源价格佐证，上涨原因仍未知，未自动解除质量隔离。发行人未知时继续显示null。

测试覆盖和失败修正见[stage-b2-delivery.md](stage-b2-delivery.md)。真实样本仅2/101合格，覆盖1.98%、广度不可用；没有下载全量或伪造覆盖，没有绕过80%门槛。B2计算层已实现不等于全市场真实数据验收完成。

## B3增补：分析API、任务与持久化

新增`analysis.py`为进程内单线程编排，`analysis_routes.py`为独立HTTP入口，`analysis_repository.py`为分析快照仓储；`web/server.py`挂载新router，`history_routes.py`增加capabilities分析状态。参数默认不请求广度，真实源未就绪时显式blocked；不调用AI、不抓全部成分。

```text
POST analysis/runs → 开关/输入校验 → 当前日历目标T
  → 同键任务去重 / 有效内存或MySQL分析缓存
  → 单工作线程 → 原HistoryService（复用行情缓存/来源/质量门禁）
  → calculate_dimensions（固定250日、日期/质量/版本门禁）
  → 广度未请求或blocked；不得伪造完整分析
  → 收集对应算法源码并核对哈希
  → AnalysisRepository事务写分析快照，外键关联真实index_batch_id
  → GET runs/{id}读取进度 / GET snapshots/{id}只读固定证据
```

新增002仅增三表；迁移检查改为模块版本上限：旧行情依赖001，分析依赖002。普通请求不执行DDL。算法源全文随快照归档，默认API仅返回版本/哈希，`include_sources=true`按需查看。多维结果及其输入能跨进程读回；旧批次版本未知时不能伪造新版本。

存储子阶段发现MySQL原生JSON浮点再序列化可能改变最后几位，导致原payload哈希不一致，已在`history_repository.py`新增证据编码：JSON外层保存规范文档字符串、校验哈希后解析。旧格式读取保留，不重写历史，不绕过损坏档案。相关旧篡改测试改为实际外层tamper_marker，并新增精度/旧格式/篡改测试。无需修改001列定义，API字段兼容。

缓存最多8项、任务最多32项、失败60秒冷却；键包含目标日、配置、源码/算法、质量/日历版本及是否请求广度，复用时检查源采集时间。持久化关闭时明确memory_only，失败不假称已归档。重启任务状态失效410，固定分析ID仍可读。当前300秒预算只能在源返回后拒绝迟到结果，不保证强制中断第三方阻塞线程；接全量广度前仍需改进有界下载。

本轮修改`start.ps1`、`.env.example`增加可选分析开关；不修改本机.env。独立库验证002幂等、故障续跑、第二库逻辑备份恢复后应用业务库增表，原七表结构和检查时行数一致。脚本暂存仅解决新增文件未跟踪问题，不提交/推送；新脚本依赖的模块也必须随用户提交。

验证：存储20项、初步任务/API26项、最终研究回归226项通过；真实B0快照跨实例/HTTP读回一致；运行中业务API返回partial及真实analysis_id并命中缓存。详细批次、文件、命令、恢复边界及待办见[stage-b3-delivery.md](stage-b3-delivery.md)。B4页面及浏览器故障验证尚未完成，旧页面继续可用。

## B4增补：页面完整请求流程

新增前端`MarketDimensions.tsx`，挂到研究页质量面板之后。共用`lib/research/api.ts`扩展为兼容旧GET的请求封装，支持POST、超时/取消及结构化状态码；`types.ts`定义分析/任务/指标契约。没有修改后端评分、来源或数据库。

```text
打开研究页 → capabilities → 若分析启用则latest（只读，不生成任务）
点击运行 → POST analysis/runs
  → 缓存快照：直接展示
  → run_id：轮询GET runs/{id} → 终态停止
      → failed：清空成功区域并显示错误
      → succeeded/partial：独立三卡、日期/来源、缺失解释及公式详情
输入分析ID → GET snapshots/{id} → 固定历史警示
停止等待/离页 → AbortController → 取消页面请求及后续轮询
```

组件不计算新评分，只对后端三个独立结果生成文字状态；缺广度时联合判断标不完整，不补权重。Risk概率解释及80%工程门槛直接可见。每次操作清除旧成功分数；旧latest请求不得覆盖用户后来发起的操作，取消后的迟到归档也不会写入组件状态。

验证脚本`apps/web/scripts/verify-market-dimensions.browser.js`通过Playwright CLI执行真实流程及故障注入，共16项通过。类型检查和独立目录构建通过，390px布局无溢出。截图和实际结果在`output/playwright/b4-*`，测试细项及真实/模拟边界见[stage-b4-delivery.md](stage-b4-delivery.md)。原A4质量面板的来源/数据库/批次读取故障也已在浏览器注入验证，不能称为真实数据库停机演练。

Git排障知识：工作区新增文件暂存A仍未进入HEAD；GitHub只显示已推送提交。远端和本地HEAD同为ba19d42时，不可能显示本地暂存的新脚本。整理提交需包含全部依赖，保留.env/output/依赖目录忽略规则，不强制添加敏感配置；提交和推送按用户授权执行。

## B阶段收尾与当前状态

用户授权后，主实现已通过`4a09999`提交/推送。新增`start-analysis.bat`只转发现有`start.ps1`的ResearchV2、HistoryPersistence、MarketAnalysis三个参数，方便在不改.env的情况下双击启动；普通start.bat保持原行为，需先停止旧服务避免端口冲突。该包装入口不安装依赖或执行DDL。

收尾修正README中“评分尚未实施”和“脚本尚未推送”的过时说明，并给B2/B3/B4历史记录加当前状态指引，避免把各阶段的历史待办重复计为尚未完成。新增[stage-b-summary.md](stage-b-summary.md)统一列出验收、已关闭事项、未关闭数据限制和后续顺序。本轮不调整公式、不新增数据源、不创建测试备份、不清理用户数据。

## 来源治理A阶段：只读审计与产品方向

新增[yahoo-breadth-audit.md](yahoo-breadth-audit.md)、101行`yahoo-ndx-mapping-audit.csv`及官方名单刷新失败记录；业务基线为69d94f6，未修改业务代码/配置/公式/数据库，也没有进入治理B阶段。审查实际yfinance1.8.0源码，确认Cookie/Crumb由库管理，应用各模块却未共享并发/速率预算；不能因库有session就认定全局治理完成。

重点新增知识：旧广度、全球雷达与新NDX门禁是不同路径，旧广度仍可运行且价格口径/交易日规则较宽松，不能视为新Breadth已接入；yf.download是逐ticker客户端聚合而非单次服务端批量。日志不足以定位B0空返回，错误文案不能当HTTP429证据；Yahoo三个历史chart可读与目标日缺失、指数路径未验证应分别记录。Windows系统代理存在不等于当前curl/requests一定采用，审计未输出代理地址或Cookie值。

本轮官方名单单次刷新25秒超时，完整CSV基于已保存Dec22,2026快照；3只有限历史身份匹配、98只UNKNOWN，全部历史改码/发行人未知。原名单sector全空，不能构造行业覆盖。仅做文档/CSV一致性检查，不重跑业务测试或下载全部行情。

新增[investment-research-roadmap.md](investment-research-roadmap.md)回应页面和投资研究目标：建议顶部导航保留总览，将主题、境内可交易产品、NDX和数据质量分开；补估值/盈利/宏观驱动、QDII时差/汇率/溢价口径及可证伪的研究卡片。都是待确认方案，不假称当前系统已经提供这些数据，不修改既有评分权重。

## 确认后的第一轮改进：导航、证据语义和共享请求准入

用户确认后新增`yahoo_gateway.py`，现有指数provider、旧广度、全球雷达调用统一准入；按ticker串行、至少0.5秒库调用间隔、5秒本地排队、300秒短缓存、60秒冷却，429及连续可分类暂态失败触发冷却。Session/Cookie/Crumb仍由yfinance管理，不修改库全局配置、不重复开发认证。库吞异常时仅提取白名单类别，明确区别库报告429与直接HTTP捕获，不保存原始秘密日志。请求层不是新的行情质量门禁：received仍需各业务审计，旧广度不会因接入准入而自动获准为新Breadth。

```text
研究页hash导航 → 只挂载/加载当前分区，全部展开可选
  → NDX/旧广度/雷达的Yahoo需求 → 同进程YahooGateway
      → 共享准入/缓存/冷却 → yfinance管理的会话 → 脱敏内存记录
      → 原来源适配/质量门禁与降级保持各自职责
  → 数据与设置：手动GET sources/yahoo，只读200条最近记录
  → 主题与行业：新闻时间known/unknown、来源及证据核查模板
  → AI按钮：旧雷达背景 + ai_analysis_context只读新latest
      → 明确analysis_id/日期/质量/版本；不使用旧广度补新快照
      → 已有模型适配器，缓存包含新快照内容哈希
```

新增前端`YahooDiagnostics.tsx`；修改`ResearchDashboard.tsx`分为overview/themes/watchlist/ndx/data/all，URL刷新/回退可用，父组件保留分组和已读板块/资讯数据，未访问重模块不自动发起。主题卡/境内产品卡只是核查模板，明确财报/估值/IOPV未接入，不将其包装成已验证投资建议。旧技术分明确标为当前自选组旧规则，不能与NDX新分混淆。

修改`intelligence.py`不再以datetime.now填未知发布时间，另带fetched_at；修改`database.py`仅跳过未知时间新闻的旧表写入，无DDL，避免违反原NOT NULL约束。未知新闻仍可内存展示、作为采集热度代理，但不能当今日事件；旧表历史错误时间不自动追改。修改`routes.py`只读新三维快照，AI输入和缓存带真实引用，失败不回退旧广度、不自动计算。

新增共享入口/时间/AI上下文测试与导航浏览器脚本，原B4脚本调整为#all入口保留所有16项检查。最终232项离线测试、9项导航检查及16项旧浏览器检查通过；类型/独立构建通过，无新SQL/依赖/.env改动。真实只请求一个NVDA小窗口，本次库报告YFRateLimitError且进入冷却，未取得可验证行情；不能将此追认为历史所有失败根因。

完整逐文件原因、真实证据哈希及限制见[research-upgrade-iteration-1.md](research-upgrade-iteration-1.md)。应用额外重试仍为0，HTTP包级限速/永久审计/强制取消/全量广度尚未实现，后续不能将首轮准入当完整供应商可靠性验收。

## 三维阅读界面：摘要与证据分层

用户要求不改内容、改善人类阅读后，新增前端`DimensionExplorer.tsx`及作用域CSS，替换`MarketDimensions.tsx`内部旧DimensionCard展示。外层所有运行、停止等待、轮询、缓存/归档和错误处理不变；子组件不访问数据源或API。

```text
原MarketDimensions快照状态（仍是同一API结果）
  → DimensionExplorer三张独立摘要（原分数/状态，缺失无刻度）
  → 本地选择trend/breadth/risk
      → 关键指标：原始值亮点 + 全部指标按需展开
      → 评分拆解：原components贡献条 + 原formula/terms
      → 口径与证据：原窗口/预热/单位/公式/算法版本
```

不将视觉刻度当概率，不重算分数/阈值；MACD只把原5日差值画相对条形。去掉卡片内部长滚动区，用正常页面滚动和明确的详情入口。旧元数据、固定批次、原始公式/JSON及不可用原因仍可查看。

新增浏览器逐字段一致性脚本，原B4脚本按新选择操作保留所有16项检查。阅读界面12项验证和旧16项回归通过、类型及构建通过，具体边界见[dimension-reading-interface.md](dimension-reading-interface.md)。本轮无SQL/.env/后端业务更改，没有重做Yahoo诊断或放宽广度门禁；源码及记录按授权同步GitHub。

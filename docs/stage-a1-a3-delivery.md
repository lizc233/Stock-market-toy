# 第一阶段 A1–A3 交付报告

范围：NDX/IXIC标的注册、可替换行情读取和数据质量门禁。不包含A4持久化/迁移和A5完整API/UI，不包含三维评分、回测和政策资金模块。

## 已完成

### A1：标的与配置

- `instruments.py`：分别注册`US_INDEX:NDX / ^NDX / .NDX`与`US_INDEX:IXIC / ^IXIC / .IXIC`，注册映射只读，不接受QQQ或其他指数作为别名。
- `config.py`：集中校验来源顺序、开关、缓存、冷却、收盘缓冲、区间上限和质量阈值；计算可追踪配置摘要。
- `.env.example`和README增加默认值与说明；未修改本机`.env`。
- 所有新指数数据明确为`price_index`、单位`index_point`。ETF和总回报不能替代该口径。
- `volume_semantics`随数据和标的元信息返回：指数成交量为供应商口径，不等于NDX成分股总成交量，不说明资金净流入。

### A2：供应商与公共读取

- `providers.py`：定义薄`HistoryProvider`契约，新浪复用`ak.index_us_daily_sina()`，Yahoo复用`yfinance.download()`，没有另写新浪行情解码器或价格填补算法。
- 新浪优先、Yahoo备用；整段换源，不把两源价格拼接或平均。
- `history.py`：提供审计读取、严格完整历史读取、内存缓存、来源冷却、降级质量缓存、as-of截断、来源与内容指纹。
- 旧雷达在显式开启`RESEARCH_V2_ENABLED`时读取新NDX/IXIC路径；保留旧`price / change_percent / state / sparkline`字段，继续标记原MA20/5日收益短期规则。
- 新开关默认false，关闭时维持原先指数范围；本轮没有替用户开启本机配置，也没有重启已运行服务。
- 内存缓存最多保留16个区间，正常1800秒、降级60秒；期待完整交易日变化会使跨收盘旧缓存失效。
- A4尚未开始，`persistence_status=memory_only_A4_pending`。批次ID和内容指纹已经生成，但不能据此声称跨重启的历史版本数据库已经存在。

### A3：交易日历与数据质量

- `trading_calendar.py`：使用交易日历而不是固定小时判断完整性，包含收盘后15分钟默认发布缓冲，输出具体日历实现与版本。
- `data_quality.py`：检测区间缺失、过期末日、重复/冲突、非法OHLC、未知成交量、异常涨跌、连续同价、非交易日数据与不完整K线。
- 完全重复行去重并计数；冲突重复不以最后一行无条件覆盖，而是将该日排除出合格历史并标记。
- 极端涨跌只标记待复核，不裁剪价格；双源价格偏差触发降级，不取均值。
- `aligned_frame()`保留期待交易日轴与NA缺口，不能压缩缺口当作连续交易日。当前末端连续有效日数、MA120可用性和各窗口`window_readiness`分别返回。
- 严格历史读取会拒绝不合格/过期序列；未知完整性行不能进入可靠结论。
- `scripts/audit_index_history.py`：独立只读审计入口，命令行显式临时开启新读取服务，不读取或写入数据库，不调用AI。

## 实际修改与新增文件

新增业务文件：

- `services/api/quantagent/research/instruments.py`
- `services/api/quantagent/research/config.py`
- `services/api/quantagent/research/providers.py`
- `services/api/quantagent/research/history.py`
- `services/api/quantagent/research/trading_calendar.py`
- `services/api/quantagent/research/data_quality.py`
- `services/api/scripts/audit_index_history.py`

修改：`research/radar.py`、`services/api/pyproject.toml`、`services/api/.env.example`、根README和2.0方案中的执行状态/新增约束。

新增6个测试文件：`test_research_instruments.py`、`test_research_providers.py`、`test_research_trading_calendar.py`、`test_research_data_quality.py`、`test_research_history.py`、`test_research_radar_quality.py`。

审计元数据与最近3根完整K线样本保存于同目录`a1-a3-ndx-audit.json`；这只是审计证据摘要，不是全量日线归档。

## 已测试

按子阶段运行了测试，没有等全部代码完成才首次验证：

- A1注册/配置：13项通过。
- A1+A2适配器初次验证：19项通过。
- A3日历/质量初次验证：23项通过；开发中发现并修复了交易日轴重建的日期列冲突和一个fixture数值类型问题。
- 公共读取、缓存、降级与质量集成后继续新增边界测试。
- 最终全部`test_research*.py`：95项通过，包含原36项及新增59项。
- 进程内显式开启新路径的雷达回归：10项通过，为上述测试的另一配置验证，不额外计作10个独立用例。
- 前端`npm run typecheck`通过；本轮没有修改前端源文件。
- FastAPI通过OpenAPI生成检查确认既有雷达/自选路由仍存在，A5历史/质量新路由尚未新增；未调用会触发数据库写入的接口。

重点已覆盖：

- 普通收盘前、恰好收盘、发布缓冲期内/后，夏令时、提前收盘、周末和假日；2025年1月9日特殊休市库规则。
- 日历依赖缺失、超覆盖范围时拒绝猜测；日期型值不转错交易日，带时区时间戳按纽约日期解释。
- OHLC缺失/负数/无穷、重复冲突、缺口、未知成交量、极端涨跌不裁剪。
- MA120之前存在缺口、缺口后只有119根时仍不能满足120日预热。
- 失败冷却、NDX/IXIC缓存隔离、调用方不能污染成功缓存、跨收盘缓存失效、完整性门禁。
- 整段来源降级与真实来源记录，双源不一致时降级，不混用ETF/总回报。
- as-of截断不会返回未来日线；这不等于后续回测引擎已经通过无未来函数验收。

依赖实际安装于本项目虚拟环境：`pandas-market-calendars 5.7.2`、`exchange-calendars 4.13.4`及其轻量依赖；没有引入Redis、MQ或新服务。

## 真实NDX历史质量审计

以下日期来自本次执行环境时钟和来源返回的审计快照，用于精确标识数据批次，不将其称为用户当前日期。

- 命令：`python scripts/audit_index_history.py --symbol '^NDX' --cross-check`。
- 主源：新浪`.NDX`，原始返回3230行。
- 目标观察窗口：2021-12-22至2026-12-22；加250个真实交易日预热后，请求范围为2020-12-24至2026-12-22。
- 期待的最近完整交易日与实际最近完整交易日均为2026-12-21。
- 实际有效区间：2020-12-24至2026-12-21，1504个期待完整交易日，1504个合格交易日，覆盖100%。
- 缺失交易日、非交易日数据、非法日期、完全重复、冲突重复、非法OHLC、末端陈旧交易日：均为0。
- 触发绝对单日变化25%或连续5日同收盘的待复核日期：均为0。
- 本次源样本没有返回需剔除的未完成当日K线；盘中排除逻辑通过合成fixture边界测试验证，尚未在真实交易时段现场验证。
- 末端连续有效交易日1504，满足120日和250日预热；这里只验证历史足够，不提前开发MA120新评分。
- `quality_version=index-history-quality-v1`，规则内审计状态`pass`。
- 数据指纹：`ab38477b5cffa98eda8c1811b8b3564cdb957bbb553fa951742e7933b0446945`。
- 数据集ID：`0ec5662f8b0d065d68e4f9dbaa8e8b61055601e60f3d064f8b74ac238ce19cbe`。

`pass`仅表示这次样本通过当前日历与质量规则，不代表所有价格已证实准确、来源长期稳定或已恢复历史各日的信息集。原始发布时间/供应商修订版本未知，`published_at`保持null；可得时间采用“日历收盘＋发布缓冲”的明确假设，实际采集时间单独保留。

## 暂时无法验证

1. **跨源价格一致性**：Yahoo真实请求触发`YFRateLimitError`、返回空表，因此`cross_source.status=not_verified`。没有把fixture降级测试写成真实Yahoo恢复成功。
2. **Nasdaq官方逐年日历核对**：库中`NASDAQ`实际上是`NYSEExchangeCalendar`别名，元数据已说明。Nasdaq Trader官方日历入口重定向后请求超时；常见边界与库规则测试通过，但尚未完成官方逐年例外的独立对照。
3. **新浪超时按调用单独配置**：其现有AKShare接口不接受timeout参数，本轮沿用已有HTTP超时`(10, 60)`，没有修改进程级AKShare配置。配置中的15秒仅作用于Yahoo适配器。
4. **历史原始版本**：现时下载的历史不等于历史每日已归档版本。A4前只提供指纹和本次元数据，不承诺数据源今后修订后还能完整重建相同原始批次。

## 未测试 / 未实施

- A4数据库表、迁移幂等、失败恢复、独立测试库验证：未实施，未连接用户现有MySQL库，没有执行任何DDL。
- A5新增历史/质量/能力API、质量UI、真实浏览器视觉验收：未实施/未测试。
- 现有雷达新路径通过注入真实结构fixture离线测试，但没有修改本机开关或重启服务来宣称线上页面已经开启NDX。
- 未重跑前端生产构建（本轮未改前端，避免影响运行中的`.next`目录）；未运行全部上游非research测试。
- 来源长期可用性、真实盘中K线现场核验、官方历史收盘价完整交叉比对：未完成。
- 三维评分、回测与政策资金：未提前开发，不存在本轮新增的胜率或预测能力结论。

## 开关与恢复

默认`RESEARCH_V2_ENABLED=false`，既有雷达路径保持兼容。审计脚本只在自己的进程里显式启用。未来用户选择开启时修改自己的配置并重启即可；本轮未改`.env`、未自动提交或推送。

后续A4应先建立并验证独立测试库，再决定是否应用至本机正式库。A5再提供可展开质量界面和完整HTTP接口。当前在A1–A3报告节点停下，先核查上述日历/双源验证限制，不将第一阶段整体标为全部验收通过。

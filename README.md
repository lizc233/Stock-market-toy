# A 股轻量投研台 · AA Gushi

一个面向个人的本地市场研究辅助工具，聚焦 A 股、行业与概念主题，同时观察纳斯达克及全球关联市场。帮助使用者了解市场主线、主题热度、价格确认和风险，再自行作出投资判断。

基于 OpenStock、QuantAgents 和 AKShare 进行本地化整合与功能开发。行情、指标和公开资讯可以独立使用；需要解释市场时，再手动调用 DeepSeek 生成总结。

适合 Windows 本机单用户运行，使用已有 MySQL，不需要 Docker、Redis、MQ 或本地大模型训练环境。默认只监听本机地址。

## 当前阶段状态：暂时冻结

NDX历史研究与金融有效性验证已完成阶段性交接，详见[最终交付与冻结说明](docs/ndx-research-phase-closure.md)。正式输入仍为502日日线/253评分日；五年候选尚未准入，完整Breadth及长期预测能力未获验证。后续方向仅登记，不自动继续开发。

## 已实现功能

- `/research` 本地可视化页面。
- NDX研究内的历史市场研究：手动从已存合格批次生成20日滚动观察、相似情景与分组统计；当前短样本，经典案例仍待核验，见[交付边界](docs/historical-research-first-delivery.md)。
- 独立离线历史审计与金融统计验证：逐年基准、区块bootstrap、时间切分及结果限制见[本轮研究总结](docs/ndx-validation-results-and-closeout.md)；不代表评分已证明具有预测能力。
- MySQL 动态自选分组、添加、删除与拖拽排序。
- “自选与产品”手动加载两只境内纳指ETF的公开资料、费率与净值日期；实时溢价尚未验证，见[产品样板交付记录](docs/nasdaq-products-prototype.md)。
- 自选分组行情刷新：股票使用新浪并以腾讯降级，ETF 使用新浪日线。
- MA20/30/60、布林线、KDJ、RSI 6/14/24、MACD、ATR；趋势、量能参与和回撤风险分别展示。
- 旧版纳斯达克100、沪深300成分股MA20/60观察工具，按需获取、缓存1小时；未通过新NDX Breadth质量验收，不代表完整新广度已可计算。
- QuantAgents FastAPI 下的 `/api/research/*` 接口。
- 全球关联市场、A 股行业/概念强弱榜与主题生命周期。
- 财联社、新浪、同花顺公开资讯聚合，标题去重并保留 30 天短摘要。
- 金十公开微博舆情榜作为讨论热度代理；不登录或绕过平台权限。
- 按需 AI 今日总结与主题分析；只有点击按钮时才调用接口，相同数据缓存 6 小时。
- 小红书等登录限制较强的平台暂不实现，反买指数仅保留在方案阶段。

### 三个独立观察维度

- **趋势**：MA20/30/60、MACD 确认与短线转强状态，避免多个高度相关的价格指标反复加分。
- **参与程度**：量能变化、当日涨跌家数、成分股站上 MA20/60 的比例。
- **风险**：RSI 超买/超卖、ATR 波动、前期高点、历史最大回撤与当前距高点回撤。

页面可以同时显示“趋势偏多、短期超买、回撤风险较高”，便于区分上涨方向与追涨风险。趋势分不是胜率，规则阈值尚未经过历史有效性验证。

### 公开资讯与按需 AI

资讯聚合覆盖财联社、新浪财经、同花顺和公开舆情榜。程序负责清洗、去重、主题归类与规则计算，AI 根据已有数据整理市场主线、支持证据、反证和情景触发条件。

只有点击“生成今日总结”或“AI分析主题”才调用 AI 接口。AI 不会自动联网搜索；新闻来自程序已获取的来源。公开讨论榜是讨论热度代理，不代表全网帖子数或评论数。

## 技术与目录

- 前端：Next.js、React、TypeScript、Tailwind CSS。
- 后端：Python、FastAPI、pandas、AKShare、yfinance。
- 存储：MySQL，保存动态自选、资讯摘要与主题热度历史。
- AI：兼容现有服务中的模型提供商，日常配置使用 DeepSeek。

```text
AA_gushi/
├── apps/web/                 # 研究页面与前端
├── services/api/
│   ├── quantagent/research/  # 自选、行情、指标、广度、资讯与AI接口
│   ├── tests/               # 后端测试
│   └── .env.example         # 配置示例，不含真实密钥
├── setup.ps1                # 首次安装
├── start.bat                # 启动前后端
├── stop.bat                 # 停止服务
├── .gitignore               # 本地配置、依赖和缓存排除规则
└── README.md
```

## 首次安装

要求：Windows、Node.js 22、Python 3.10+、已运行的 MySQL；安装时至少预留 2 GB 空闲磁盘。macOS/Linux 启动流程尚未验证。

下载包含 `apps/web` 和 `services/api` 源码的完整项目，在项目根目录打开 PowerShell。首次安装需要网络下载依赖。

1. 在 MySQL 中创建空数据库：`CREATE DATABASE a_share_research CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;`
2. 运行 `powershell -ExecutionPolicy Bypass -File .\setup.ps1`。
3. 编辑 `services\api\.env`，填写 `MYSQL_HOST`、`MYSQL_PORT`、`MYSQL_DATABASE`、`MYSQL_USER`、`MYSQL_PASSWORD`；已有数据库也可以使用，例如 `gushi`，将 `MYSQL_DATABASE` 改为对应名称即可。
4. 双击 `start.bat`，打开 `http://127.0.0.1:3000/research`。
5. 双击 `stop.bat` 停止本项目启动的两个服务。

后端首次访问自选 API 时会自动创建所需表，不会创建数据库，也不会修改其他数据库。

`services\api\.env` 只保存在本机，不要提交或发送其中的数据库密码和 AI Key。

### MySQL 示例

```dotenv
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_DATABASE=a_share_research
MYSQL_USER=your_mysql_user
MYSQL_PASSWORD=your_mysql_password
```

### DeepSeek 配置

在 `services/api/.env` 中设置：

```dotenv
DEEPSEEK_API_KEY=your_deepseek_api_key
QUANTAGENT_LLM_PROVIDER=deepseek
QUANTAGENT_QUICK_THINK_LLM=your_available_deepseek_model
QUANTAGENT_DEEP_THINK_LLM=your_available_deepseek_model
```

模型名称应使用 DeepSeek 账号当前可用的 API 模型 ID；网页市场总结使用快速模型配置。官方接口地址已经内置，无需另填。修改配置后先运行 `stop.bat`，再运行 `start.bat`。不填写 AI Key 仍可使用行情、指标和公开资讯。

本地页面：<http://127.0.0.1:3000/research>；后端接口文档：<http://127.0.0.1:8420/api/docs>。

## 日常使用

### 2.0 第一阶段 A1–A5：NDX与数据质量

已加入NDX/IXIC注册、来源适配、交易日历、质量审计、可选MySQL批次归档与页面质量面板。默认`RESEARCH_V2_ENABLED=false`及`RESEARCH_HISTORY_PERSISTENCE_ENABLED=false`，本机`.env`不会自动修改。独立Trend/Risk、分析归档和三维页面已实现；完整市场广度来源尚未通过验收，历史回测未实施。

本机已完成独立测试库验证和新增表迁移。停止旧服务后，可在根目录执行以下命令启用质量与归档功能，无需修改`.env`：

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1 -ResearchV2 -HistoryPersistence
```

打开研究页的“数据质量”面板，点击查询，展开来源、缺口、连续预热和版本信息；复制批次ID可查看固定历史快照。新环境必须先显式迁移，接口不会自动创建历史归档表。操作、验证与边界见[交付记录](docs/stage-a4-a5-delivery.md)、[开发知识文档](docs/development-guide.md)及[官方日历比对](docs/nasdaq-calendar-comparison.md)。

显式启用该开关后，现有雷达可通过新路径读取两个指数；关闭时保持原先指数范围。新路径只复用原MA20/5日收益短期状态，没有新增三维评分或回测。数据不完整或存在待核验异常时，不绕过质量门禁调用旧源补齐。

在项目根目录进行只读历史审计：

```powershell
Push-Location services/api
.\.venv\Scripts\python.exe scripts/audit_index_history.py --symbol '^NDX' --cross-check
Pop-Location
```

该命令仅在进程内启用质量服务，按当前纽约日期请求近5年并增加250个真实交易日预热，不修改`.env`、不连接MySQL、不调用AI。输出包含区间覆盖、缺口、重复、OHLC异常、完整性、源失败与版本指纹；它不会用模拟价格兜底。返回码0只代表本次来源通过当前日历和质量规则，不代表来源长期稳定或已通过独立价格核验；降级/不可用返回非0。

日历依赖：`pandas-market-calendars>=5.1,<6`，包含于后端`research`可选依赖。当前库的`NASDAQ`映射到`NYSEExchangeCalendar`，元数据会明确记录。已对照Nasdaq官网2026/2027全年常规交易日及提前收盘，各251个交易日，差异为零；2020–2025尚未完成官方独立核验。日历缺失/超出应用声明范围时返回不可用，不猜测收盘时间。

配置说明：

- `RESEARCH_HISTORY_PROVIDERS=sina,yahoo`：整段换源，不拼不同来源价格。
- 缓存1800秒，失败与降级质量缓存60秒；跨收盘边界重新检查期待交易日。
- 收盘发布缓冲15分钟；不确定完整性的行不进入研究历史。
- 最大请求10年，审计5年，预热250个交易日；各参数可在`.env.example`查阅。
- 绝对单日变化25%、双源收盘差0.5%、连续5日同收盘为可配置审计阈值，不自动裁剪极端行情，也不证明价格必然错误。
- `RESEARCH_HISTORY_REQUEST_TIMEOUT_SECONDS=15`控制Yahoo适配器；新浪复用AKShare现有HTTP超时配置，不修改进程级全局设置。
- 指数为`price_index`、单位`index_point`，与ETF及含分红总回报分开。指数成交量为供应商口径，不等于NDX成分股总成交量，不能推断资金净流入。
- 所有结果带实际日期、来源、参数、质量、采集时间和内容指纹。开启持久化后保留不可变批次、原始候选来源CSV及审计报告；未开启时明确显示仅内存。Yahoo保持未验证，不因新浪通过而标为双源确认。

### 现有功能操作

B3/B4已提供NDX独立Trend/Risk分析API、MySQL不可变归档及三维页面。先停止旧服务，再用`powershell -ExecutionPolicy Bypass -File .\start.ps1 -ResearchV2 -HistoryPersistence -MarketAnalysis`启动；本机已验证并迁移，新环境需先显式迁移。研究页点击“运行NDX分析”，展开原始指标和公式；只有手动运行才生成任务，不调用AI。完整成分来源仍未就绪，广度明确降级。详见[B3](docs/stage-b3-delivery.md)与[B4交付记录](docs/stage-b4-delivery.md)。

Windows统一使用`start.bat`启动，默认启用行情质量、历史归档和NDX分析，无需另选“分析版”或修改`.env`。旧的`start-analysis.bat`已移除。启用仅开放功能，分析计算和AI仍按按钮触发；不自动下载全量成分，不自动执行迁移。更新后先运行`stop.bat`再启动。新电脑仍需先安装依赖、配置MySQL并完成显式迁移。阶段验收与剩余事项见[B阶段总结](docs/stage-b-summary.md)。

源码审计及首轮改进已实施：[Yahoo与广度源码审计](docs/yahoo-breadth-audit.md)、[101证券映射审计表](docs/yahoo-ndx-mapping-audit.csv)、[投资研究能力与页面规划](docs/investment-research-roadmap.md)、[首轮交付记录](docs/research-upgrade-iteration-1.md)。新导航、主题核查模板和共享Yahoo请求准入已接入；完整广度、估值/财报及ETF净值数据尚未完成。

顶部导航按功能分为市场总览、主题与行业、自选与产品、NDX研究、数据与设置，也可选“全部展开”。可直接访问`/research#ndx`；未访问的重量模块不随页面首次加载下载。AI只在按钮点击时调用，并显示新三维依据的快照ID/实际日期；旧广度不进入新AI证据。数据页可手动读取Yahoo请求分类，空数据不会自动称为限流。

NDX三维页采用“状态摘要 → 关键指标 / 评分拆解 / 口径与证据”的阅读层次，点击任一维度可切换详情。分数、原公式、权重和预热信息均保留，刻度不是概率；广度缺失不显示为0分。[界面改进记录](docs/dimension-reading-interface.md)。

1. 双击 `start.bat`，打开 `http://127.0.0.1:3000/research`。
2. 点击左侧分组，页面会自动获取该组行情。
3. 点击“刷新行情”可主动更新；60 秒内重复点击仍使用缓存，正常缓存时间为 10 分钟。
4. 表格中的红色表示上涨、绿色表示下跌，符合 A 股习惯。
5. 趋势分由均线结构与MACD确认组成，短期超买、量能和回撤风险单独展示；这些透明观察规则尚未经历史胜率验证。
6. “更新资讯”抓取公开来源；第一天只积累热度基线，后续日期才显示相对 7 日变化。
7. 按需 AI 可以使用 DeepSeek，在 `.env` 填入密钥和账号可用模型 ID 后重启即可。页面主题分析和市场总结均按需调用，不后台轮询。
8. 点击行业或概念名称，可按需查看板块成分股中经成交额、涨跌强度和换手活跃验证的头部股票；结果缓存 10 分钟。成分股来源按东方财富、同花顺、新浪自动降级，东方财富 push2 限流后会冷却 15 分钟，期间不重复请求。
9. 黄色“部分数据源暂不可用”提示可悬停或键盘聚焦，展开查看具体失败来源。
10. 双击 `stop.bat` 停止前后端进程树。

## 趋势、参与和风险的计算口径

- 趋势分：`50 + 35 × 均线结构 + 15 × MACD方向`。均线结构取四个比较值的平均：收盘价与MA20、MA20与MA30、MA30与MA60、MA60与5个交易日前MA60；高于取+1、低于取-1、相等取0。MACD方向比较DIF与DEA，同样取+1/-1/0。≥65为偏多，≤35为偏空；至少65根日线才评分。
- 及时性：收盘价站上MA20且MA20较5日前上升时，可显示“短线转强待确认”；中期趋势仍依赖均线，存在滞后。
- RSI14≥75显示超买、≤25显示超卖。RSI、KDJ、BOLL、20日涨幅不再独立增加趋势分。5日均量/20日均量≥1.2为放量、<0.8为缩量。
- 风险提示项：RSI超买、价格偏离MA20达到2倍ATR、ATR/价格≥4%、距离近120日收盘高点回撤≥10%。出现2项以上为高、1项为中、无提示项为低；历史不足时显示数据不足。这是风险特征分档，不是回撤概率。前高为不含当日的前60日最高价；最大历史回撤与当前距高点回撤分开展示。
- 成分广度：点击“计算广度”才获取当前完整名单和近半年日线，不调用AI。纳斯达克100使用Nasdaq官方名单，沪深300使用新浪名单；Yahoo前复权日线失败时尝试新浪（A股可进一步使用腾讯）。每个MA周期分别显示有效样本分母，缺失行情不向前填充、不当作弱势股；覆盖不足80%不判断整体强弱。美国/中国市场收盘前排除当日日线。
- 5日广度变化为同一批两端均有效股票的占比差，单位是百分点；当前成分名单不适用于历史成分回测。多股本公司可能使纳斯达克100有超过100个证券代码。广度与指数收益权重不同。
- 广度结果缓存1小时，失败冷却60秒；只在人工点击后计算，首次备用源可能较慢。AI总结只读取已计算且未过期的广度，不暗中触发下载。新增功能无需安装依赖、训练模型或额外数据库。

## 资讯热度如何计算

程序先对新闻标题归一化去重，再通过主题关键词匹配人工智能、半导体、银行、高股息等预设主题。当前热度公式为：

```text
热度 = min(100, 12 + 去重新闻数 × 7 + 来源数 × 6 + 热榜匹配实体数 × 4)
相对热度变化 = (本次热度 / 历史7日平均热度 - 1) × 100%
```

热度用于工具内部的主题比较；来源数不保证每个来源都进行独立采编，热榜匹配实体数也不等于讨论帖数。新闻情绪标签使用简单词典，尚不具备完整语义判断能力。未积累历史基线时不展示相对变化。

## 数据来源与可用性

- 自选 A 股日线：新浪，失败时降级腾讯；ETF 日线使用新浪。
- 全球市场：Yahoo Finance，部分指数和证券提供新浪备用。
- 板块行情与成分股：东方财富、同花顺、部分新浪数据，按功能提供降级支持。
- 纳斯达克100名单：Nasdaq 官方公开接口；沪深300名单：新浪公开接口。
- 成分股广度日线：Yahoo Finance 前复权收盘，失败时尝试新浪，A 股可进一步使用腾讯。
- 资讯：财联社、新浪财经、同花顺；舆情榜通过 AKShare 获取公开聚合数据。

东方财富 push2 限流后，成分股查询会进入15分钟冷却。同花顺备用页面可能只返回部分成分候选，头部股排名以页面标注的来源和候选范围为准。来源访问限制、字段变动、停牌、新股历史不足都可能造成缺失。

页面显示行情日期、覆盖率和失败来源，不应将缓存或延迟数据当作实时交易行情。广度采用等权统计，而指数通常采用市值权重；两者应结合观察。

## 本地验证

在项目根目录执行以下命令：

```powershell
Push-Location services/api
.\.venv\Scripts\python.exe -m pytest tests/test_research_market.py tests/test_research_breadth.py tests/test_research_intelligence.py tests/test_research_radar.py tests/test_research_routes.py -q -p no:cacheprovider
Pop-Location

Push-Location apps/web
npm run typecheck
npm run build
Pop-Location
```

测试依赖已安装 pytest。建议先停止前端开发服务再进行生产构建，避免共享 `.next` 目录导致旧进程读取构建文件异常。

## 当前边界

- 用于市场研究辅助，最终决策由使用者自行判断；没有自动交易或自动下单功能。
- 不承诺预测收益或高胜率；技术指标存在滞后，评分权重与阈值是项目自定义规则。
- 未实现机器学习训练、自动调参、历史时点成分回测和全平台讨论采集。
- 经济日历、完整形态识别、AI 图表画线尚未接入；不能等同于 WarrenAI 的完整数据与工具能力。
- 不应直接暴露到公网；当前运行方式面向本机单用户，没有为公开多用户部署配置鉴权。

## 磁盘控制

- 两个上游仓库均为浅克隆。
- 不使用 Docker、MongoDB、Redis 或 MQ。
- 安装脚本在磁盘剩余不足 2 GB 时拒绝继续。
- 当前图形使用轻量 SVG，不额外安装 ECharts；依赖目录和构建缓存只保存在本机。

## 上传 GitHub 前

本项目使用根目录统一 Git 仓库，前端和后端均作为普通源码目录跟踪。提交与推送请在项目根目录执行，目标仓库为 <https://github.com/lizc233/Stock-market-toy>。

新增研究脚本及其依赖已随`4a09999`提交并推送。以后新增文件若显示`??`，仍需与依赖模块、SQL、测试和文档一起加入版本管理；只提交已跟踪修改会漏掉它们。不要只上传脚本而遗漏导入模块；IDE请选择项目根仓库及“未版本化文件”。

本机整合前保留的两个上游 Git 元数据目录已备份到 `.run/repository-metadata-backup/`，其中包含整合前的本地提交记录；该目录不上传 GitHub。普通克隆本项目不需要这些备份。

根目录 `.gitignore` 已排除 `.env`、依赖、构建目录、运行状态与数据库导出。`.gitignore` 只影响 Git 的默认跟踪行为，不会清理已跟踪的文件，也不会替手工压缩包过滤内容。不要上传真实密码、API Key、自选数据库导出或本地日志；配置仅提供经过检查的 `.env.example`。

可先单独发布此 README。若要公开整个整合项目，需先确认下方上游许可证与代码再分发权限，不能因为这是个人修改就给全部上游代码换发许可证。

## 上游与许可证

- [OpenStock](https://github.com/Open-Dev-Society/OpenStock)：本地前端包含 AGPL-3.0 许可证，分发及提供网络服务时需遵守适用条款并保留原有声明。
- [AKShare](https://github.com/akfamily/akshare)：MIT；第三方行情和资讯内容的使用仍受各数据来源条款约束。
- [QuantAgents](https://github.com/QiuMoonlit/QuantAgents)：当前本地仓库未发现明确许可证文件，公开再分发相关源码前需向上游确认授权；不能将其视作默认允许任意再分发。

本说明未替上游授予新的许可，也未给整个整合项目声明统一开源许可证。

# B3交付记录：分析归档、按需任务与API

本文件记录B3交付时点；后续B4页面、浏览器验证及GitHub发布已完成，当前状态以[阶段总结](stage-b-summary.md)为准，不将本文历史“尚未”描述当作当前状态。

## 已完成与范围

独立Trend/Risk已接入按需API及MySQL不可变快照；广度来源未通过验收，保留明确不可用事实。没有开发B4前端、完整成分下载、回测、国家队或AI调用。原有未提交修改保留；本机.env未改，没有Git提交或推送。

### 文件变更

| 文件 | 原因 |
| --- | --- |
| 新`analysis_repository.py` | 事务保存输入引用、分析参数、原始指标、得分、源码版本及完整性哈希，跨实例读取固定归档 |
| 新`analysis.py` | 进程内单工作线程、同请求去重、缓存、失败冷却、进度与明确广度降级，不依赖Redis/MQ |
| 新`analysis_routes.py`、修改`web/server.py` | 挂载独立API，兼容旧接口，错误不泄漏数据库凭据 |
| 新`002_market_analysis.sql` | 仅增三表，001内容不变 |
| 修改`migrations.py` | 各模块按所需迁移版本检查，避免002待迁移时把已有001行情接口一并禁用 |
| 修改`history_repository.py` | 修复MySQL原生JSON浮点重排导致部分历史批次哈希不可重现的问题，新格式保留完整规范文档字符串，旧格式继续兼容读取 |
| 修改`history_routes.py` | capabilities增加分析开关、迁移就绪及广度受阻状态；旧Yahoo指数路径仍标未验证 |
| 修改`start.ps1`、`.env.example` | 新增可选`-MarketAnalysis`及`RESEARCH_ANALYSIS_ENABLED`，不修改真实.env |
| 新`scripts/verify_analysis_archive.py` | 明确独立测试库内用真实B0快照验证跨实例和HTTP归档，不拿fixture充真实行情 |
| 新分析存储/任务/API/编码测试，修改原篡改测试路径 | 验证精度、旧格式、篡改拒绝、迁移恢复、逻辑备份恢复及API故障 |

## 数据库验证与迁移

先实际创建独立库`stock_market_toy_test_b3_a4d01eb6eb`，运行002首次应用、重复执行、故障恢复和归档测试；通过后才对业务库执行增表迁移。

新增：`research_membership_snapshots`、`research_constituent_batches`、`research_analysis_snapshots`。当前线上任务不下载成分，前两表仅预留持久化契约，不用空名单伪造覆盖；相应引用为null。

全部迁移文件聚合校验和：

```text
1f4d8e284ede896ba69d1f715c048ad1ccfbd619d48ffa2cd2b95d1fb16be804
```

业务迁移结果001为already_applied、002为applied，分析schema ready。迁移前后原四张业务表及三张行情表的DDL和检查时行数一致。没有改写001、没有在请求里自动执行DDL。

故障恢复测试注入第二条DDL瞬时失败，实际记录已完成1步，使用**同脚本/同校验和**重跑续到2步applied；不是只断言留下failed状态。测试表与库保留。

逻辑备份恢复测试将独立库七张研究相关表的DDL和行写入本机`output/b3/*.backup.json`，恢复到第二个新独立库，逐表核对行数、外键可用性、所选分析及输入哈希，并以保存参数重算Trend/Risk，结果一致。备份中包含明确测试数据和故意损坏的负例，不能宣称全库每条测试批次都有效。该测试是**所列七张表的应用级逻辑恢复**，不是业务库全量备份、mysqldump、MySQL物理恢复或时间点恢复。

保留的恢复库包括`stock_market_toy_test_b3_restore_abebea8b73`等测试运行产生的库；没有删除或覆盖业务数据库。多次调试产生的测试备份累计约二十多MB，均在Git忽略目录，未自动清理。

## 精度问题与修复边界

新增长历史集成测试发现：写入前`127.19999999999999`可被MySQL JSON转换为`127.2`，返回文档重新计算SHA256时不一致。曾有4项新测试失败，定位为浮点序列化后修复，未删除校验或放松哈希。

新存储格式是在JSON列中保存`storage_format=canonical-json-string-v1`及原规范JSON文档字符串；校验外层，再精确解析内层。API输出契约保持不变；normalized日线DOUBLE列保留，复现使用完整payload。旧对象格式仍按原哈希读取。**已经因旧JSON精度变化而无法校验的批次不会被静默“修好”或放行**，需要另采集新批次，旧证据不覆盖。

篡改测试向实际存储外层添加tamper_marker，确认读取拒绝；还覆盖算法源码不匹配和输入引用不一致。JSON中的tuple转list属于标准JSON归一化，保存返回与重新读回统一为同一JSON结构，不改变数值。

## API与运行方式

| 接口 | 当前行为 |
| --- | --- |
| `POST /api/research/analysis/runs` | `{ "symbol":"^NDX", "include_breadth":false }`；默认只计算Trend/Risk，缓存命中200、任务受理202 |
| `GET /api/research/analysis/runs/{run_id}` | queued/running/succeeded/partial/failed及阶段、当前快照/错误 |
| `GET /api/research/analysis/latest?symbol=^NDX` | 只读最近结果，无快照404，不暗中触发计算；标明是否仍匹配当前目标交易日 |
| `GET /api/research/analysis/snapshots/{analysis_id}` | 固定归档及来源/版本/公式；`include_sources=true`可查看归档算法源码 |

三个维度不相加。`include_breadth=true`不会触发未获准的成分下载，返回blocked及原因；Trend/Risk可用时整体partial，而不是全市场分析成功。默认不请求广度时可succeeded，返回scope和requested_dimensions，不能据此声称广度可用。

同键任务返回同run_id，不同任务并发409；失败60秒冷却。只有一个进程内工作线程，保留32个任务和最多8个计算缓存。历史源缓存继续复用原服务；分析复用还要核对源取得时间、算法、配置、日期、质量和日历版本，源尚未过期才复用。跨进程可从匹配的MySQL归档读取；旧归档仍可查看，不把时间改成现在。

任务状态仅内存，重启旧run_id返回410，不伪称续跑；已保存analysis_id不失效。源或数据库失败不回退成“已保存成功”，前端接入时应读取failed/error或503。API错误仅保留分类与必要的来源状态，不输出原始数据库异常字符串。

当前进程已开启分析和历史持久化，不写.env。以后先停止旧服务，再运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1 -ResearchV2 -HistoryPersistence -MarketAnalysis
```

本机已迁移，新环境需先独立库验证再显式迁移；普通启动仍默认不开新功能。页面尚未添加新分析卡，可先在`http://127.0.0.1:8420/api/docs`调用。

## 已测试

- 存储子阶段20项通过，覆盖新精度格式、旧格式、实际MySQL迁移/恢复和备份恢复。
- 任务/API及原质量接口子阶段26项通过，后续增加归档404/503与源码按需输出等用例。
- 最终全部研究回归：**226 passed，1244 deselected**，集成测试仅使用独立库。
- PowerShell启动脚本语法检查、Git差异空白检查通过。
- 真实B0历史快照501根写独立库，跨实例payload一致，实际FastAPI TestClient归档200：输入批次`cf861f7316ff401787bbb71116d923e2`、分析`74bcaa94b37540218273ebf8409eb972`。这是注入测试库的真实HTTP测试，不冒充业务服务访问。
- 重启本项目8420后端后，**真实运行中的业务API**完成一次请求：run `60fcd0aa-64ddf57e55914d95ac8f8143f34e00be`，分析`c4b45200341c49a4995a6f1fb9e5973e`，输入批次`f250685010e94579adc52b2fc13b0ccf`。归档读取成功，重复POST命中同analysis_id。源数据日期2026-12-22，Trend33.5208、Risk52.9606、Breadth blocked，整体partial。

真实证据摘要：`output/b3/real-archive-verification.json`及`live-api-verification.json`，不包含密码/AI Key；算法及原始行情由相关不可变批次引用。历史日期结果不是预测能力验证。

## 未测试与限制

- B4页面尚未开发，浏览器数据源/数据库/批次失败演练没有在本阶段完成。后端故障状态已测试不能代替浏览器实测。
- 广度仍未全量来源验收，Yahoo指数适配器仍未验证，发行人映射和2020–2025官方日历历史核验保持原待办。
- 300秒预算目前在取得行情并完成计算后、归档前检查；迟到计算不会写成功快照，但第三方源调用仍沿用现有超时策略，**不能保证在300秒精确中断正在阻塞的线程**。当前单指数阶段可用；B4应显示运行阶段，未来接全量成分前须完善有界下载，不能宣称硬取消已实现。
- 测试恢复仅验证所列研究表，不保证全系统灾难恢复；未对业务库做故障注入或恢复覆盖。
- 分析缓存不含未实现的完整广度输入，改权重/算法重算复用行情缓存；未来全量广度必须把真实名单、成分批次版本纳入缓存身份。

## 脚本Git问题

已实际检查：`services/api/scripts/*.py`没有被忽略，也不是被git子模块排除；根仓库原先只跟踪`fix_ca_bundle.py`，新增研究脚本均显示`??`（未跟踪），普通只提交“已跟踪修改”的操作会漏掉它们。

本轮将原七个新增脚本及本轮`verify_analysis_archive.py`加入根仓库暂存区，状态应为`A`。未提交、未推送，也没有为此删除忽略规则或强制加入.env/缓存。提交时仍须包含它们依赖的新研究模块、SQL、测试及文档；**只上传scripts目录会缺模块**。建议在IDE根仓库`D:/AA_gushi`的“未版本化文件”中一起选择项目源码，确认排除.env、.venv、output等，再提交到自己的仓库。

可在根目录核查`git status --short services/api/scripts`和`git diff --cached --stat`。Commit只上传本地记录，之后还要Push才会出现在GitHub。本轮没有代替用户执行这两步。

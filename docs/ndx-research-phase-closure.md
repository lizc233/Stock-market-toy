# NDX历史研究与金融有效性验证：最终阶段性交付

**状态：本阶段已结束，项目进入暂时冻结；未完成研究事项保持未完成，不转成收尾开发目标。**

核验日期：本机UTC 2026-12-25。业务代码冻结基线：`485f6c9d4d95f5052926370e869b113cea8d81e1`，分支`main`。本次只补交付文档、澄清README并执行允许的离线核验，没有修改业务代码、评分、权重、边界、验证参数或数据库结构。

本文是最终交接入口，不替换既有阶段记录。实现/详细公式见[历史研究首版](historical-research-first-delivery.md)，数据与方法见[审计及验证方案](ndx-extension-audit-and-validation-plan.md)，实际结果详表见[金融验证结果](ndx-validation-results-and-closeout.md)，宏观仅有[来源可行性报告](macro-source-feasibility.md)。旧文档中的“下一步建议”均为冻结后的方向记录，不代表后台仍在开发。

## 1. 本阶段目标与实际完成范围

已交付：合格NDX批次上的逐日Trend/Risk重建、20日滚动观察、历史相似检索、5/20/60日后验、分组/联合状态统计、非重叠敏感性、本地不可变研究包，以及独立的逐年/基准/区块bootstrap/时间切分/相关验证器。

工程成功不等于金融有效。本阶段没有证明稳定预测能力，没有建立十年无缺口正式数据，也没有接通完整Breadth、宏观vintage或ETF实时交易研究。

已存在并冻结的工程交付：

- `services/api/quantagent/research/study.py`、`study_store.py`、`study_routes.py`：逐日重建、存储/任务与原研究接口。
- `apps/web/components/research/HistoricalStudy.tsx`及原Dashboard挂载：既有历史研究界面，本次未修改。
- `services/api/quantagent/research/effectiveness.py`：独立离线金融验证器。
- `services/api/scripts/audit_ndx_extension.py`、`validate_ndx_rules.py`：有运行说明的审计和结果生成脚本。
- `services/api/tests/test_research_study.py`、`test_research_study_routes.py`、`test_research_effectiveness.py`：既有核心、API及统计测试，本次未修改或弱化。

## 2. 收尾检查顺序与发现

1. 只读检查仓库、最近提交、脚本、文档与全部本机相关输出；起始工作区干净，无用户未提交修改。
2. 核对正式结果包manifest、输入研究ID、报告ID、源码快照；五个实质文件的已有SHA256全部匹配。
3. 发现交付说明可改进：FRED超时与Nasdaq早先404没有独立响应文件；初始新浪解码ImportError有后续重放补证；README旧广度条目容易被误认为新NDX完整广度。只补说明，不重抓外网或重构。
4. 对136个既有证据/研究文件及受保护配置源码保存前置指纹，在全新目录复跑离线审计、统计验证、研究测试和编译检查。
5. 只用已保存响应复算官方三个小窗口，不新增请求；比对JSON、CSV、Markdown及源码与同一次运行的一致性。
6. 后置核对文件和数据库：136项无修改/丢失，NDX批次/分析快照及正式502日数据未变化。完成本文件与冻结入口。

没有删除“临时”报告、试运行目录、旧研究包、源码快照或历史证据，也没有将本机输出纳入Git。

## 3. 正式历史与候选数据状态

| 数据 | 状态 | 本轮复核 |
| --- | --- | --- |
| 正式NDX价格指数批次`88d00e3e887f4e00b27e57ca18ec04dd` | 现行质量pass | 2024-12-23至2026-12-23，502个完整日；原payload读取及哈希校验通过 |
| 逐日评分 | 正式批次的事后重建 | 2025-12-22至2026-12-23，共253日，固定250日预热 |
| 未来5/20/60日结果 | 描述性后验 | 有效248/233/193日，重叠，不等于独立事件数 |
| 五年同源候选 | 程序pass，尚未正式准入 | 2021-12-23至2026-12-23，1255行，无程序报告缺口；官方日历等资格未完成 |
| 十年同源候选 | degraded，不准入 | 2016-12-23至2026-12-23，2512/2513行，缺2019-11-08 |

正式数据哈希：`a0ddaa2bd494b6bae916d7258d87fd8cf56cacbc9233bb32a0ab5252f676b12d`。

数据库前后指纹一致：9个NDX历史批次、4个分析快照；正式批次502行的起止日期、完成数、批次payload哈希及来源数据哈希均一致。核对使用READ ONLY事务和SELECT，没有调用ensure_schema、save、迁移或生产写入。

“正式”仅指本项目当前规则下已归档合格，不是全历史多源/官方金融事实认证。已保存源CSV始于2014年，也不能把其范围当作已验证范围。

## 4. 数据源证据及证据强度

证据根目录：`output/ndx-validation/source-audit-1/`。

| 检查 | 已保存证据 | 本轮结论 |
| --- | --- | --- |
| 新浪旧源数据缺2019-11-08 | MySQL原批次provider_snapshots及audit.json的gap记录 | 原始解码CSV已缺，不是本应用落库漏行 |
| 新压缩响应同样缺失 | sina_ndx.response、sina_decoded.csv、sina-replay.json | 本轮离线核对响应哈希；原3232个交集日收盘一致的历史记录保留 |
| 最初解码失败 | audit.json的ImportError | 保留失败，后续sina-replay.json补证；不能只读初始失败或抹去它 |
| 官方2019-11-08行情 | nasdaq_gap_iso.response、nasdaq-gap-iso.json | symbol=NDX、rCode200，收盘8255.89；原始JSON和SHA匹配，未拼入新浪 |
| 官方与新浪小窗口对照 | covid_window.response、tightening_window.response、mourning_window.response及cross-samples.json | 本轮离线复算6/6/5个交集日，记录的均值/最大差精度1e-12内一致；不是全历史认证 |
| 错日期格式请求 | nasdaq_gap.response及audit.json | HTTP200但业务rCode400，原响应仍在，不算成功 |
| Yahoo指数小窗口 | yahoo-ndx-gap.json | yfinance报告YFRateLimitError、网关分类429，非直接HTTP抓包；无有效行情 |
| FRED超时、早先Nasdaq旧路径404 | 前次执行输出及文档描述 | **没有找到独立响应/异常证据文件**；仅能按当时文字观察保留，不能宣称原始证据完整或本轮复验成功 |
| 官方历史交易日历 | calendar_verification.json及已存官方页面响应 | 已核对仍仅2026/2027；2020–2025未完成，未更新核验名单 |
| 许可与再分发 | 既有审计方案的不确定性说明 | 没有取得公开原始行情再分发授权；不上传这些响应和价格包 |

FRED/404证据缺口本轮不通过重新联网、补写旧时间或伪造响应解决。未来如复核，必须以新请求新时间生成独立证据，不覆盖旧描述。

## 5. 真实金融结果与统计边界

输入研究ID：`2db6ab36fd8d7fd41682df0494c0382641a61ba7c89fa5bd72456bb25a523264`。

验证报告ID：`235fc56f5a3314765816451b64d238d6cb10586ac865bb4517202a7a4f58d3f3`。

| 期限 | 无条件n / 平均收益% | Trend[80,100] n / 平均收益% | Trend[0,20) n / 平均收益% |
| --- | --- | --- | --- |
| 5日 | 248 / +0.211 | 83 / -0.365 | 38 / +1.042 |
| 20日 | 233 / +0.650 | 83 / -1.101 | 26 / +4.772 |
| 60日 | 193 / +4.052 | 73 / -2.064 | 10 / +24.968 |

负面/未知结论保持：这段样本未支持高Trend对应更好的后续收益，但低Trend仅3个状态段，不能反推长期反向策略。2025只有7个评分日，主要数据集中于2026；Risk[80,100]无样本，高Trend/高Risk每期限仅1日，不能确认风险单调关系或联合增量。60日低Risk平均MAE约10.412%，高于无条件7.898%，并非“低Risk保证安全”。

方法保持原样：15组、极端桶[80,100]/[0,20)、联合50分；按T所属年分组；保留全部h个非重叠起点；在完整时间轴配对移动区块bootstrap，h/2h/4h、1000次、固定种子及门槛。少块/少日/少状态段时明确不给区间，普通日数不当独立样本。

已核对每期限15组、两年年度明细、全部偏移、三种区块长度、三段时间切分、相关矩阵和条件对照都有输出。按期限purge跨段后验后，5/20/60日开发/验证/末段有效数分别146/46/46、131/31/31、91/0/0；末段已被观察过，不能称真正未见样本外。

T收盘观察收益非T+1可成交策略收益；MAE/MFE相对T收盘，MDD为收盘路径峰谷，不能当盘中可执行回撤。NDX价格指数非总回报、非境内ETF人民币收益。区块区间为探索性逐点区间，多重比较未校正；相关不等于因果或独立增量。

## 6. 复跑一致性与测试范围

本轮新目录：`output/ndx-phase-closure/freeze-1/`，没有覆盖旧输出。

- audit-replay：固定原batch_id、默认不联网；五年/十年审计、正式批次质量及数据哈希与旧结果相同，network为空。
- validation-replay：原study_id、原参数运行；报告ID相同，validation.json、annual.csv、all-groups.csv、results.md、effectiveness.py.snapshot与原正式结果五个文件逐字节相同。manifest的生成时间及输出路径不同属于预期，不要求manifest字节相同。
- consistency-checks.json：33项检查全部通过；包括manifest五文件哈希、CSV逐行与JSON、Markdown重新渲染与JSON、源码快照、官方响应及三个窗口复算。
- research-tests.txt：本轮288 passed、1261 deselected。命令范围是研究离线测试，不是整个仓库所有测试。
- 三个文件py_compile通过：effectiveness.py、audit_ndx_extension.py、validate_ndx_rules.py。
- preservation-checks.json：136个受保护文件无变更/缺失，数据库前后指纹一致。

本轮未执行：前端构建/浏览器（没有界面改动）、全仓测试、数据库集成/备份恢复/迁移、真实AI、付费服务、外部来源重新请求、真正前瞻测试。前阶段的10项历史浏览器/9项导航结果是历史验证记录，不计作本轮重跑。ruff前阶段未安装，本轮未安装依赖或声称lint通过。

## 7. 本机交接包及关键哈希

所有路径以仓库根目录为基准。

| 路径 | 角色/状态 |
| --- | --- |
| output/history-studies/2db6…3264.json.gz | 本次验证的正式输入包；完整文件名为上面的64位输入ID |
| output/history-studies/7c705…9fff.json.gz | 较早实现版本研究包，保留，不替代正式输入 |
| output/ndx-validation/release-validation | **正式金融验证入口**，五个结果文件+manifest |
| output/ndx-validation/formal-batch-validation-1、formal-batch-validation-final | 历史试运行目录，保留，非最终入口 |
| output/ndx-validation/source-audit-1 | 原始网络证据、初始失败与补证，不重写 |
| output/ndx-validation/offline-audit-release | 前阶段默认离线审计记录 |
| output/ndx-validation/macro-source-check-1 | 前阶段宏观页面可达性，不等于vintage验证 |
| output/ndx-phase-closure/freeze-1 | 本轮前后指纹、数据库只读快照、复跑及33项核验记录 |

| 文件 | SHA256 |
| --- | --- |
| release-validation/validation.json | 92a59e6a9103a692a5987eb2e6e68c56fd7218c86ff409f4d521f0cb6c3a7209 |
| release-validation/annual.csv | 3bb1912b4f19304e24d66d43a85506ed047628b1dbc1b0f40b2562c853b0f9ea |
| release-validation/all-groups.csv | c9f7485a3d00cd0ac180fa94de20fe03048e7323e7943834fb4329629f3c03c9 |
| release-validation/results.md | 0810824ce217cd751540ffe299c76b6e76a7afbb29703a4ca34aa29fe0025098 |
| release-validation/effectiveness.py.snapshot | c36a0b28b898c6c8a669d047bcdc4c883369281af1b24cb68a2a9ac1f653236d |
| freeze-1/consistency-checks.json | 508edd862121bd672dbdc1ab9e37a06f9b23daa5459f437ecd712ef859eecfd9 |
| freeze-1/preservation-checks.json | 8b4f503bfa37ba24d825e6e189a5bacf8faea0c4e2e2cc6097c08d3195eb679a |
| freeze-1/closure-evidence-manifest.json | c7dccbd793b70c22899853074d7eda89f9646c1ea15417b536aca4edbff782b2 |

前两个表中的release-validation位于output/ndx-validation下，freeze-1位于output/ndx-phase-closure下。完整本机文件指纹在before-files.json，闭包新增证据文件哈希在closure-evidence-manifest.json；后者不包含它自身的哈希。

GitHub只保存源码、方法、测试及本说明，不含原始响应、完整价格包、.env或API密钥。交接另一台机器时需要用户另行妥善转移合法可用的研究包及MySQL历史证据；仅克隆仓库不代表已有本机数据。未经确认不公开这些原始文件，也未自动创建额外数据库备份。

## 8. 安全与完整性审查

- 两个CLI的输出目录要求不存在，文件使用独占创建；审计只读数据库、不调用保存/准入，验证器只读本地研究包。未发现本轮使用路径将五年候选写为正式批次。
- 研究输入要求NDX price_index、已保存来源/版本、完整轴及250日预热；缺口/坏行被拒绝，窗口末端不足为空，未发现用0或前向填补制造价格的路径。
- 原指标先截断到T，后验独立保存；检索按过去特征标准化及距离排序，成熟窗口/60日间隔为明确资格条件，不按未来收益正负挑样本。
- 资格仍受事后整批质量筛选、来源修订及缺少历史发布版本影响；这些是已说明偏差，不宣称完整point-in-time重建。
- 已存研究包保留算法源码，但不自动执行旧源码。页面读取时的检索使用部署逻辑；冻结保持当前版本，未来变更须另立版本兼容任务。
- 本轮数据库只读不等于整个应用所有功能技术上永远只读。现有普通自选等交互可能写业务数据；本轮没有打开页面触发刷新/生成，没有调用旧仓库ensure_schema。冻结是交付约定，不更改用户权限或数据库设置。

本次未发现需要修改评分/验证逻辑才能完成交接的直接问题，故没有业务修复、参数变更、新模块或新测试代码；33项为本轮离线核验断言，区别于288项已有研究测试。

## 9. 未完成事项登记（冻结保留，不强行完成）

| 事项 | 当前状态与已有证据 | 尚缺什么/为何本次不能完成 | 再继续的必要条件 |
| --- | --- | --- | --- |
| 2020–2025完整官方日历 | 未完成；仅2026/2027官方逐年对照，个别窗口可比 | 没有完整历史年度官方休市/提前收盘原件；本轮不新增外网审计 | 取得官方历史材料、覆盖特殊休市并逐日对账，版本化证据 |
| 十年无缺口正式NDX | 未完成；2512/2513、degraded | 缺2019-11-08，不能补0/删交易日/混源拼接 | 全区间同口径可靠来源、完整审计及独立新批次准入 |
| 2019-11-08最终根因 | 部分定位；原/新新浪解码均缺，官方有该日 | 尚不能区分服务端遗漏与共享解码器缺陷 | 独立解码或供应商说明，保留原始证据，不改旧批次 |
| 全历史系统性跨源一致 | 未完成；只有有限小窗口差异很小 | 小窗口不能代表全部年份/极值/版本 | 同身份、日期/时区、价格定义对齐后的全区间比较 |
| 长期稳定性/修订机制 | 未完成；两次新浪交集收盘相同 | 两次观察不是SLA或历史vintage证明 | 有限长期监测、供应商规则及逐版本修订档案 |
| 原始行情再分发许可 | 未确认；公开端点可读 | 技术可读不等于公开分发授权 | 对具体用途取得明确许可/条款审查，必要时先批准费用 |
| 五年候选正式准入 | 未完成；1255行程序pass | 官方日历、价格语义/完整对照及适用授权未齐 | 上述证据齐备后单独审批、产生新不可变输入，不覆盖旧数据 |
| Breadth完整生产链路 | 未完成；纯算法有、接口仍报告不可用 | 缺完整成分历史、拆股语义、历史时点名单及生产审计链路 | 小批量先验证，再有界采集/归档；历史使用历史名单 |
| Trend/Risk长期稳定预测 | 未证实；短样本有负面/不确定结果 | 多年度与多状态样本不足，极高Risk为空 | 更长合格样本、冻结方法、稳健性/多重比较及外部复核 |
| 真正前瞻样本外 | 未完成；时间切分为回顾性且purge | 末段已被观察，不可追认为未见 | 预先冻结并记录方法，对之后新公开数据独立验证 |
| 宏观历史vintage | 未验证；仅有来源可行性和访问失败记录 | 初值、修订、真实公布时间和可用性未取得 | 逐序列核对官方发布/实时期与许可，不用今日修订值回填 |
| ETF实时溢价与执行 | 未完成；仅资料/净值样板 | 缺可比实时价格/IOPV/汇率/份额及成交成本口径 | 同时点同单位验证，再单独评估T+1、费用滑点及执行条件 |

另保留：经典案例缺历史指标/事件来源；FRED超时/旧路径404原始证据缺失；相关矩阵不证明因果。均不是本次必须补成“已完成”的任务。

## 10. 运行与复跑交接

现有应用仍统一stop.bat停止旧服务、start.bat启动；本轮未启动/停止或改服务配置。已有研究只读时使用“读取已保存研究”，不要误将“生成/更新”当冻结报告读取。

复跑只在新路径操作，从services/api目录执行；路径已经存在就换新名字，不删除旧目录。本轮示例路径已存在，**不要原样再次使用**：

```powershell
.\.venv\Scripts\python.exe scripts/audit_ndx_extension.py --batch-id 88d00e3e887f4e00b27e57ca18ec04dd --output ../../output/ndx-phase-closure/ANOTHER-NEW-RUN/audit
.\.venv\Scripts\python.exe scripts/validate_ndx_rules.py --study-id 2db6ab36fd8d7fd41682df0494c0382641a61ba7c89fa5bd72456bb25a523264 --output ../../output/ndx-phase-closure/ANOTHER-NEW-RUN/validation
$env:RESEARCH_TEST_DATABASE=''
.\.venv\Scripts\python.exe -m pytest tests -k test_research -m 'not integration' -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m py_compile quantagent/research/effectiveness.py scripts/audit_ndx_extension.py scripts/validate_ndx_rules.py
```

审计需要本机既有MySQL配置和批次，仅SELECT；验证器不需要联网/数据库，只需原研究包及相同依赖。不要在收尾复跑中加--network。路径/manifest时间差与统计内容差异分开判断，有实质结果不同先停止调查，不覆盖旧报告。

检查正式结果包的公开操作示例（仓库根目录执行，只读；不打印配置）：

```powershell
Get-FileHash output/ndx-validation/release-validation/validation.json -Algorithm SHA256
Get-FileHash output/ndx-validation/release-validation/annual.csv -Algorithm SHA256
Get-FileHash output/ndx-phase-closure/freeze-1/closure-evidence-manifest.json -Algorithm SHA256
git show --stat 485f6c9
git status --short
```

## 11. Git交付与冻结范围

- 业务基线为485f6c9，完整哈希在页首；此前历史研究实现为0ba66fe，原阶段记录均保留。
- 本轮只提交本文件、README状态入口及少量既有文档澄清；没有业务源码、SQL、配置、原始响应或研究包变更。
- 本轮文档提交哈希和推送结果以最终交付消息、git log及远端main核对为准，避免把业务基线与文档提交混为一谈。
- 不创建空提交、不重写历史、不强制推送。冻结后不自动扩大数据、调参、开发新页面/API/模块或调用AI；后续方向留在本登记，需新的明确授权再开启阶段。
- 本轮冻结不关闭用户已有服务、不删除依赖、不把文件强设只读。用户后续手动运行可能新增数据，应保留此次固定ID/哈希作为冻结基线。

## 12. 最终验收

- [x] 仓库、Git和本机研究文件已核对。
- [x] 正式/候选状态、证据缺口及许可不确定性如实保留。
- [x] 金融报告、JSON/CSV/Markdown/源码及原始输出一致。
- [x] 旧研究文件无覆盖，原数据库批次与502日数据前后相同。
- [x] 允许的离线审计/验证已在新目录复跑。
- [x] 已测/未测范围准确，未把工程通过解释为金融有效。
- [x] 十二项未完成事项逐项登记状态、缺口、原因和重启条件。
- [x] 最终文档、复跑方式、证据路径及冻结范围齐全。
- [x] 未扩大研究或开发范围，Git只包含应公开的交付说明。

本阶段以“所有已完成事项有证据、未完成事项有边界、历史证据不丢失”正式结束。

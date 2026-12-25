# 宏观研究来源与时点可行性（P3，仅方案）

本轮不建设宏观评分，不把宏观变量加入Trend/Risk，不注册付费服务。核查的是来源页面及时间/修订契约可行性，不能将网页HTTP200当成完整历史数据接入成功。

本机核查UTC日期2026-12-25；响应及哈希在`output/ndx-validation/macro-source-check-1/sources.json`，正文另存`.response`。以下所有序列尚未进入生产。

## 1. 来源、可达性及主要难点

| 变量 | 官方/候选来源 | 本次真实结果 | 正确使用边界 |
| --- | --- | --- | --- |
| 联邦基金目标政策利率 | Federal Reserve FOMC日历、声明、实施说明 | FOMC日历HTTP200，列出会议、声明和纪要发布日期 | 会议日、声明发布、纪要发布是不同事件；需逐份核实实际时间，紧急会议不能套固定时刻 |
| 政策预期 | 联邦基金期货或其他明确合约的市场数据 | 未取得预期序列；未接入付费数据 | 已实现政策利率、有效联邦基金利率均不是政策预期；期货概率也依赖定价假设，不是客观确定概率 |
| 美国10年收益率 | 美国财政部Daily Treasury Rate Archives；候选FRED DGS10/H.15 | 财政部档案页HTTP200；FRED本轮其他序列请求超时，DGS10未单独下载 | 财政部常期限收益率、交易债券收益率、期货价格不是同一标的；参考日不等于当时已发布；不是NDX同一交易日历 |
| CPI | BLS发布日程/新闻稿/历史表；ALFRED vintage候选 | BLS日程HTTP403；未绕过；ALFRED未验证 | 所属月份与发布日期分开；同比/环比、季调/非季调分开；季调历史可能修订；不能只读今天最新历史值 |
| 非农就业 | BLS Employment Situation新闻稿、修订与年度基准资料；ALFRED候选 | BLS新闻稿入口HTTP403；未下载序列 | 初次发布、后续月度修订和年度基准修订应区分；调查口径须明确，不能把家庭调查与机构就业人数混用 |
| VIX | Cboe官方历史数据页、官方链接的VIX_History.csv | 页面HTTP200，确认链接文字“1990 to present (Updated Daily)”；CSV本身未下载/审计 | VIX源于S&P500期权，不是NDX自身波动率；指数收盘、盘中报价、VIX期货三者分开；历史文件不等于逐次发布vintage |
| 美元指数 | ICE USDX定义；现金指数与期货数据分别核验 | ICE US Dollar Index Futures产品页HTTP200，实际是期货合约说明 | 不把期货连续合约当美元现货指数；需处理合约、展期、时区及授权；广义贸易加权美元也不是ICE美元指数 |

引用入口：

- FOMC：[会议日历及信息](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm)。
- Treasury：[日利率档案](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rate-archives)。
- BLS：[CPI日程](https://www.bls.gov/schedule/news_release/cpi.htm)、[就业新闻稿入口](https://www.bls.gov/bls/news-release/empsit.htm)，本次均403。
- Cboe：[VIX历史页面](https://www.cboe.com/tradable-products/vix/vix-historical-data)，页面实际链接`https://cdn-api.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv`；尚未验证文件。
- ICE：[美元指数期货定义](https://www.ice.com/products/194/US-Dollar-Index-Futures)。
- 候选vintage机制：[FRED实时期文档](https://fred.stlouisfed.org/docs/api/fred/realtime_period.html)、[ALFRED](https://alfred.stlouisfed.org/)。这些是方案参考链接，本次未验证API、账户要求或各序列vintage完整性。

## 2. 必需的事件与数值记录

如果后续接入，至少保存：

```text
series_id / definition / units / seasonal_adjustment / source
observation_period_start / observation_period_end
release_at / release_timezone / release_time_precision
vintage_date / revision_kind / value
first_observed_at / fetched_at / source_url / source_document_sha256
methodology_version / usage_rights_status / quality_status
```

release_at是实际公开时间，observation_period是经济数据所属期，vintage是所见版本，fetched_at是本程序抓到的时间，不互相替代。如果来源只提供日期、不提供时刻，不能伪造盘前可用性；历史研究采用保守下一可确认交易时点或直接判定不可用，并将规则写入版本。

首次值已找不到时保留缺失，不以当前修订值冒充初值。FRED普通series observations历史通常不是完整“当时所见”档案；需要确认该series是否有可用实时期记录、版本时间粒度以及授权。ALFRED的日期vintage也未必足以支持盘中决策模拟。

## 3. 与NDX研究如何对齐

- 只使用`release_at <= observation_cutoff`且有来源证据的最新当时版本，采用as-of连接，不按数据所属月份回填。
- 不同交易日历的利率、VIX、政策事件不得假定同日收盘都在NDX信号之前公开。无新发布时可保留此前已知值，但须标注上次发布日/陈旧度；这不是填补缺失NDX交易日。
- 同一数字的新修订以新版本保存，旧版本不覆盖。对原发布日进行研究时只能取当时已公开版本。
- 政策预期和宏观“超预期”都需要当时的市场预期档案，只有实际值不能自行声称超预期。未取得一致预期数据就不做该标签。
- 优先做事件前后描述与市场状态的条件分布，后续仍须处理重叠、样本稀少和多重比较。相关性不证明利率/CPI变化导致NDX变化。

## 4. 许可和实施建议

政府页面可读不自动授权所有第三方系列再分发；Cboe、ICE等指数与市场数据另有权利及使用条件。个人研究免费可读也不代表商业使用或GitHub公开原始数据可行。没有在本轮确认具体收费或开通服务，应在选择序列及用途后逐项核实。

建议顺序：先用少数官方FOMC声明建立可核对的事件时间样板，再核验VIX文件及财政部日数据口径；CPI/就业先解决BLS访问与历史初值/修订档案，政策预期和ICE历史产品最后评估授权。每种来源先验证一个发布周期，再考虑批量。

本阶段交付到可行性报告为止，没有新增宏观采集器、填充缺失宏观数据或调整生产评分。

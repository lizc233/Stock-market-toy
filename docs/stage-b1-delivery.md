# B1交付记录：NDX Trend/Risk纯计算

## 已完成

本阶段只实现B1，没有开始B2全量成分下载、B3分析快照数据库/API、B4页面，也没有历史回测、国家队或AI调用。已有自选、行情、指标、广度和页面代码未被本轮改动；已有未提交内容保留，本机.env未修改，未提交/推送Git。

| 新文件 | 实际职责 |
| --- | --- |
| `quantagent/research/analysis_config.py` | 不可变参数及校验，保存组权重/尺度/种子口径和配置哈希，不读取或写入.env |
| `quantagent/research/dimension_indicators.py` | 交易日对齐、连续尾段、固定250日输入、SMA种子MACD、Wilder RSI/ATR、波动/偏离/回撤及指标窗口证据 |
| `quantagent/research/dimensions.py` | 严格检查NDX价格指数、目标T、完整末日、质量与规则版本；分别计算Trend/Risk、组贡献及公式，不相加 |
| `scripts/analyze_index_dimensions.py` | 校验文件/标的/日历版本后离线复算B0快照，不访问网络或数据库，保存结果及匹配算法源码 |
| `tests/test_research_dimension_indicators.py` | 手算种子、参考RSI样例、窗口边界、缺口、重复、完整日线、未来数据与固定输入测试 |
| `tests/test_research_dimensions.py` | 分组上限、独立评分、风险单调性、质量拒绝、参数/版本追溯、MACD负柱收窄解释 |
| `tests/test_research_dimensions_cli.py` | 离线读入、文件哈希错误与日历版本变化拒绝 |

同步更新方案状态及`development-guide.md`的模块职责、调用链与验证边界。

## 公式与输入行为

实现严格使用已批准的公式：

```text
Trend = clip(50+50*(0.45*A+0.25*S+0.15*M+0.15*P),0,100)
Risk  = 0.35*max(RSI_heat,DEV_heat)
      + 0.35*max(ATR_risk,HV_risk) + 0.30*Drawdown
```

每个维度输出原始指标、单位、所需/实际连续交易日、窗口起止、公式、组内标准化值、权重和贡献，保存全精度结果。MA20/60/120、5日斜率、5/20/60日收益、MACD按方案计算；Risk的RSI14/ATR14采用Wilder递推，区别于未修改的旧简单均值口径。

新增DIF/收盘价百分比、最近5日柱体差值、数值变化方向/连续天数、绝对幅度方向及负柱收窄标记，权重为0。MACD相关性警示保留。Risk直接声明不是未来亏损概率；无综合买卖分。

输入沿审计交易日轴对齐，只使用截至明确T的完整、未拒绝日线，缺口后重新计算连续尾段，不跨缺口压缩样本。递推严格取最后250个连续有效日，增加更早历史不改变指标。少于250日或质量不通过时分数为null；已足够窗口的原始值可看，但递推值标`provisional_seed`。

这里只验证指定数据时点，不宣称实时新鲜度；未来B3当前行情服务必须从日历确定T。Breadth保持`score=null/status=blocked`，附B0来源/调整口径原因及80%工程门槛说明。

## 已测试

- 子阶段一：纯指标**18项通过**。
- 子阶段二：指标及评分**38项通过**。
- 子阶段三：加入离线读入契约后**41项通过**。
- 全部研究模块回归：`pytest tests -k test_research` **172项通过，1244项未选**，包含已有独立测试库`stock_market_toy_test_a4_718195872c`的MySQL集成验证；没有对业务库运行DDL。

测试覆盖固定SMA种子与Wilder标准样例、124/125与249/250日边界、断档、盘中行拒绝、未来行隔离、增加旧历史不改变结果、重复/非法OHLC、风险组上限与单调性、高趋势和高风险共存、修改参数改变配置哈希、匹配来源/输入/算法版本、文件篡改及日历漂移拒绝。

测试中的人工价格是明确的fixture，不能当成真实来源核验。Yahoo没有在B1重试。

## 真实NDX离线复算

复用B0保存的`output/b0/20261223-source-check/ndx_history.json`。本轮没有再次抓取行情，先核对输入SHA256：

```text
0754bb3e04a0793b356cec58a17e0663d684ae19844b3f6d7d4165cbde84288b
```

数据日期2026-12-22，来源新浪价格指数；501个连续有效日通过原门禁。算法实际使用2025-12-24至2026-12-22的最后250个交易日。

| 指标 | 结果（展示舍入） |
| --- | ---: |
| Trend | 33.52，趋势偏弱 |
| Risk | 52.96，中等 |
| MA20 / MA60 / MA120 | 26816.68 / 28252.38 / 28790.34 |
| RSI14 Wilder | 53.26 |
| ATR14 / 价格 | 2.5069% |
| HV20年化 | 30.2245% |
| 偏离MA20 | +2.6535% |
| 距120日收盘高点回撤 | 11.8376% |
| Breadth | 阻断，未计算 |

这些是固定历史输入的规则观察，未经预测能力检验，不是当前实时行情、胜率或交易建议。中期偏弱、短线反弹和波动风险可以并存。

结果文件：`output/b1/20261223-dimensions/result.json`，SHA256：

```text
801ede8ef69fc8ab7872a41c34d279b3e01d4146748553ef6ccd9177336ec0fe
```

算法版本为`indicators-v1`、`trend-rule-v1`、`risk-rule-v1`；Python3.12.4、pandas3.1.2。三个对应算法源文件副本按内容哈希保存在同目录，JSON记录全部参数、来源、质量、配置/输入/源码哈希。

该输入来自B0只读检查，真实数据库批次ID为null，没有补造UUID。输出同样`analysis_id=null`、`not_persisted_b1`；本机文件证据不冒充数据库分析归档。

## 如何复核

在项目根目录执行，换一个未存在的输出路径，避免覆盖已有结果：

```powershell
Push-Location services/api
.\.venv\Scripts\python.exe scripts/analyze_index_dimensions.py --input-json ../../output/b0/20261223-source-check/ndx_history.json --expected-sha256 0754bb3e04a0793b356cec58a17e0663d684ae19844b3f6d7d4165cbde84288b --output ../../output/b1/manual-review/result.json
Pop-Location
```

该命令只读本机输入、不联网、不读写MySQL、不调用AI。原始B0文件和B1结果目录已被原Git忽略规则排除；跨机器复核需另附这些公开行情证据。重算时计算时间可不同，固定输入和参数的原始指标/分数应一致。

## 未测试及未解决

- B1没有新页面或API，尚不能在研究页点击查看这些新分数；未执行新UI或浏览器故障演练。旧API/旧评分未替换。
- 未用新的真实盘中数据验证B1；未验证长期来源稳定性和分数预测能力。
- B2仍需解决仅拆股价格、NVDA额外异常涨幅、Yahoo有效数据和发行人可靠映射；不能因NDX可计算就把广度标为可用。
- 未新增/迁移数据库表；既有迁移失败恢复、备份恢复仍是待办。运行独立测试库回归不等于备份恢复验证。
- 2020–2025 Nasdaq官方历史日历核验仍未完成。

建议下一步先在已保存的三个B0样本上补充调整因子和事件证据，确认B2口径；不立刻下载全部成分股。B3/B4继续按阶段实施。

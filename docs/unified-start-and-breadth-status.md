# 统一启动入口与NDX广度状态核查

## 本轮实际改动

用户指出两个启动入口不必要，本轮移除`start-analysis.bat`，统一双击`start.bat`。原先两个入口是为了保留未启用新模块的旧启动方式，并非AI版本区别。现在`start.ps1`的ResearchV2、HistoryPersistence、MarketAnalysis开关默认true，脚本读取原.env后仅在子进程环境开启功能，不写回配置。

开启不等于自动分析：没有启动下载、AI、成分全量请求或自动DDL。计算仍需页面按钮。新安装尚需显式完成已验证迁移；数据库不可用时继续显示原有错误，不自动改成“成功”。高级PowerShell参数保留兼容，普通用户无需选择。更新后用`stop.bat`停止旧服务，再用唯一启动入口。

## 广度为什么不能算

核对`analysis.py`真实执行路径，生产分析仅获取NDX指数历史并计算Trend/Risk；`breadth_analysis.py`纯计算算法已实现并测试，但没有连接完整成分行情生产采集与归档链路。旧的“同时检查广度状态”勾选只改变请求标记，不能真正下载并计算广度，现已移除。兼容API仍接受原`include_breadth`参数，后端保护不变。

这不是用户漏开开关，也不只是当次网络偶发错误。前期“B0–B4交付”表示有限验证、纯算法、指数分析编排和界面交付，不能解释为全量生产广度已经可用。

新增`capabilities.analysis.breadth_availability`：

```text
calculation_implemented: true
production_collection_connected: false
source_validation: not_approved
can_run: false
coverage_pct: null
message: 当前具体阻断原因
requirements: 完整当前名单 / 拆股及连续历史验证 / 采集审计归档接入
```

能力接口仅报告部署状态，不发起来源检查或伪装实时监控。`coverage_pct=null`代表生产覆盖未知，不是0%，也不把旧有限样本覆盖率当现在全市场覆盖率。页面直接展示原因和下一步前提，运行仍只提交`include_breadth=false`，不合成买卖分或将缺失证券当下跌。

## 本次真实来源核查

运行环境UTC日期2026-12-24，仅做以下有限请求，无全量个股下载：

| 检查 | 结果 | 可得结论 |
| --- | --- | --- |
| Yahoo共享网关，NVDA 2024-06-01至06-13，一次库调用 | yfinance报告YFRateLimitError，分类http_429，未取得行情 | 本次仍无法验证。不是直接抓包HTTP429，也不能外推所有历史失败原因 |
| Nasdaq官方当前名单，一次GET | HTTP200；来源日期Dec 23, 2026；101行、101唯一证券，完整性检查通过 | 当前名单接口本次恢复，不是历史成分档案，也不证明个股行情可用 |
| AKShare现有美股备用接口检查 | 本机提供stock_us_hist_sina；未提供stock_us_hist_tx、旧stock_us_daily/stock_us_hist入口 | 没有现成腾讯备用适配器；新浪拆股因子仍需后续有限补证，不能直接采用带分红qfq替代 |

本机公开证据：

- `output/yahoo-governance/launcher-breadth-recheck.json`，SHA256 `fd2d5176682e12a2e88974516cbcbcef5bf25ef849d69722cd1d654ec39f56cc`。
- `output/yahoo-governance/launcher-membership-recheck.json`记录名单契约/证券代码与响应哈希；当次官方响应SHA256 `7a95d27bf5ba04c7e0c9b094c483dc55de597714e272ef197698f0141a05271e`。

上述output为本地运行证据，默认不推送Git；名单原始响应未持久化，哈希不能重建响应。未将单次诊断嵌入生产接口，页面不会把历史复核日期伪装为实时源状态。

## 测试及边界

- 统一启动器隔离模拟执行通过：假文件系统和假Start-Process；原配置为false时三开关最终为true；恰好两个Hidden服务启动。没有实际开启双份服务、安装、迁移或修改.env。未完整执行真实stop/start整机流程。
- 能力接口与分析定向21项通过；最终全部研究离线248项通过，1261项排除。新增用例确认开关开启不能绕过广度门禁、能力读取不获取行情。
- 前端typecheck通过；新增浏览器6项通过：真实能力/快照冻结、无自动计算、无无效勾选、请求兼容、缺失解释、390像素、旧后端关闭提示。计算POST及关闭状态显式注入，未真实触发计算或AI。网络控制台中的注入错误不等于JS pageerror。
- 原导航9项回归通过；独立目录生产构建通过。构建按原配置跳过内部类型/lint检查，类型由单独typecheck验证，不声称全仓lint通过。原三维16项浏览器本轮未重跑。
- 原有三维算法、权重、历史批次、数据库结构和.env不改；本轮不做回测，不新增历史广度或假数据。

## 文件与调用关系

| 文件 | 原因 |
| --- | --- |
| start.ps1、删除start-analysis.bat、README.md | 统一用户启动方式，保留参数兼容 |
| services/api/quantagent/research/history_routes.py | 只读能力中明确算法、采集和验证各自状态 |
| services/api/tests/test_research_history_api.py | 开关与来源门禁独立、不触发下载 |
| apps/web/lib/research/types.ts | 兼容增加可选能力字段 |
| apps/web/components/research/MarketDimensions.tsx | 原因直接可见，移除无作用选项，统一启动提示 |
| apps/web/components/research/DimensionExplorer.tsx | 未请求原因不再暗示用户勾选就能恢复 |
| apps/web/scripts/verify-breadth-availability.browser.js | 状态/兼容请求/手机浏览器回归 |
| 本记录、development-guide.md | 留存真实问题、结果及未验证边界 |

下一步真正恢复广度需要完成拆股价格语义补证，再接通成分采集、版本归档和逐窗口覆盖展示。官方当前名单已经本次复核成功，可优先复用；Yahoo仍未获准，不能重试数百只“碰碰运气”。数据不合格时继续独立提供趋势和风险。

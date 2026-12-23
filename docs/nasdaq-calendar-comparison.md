# Nasdaq官方交易日历差异报告

## 本次已核对

来源：<https://www.nasdaq.com/market-activity/stock-market-holiday-schedule>。

实际页面采集时间、内容SHA-256、休市及提前收市日期保存在`services/api/quantagent/research/calendar_verification.json`。采集时间仅标识该快照，不将执行环境日期当成用户当前日期。

比较工具：`services/api/scripts/verify_nasdaq_calendar.py`。读取官方页面Holiday/Date/Market Status表，以官方列出的例外构建全年工作日集合，逐日比较常规开盘09:30和收盘16:00 ET、全部休市及13:00提前收市。

- 2026：官方251日，库251日，差异0；10个休市日、2个提前收市日。
- 2027：官方251日，库251日，差异0；10个休市日、1个提前收市日。
- 库版本：pandas-market-calendars 5.7.2；NASDAQ仍映射到NYSEExchangeCalendar。本次验证是两个具体年份的规则一致，不把实现别名改称Nasdaq独立日历。

## 核验边界

- 当前官方页面只提供2026/2027，不能据此确认2020–2025的所有临时休市。此前近5年NDX审计的这些历史年份仍主要依据库规则。
- 官方同页有全球延长交易时段，本项目只比较美国常规交易时段和Closing Cross对应的日线边界，不能套用到Global Trading Session、期权或其他市场。
- 未来临时公告可能改变日历；本报告是来源快照，不保证未来日历永远不变。更新库后原核验年份不会自动视为该新版本已核验，应重新运行比较。
- Yahoo行情仍保持未验证，日历核验不代表Yahoo价格核验。

## 重新运行

在`services/api`中执行`.venv\Scripts\python.exe scripts/verify_nasdaq_calendar.py`，命令只输出真实请求解析和差异JSON，不写数据库或自动修改核验快照。若官方结构变化或状态未知，脚本失败，不填造日期。

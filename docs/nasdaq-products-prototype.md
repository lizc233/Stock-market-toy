# 境内纳指ETF：资料与净值对比样板

## 交付与真实来源

“自选与产品”页点击“加载产品对比”，读取513100和159941的公开资料及最近两条基金净值。进入页面不请求产品来源，不调用AI。代码只是可行性样本，不是推荐或全市场排名。

卡片展示全称、跟踪标的、原文业绩基准、管理/托管/销售服务费率、净值日及距请求日的自然日数；展开提供链接、抓取时间、内容SHA256及解析字段/原始净值行。原有动态自选、三维公式及导航保持兼容。

本机真实验证时间为2026-12-24（运行环境时间），不代表资料已获官方认证：

| 来源 | 真实结果 | 处理 |
| --- | --- | --- |
| 雪球/蛋卷公开基金资料，两样本各一次 | HTTP403，JSON解析失败 | 不绕过；未纳入生产路径 |
| 天天基金jbgk资料页，两样本 | HTTP200，基金代码/名称可核对 | 保留原文，明确第三方资料 |
| 东方财富基金f10/lsjz，两样本各两行 | HTTP200，最新净值日2026-12-22 | 检查有限正值、日期、重复，不补历史 |
| ProductService及真实本地API | 两产品均received | 仅代表读取和本契约校验，非完整金融口径认证 |

真实适配器初次发现资料页省略部分`</td>`，标准库HTMLParser不会像浏览器自动关闭；已按单元格/行边界收尾，并增加回归用例。成功记录来自修复后真实请求。

本次513100来源净值1.8381、管理费0.60%/年、托管费0.20%/年；159941净值1.3733、管理费0.80%/年、托管费0.20%/年。费率生效日期未验证，不能当未来恒定费率。净值高低不能比较贵便宜。

513100基准原文包含“经汇率调整后的总收益指数收益率”；159941写“汇率调整后的纳斯达克100指数收益率”。不自行将后者认定为价格或总回报版本，不将两者统一为NDX价格收益，仍需管理人文件核验。

当次资料页SHA256：

- 513100：`df9016fefb0fddee6426d44903d534a4c3a7ce3614a4f0c9d8c66910762083a2`
- 159941：`2bf3d3aa0ca2f6e33d30bc2af7001779df331d8311271f1c2a78198cf060aa04`

当次净值响应SHA256：

- 513100：`5fcb56cd9bc2f5c6ded8ca204c4052292752fd706046aee75f74050195686d61`
- 159941：`e72400d22aaadafb0e56caf8ad84eee7b802412ef9110c1062de8d801af50d9c`

哈希针对完整响应字节。原始HTML不长期归档，不能仅凭哈希重建历史页面。

## API与数据结构

`GET /api/research/products/nasdaq-etfs`：固定两产品，不接受任意URL，不依赖数据库。

```text
contract_version: nasdaq-products-1
requested_at: 批次开始UTC时间，不是净值发布时间
parameters: codes / nav_rows=2 / cache_seconds=600
cache_hit: 是否复用进程内快照
products[]:
  code / status: received | partial | unavailable
  profile: 原文字段或null
  nav[]: date / unit_nav / age_calendar_days / 申赎原文 / raw
  sources[]: kind / url / provider / fetched_at / sha256 / status / error类别
  currency / share_basis / fx / iopv / market_price / premium_pct: null
  premium_status: unavailable
  premium_reason / warnings
limitations[]
```

用上海自然日拒绝未来净值；零、负数、NaN、无穷、重复日期、无数据均不可用。实际行倒序，不解释为连续交易日，不计算收益或指标。净值日与未知发布时间分开，旧净值不能充当实时估值。申赎标记保留原文，不是实时权限或成交保证。

## 调用、缓存和降级

```text
ResearchDashboard的watchlist/all → NasdaqProducts按钮
  → researchApi → 新GET路由 → ProductService进程锁 / 600秒缓存
  → 两产品最多并行2项，每产品依次请求资料和净值
  → parse_profile身份检查 / parse_nav数值日期门禁
  → 按来源独立状态 → 摘要卡片 / 展开证据
```

缓存未命中最多四次应用GET，requests连接3秒/读6秒超时，无应用重试，无push2行情请求。超时不是整体硬截止；前端60秒停止等待或离页取消请求，不保证强制中断后端线程。1MB响应大小检查在下载后执行，不是流式带宽上限。

成功/失败都缓存10分钟，避免失败后连点刷新；到期重新读取。失败不把旧数据换日期重发，不回填默认身份。缓存重启清空。当前只有开发时选定可读资料页，没有自动跨供应商切换；两接口属于东方财富体系，不是两个独立供应商。Yahoo未参与、验证状态不变。

未增加SQL、Redis、MQ或包依赖，未修改本机.env。没有新增历史产品档案。

## 验证与限制

- 14项产品离线用例：身份不符、省略闭合、非法净值、未来日、重复日、上海时区、旧净值不算溢价、缓存副本/到期、部分/全部失败、异常脱敏、路由无数据库/AI依赖。
- 全部研究模块离线回归246项通过、1261项排除（非本轮研究离线范围）；前端typecheck及独立目录生产构建通过。构建按项目配置跳过内部类型/静态检查，类型由单独typecheck验证；不声称全仓lint通过。
- 浏览器7项通过：进入页不请求、真实API字段/来源哈希一致、未知口径可见、390/768像素无溢出、部分失败保留其余数据、503清除旧卡片、无JS异常。健康/自选列表为fixture，产品首次来自真实API后冻结；故障是注入，并非供应商真实停机。503带来的网络控制台错误为预期。
- 原导航脚本9项回归通过，主题/新闻/AI为明确fixture，其余使用真实本地只读接口，未调用真实模型。原三维浏览器16项本轮未重跑，未改动三维组件或公式。
- 未验证：管理人一手文件、费率生效日、币种/份额、IOPV、场内实时价格、FX、价差、跟踪误差、全产品覆盖。未调用真实AI、未做迁移/恢复/历史回测。

实时溢价继续为空，不能据此判断哪只当前值得买。后续应先验证官方产品身份、净值与份额、价格时间和可比较的估值口径，再讨论交易成本和溢价；不得将NDX价格指数与基金含分红/汇率收益混用。

## 文件职责

| 文件 | 修改原因 |
| --- | --- |
| services/api/quantagent/research/products.py | 固定来源、纯解析门禁、元数据及缓存 |
| services/api/quantagent/research/routes.py | 新增独立只读端点 |
| services/api/tests/test_research_products.py | 失败/缺口及缓存不伪造成功 |
| apps/web/components/research/NasdaqProducts.tsx | 手动读取、分层卡片与证据 |
| apps/web/components/research/ResearchDashboard.tsx | 产品分区挂载，更新过时说明 |
| apps/web/scripts/verify-nasdaq-products.browser.js | 实际API展示和显式故障注入 |
| README.md、development-guide.md、本记录 | 使用方式、调用链、验证和局限 |

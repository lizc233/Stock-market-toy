import {
  Callout,
  Card,
  CardBody,
  CardHeader,
  Grid,
  H1,
  H2,
  H3,
  Link,
  Pill,
  Row,
  Stack,
  Stat,
  Table,
  Text,
  useCanvasState,
  useHostTheme,
} from "cursor/canvas";

const projectRows = [
  [
    <Link href="https://github.com/Open-Dev-Society/OpenStock">OpenStock</Link>,
    "前端主干",
    "复用 dashboard、动态自选、分组、个股页、TradingView 图表、提醒",
    "移除 MongoDB、Finnhub 主路径、邮件和云任务",
  ],
  [
    <Link href="https://github.com/QiuMoonlit/QuantAgents">QuantAgents</Link>,
    "分析后端主干",
    "复用 FastAPI、SSE、中止、成本统计、A 股 vendor、多智能体流程",
    "增加 MySQL repository、快速分析模式和行情 API",
  ],
  [
    <Link href="https://github.com/akfamily/akshare">AKShare</Link>,
    "国内数据源",
    "复用 A 股、ETF、行业、财务和宏观接口",
    "增加统一字段、缓存、异常检查和多上游降级",
  ],
  [
    <Link href="https://github.com/openbq-org/OpenBB">OpenBB</Link>,
    "未来参考",
    "暂不安装",
    "以后扩展美股和更多付费数据源时再评估",
  ],
];

const decisions = [
  "以 OpenStock 为前端主干，不重新设计 dashboard 与自选结构",
  "以 QuantAgents 为 FastAPI/AI 主干，保留快速和深度两种模式",
  "使用现有 MySQL，移除 MongoDB、SQLite、Redis 与 MQ 依赖",
  "自选支持搜索、增删、排序、标签、命名分组与动态候选池",
  "首发 AI 适配 DeepSeek，并支持自定义 OpenAI 兼容接口",
  "反买指数第二阶段实现，数据来源由用户确认",
];

function Decision({ index, children }: { index: number; children: string }) {
  const theme = useHostTheme();
  const [accepted, setAccepted] = useCanvasState(`revised-decision-${index}`, true);
  return (
    <Row
      gap={12}
      align="center"
      justify="space-between"
      style={{ padding: "10px 0", borderBottom: `1px solid ${theme.stroke.tertiary}` }}
    >
      <Text style={{ margin: 0, flex: 1 }}>{children}</Text>
      <Pill
        active={accepted}
        tone={accepted ? "success" : "warning"}
        onClick={() => setAccepted((value) => !value)}
      >
        {accepted ? "接受" : "待讨论"}
      </Pill>
    </Row>
  );
}

function App() {
  const theme = useHostTheme();
  return (
    <Stack
      gap={24}
      style={{ maxWidth: 1180, margin: "0 auto", padding: 28, color: theme.text.primary }}
    >
      <Stack gap={10}>
        <Row gap={8} wrap>
          <Pill active tone="info">修订版</Pill>
          <Pill>复用 GitHub 项目</Pill>
          <Pill>MySQL</Pill>
          <Pill>动态自选</Pill>
          <Pill>反买指数</Pill>
        </Row>
        <H1>A 股轻量投研系统 · 复用式方案</H1>
        <Text tone="secondary" style={{ maxWidth: 900, margin: 0 }}>
          不再从零搭结构：OpenStock 负责成熟可视化和动态自选，QuantAgents 负责 FastAPI 与 AI 分析，AKShare 负责中国市场数据，MySQL 负责持久化。
        </Text>
      </Stack>

      <Grid columns={4} gap={16}>
        <Stat value="3" label="直接复用的项目模块" tone="success" />
        <Stat value="2" label="快速 / 深度 AI 模式" tone="info" />
        <Stat value="0" label="Docker / MongoDB / Redis" tone="success" />
        <Stat value="1–2 GB" label="目标安装占用，需实测" />
      </Grid>

      <Callout tone="warning" title="已纠正“宝妈指数”定义">
        本方案把它作为社区群体的反向情绪或反买指数，不再解释为母婴消费指标。公开网络没有稳定正式定义，因此公式、来源和阈值必须可配置、可回测。
      </Callout>

      <Stack gap={12}>
        <H2>项目怎么拼，而不是重新造</H2>
        <Table
          headers={["项目", "角色", "直接复用", "必要改造"]}
          rows={projectRows}
          rowTone={["success", "success", "success", "neutral"]}
          striped
        />
        <Text size="small" tone="tertiary">
          依据：OpenStock 已有 watchlist 页面、命名分组、WatchlistTable 和 StockChart；QuantAgents 已有 FastAPI、SSE、多智能体状态、取消和费用统计。
        </Text>
      </Stack>

      <Stack gap={14}>
        <H2>最终运行结构</H2>
        <Grid columns="1fr 1.2fr 1fr" gap={16}>
          <Card size="lg">
            <CardHeader trailing={<Pill size="sm" tone="info" active>界面</Pill>}>
              OpenStock / Next.js
            </CardHeader>
            <CardBody>
              <Stack gap={8}>
                <Text>今日 dashboard</Text>
                <Text>动态自选与命名分组</Text>
                <Text>个股 / ETF 详情页</Text>
                <Text>TradingView K 线与 ECharts 热力图</Text>
                <Text>分析进度和报告</Text>
              </Stack>
            </CardBody>
          </Card>

          <Card size="lg">
            <CardHeader trailing={<Pill size="sm" tone="success" active>核心</Pill>}>
              QuantAgents / FastAPI
            </CardHeader>
            <CardBody>
              <Stack gap={8}>
                <Text>行情、搜索、自选 API</Text>
                <Text>AKShare 数据与规则引擎</Text>
                <Text>快速单次 AI 分析</Text>
                <Text>深度多智能体 SSE</Text>
                <Text>反买指数与回测</Text>
              </Stack>
            </CardBody>
          </Card>

          <Card size="lg">
            <CardHeader trailing={<Pill size="sm" tone="warning" active>持久化</Pill>}>
              MySQL
            </CardHeader>
            <CardBody>
              <Stack gap={8}>
                <Text>自选、分组、排序与标签</Text>
                <Text>行情快照与有限历史缓存</Text>
                <Text>AI 输入、报告与费用</Text>
                <Text>情绪来源与样本</Text>
                <Text>反向信号验证结果</Text>
              </Stack>
            </CardBody>
          </Card>
        </Grid>
      </Stack>

      <Stack gap={14}>
        <H2>动态自选不是写死代码列表</H2>
        <Grid columns="1fr 1fr" gap={18}>
          <Stack gap={8}>
            <H3>人工自选</H3>
            <Text>搜索 A 股或 ETF 后即时添加、删除和拖动排序。</Text>
            <Text>支持银行、红利、宽基、纳指 QDII 等多个命名分组。</Text>
            <Text>支持标签、备注、关注价与风险偏好。</Text>
          </Stack>
          <Stack gap={8}>
            <H3>动态候选池</H3>
            <Text>保存筛选规则，每次刷新自动生成候选，不直接加入固定自选。</Text>
            <Text>示例：银行股息率与 PB、ETF 溢价和流动性、行业相对强度。</Text>
            <Text>用户确认后再“钉住”到自选，避免列表每天失控变化。</Text>
          </Stack>
        </Grid>
      </Stack>

      <Stack gap={14}>
        <H2>可视化直接沿用成熟设计体系</H2>
        <Grid columns={3} gap={16}>
          <Card>
            <CardHeader>市场总览</CardHeader>
            <CardBody><Text tone="secondary">状态与风险卡片、行业矩形树图、涨跌广度、成交结构。</Text></CardBody>
          </Card>
          <Card>
            <CardHeader>自选与候选</CardHeader>
            <CardBody><Text tone="secondary">响应式表格、标签筛选、收益与回撤、相对基准强弱曲线。</Text></CardBody>
          </Card>
          <Card>
            <CardHeader>个股与 ETF</CardHeader>
            <CardBody><Text tone="secondary">TradingView K 线、技术指标选择、ETF 溢价风险和 AI 报告分栏。</Text></CardBody>
          </Card>
        </Grid>
        <Text size="small" tone="tertiary">OpenStock 提供页面骨架、组件和交互；ECharts 按需引入行业热力、广度、回撤和反买指数图表。</Text>
      </Stack>

      <Stack gap={14}>
        <H2>宝妈反买指数：双信号展示</H2>
        <Grid columns={4} gap={16}>
          <Stat value="+82" label="群众情绪分：极度看多" tone="warning" />
          <Stat value="0.76" label="拥挤度：高度一致" tone="warning" />
          <Stat value="0.72" label="来源可靠度：历史适合反买" />
          <Stat value="−45" label="反向信号：偏空观察" tone="danger" />
        </Grid>
        <div
          style={{
            padding: 16,
            border: `1px solid ${theme.stroke.secondary}`,
            borderRadius: 8,
            background: theme.fill.tertiary,
            fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
            fontSize: 13,
            lineHeight: 1.8,
          }}
        >
          反向信号 = −群众情绪分 × 拥挤度系数 × 来源可靠度
        </div>
        <Text tone="secondary">
          AI 只负责批量判断内容涉及哪个标的、方向和情绪强度；公式、阈值、样本与回测由程序保存。没有验证的来源只显示观察值，不进入主评分。
        </Text>
      </Stack>

      <Callout tone="info" title="需要你补充的反买指数来源">
        实施第二阶段前，需要明确观察哪些网站、账号、社群公开内容或导入文件。若目标需要登录或禁止抓取，改用手工导入、RSS 或合规搜索 API，不绕过权限。
      </Callout>

      <Callout tone="warning" title="开源许可证边界">
        OpenStock 是 AGPL-3.0，本地自用最简单，对外提供修改版需履行相应开源义务。QuantAgents 当前未检测到明确许可证，正式复制或修改前应确认作者授权；否则只研究结构、调用独立服务或重新实现必要适配层。
      </Callout>

      <Stack gap={14}>
        <H2>交付顺序</H2>
        <Table
          headers={["阶段", "直接复用", "完成结果"]}
          rows={[
            ["1 · 主系统", "OpenStock + QuantAgents + AKShare", "动态自选、MySQL、可视化、行情、快速/深度 AI"],
            ["2 · 反买指数", "QuantAgents 情绪分析能力", "来源管理、双分数、反向阈值、历史验证"],
            ["3 · 扩展", "OpenStock 提醒与 OpenBB 适配思想", "行业提醒、美股供应商、回测优化"],
          ]}
          rowTone={["success", "info", "neutral"]}
        />
      </Stack>

      <Card size="lg">
        <CardHeader trailing={<Pill size="sm" tone="info" active>点击切换</Pill>}>
          修订后的确认项
        </CardHeader>
        <CardBody>
          <Stack gap={0}>
            {decisions.map((item, index) => (
              <Decision key={item} index={index}>{item}</Decision>
            ))}
          </Stack>
        </CardBody>
      </Card>

      <Callout tone="success" title="确认后的第一步">
        浅克隆 OpenStock 与 QuantAgents，建立裁剪清单和 MySQL schema，再跑通“搜索标的 → 加入自选 → AKShare 行情 → 个股图表 → 手动 AI 分析”的首条完整链路。
      </Callout>
    </Stack>
  );
}

export default App;

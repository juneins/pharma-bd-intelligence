# pharma-bd-intelligence

面向创新药资产的商务拓展（BD）情报 Skill：给定一个在研药物资产，用公开的管线数据、历史交易、企业战略和意向信号，反向找出最可能引进、收购、联合开发或投资它的企业，并输出带来源的买方名单、BD Mapping 和接洽策略。

这是给 AI Agent 用的 Skill（`SKILL.md` 是入口），不是独立软件。脚本只依赖 Python 3.10+ 标准库。

## 安装

- **Claude 桌面端 / 网页端**：在技能设置里上传 `pharma-bd-intelligence.skill`（本质是 ZIP）。是否允许添加自定义技能取决于你所在组织的设置。
- **Claude Code**：解压到 `~/.claude/skills/pharma-bd-intelligence/`（个人）或项目内 `.claude/skills/pharma-bd-intelligence/`。
- **其他支持 Agent Skills 规范的环境**：解压后把目录放到该环境的 skills 路径下。

验证安装：

```
cd pharma-bd-intelligence
python3 -m unittest discover -s scripts/tests        # 应全部通过
python3 scripts/validate_run.py --run examples/obesity-nextgen
```

## 怎么用

直接对 Agent 说需求即可，例如：

- "我们有一款在研减重药，对标替尔泊肽，帮我找最可能引进它的药企。"
- "Our Phase 2 amylin analogue needs a Greater China partner. Who should we approach?"
- "上个月跑过一次买方分析，更新一下，看看有什么变化。"

Agent 会按 `SKILL.md` 的八个步骤执行：检查环境 → 建资产档案 → 建候选池 → 四个模块采集证据 → 合并校验 → 评分 → 生成报告 → 增量比对。

## 目录

```
SKILL.md                      入口：规则与工作流
config/scoring.json           评分权重、预设、封顶规则、可信度参数（可改）
data/deals_seed.json          肥胖/代谢领域交易种子库（2023-2026，42 笔，带来源）
references/                   按需加载的参考文档
  schemas.md                  所有数据文件的格式约定
  data-sources.md             数据源目录与"取数阶梯"
  pharma-bd-methodology.md    BD 分析方法
  buyer-intent-signals.md     意向信号分级
  scoring-methodology.md      评分模型说明
  obesity-market-framework.md 肥胖/代谢领域框架
scripts/
  collect_clinical_trials.py  ClinicalTrials.gov API v2 采集与按公司聚合（支持时间点截断）
  normalize_company_names.py  公司名归一
  deduplicate_evidence.py     合并买方档案、证据去重编号
  validate_run.py             按数据约定校验一次运行
  score_buyers.py             买方评分模型
  generate_report.py          生成 Markdown / HTML 报告和 BD Mapping 气泡图
  export_pdf.py               用本机 Chrome/Edge 把 HTML 报告导出为 PDF（可嵌入指定字体）
  diff_runs.py                Opportunity Radar：两次运行的差异
  backtest.py                 历史回测
  tests/                      单元测试（合成数据）
templates/                    资产档案、买方档案、报告骨架
evals/                        行为测试用例与评估方法
examples/obesity-nextgen/     一次完整的真实运行（新一代减重药测试案例）
```

## 数据源

只用公开数据就能完成基础分析：ClinicalTrials.gov、PubMed、openFDA、SEC EDGAR、港交所披露易、巨潮资讯、公司公告与财报，加网页检索。

需要订阅或密钥的数据库（Cortellis、Pharmaprojects、Evaluate、医药魔方、丁香园 Insight、PitchBook、GlobalData、Bombora、6sense、Semrush/Ahrefs、Google Keyword Planner 等）都是**可选连接器**：没接入时 Skill 会明确说"未连接"，不会假装有数据。Google Trends 和百度指数没有稳定的免费官方接口，支持导入你自己导出的文件。

**网络受限环境**：有些云端沙箱的命令行访问不了 `clinicaltrials.gov` 等主机，采集脚本会以退出码 2 结束并提示替代办法（MCP 连接器、用浏览器取数后 `--from-raw`、网页检索、上传文件）。详见 `references/data-sources.md`。

## 评分模型

七个维度加权（战略匹配 20、管线缺口 20、技术互补 15、历史交易偏好 15、近期意向 15、资金实力 10、地域与商业化 5），输出 0-100 的机会评分和独立的证据可信度。要点：

- 缺失数据记为 Unknown，从权重中剔除后重新归一，同时拉低可信度；已知维度权重不足 60% 的公司只列出、不排名。
- 负面因素显式扣分（每级 4 分，封顶 20 分）。
- 资产机制未披露时"技术互补性"为 Unknown；用 `--scenario` 按差异化假设做情景重排。
- 证据全部指向仿制药/生物类似药的公司，在创新资产评分中被封顶（`basis_caps`）。
- 评分是相对排序，不是经过校准的成交概率。

权重、预设和阈值都在 `config/scoring.json`，也可以用 `--preset` 或 `--weights` 临时覆盖。

## 保密

资产档案分两区：`public_description` 可用于构造外部检索；`confidential` 下的结构、序列、靶点细节、临床数据和专利策略只留在本地，未经明确授权不进入任何外发请求。

## 已知局限

- 意向信号、战略匹配等评分是依据评分表做的分析判断，不同分析者会有差异。
- 回测样本只有几十笔，结论是方向性的；见 `evals/evaluation-methodology.md`。
- ClinicalTrials.gov 聚合只按牵头申办方统计，合作方或学术机构牵头的试验会漏掉。
- 交易种子库以 2023-2026 年为主，2018-2022 年尚未补全；其中 14 笔 2026 年交易目前只有单一汇总来源，使用前应核对原始公告。
- 采集脚本的联网路径是对照 API 文档和真实响应样本写的，在本包制作环境里无法直连 ClinicalTrials.gov，联网调用未实测。

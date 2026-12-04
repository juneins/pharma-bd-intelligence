# 本次运行的已知问题（2026-12-04）

这是 Skill 在"新一代减重药"测试案例上的第一次真实运行。独立复核发现以下问题，尚未解决，使用前请留意。

## 覆盖不全

- 公开检索额度在本轮用尽。86 家公司中 17 家未完成研究，只有由交易库自动推导的部分档案，未参与排名：
  Roche、AstraZeneca、Merck & Co、AbbVie、Amgen、Novartis、Regeneron、Biogen、Vertex、Organon、Sandoz、Daiichi Sankyo、Salubris、Tonghua Dongbao、Zai Lab、Akeso、Hisun。
- 另有 22 家因已知维度权重不足 60% 而未排名。
- 财务能力、商业化覆盖两个维度只有不到一半公司有证据；官方 BD 联系渠道只找到 7 家。
- 交易库 42 笔，集中在 2023-2026 年；2018-2022 年的线索（如 Lilly–Chugai、Lilly–Innovent、Novo–Emisphere、Merck–Hanmi）未能核实，未收录。

## 需要核对原始来源

- 14 笔 2026 年交易只有一个汇总页面作为来源（deals.json 的 notes 中已标注）。
- Pfizer–Metsera 的首付款和总额是媒体报道的近似值。
- 28 条证据只依据标题，未读到正文。
- 文件之间不一致的交易信息：
  - Menarini–Gan & Lee：deals.json 为 2026-08-10、首付 7,200 万美元；buyers.json 中 Menarini 档案为 2026-09、6,200 万欧元；Gan & Lee 档案为 2026-09-05。
  - Lilly–Nimbus：日期 2026-01-06 与 2026-01-07；5,500 万美元在一处记为近期付款，另一处记为首付款。
  - Madrigal–Ribo：2026-02-11 与 2026-02-01。Madrigal–Arrowhead：2026-05-05 与 2026-05-01。
  - Novo–Kallyope：一处记为合作，另一处记为资产购买。
  - Kailera（Hengrui 新设公司）：milestones_usd_m 为 200，但 60.1 亿美元总额中约 57 亿为销售里程碑。

## 评分口径

- Menarini、Eurofarma、Cipla 的排名主要来自各自的一笔交易，同一事件被计入多个维度，得分偏高。
- 校验器提示 8 家公司有"单一来源支撑三个及以上维度"的情况，其中 Neurocrine Biosciences（第 7 名，六个维度出自同一篇新闻稿）和 Alnylam（第 12 名，四个维度）排名因此不可靠。
- 37 个"1 分"评级的依据是"有限检索下未发现"，按修订后的规则应区分"查过没有"和"未查"（Unknown）。Sanofi 有两条中等信号，按评分表可能应为 3 分。
- 10 条意向证据缺少强度标注（校验器已告警）。

## 回测

- 41 家公司没有营收数据（包括 Roche、Menarini、Zealand 等实际买方），在规模基线中排在最后，所以"相对规模基线的提升"被高估，不能直接引用。
- 关注度代理是 2026-12-04 当天下载的 PubMed 按年发文量，只是近似的时间点数据；它在全部交易上表现最好，是因为 Novo Nordisk 和 Eli Lilly 发文最多且是 14 笔交易的买方，剔除这两家后与规模基线无差别。
- 样本 32 笔（剔除龙头后 18 笔），结论只是方向性的。

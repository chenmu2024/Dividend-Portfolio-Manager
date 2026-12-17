# 长期收息资产管理系统 V5（研究引擎）

个人使用的 A 股及 ETF 研究工具，零固定费用目标，不连接券商、不自动交易。下载仓库或解压项目后双击 index.html；个人交易、分红、成本与资产目标仅保存在本地。迁移版本前先导出旧版个人 JSON，再导入新版。

## 现状
- V4 独立 HTML、公开行情引擎、分红和财务初筛、专项研究模块。
- 银行、分红质量、ETF 专项研究目前需要导入经核对的数据。
- 未取得真实全市场快照；在线数据、单位及财报覆盖率尚待验收。
- 不将合成数据当行情，不将研究筛选作为买入指令。
- 不上传个人持仓、券商信息、交易记录或私人备份。
- V4 核心源码及 33 项逻辑测试已迁入仓库；浏览器回归已加入仓库（以合成记录测试，见 [验收范围](docs/browser-acceptance.md)）。自动定时更新仅在真实数据联调通过后启用。

## 本地公开数据更新
Python 3.11+：安装 requirements.txt，运行 python update_market.py，再在公开数据筛选页面导入 data/market.json。默认十个已过结算观察期的财年；保留分红原始比例，未确认单位不转换每股分红。报告期之外特别分红、复权及历史时点数据尚不完整。

## 开发与验收
运行 python -m unittest -v test_engine、node test_frontend.js、node test_special.js。
尚待验收：完整在线行情和研究覆盖、定期维护与其数据许可。不要把个人台账提交到仓库；控制 Actions 免费额度，不启用付费服务。

数据接口：https://github.com/akfamily/akshare

## V5 研究模块
[分析引擎使用说明](docs/V5-analytics.md)。新增估值经验分位、ETF披露持仓重合度和连续月度含息净值回测。当前为CLI，未接入前端。
真实数据联调记录：2026-12-15，运行 49511208732，在东方财富 push2 股票行情入口失败（AKShare Push2RateLimitError）；没有生成或发布快照。显式限流立即停止，不重试。后续应验证独立数据源，不能以缺失估值冒充零值。月度自动更新仍未启用。

## V5.2
新浪股票基础行情 5581 条、ETF 359 条，BaoStock 五只股票历史估值小样本已通过真实接口验收。仍不是完整市场快照。新增财务接口验证和[本地研究数据缓存](docs/local-data-cache.md)，不公开提交原始行情或私人持仓。正式月度运行暂不启用。

## V5.5 浏览器研究报告
独立 index.html 新增 V5研究报告页，可本地导入 valuation-probe、research_report、ETF验收及 analytics_v5 的 overlap/backtest JSON。报告只在当前会话显示，未独立验证的结果不会转成真实个人持仓或买入指令。支持类型和已验收范围以对应浏览器文档为准。现有独立 V7.5 CLI 日度结果不是网页导入格式。

## ETF 只读研究摘要 · 2026-12-17
在首页进入「V5研究报告」→「查看已整理的 ETF 研究摘要（只读）」，或打开 [版本化研究页](research-summary-2026-12-17.html)。整包可离线查看，不读取或修改用户实际持仓、交易、分红和备份，不请求在线行情。

- 双基金 1,109 日较短窗口与 1,212 日暂行五年试算，分别比较现金留存及到账后自行再投。五年输入仍有官方证据缺口；净值和分数份额是模拟口径，不是实盘或投资建议。
- 收录三基金 95 个月（20 种策略与 3 档成本）与九基金 21 组 × 2 的历史作业结果。均来自已运行的公开 GitHub 日志，按原口径标作暂定，不是独立核准的正式结果。
- 本页由共享的固定汇总数据生成，不在网页计算收益。维护时运行 python scripts/render_research_summary.py 生成，运行 python scripts/render_research_summary.py --check 检查同步。不要手改生成页，也不提交原始净值或个人交易数据。


### CLI 的三个不同口径
- `python portfolio_daily_v74.py` 仍按原默认窗口（2025-02-28 至 2026-11-30）获取公开净值并在除息日记账。可成对指定 `--start YYYY-MM-DD --end YYYY-MM-DD` 缩小窗口；端点必须有净值，不移动日期。导出新增口径和证据标注，原组合结果计算不变。
- `python portfolio_daily_v74.py --settlement-snapshot 1109`（或 `1212`）只打印同一固定汇总，离线、不下载原始数据。前者是较短已核窗口，后者是暂定完整窗口，不能把已打印当成重新回算。
- `python portfolio_daily_v74.py --settlement-replay-1109 PRIVATE_DIRECTORY` 只重算与校验值一致的已有输入快照，在本机运行；不接受未核日期或缺失净值，也没有 1,212 日正式回算开关。原始输入不随仓库分发。

沪市预定交易日据上交所年度休市公告：[2022](https://www.sse.com.cn/disclosure/dealinstruc/closed/c/c_20211220_5663057.shtml)、[2023](https://www.sse.com.cn/disclosure/dealinstruc/closed/c/c_20221227_5714459.shtml)、[2024](https://www.sse.com.cn/disclosure/dealinstruc/closed/c/c_20231226_5733941.shtml)、[2025](https://www.sse.com.cn/disclosure/dealinstruc/closed/c/c_20241223_10767110.shtml)、[2026](https://www.sse.com.cn/disclosure/dealinstruc/closed/c/c_20251222_10802510.shtml)。2021 只使用 11 月 30 日至年末。预定交易日与每只基金的官方分红、份额及净值覆盖不是同一种证据。


### 官方公告快照（本地核对）
[两只 ETF 的来源清单和更新步骤](docs/official-etf-source-cache.md) 记录公告链接和必要事实。独立命令 `python settlement_source_cache.py validate` 不请求网络，也不改变上面的研究结果。公告快照缺项不等于零分红或零拆分。


## 股息候选研究池（2026-12-17）
用户提供的 [候选配置](data/research_universe.json) 补齐了 12 只股票与 7 只 ETF 的研究目录。标的身份、指数标签、税务说明、配置示例及筛选参考是原始研究口径，不视为最新独立核验、投资建议或正式买入名单。研究用的三态检查、历史估值分位和实验行情样本与既有 candidate_gate 独立运行；缺证一律待核，无法形成正式通过。样本使用 mode=sample，仅写入 market-sample.json，不覆盖或伪装为生产行情。新增新浪 JSONP 探针仅限手动实验，未完成真实接口验收，不启用定时监控或邮件。

本地验证：`python -m unittest discover -v`（不需要私人历史净值快照；对应私有数据测试会明确跳过）。参见 [附件合并说明](ATTACHMENT-REVIEW.md) 和 [候选证据核验契约](candidate-gate.md)。

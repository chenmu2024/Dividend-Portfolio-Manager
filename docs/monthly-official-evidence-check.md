# 双 ETF 官方证据月检（未启用自动化）

这是可人工触发的**只读月检演练**，不是市场数据自动更新。只看 511010、512890 的有限公开公告和人工提供的下载收据；没发现新资料或没有收据，都不能推断零分红、零拆分、行情没变化或已覆盖整个区间。它不连网、不修改快照、不上传文件、不发通知、不发布、不交易。

## 为什么用这一条入口

当前 18 个既有 GitHub Actions 中，7 个只手动触发，11 个还在指定 push 时运行，没有 schedule 或 contents 写权限。市场探测、估值、持仓穿透和日度回测不选入月检：它们可能请求第三方数据，且许可没明确前不能发布原始输出。将来需要 CI 验证时，以现有 Portfolio regression 的公开只读回归作为最窄边界；其 live 作业仍由私库条件和显式选择保护。本次没有修改、运行或新增工作流。

月检只复核现有公告清单和已独立核过的原件散列；可使用仓库 V1 或本机现行证据状态。不读资金、持仓、净值或个股证据卡。官方新资料发现与原件核验仍由维护人完成，未找到可稳定、合规、自动发现并验证新原件的完整来源。确有新资料时，用[手工公告暂存与批准流程](official-etf-source-cache.md)另做复核。**不能把月度检查称作无人值守更新。**

## 本地演练

未提供收据只能列出已知公告和未检查状态：

    python monthly_official_evidence_check.py --dry-run --month 2026-12

有本月收据时，分别指定 --receipts（收据 JSON）、--source-dir（明确保存原件的本地目录），可选 --store 指向既有的本地接受快照。来自网络的资料必须由维护人从发布方自行取得、验证公开访问及许可。示意 JSON（只是格式例子，不声称本月实际有失败）：

    {
      "schema": "dpm-official-monthly-receipts/1",
      "month": "2026-12",
      "entries": [{
        "url": "https://st.gtfund.com//GSGG/2026/09/15/842733825427.PDF",
        "fund": "511010",
        "published_on": "2026-09-15",
        "checked_on": "2026-12-17",
        "transport": "download_failed",
        "file": null,
        "sha256": null
      }]
    }

最多 12 条；只接受两只基金、合规官方路径及本月检查日期。下载失败写 download_failed，官方人工查询没给可用原件写 no_document_reported，成功保存才填 saved、文件名（不允许任意路径）和核过的 SHA-256。校验通过且属于支持的现金公告才使用免费的 Poppler pdftotext 读取；没有工具或空表都报告解析失败，不把结果记成零。下载失败、无材料、文件缺失、散列校验失败、来源字节变化、同条公告无变化以及新资料待审核均分开。从报告中可追到官方 URL、日期、散列和事件标识，但不能看到 PDF 正文、本地原件路径、金额或账户。未到发放日、超出研究截点或条款冲突都不进入现用版本。

执行成功不等于资料完整：official_coverage_complete 始终为 false，退出码 0 不作数据通过标记。月检从不替换旧版或输出可直接发布的更新。审核通过后，仍须人工使用现有 validate 与 promote 命令。只在真实来源及许可具备后才考虑进一步自动化。

## 免费条件与调度风险

截至 2026-12-17，[GitHub 官方账单文档](https://docs.github.com/en/billing/concepts/product-billing/github-actions#included-compute-usage-and-storage)显示公共仓库用标准 GitHub-hosted runner 免费，大型 runner 在公共仓库也收费；GitHub Free 私库每月含 12 美元的计算用量和 500 MB artifact 存储，不能将其当作固定分钟或本账户保证余额。演练不启用 runner、不采购、不保留 artifact。这里是按上述日期核对的平台条件，不承诺未来规则、账户剩余额度或任务总费用；将来接入前应再次核对，不在预算内就保持离线。若未来另获授权再设定时，[GitHub 触发说明](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)说明定时仅从默认分支运行，可能延误或被丢弃；公共仓库 60 天无活动会自动停用。不承诺全天运行或严格准时。

本地复验：python -m unittest -v test_monthly_official_evidence_check

## 从哪里拉新

优先走[上交所最新基金公告](https://www.sse.com.cn/disclosure/fund/announcement/)的公开代码筛选；可从[511010](https://www.sse.com.cn/assortment/fund/list/etfinfo/basic/index.shtml?FUNDID=511010)与[512890](https://www.sse.com.cn/assortment/fund/list/etfinfo/basic/index.shtml?FUNDID=512890)专页的“相关公告”复核。记录已经完成加载、显示对应基金的列表日期区间和实际链接；只有标题/日期不同或原件字节异常才打开核对，招募书、指数调整和做市不是直接的现金或拆分证据。清空结果、页面只回模板或网络超时，一律待核，不能当整期无公告。新原件属研究截止日之外或尚未到发放日，同样不进入活跃快照；不据搜索摘要确认到账或补前期数据。

[上交所说明](https://www.sse.com.cn/home/legal/)允许遵守条件的非商业浏览与下载；这不代表商业再分发许可。当前没有核实可用的官方基金公告 RSS 或文档化自动推送，也没有证明常用 GitHub runner 能稳定加载此动态公告页，所以只沿用正常公开网页查看、人工保存，再用此处只读入口复核。没有官方证据时不推进证据版本，不安排定时。

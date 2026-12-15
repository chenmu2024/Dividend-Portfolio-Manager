# V5 研究计算模块（CLI）

仅处理经核实的历史数据，不自动下单、不输出买入信号。使用 Python 3.11+ 标准库。
运行：
- python analytics_v5.py valuation input.json
- python analytics_v5.py overlap input.json
- python analytics_v5.py backtest input.json
- python -m unittest -v test_analytics_v5

输入顶层 mode 为 verified 或 fixture（测试），source 为可追溯来源，asof 为 YYYY-MM-DD。verified 表示输入者确认来源，不是程序自动认证。比例统一为小数（4% 写 0.04）。
估值：metric=pe/pb/dividend_yield，basis 指定一致的统计口径，current 当前值，history=[{date,value}]。排除非正数和缺失值，拒绝未来日期和重复观察；至少24个有效观测且跨度两年才输出经验分位。非等频采样可能偏倚，历史分位不是内在价值。
穿透：funds=[{id,date,source,allocation,holdings:[{code,industry,weight}]}]。weight 按基金净值，allocation 按组合净值；同一日期及行业分类。重合权重为共同股票较小权重之和，只代表已披露股票的下界；未知残余单列，不假定为现金，不支持嵌套基金穿透。
回测：basis=total_return_nav；initial、monthly_contribution、weights、rebalance=monthly/annual/never；returns=[{month:"2025-01",returns:{资产ID:小数收益率}}]。完整连续月份，拒绝当前月及未来月份。月初投入、按目标比例分配新增资金，按指定频率再平衡；未计交易费用和税，基金费已反映在净值收益中。时间加权收益剔除新增资金影响；月末最大回撤不是日度最大回撤。无历史估值择时、无幸存者偏差控制的个股回测。当前尚无真实历史序列自动导入，未接入浏览器界面，不应据合成测试结果做投资判断。

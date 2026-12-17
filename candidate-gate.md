# 股息候选证据核对（v1，本地 CLI）
基线：Dividend-Portfolio-Manager main 42a5c0709f5563f96d8648920a5fbd8964fbf536。独立入口，不改台账、既有回测、自动化和网页。不需要第三方库、账号或网络。它检查研究条件，不分配资金，不从报价发出买卖信号。

    python -B candidate_gate.py candidate-gate.synthetic.json
    python -B -m unittest -v test_candidate_gate

合成示例以不可用的 example.invalid 域名和虚构代码测试；0.50 元的假设历史已发额和 5% 的假设用户规则只用来覆盖数学边界。真实证据和规则必须另外填写，系统没有默认阈值。不得把示例直接用于真实资产。

## 输入契约
- 顶层：schema 值 candidate-gate/v1、as_of（核对日）、candidate、policy。示例使用 fixture_only: true，输出会醒目标识 synthetic_fixture。可选的 expected_price_session 和 strict_price_session 见下文。数字可为数值或普通十进制字符串，比例用小数（例如 0.05 为 5%），金额均人民币，日期 YYYY-MM-DD，时效规则为日历日。
- candidate.code 六位字符串；candidate.type 为 etf 或 stock。stock.industry 为 non_financial 或 bank；其余金融类单独研究。目前未把资产大类作为投资风险评级。
- 每个证据对象带 basis、as_of（观察日期）、published_on（来源信息在何时可用）、source_url（实际 HTTPS 原件）、verification: verified。verified 是录入者已对原件核验的声明，本工具离线不鉴真。未来来源、已过时、类型错、数值异常或未核一律不形成“条件满足”。

### 通用
- quote：basis 必须为 exchange_close_cny_per_share，value 单位元/股（份）。ETF 官网净值不是成交收盘价。设置 max_quote_age_days（0–10 日内自设，严格上限断绝把几周/几月前的旧报价作为当前条件；估值相同）。
- dividend：gross_cash_paid_per_share_trailing_12m，value 为过去整 12 个月已经实施发放的税前元/股（份）；start 与 end 含两端，end 与证据观察日一致。需 coverage_complete=true、only_implemented=true、same_share_basis=true、share_basis_as_of 等于报价观察日。日历年迄今、财年归属、仅公告计划发放都不等于这个窗口。拆分前后应先核对并统一每份口径。设置 max_dividend_age_days 与严格正的 min_cash_paid_cny_per_share；确证零是“观察”，缺证绝不填零。
- 明示 target_history_cash_yield；纯算术参考价为过去 12 个月同口径已发金额 / 目标历史现金率。对应比较使用未舍入的乘法；界面数字向下截取 4 位。结果不是未来分红、实际入场点或估计内在价值。

### 按标的
- ETF：etf_scale（fund_net_assets_cny，使用基金净资产而不是管理公司数据），显式 max_etf_scale_age_days、min_etf_scale_cny；不适用企业 PE、PB、利润、经营现金流，不默认证明跟踪、集中度、流动性或长期稳定。
- 非金融股票：financials（consolidated_audited_annual，观察日在同一已核的最近审计财年结尾）中的 net_profit_cny（归母）、operating_cash_flow_cny 与 liabilities_to_assets；利润和经营现金流须为正，另按用户配置 max_financial_age_days、max_liabilities_to_assets。valuation 与报价同一天，明确 pe_ttm 或 pb_latest_report，设置 valuation_method、max_valuation_age_days、max_valuation_multiple。亏损下非正 PE 无效，不表示便宜。分红或盈利连续性/跨年稳定性本版未判断。
- 银行：financials 同为已核审计年报，用 cet1_ratio、npl_ratio，设置 min_cet1_ratio、max_npl_ratio、max_financial_age_days，按用户规则而非监管线；估值本版仅 pb_latest_report。正利润仍可单独展示但不替代资本和不良率证据。
- 历史估值分位模型本版禁止参与：启用 historical_percentile_model 得到待核。后续要先确定窗口、最少观测数、收盘与财报披露对齐、版本来源、异常与复权口径及缺证时的降级方式。

## 指定最新已收盘交易日
- 临时研究可省略 expected_price_session；仍按报价日期时效筛查，但输出 price_session.daily_review_eligible 始终为 false。
- 日核对接入应同时提供 strict_price_session: true 和 expected_price_session（该市场最新**已收盘**交易日，由调用者根据可信的交易所日历与收盘状态提供）。没有该字段、日期无效/比核对日晚、报价观察日不完全一致均硬停；即使星期五报价距星期一只有三天，已知星期一收盘后也不能用星期五代替。同时保留报价日期的时效上限，不猜休市、跨周末或停牌。
- 字段即使在非严格档被显式提供，也要求日期完全一致，但非严格档依然不能进入日核对。合成测试即便完全匹配亦不能进入日核对。price_session 只是调用者提供日期的一致性与资料完整性状态；程序不核实交易所日历，不发送消息、不监控和不生成交易信号。

## 输出
每个判断均有理由。只要一项必需信息待核就是“资料不足”，不会把缺证或坏数据说成已通过；资料齐全但不满足规则是“观察”；“条件满足”只表示符合所填条件，不建议买入或卖出，不下单。输入解析或契约级失败退出码为 2，不产生结果。没有授权许可，不转载行情序列或真实交易、账户数据。

## 个人核对与后续接入
可在来源条款允许的范围内打开交易所、基金管理人或发行人的公开原件，做个人手工核对，只在本机输入授权资料。自动行情供应、自动再分发许可和交易日历可用性尚未验证；不要将能够浏览公开网页视为自动化或再发布许可。合成临界值仅检验数学逻辑；不输出交易建议，不提供任何真实标的价格或订单。

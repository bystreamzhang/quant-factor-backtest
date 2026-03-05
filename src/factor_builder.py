"""
因子构建模块：构建价值、动量、波动率、换手率因子
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

import numpy as np
import pandas as pd
from data_fetcher import query_df, get_monthly_end_dates


def winsorize_mad(series, n=5):
    """MAD法去极值"""
    median = series.median()
    mad = (series - median).abs().median()
    upper = median + n * 1.4826 * mad
    lower = median - n * 1.4826 * mad
    return series.clip(lower, upper)


def standardize(series):
    """z-score标准化"""
    return (series - series.mean()) / series.std()


def build_factors():
    """
    构建月度截面因子数据
    返回: DataFrame，columns = [date, code, value, momentum, volatility, turnover, forward_ret]
    """
    # 获取所有日线数据
    daily = query_df("""
        SELECT code, date, close, turnover_rate
        FROM stock_daily
        ORDER BY code, date
    """)
    daily["date"] = pd.to_datetime(daily["date"])
    daily = daily.sort_values(["code", "date"])

    # 计算日收益率
    daily["ret"] = daily.groupby("code")["close"].pct_change()

    # 获取月末日期
    month_ends = get_monthly_end_dates()
    month_ends = pd.to_datetime(month_ends)

    all_factors = []

    for i in range(1, len(month_ends) - 1):
        date = month_ends[i]
        next_date = month_ends[i + 1]
        prev_start = date - pd.Timedelta(days=40)  # 回溯约20个交易日

        # 截取窗口数据
        window = daily[(daily["date"] > prev_start) & (daily["date"] <= date)]
        future = daily[(daily["date"] > date) & (daily["date"] <= next_date)]

        if window.empty or future.empty:
            continue

        factors = pd.DataFrame()
        factors["code"] = window["code"].unique()
        factors["date"] = date

        # 1. 价值因子：用收盘价的倒数作为代理（实际应用PB倒数，但akshare日线无PB）
        # 这里用换手率低 => 价值股的代理
        last_close = window.groupby("code")["close"].last()

        # 2. 动量因子：过去20日收益率
        def calc_momentum(g):
            if len(g) < 5:
                return np.nan
            return g["close"].iloc[-1] / g["close"].iloc[0] - 1
        momentum = window.groupby("code").apply(calc_momentum, include_groups=False)
        momentum.name = "momentum"

        # 3. 波动率因子：过去20日收益率标准差
        volatility = window.groupby("code")["ret"].std()
        volatility.name = "volatility"

        # 4. 换手率因子：过去20日平均换手率
        turnover = window.groupby("code")["turnover_rate"].mean()
        turnover.name = "turnover"

        # 5. 前瞻收益率（下月收益率，用于IC分析）
        def calc_forward_ret(g):
            if len(g) < 2:
                return np.nan
            return g["close"].iloc[-1] / g["close"].iloc[0] - 1
        forward_ret = future.groupby("code").apply(calc_forward_ret, include_groups=False)
        forward_ret.name = "forward_ret"

        # 合并
        factors = factors.set_index("code")
        factors["momentum"] = momentum
        factors["volatility"] = volatility
        factors["turnover"] = turnover
        factors["forward_ret"] = forward_ret
        factors = factors.dropna()

        if len(factors) < 20:
            continue

        # 去极值 + 标准化
        for col in ["momentum", "volatility", "turnover"]:
            factors[col] = winsorize_mad(factors[col])
            factors[col] = standardize(factors[col])

        # 反转因子：波动率取负（低波动异象）
        factors["volatility"] = -factors["volatility"]
        # 反转换手率（低换手率 => 价值特征）
        factors["turnover"] = -factors["turnover"]

        factors = factors.reset_index()
        all_factors.append(factors)

    result = pd.concat(all_factors, ignore_index=True)
    print(f"因子构建完成: {len(result)} 条记录, 覆盖 {result['date'].nunique()} 个月")
    return result


if __name__ == "__main__":
    factors = build_factors()
    print(factors.head(10))
    print(factors.describe())

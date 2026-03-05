"""
因子分析模块：IC分析、分层回测
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

import numpy as np
import pandas as pd
from scipy import stats


def calc_rank_ic(factors, factor_name):
    """
    计算单因子的Rank IC序列
    Rank IC = Spearman(因子值排名, 下期收益排名)
    """
    ic_series = []
    for date, group in factors.groupby("date"):
        if len(group) < 20:
            continue
        corr, _ = stats.spearmanr(group[factor_name], group["forward_ret"])
        ic_series.append({"date": date, "ic": corr})
    return pd.DataFrame(ic_series)


def ic_summary(ic_df):
    """IC统计汇总"""
    ic = ic_df["ic"]
    return {
        "IC均值": ic.mean(),
        "IC标准差": ic.std(),
        "ICIR": ic.mean() / ic.std() if ic.std() > 0 else 0,
        "IC>0占比": (ic > 0).mean(),
        "IC绝对值均值": ic.abs().mean(),
        "期数": len(ic),
    }


def factor_ic_analysis(factors, factor_names=None):
    """对所有因子进行IC分析"""
    if factor_names is None:
        factor_names = ["momentum", "volatility", "turnover"]

    results = {}
    ic_all = {}
    for name in factor_names:
        ic_df = calc_rank_ic(factors, name)
        results[name] = ic_summary(ic_df)
        ic_all[name] = ic_df

    summary = pd.DataFrame(results).T
    summary.index.name = "因子"
    return summary, ic_all


def factor_correlation(factors, factor_names=None):
    """因子截面相关性矩阵（取所有截面的平均）"""
    if factor_names is None:
        factor_names = ["momentum", "volatility", "turnover"]

    corr_list = []
    for _, group in factors.groupby("date"):
        corr_list.append(group[factor_names].corr())

    avg_corr = sum(corr_list) / len(corr_list)
    return avg_corr


def layered_backtest(factors, factor_name, n_groups=5):
    """
    分层回测：按因子值分n组，计算各组累计收益
    """
    all_group_rets = {i: [] for i in range(1, n_groups + 1)}
    dates = []

    for date, group in factors.sort_values("date").groupby("date"):
        if len(group) < n_groups * 5:
            continue
        group = group.copy()
        try:
            group["group"] = pd.qcut(group[factor_name], n_groups, labels=range(1, n_groups + 1), duplicates="drop")
        except ValueError:
            continue
        dates.append(date)
        for g in range(1, n_groups + 1):
            mean_ret = group[group["group"] == g]["forward_ret"].mean()
            all_group_rets[g].append(mean_ret)

    # 累计收益
    cum_rets = {}
    for g in range(1, n_groups + 1):
        cum_rets[f"G{g}"] = (1 + pd.Series(all_group_rets[g], index=dates)).cumprod()

    cum_df = pd.DataFrame(cum_rets)
    cum_df["多空"] = cum_df[f"G{n_groups}"] / cum_df["G1"]
    return cum_df


if __name__ == "__main__":
    from factor_builder import build_factors
    factors = build_factors()

    print("=" * 60)
    print("因子IC分析")
    print("=" * 60)
    summary, ic_all = factor_ic_analysis(factors)
    print(summary.round(4))

    print("\n因子相关性矩阵:")
    print(factor_correlation(factors).round(4))

"""
回测引擎：多因子组合选股与回测
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

import numpy as np
import pandas as pd
from data_fetcher import query_df


def composite_score(factors, weights=None):
    """
    等权合成多因子打分
    factors: DataFrame with columns [date, code, momentum, volatility, turnover, forward_ret]
    """
    factor_names = ["momentum", "volatility", "turnover"]
    if weights is None:
        weights = {name: 1.0 / len(factor_names) for name in factor_names}

    factors = factors.copy()
    factors["score"] = sum(factors[name] * w for name, w in weights.items())
    return factors


def run_backtest(factors, top_pct=0.2):
    """
    运行回测
    - 每月末按composite score选Top N%股票
    - 等权持仓，月度调仓
    """
    factors = composite_score(factors)
    dates = sorted(factors["date"].unique())

    portfolio_rets = []
    benchmark_rets = []

    # 获取沪深300指数数据
    index_data = query_df("SELECT date, close FROM index_daily ORDER BY date")
    index_data["date"] = pd.to_datetime(index_data["date"])
    index_data = index_data.set_index("date")["close"]

    for date in dates:
        month_data = factors[factors["date"] == date].copy()
        if len(month_data) < 10:
            continue

        n_select = max(int(len(month_data) * top_pct), 5)
        selected = month_data.nlargest(n_select, "score")

        # 组合等权收益
        port_ret = selected["forward_ret"].mean()
        portfolio_rets.append({"date": date, "port_ret": port_ret})

        # 基准收益（全部股票等权）
        bench_ret = month_data["forward_ret"].mean()
        benchmark_rets.append({"date": date, "bench_ret": bench_ret})

    result = pd.DataFrame(portfolio_rets).merge(pd.DataFrame(benchmark_rets), on="date")
    result["excess_ret"] = result["port_ret"] - result["bench_ret"]

    # 累计净值
    result["port_nav"] = (1 + result["port_ret"]).cumprod()
    result["bench_nav"] = (1 + result["bench_ret"]).cumprod()
    result["excess_nav"] = (1 + result["excess_ret"]).cumprod()

    return result


def calc_metrics(result):
    """计算回测绩效指标"""
    n_months = len(result)
    if n_months == 0:
        return {}

    port_rets = result["port_ret"]
    bench_rets = result["bench_ret"]
    excess_rets = result["excess_ret"]

    def annual_ret(rets):
        total = (1 + rets).prod()
        return total ** (12 / len(rets)) - 1

    def annual_vol(rets):
        return rets.std() * np.sqrt(12)

    def sharpe(rets, rf=0.025):
        ar = annual_ret(rets)
        av = annual_vol(rets)
        return (ar - rf) / av if av > 0 else 0

    def max_drawdown(nav):
        peak = nav.expanding().max()
        dd = (nav - peak) / peak
        return dd.min()

    metrics = {
        "回测月数": n_months,
        "组合年化收益": f"{annual_ret(port_rets):.2%}",
        "组合年化波动": f"{annual_vol(port_rets):.2%}",
        "组合夏普比率": f"{sharpe(port_rets):.2f}",
        "组合最大回撤": f"{max_drawdown(result['port_nav']):.2%}",
        "基准年化收益": f"{annual_ret(bench_rets):.2%}",
        "超额年化收益": f"{annual_ret(excess_rets):.2%}",
        "超额最大回撤": f"{max_drawdown(result['excess_nav']):.2%}",
        "月胜率": f"{(excess_rets > 0).mean():.2%}",
    }
    return metrics


if __name__ == "__main__":
    from factor_builder import build_factors
    factors = build_factors()
    result = run_backtest(factors)
    metrics = calc_metrics(result)

    print("=" * 60)
    print("回测绩效指标")
    print("=" * 60)
    for k, v in metrics.items():
        print(f"  {k}: {v}")

"""
数据获取模块：使用akshare获取A股数据并存入SQLite数据库
"""
import sqlite3
import time
import akshare as ak
import pandas as pd
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "data" / "stock.db"


def get_connection():
    """获取SQLite数据库连接"""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(str(DB_PATH))


def init_tables(conn):
    """创建数据库表"""
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS stock_daily (
            code TEXT NOT NULL,
            date TEXT NOT NULL,
            open REAL,
            high REAL,
            low REAL,
            close REAL,
            volume REAL,
            turnover_rate REAL,
            pe REAL,
            pb REAL,
            PRIMARY KEY (code, date)
        );

        CREATE TABLE IF NOT EXISTS index_daily (
            code TEXT NOT NULL,
            date TEXT NOT NULL,
            open REAL,
            high REAL,
            low REAL,
            close REAL,
            volume REAL,
            PRIMARY KEY (code, date)
        );

        CREATE TABLE IF NOT EXISTS hs300_members (
            code TEXT PRIMARY KEY,
            name TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_stock_daily_date ON stock_daily(date);
        CREATE INDEX IF NOT EXISTS idx_index_daily_date ON index_daily(date);
    """)
    conn.commit()


def fetch_hs300_members():
    """获取沪深300成分股列表"""
    df = ak.index_stock_cons(symbol="000300")
    df = df[["品种代码", "品种名称"]].rename(
        columns={"品种代码": "code", "品种名称": "name"}
    )
    return df


def fetch_stock_daily(code, start_date="20230101", end_date="20260301"):
    """获取个股日线行情（含基本面指标）"""
    try:
        df = ak.stock_zh_a_hist(
            symbol=code, period="daily",
            start_date=start_date, end_date=end_date, adjust="qfq"
        )
        if df.empty:
            return pd.DataFrame()

        df = df.rename(columns={
            "日期": "date", "开盘": "open", "最高": "high",
            "最低": "low", "收盘": "close", "成交量": "volume",
            "换手率": "turnover_rate",
        })
        df["code"] = code
        cols = ["code", "date", "open", "high", "low", "close", "volume", "turnover_rate"]
        for c in cols:
            if c not in df.columns:
                df[c] = None
        return df[cols]
    except Exception as e:
        print(f"  [WARN] 获取 {code} 行情失败: {e}")
        return pd.DataFrame()


def fetch_stock_valuation(code):
    """获取个股估值指标（PE/PB）"""
    try:
        df = ak.stock_zh_valuation_baidu(symbol=code, indicator="总市值", period="近一年")
        # 备选方案：直接从日线数据中获取
        return df
    except Exception:
        return pd.DataFrame()


def fetch_index_daily(code="sh000300", start_date="20230101", end_date="20260301"):
    """获取指数日线行情"""
    try:
        df = ak.stock_zh_index_daily(symbol=code)
        df = df.reset_index() if "date" not in df.columns else df
        df.columns = [c.lower() for c in df.columns]
        if "date" in df.columns:
            df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
            df = df[(df["date"] >= start_date[:4] + "-" + start_date[4:6] + "-" + start_date[6:])
                     & (df["date"] <= end_date[:4] + "-" + end_date[4:6] + "-" + end_date[6:])]
        df["code"] = "000300"
        cols = ["code", "date", "open", "high", "low", "close", "volume"]
        for c in cols:
            if c not in df.columns:
                df[c] = None
        return df[cols]
    except Exception as e:
        print(f"  [WARN] 获取指数行情失败: {e}")
        return pd.DataFrame()


def save_to_db(conn, df, table_name):
    """将DataFrame存入SQLite"""
    if df.empty:
        return
    df.to_sql(table_name, conn, if_exists="replace" if table_name == "hs300_members" else "append",
              index=False)


def fetch_all_data(start_date="20230101", end_date="20260301", max_stocks=None):
    """主流程：获取所有数据并存入数据库
    Args:
        max_stocks: 限制获取的股票数量，None表示全部
    """
    conn = get_connection()
    init_tables(conn)

    # 1. 获取沪深300成分股
    print("[1/3] 获取沪深300成分股列表...")
    members = fetch_hs300_members()
    save_to_db(conn, members, "hs300_members")
    print(f"  成分股数量: {len(members)}")

    # 2. 获取个股日线行情
    print("[2/3] 获取个股日线行情...")
    codes = members["code"].tolist()
    if max_stocks:
        codes = codes[:max_stocks]
        print(f"  限制获取前 {max_stocks} 只股票")
    all_daily = []
    for i, code in enumerate(codes):
        if (i + 1) % 20 == 0 or i == 0:
            print(f"  进度: {i+1}/{len(codes)}")
        df = fetch_stock_daily(code, start_date, end_date)
        if not df.empty:
            all_daily.append(df)
        time.sleep(0.3)  # 避免请求过于频繁

    if all_daily:
        daily_df = pd.concat(all_daily, ignore_index=True)
        # 去重后写入
        conn.execute("DELETE FROM stock_daily")
        conn.commit()
        daily_df.to_sql("stock_daily", conn, if_exists="append", index=False)
        print(f"  共获取 {len(daily_df)} 条日线记录")

    # 3. 获取沪深300指数行情
    print("[3/3] 获取沪深300指数行情...")
    index_df = fetch_index_daily("sh000300", start_date, end_date)
    if not index_df.empty:
        conn.execute("DELETE FROM index_daily")
        conn.commit()
        index_df.to_sql("index_daily", conn, if_exists="append", index=False)
        print(f"  共获取 {len(index_df)} 条指数记录")

    conn.close()
    print("数据获取完成！")


# SQL查询工具函数
def query_df(sql, params=None):
    """执行SQL查询并返回DataFrame"""
    conn = get_connection()
    df = pd.read_sql_query(sql, conn, params=params)
    conn.close()
    return df


def get_monthly_end_dates():
    """获取每月最后一个交易日"""
    sql = """
        SELECT date, MAX(date) as month_end
        FROM stock_daily
        GROUP BY substr(date, 1, 7)
        ORDER BY date
    """
    return query_df(sql)["month_end"].tolist()


def get_stock_data_on_dates(dates):
    """获取指定日期的全部股票数据"""
    placeholders = ",".join(["?"] * len(dates))
    sql = f"""
        SELECT code, date, close, volume, turnover_rate, pe, pb
        FROM stock_daily
        WHERE date IN ({placeholders})
        ORDER BY date, code
    """
    return query_df(sql, params=dates)


if __name__ == "__main__":
    fetch_all_data()

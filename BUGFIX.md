# Bug修复记录

本文档记录项目开发过程中遇到的Bug及其排查和修复过程。

---

## Bug #1: akshare API函数名变更

**现象**: 运行 `data_fetcher.py` 时报错
```
AttributeError: module 'akshare' has no attribute 'index_stock_cons_df'
```

**排查过程**:
1. akshare版本为1.18.35，怀疑是API更新导致函数名变更
2. 通过 `dir(ak)` 搜索包含 `index`、`stock`、`cons` 的函数名
3. 找到新函数名 `index_stock_cons`

**根因**: akshare在版本迭代中将 `index_stock_cons_df` 重命名为 `index_stock_cons`，去掉了 `_df` 后缀。这是akshare的常见问题——作为活跃维护的开源项目，其API命名会频繁调整。

**修复**: `data_fetcher.py` 第59行
```python
# 修复前
df = ak.index_stock_cons_df(symbol="000300")
# 修复后
df = ak.index_stock_cons(symbol="000300")
```

**经验**: 使用akshare时应关注其changelog，或在代码中加入版本兼容处理。

---

## Bug #2: 分层回测结果全部为NaN（pandas index对齐陷阱）

**现象**: `layered_backtest()` 函数返回的DataFrame所有值均为NaN，但没有任何报错。

**排查过程**:
1. 首先怀疑是 `pd.qcut` 分组失败——添加 `duplicates="drop"` 参数，但问题未解决
2. 然后怀疑是股票数量太少导致分组为空——打印每月股票数和分组情况，发现分组正常（每组5-6只）
3. 手动在函数外复现分组逻辑，发现 `mean_ret` 计算完全正常，没有NaN
4. 怀疑是 `cumprod()` 传播NaN——但手动对列表做cumprod也正常
5. **关键发现**: 用一个最小示例复现了问题

```python
all_group_rets = {1: [0.1, 0.2], 2: [0.15, 0.05]}
dates = [pd.Timestamp('2023-01-31'), pd.Timestamp('2023-02-28')]

cum_rets = {}
for g in range(1, 3):
    cum_rets[f'G{g}'] = (1 + pd.Series(all_group_rets[g])).cumprod()
    # 此时 Series 的 index 是 [0, 1]

cum_df = pd.DataFrame(cum_rets, index=dates)
# dates 的 index 是 [Timestamp('2023-01-31'), Timestamp('2023-02-28')]
# pandas 按 index 对齐 → 找不到匹配 → 全部填NaN！
```

**根因**: `pd.Series(list)` 默认使用整数index `[0, 1, 2, ...]`，而 `pd.DataFrame(dict_of_series, index=dates)` 使用日期作为index。pandas在构造DataFrame时会按index对齐各列，整数index与日期index不匹配，**pandas不会报错，而是静默地将所有值设为NaN**。

这是pandas中一个经典的"静默失败"陷阱——它的index对齐机制非常强大但也容易出错，因为不匹配时不会抛出异常。

**修复**: `factor_analysis.py` 第88-91行
```python
# 修复前
cum_rets[f"G{g}"] = (1 + pd.Series(all_group_rets[g])).cumprod()
cum_df = pd.DataFrame(cum_rets, index=dates)

# 修复后
cum_rets[f"G{g}"] = (1 + pd.Series(all_group_rets[g], index=dates)).cumprod()
cum_df = pd.DataFrame(cum_rets)
```

**经验**:
- 在pandas中构造DataFrame时，务必确保各Series的index一致，或在构造时显式指定index
- 当结果出现意外的全NaN时，首先检查index对齐问题
- pandas的"静默对齐"设计虽然灵活，但调试时可以用 `pd.options.mode.use_inf_as_na = True` 等方式辅助排查

---

## Bug #3: FutureWarning - DataFrameGroupBy.apply包含分组列

**现象**: 运行因子构建时出现大量警告
```
FutureWarning: DataFrameGroupBy.apply operated on the grouping columns.
This behavior is deprecated, and in a future version of pandas the grouping
columns will be excluded from the operation.
```

**根因**: pandas 2.x 版本中，`groupby().apply(func)` 默认会将分组列也传入 `func`。未来版本将改为默认排除分组列。

**修复**: `factor_builder.py` 第71、87行
```python
# 修复前
momentum = window.groupby("code").apply(calc_momentum)
# 修复后
momentum = window.groupby("code").apply(calc_momentum, include_groups=False)
```

**经验**: pandas大版本升级时应关注deprecation warning，提前适配以避免未来版本不兼容。

---

## Bug #4: conda环境在bash中不可用

**现象**: 在VSCode/Claude Code的bash终端中执行 `conda activate quant` 报错
```
/usr/bin/bash: line 1: conda: command not found
```

**排查**: Windows上的bash（Git Bash/MSYS2）默认不会加载conda的初始化脚本，需要手动source。

**修复**: 每次执行命令前加入初始化
```bash
source /c/Users/ZNBC/miniconda3/etc/profile.d/conda.sh && conda activate quant
```

**经验**: 在Windows + bash环境下使用conda时，需要显式source conda的初始化脚本，不能依赖默认的PATH配置。

---

## Bug #5: 高频请求导致数据获取失败

**现象**: 通过akshare批量获取300只股票数据时，大量请求返回
```
ConnectionError: ('Connection aborted.', RemoteDisconnected('Remote end closed connection without response'))
```

**根因**: akshare底层请求东方财富等数据源，短时间内发送过多请求会被服务端限流或断开连接。

**修复**: 在每次请求后添加延时
```python
time.sleep(0.3)  # 每次请求间隔0.3秒
```

**经验**: 爬取金融数据时应注意频率控制。可进一步优化为失败自动重试（exponential backoff）。

---

## Bug #6: matplotlib图表中文显示为方框

**现象**: 运行Jupyter Notebook生成的4张分析图表（因子分布、IC时序、分层回测、策略净值）中，所有中文标题、轴标签、图例均显示为空心方框"□□□"，英文和数字正常显示。

**排查过程**:
1. 系统已安装SimHei、Microsoft YaHei等中文字体（通过 `fc-list` 和 `fm.fontManager.ttflist` 确认）
2. `fm.findfont(FontProperties(family='SimHei'))` 能正确解析到 `C:\Windows\Fonts\simhei.ttf`
3. 单独运行Python脚本（`plt.rcParams['font.sans-serif'] = ['SimHei']`）时中文显示正常
4. **关键发现**: 通过 `jupyter nbconvert --execute` 执行notebook时中文仍为方框，与直接运行脚本行为不一致
5. 进一步排查发现：notebook中使用了 `plt.style.use('seaborn-v0_8-whitegrid')`，**该调用会重置 `font.sans-serif` 等字体相关的rcParams**，覆盖后续的中文字体配置
6. 同时 matplotlib 的字体缓存（`fontlist-v390.json`）可能记录了旧的字体索引，导致 `SimHei` 无法被正确识别

**根因**: `plt.style.use()` 会加载样式文件并覆盖当前所有rcParams，若在 `style.use()` 之前设置了 `font.sans-serif`，字体设置会被样式文件重置为默认值（不含中文字体）。此外，matplotlib字体缓存损坏或过期也会导致已安装的字体无法被发现。

**修复**: `notebooks/analysis.ipynb` 初始化单元格，调整配置顺序并显式注册字体文件
```python
# 修复前（style.use 在字体设置之后，或字体设置在 style.use 之前）
plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei']
plt.rcParams['axes.unicode_minus'] = False
plt.style.use('seaborn-v0_8-whitegrid')   # ← 此行覆盖了上面的字体设置

# 修复后：先应用样式，再设置字体；并显式注册字体文件
plt.style.use('seaborn-v0_8-whitegrid')
fm.fontManager.addfont('C:/Windows/Fonts/simhei.ttf')  # 显式注册，绕过缓存问题
plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei']
plt.rcParams['axes.unicode_minus'] = False
```

同时清除过期的字体缓存文件 `C:\Users\ZNBC\.matplotlib\fontlist-v390.json`。

**经验**:
- `plt.style.use()` 必须在字体设置**之前**调用，否则样式会覆盖字体配置
- 在不确定字体缓存状态时，使用 `fm.fontManager.addfont()` 显式注册字体文件是最可靠的方式
- matplotlib字体缓存损坏时可手动删除 `~/.matplotlib/fontlist-*.json` 文件，下次运行会自动重建

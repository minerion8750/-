import argparse
import os
import sys
import importlib.util
from datetime import datetime
from collections import defaultdict
import pandas as pd
from patent_classifier import PatentClassifier, load_rules

# 自动定位默认配置文件与输出目录（相对脚本所在项目根目录）
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DEFAULT_CONFIG = os.path.join(ROOT_DIR, "config", "rules.yaml")
DEFAULT_OUTPUT_DIR = os.path.join(ROOT_DIR, "outputs")

def read_any(path: str, encoding: str = "utf-8-sig", chunksize: int = 0):
    ext = os.path.splitext(path)[1].lower()
    if ext in [".xlsx", ".xls"]:
        if chunksize and chunksize > 0:
            print("警告：Excel 不支持分块读取，将一次性读入内存。请考虑先转换为 CSV。")
        return pd.read_excel(path)
    elif ext == ".csv":
        if chunksize and chunksize > 0:
            return pd.read_csv(path, encoding=encoding, chunksize=chunksize, low_memory=False)
        else:
            return pd.read_csv(path, encoding=encoding, low_memory=False)
    else:
        # 尝试按 CSV 读
        if chunksize and chunksize > 0:
            return pd.read_csv(path, encoding=encoding, chunksize=chunksize, low_memory=False)
        else:
            return pd.read_csv(path, encoding=encoding, low_memory=False)

def read_header_columns(path: str, encoding: str = "utf-8-sig"):
    ext = os.path.splitext(path)[1].lower()
    if ext in [".xlsx", ".xls"]:
        try:
            df0 = pd.read_excel(path, nrows=0)
            return list(df0.columns)
        except Exception:
            df0 = pd.read_excel(path)
            return list(df0.columns)
    else:
        # CSV 或其他：先尝试只读表头
        try:
            df0 = pd.read_csv(path, encoding=encoding, nrows=0, low_memory=False)
            return list(df0.columns)
        except Exception:
            df0 = pd.read_csv(path, encoding=encoding, low_memory=False)
            return list(df0.columns)

def check_columns_and_report(input_path: str, encoding: str, clf: PatentClassifier, output_dir: str, rules_path: str) -> None:
    cols = read_header_columns(input_path, encoding=encoding)
    cols_set = set(cols)

    missing = []
    warnings = []

    # 关键字段检查
    if clf.col_stock not in cols_set:
        missing.append(("股票代码", clf.col_stock, 'columns.stock_code'))
    if clf.col_type not in cols_set:
        missing.append(("专利类型", clf.col_type, 'columns.patent_type'))
    has_year = (clf.col_year in cols_set)
    has_app_date = (clf.col_app_date in cols_set)
    if not (has_year or has_app_date):
        missing.append(("年份/申请日", f"{clf.col_year} / {clf.col_app_date}", 'columns.year 或 columns.app_date'))

    # 非关键但有用
    if clf.col_title not in cols_set and clf.col_abstract not in cols_set:
        warnings.append("未找到 标题/摘要 列，将无法进行文本关键词匹配，仅能依赖 IPC（若存在）。")
    if clf.col_ipc not in cols_set:
        warnings.append(f"未找到 IPC 列 {clf.col_ipc}，将跳过 IPC 前缀匹配，仅基于文本关键词判定。")

    # 生成报告文本（中文且清晰）
    lines = []
    lines.append("列名检查报告（仅打印一次）：")
    lines.append(f"- 检测到列数：{len(cols)} -> {', '.join(map(str, cols))[:500]}{'...' if len(', '.join(map(str, cols)))>500 else ''}")
    if missing:
        lines.append("- 缺失的关键列（需要在 rules.yaml 中映射）：")
        for zh, expected, key in missing:
            lines.append(f"  · {zh} 对应列未找到（期望：{expected}）。请在 {rules_path} 的 {key} 修改为你的表头实际名称。")
    else:
        lines.append("- 关键列齐全。")
    if warnings:
        lines.append("- 其他提示：")
        for w in warnings:
            lines.append(f"  · {w}")

    # 打印一次
    print("\n".join(lines))

    # 写入日志
    try:
        os.makedirs(output_dir, exist_ok=True)
        log_path = os.path.join(output_dir, "run_log.txt")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"\n===== {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} 列名检查 =====\n")
            f.write("\n".join(lines) + "\n")
        print(f"列名检查详情已写入：{log_path}")
    except Exception:
        pass

    # 对关键缺失给出立即退出，避免跑到中途才失败
    if missing:
        raise SystemExit("存在关键列缺失，请按上方提示修改 config/rules.yaml 后重试。")

def main():
    parser = argparse.ArgumentParser(description="企业物联网/传感器/追溯技术专利年度统计（支持分块）")
    parser.add_argument("--input", required=False, default=None, help="输入 CSV/Excel 文件路径（可省略，将弹窗选择或命令行提示）")
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR, help="输出目录（默认：项目 outputs）")
    parser.add_argument("--config", default=DEFAULT_CONFIG, help="规则配置 YAML 路径（默认：项目 config/rules.yaml）")
    parser.add_argument("--mode", default=None, help="union | intersection | iot_only | sensor_only（默认从配置读取）")
    parser.add_argument("--encoding", default="utf-8-sig", help="CSV 文件编码，默认 utf-8-sig")
    parser.add_argument("--chunksize", type=int, default=0, help="分块行数（>0 启用分块读取，仅适用于 CSV）")
    parser.add_argument("--no-labeled", action="store_true", help="只输出年度汇总，不输出逐条标注")
    args = parser.parse_args()

    # 从外部运行配置加载默认值（仅对未在命令行提供的参数生效）
    try:
        _cfg_path = os.path.join(ROOT_DIR, "config", "run_config.py")
        _rc = None
        if os.path.isfile(_cfg_path):
            _spec = importlib.util.spec_from_file_location("run_config", _cfg_path)
            _rc = importlib.util.module_from_spec(_spec)
            assert _spec.loader is not None
            _spec.loader.exec_module(_rc)

        def _cli_supplied(flag: str) -> bool:
            return any((arg == flag) or arg.startswith(flag + "=") for arg in sys.argv)

        if _rc is not None:
            if not _cli_supplied("--input") and getattr(_rc, "INPUT", None):
                args.input = getattr(_rc, "INPUT")
            if not _cli_supplied("--output-dir") and getattr(_rc, "OUTPUT_DIR", None):
                args.output_dir = getattr(_rc, "OUTPUT_DIR")
            if not _cli_supplied("--config") and getattr(_rc, "CONFIG", None):
                args.config = getattr(_rc, "CONFIG")
            if not _cli_supplied("--mode") and getattr(_rc, "MODE", None):
                args.mode = getattr(_rc, "MODE")
            if not _cli_supplied("--encoding") and getattr(_rc, "ENCODING", None):
                args.encoding = getattr(_rc, "ENCODING")
            if not _cli_supplied("--chunksize") and getattr(_rc, "CHUNKSIZE", None) is not None:
                try:
                    args.chunksize = int(getattr(_rc, "CHUNKSIZE"))
                except Exception:
                    pass
            # store_true：命令行未显式提供时，采用配置文件布尔值
            if not _cli_supplied("--no-labeled") and getattr(_rc, "NO_LABELED", None) is not None:
                args.no_labeled = bool(getattr(_rc, "NO_LABELED"))
    except Exception as _e:
        print(f"警告：读取 run_config.py 失败，继续使用内置默认值。原因：{_e}")

    # 如未提供 --input，尝试弹出文件选择器；若失败则走命令行交互
    if not args.input:
        def _pick_file_gui():
            try:
                import tkinter as tk
                from tkinter import filedialog
                root = tk.Tk()
                root.withdraw()
                path = filedialog.askopenfilename(
                    title="选择输入文件（CSV/Excel）",
                    filetypes=[("CSV/Excel", "*.csv *.xlsx *.xls"), ("CSV", "*.csv"), ("Excel", "*.xlsx *.xls"), ("All", "*.*")],
                )
                try:
                    root.destroy()
                except Exception:
                    pass
                return path if path else None
            except Exception:
                return None

        picked = _pick_file_gui()
        if not picked:
            try:
                picked = input("未提供 --input。请输入或拖拽文件路径后回车：\n> ").strip()
            except Exception:
                picked = None
        if picked:
            # 去掉可能的引号
            picked = picked.strip().strip('"').strip("'")
        if not picked:
            raise SystemExit("未提供输入文件，操作已取消。请提供 --input 或在交互中选择文件。")
        args.input = picked

    # 取消之前的强制默认；此处默认由命令行/配置文件/脚本逻辑共同决定

    # 规范化路径，避免相对路径混淆
    args.output_dir = os.path.abspath(args.output_dir)
    config_path = os.path.abspath(args.config)

    os.makedirs(args.output_dir, exist_ok=True)

    rules = load_rules(config_path)
    clf = PatentClassifier(rules)

    if not os.path.isfile(args.input):
        raise FileNotFoundError(f"输入文件不存在：{args.input}")

    # 开始前做一次关键列检查与报告（仅读表头，不耗内存）
    check_columns_and_report(args.input, args.encoding, clf, args.output_dir, config_path)

    # 若是 CSV 且未指定 chunksize，则为大文件自动启用一个稳妥的默认值
    _ext = os.path.splitext(args.input)[1].lower()
    if _ext == ".csv" and (args.chunksize is None or args.chunksize <= 0):
        # 经验默认：每块 200,000 行，内存友好且性能较好；如内存紧张可下调
        args.chunksize = 200_000
        print(f"未指定 --chunksize，默认按 {args.chunksize:,} 行/块 分块读取 CSV")

    data = read_any(args.input, encoding=args.encoding, chunksize=args.chunksize)

    labeled_path = os.path.join(args.output_dir, "labeled_patents.csv")
    summary_path = os.path.join(args.output_dir, "summary_by_company_year.csv")

    # 汇总累加器： (stock, year) -> counts
    agg = defaultdict(lambda: {"iot_count": 0, "sensor_count": 0, "target_count": 0, "total_after_type_filter": 0})

    def process_chunk(df: pd.DataFrame, chunk_idx: int):
        # 仅保留“发明申请”“实用新型”
        if clf.col_type not in df.columns:
            raise ValueError(f"未找到专利类型列：{clf.col_type}（可在 {args.config} 的 columns.patent_type 中指定实际列名）")
        df = clf.filter_patent_types(df)

        # 解析年份（向量化）
        df = clf.ensure_year(df)

        # 分类打标（向量化）
        df = clf.apply_classification(df, mode=args.mode)

        # 汇总分组
        valid = df[df[clf.col_year].notna() & df[clf.col_stock].notna()].copy()
        # 标准化年份为 int
        valid[clf.col_year] = valid[clf.col_year].astype("Int64")

        if not valid.empty:
            group = valid.groupby([clf.col_stock, clf.col_year], dropna=False).agg(
                iot_count=("is_iot", "sum"),
                sensor_count=("is_sensor", "sum"),
                target_count=("is_target", "sum"),
                total_after_type_filter=(clf.col_type, "count"),
            )
            for (stock, year), row in group.iterrows():
                key = (str(stock), int(year))
                agg[key]["iot_count"] += int(row["iot_count"])
                agg[key]["sensor_count"] += int(row["sensor_count"])
                agg[key]["target_count"] += int(row["target_count"])
                agg[key]["total_after_type_filter"] += int(row["total_after_type_filter"])

        # 增量写出标注文件（可选）
        if not args.no_labeled:
            mode = "w" if chunk_idx == 0 else "a"
            header = (chunk_idx == 0)
            df.to_csv(labeled_path, index=False, encoding="utf-8-sig", mode=mode, header=header)

        return len(df)

    total_rows = 0
    if isinstance(data, pd.DataFrame):
        # 非分块模式
        processed = process_chunk(data, 0)
        total_rows += processed
    else:
        # 分块模式
        for i, chunk in enumerate(data):
            processed = process_chunk(chunk, i)
            total_rows += processed
            if (i + 1) % 5 == 0:
                print(f"进度：已处理 {i+1} 个分块；累计行数 ≈ {total_rows:,}")

    # 输出汇总
    rows = []
    for (stock, year), v in agg.items():
        rows.append({
            clf.col_stock: stock,
            clf.col_year: year,
            "iot_count": v["iot_count"],
            "sensor_count": v["sensor_count"],
            "target_count": v["target_count"],
            "total_after_type_filter": v["total_after_type_filter"],
        })
    summary = pd.DataFrame(rows)
    if not summary.empty:
        summary = summary.sort_values([clf.col_stock, clf.col_year])
    summary.to_csv(summary_path, index=False, encoding="utf-8-sig")

    print("处理完成：")
    if not args.no_labeled:
        print(f"- {labeled_path}")
    else:
        print("- 跳过 labeled_patents.csv（--no-labeled 已启用）")
    print(f"- {summary_path}")
    print(f"- 累计处理行数 ≈ {total_rows:,}")

if __name__ == "__main__":
    main()

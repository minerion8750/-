import os
import sys
import random
from datetime import datetime
import pandas as pd

# 与 run.py 保持一致的默认路径推断
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DEFAULT_CONFIG = os.path.join(ROOT_DIR, "config", "rules.yaml")
DEFAULT_OUTPUT_DIR = os.path.join(ROOT_DIR, "outputs")

from patent_classifier import PatentClassifier, load_rules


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
        if chunksize and chunksize > 0:
            return pd.read_csv(path, encoding=encoding, chunksize=chunksize, low_memory=False)
        else:
            return pd.read_csv(path, encoding=encoding, low_memory=False)


def main():
    # 输出目录
    os.makedirs(DEFAULT_OUTPUT_DIR, exist_ok=True)

    # 优先使用已生成的 labeled 输出，避免重新分类耗时
    labeled_path = os.path.join(DEFAULT_OUTPUT_DIR, "labeled_patents.csv")
    use_labeled = os.path.isfile(labeled_path)

    # 载入规则与分类器（当不使用 labeled 时需要）
    rules = load_rules(DEFAULT_CONFIG)
    clf = PatentClassifier(rules)

    sample_n = 15
    random.seed()

    # 输出文件名
    out_name = f"validation_sample_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    out_path = os.path.join(DEFAULT_OUTPUT_DIR, out_name)

    # 快速抽样策略：
    # - 如果有 labeled，优先从 labeled 的“首个分块”随机抽取 15 条（避免全文件扫描耗时）
    # - 如果没有 labeled：
    #     * 交互选择原始文件
    #     * 读取首个数据分块（CSV 默认 200k 行；Excel 将一次性读入），做筛选+打标，再随机取 15 条
    # 说明：为避免对 8GB 文件进行全量扫描，这里采用“首块快速抽样”。若你需要全文件均匀随机，我可以再提供“全量蓄水池采样”版本（会更耗时）。

    if use_labeled:
        print(f"发现已生成的标注文件：{labeled_path}\n将从首个分块快速随机抽取 {sample_n} 条用于人工校验。")
        # 读取一个分块
        try:
            chunk_iter = pd.read_csv(labeled_path, encoding="utf-8-sig", chunksize=200_000, low_memory=False)
            first_chunk = next(iter(chunk_iter))
        except StopIteration:
            print("labeled_patents.csv 为空，无法抽样。")
            sys.exit(1)

        df_candidates = first_chunk.copy()
        # 尽量保留关键列
        keep_cols = [
            clf.col_stock, clf.col_ipzlid, clf.col_year, clf.col_type,
            clf.col_title, clf.col_abstract, clf.col_pub_no, clf.col_ipc,
            "is_iot", "is_sensor", "is_target",
        ]
        exist_cols = [c for c in keep_cols if c in df_candidates.columns]
        if not exist_cols:
            exist_cols = list(df_candidates.columns)
        df_candidates = df_candidates[exist_cols]

        if len(df_candidates) <= sample_n:
            df_sample = df_candidates
        else:
            df_sample = df_candidates.sample(n=sample_n, random_state=None)

        df_sample.to_csv(out_path, index=False, encoding="utf-8-sig")
        print(f"已输出人工校验样本：{out_path}")
        return

    # 无 labeled，则从原始输入抽样
    print("未发现 labeled_patents.csv，将从原始数据中快速抽样（首块）……")

    # 交互式选择输入文件
    picked = _pick_file_gui()
    if not picked:
        try:
            picked = input("请输入或拖拽输入文件路径后回车：\n> ").strip()
        except Exception:
            picked = None
    if not picked:
        print("未提供输入文件，操作已取消。")
        sys.exit(1)
    picked = picked.strip().strip('"').strip("'")
    if not os.path.isfile(picked):
        print(f"输入文件不存在：{picked}")
        sys.exit(1)

    # 读取首个分块
    data = read_any(picked, encoding="utf-8-sig", chunksize=200_000)
    if isinstance(data, pd.DataFrame):
        df0 = data
    else:
        try:
            df0 = next(iter(data))
        except StopIteration:
            print("输入文件为空，无法抽样。")
            sys.exit(1)

    # 按主流程做一次性筛选与打标
    if clf.col_type not in df0.columns:
        print(f"警告：未找到专利类型列 {clf.col_type}，将跳过类型过滤。")
        df_f = df0.copy()
    else:
        df_f = clf.filter_patent_types(df0)

    df_f = clf.ensure_year(df_f)
    df_f = clf.apply_classification(df_f, mode=None)

    # 选择用于人工校验的字段
    keep_cols = [
        clf.col_stock, clf.col_ipzlid, clf.col_year, clf.col_type,
        clf.col_title, clf.col_abstract, clf.col_pub_no, clf.col_ipc,
        "is_iot", "is_sensor", "is_target",
    ]
    exist_cols = [c for c in keep_cols if c in df_f.columns]
    if not exist_cols:
        exist_cols = list(df_f.columns)
    df_candidates = df_f[exist_cols]

    if len(df_candidates) == 0:
        print("首个分块在过滤后为空，无法抽样。可以重新运行主程序生成 labeled，再用本脚本抽样。")
        sys.exit(1)

    if len(df_candidates) <= sample_n:
        df_sample = df_candidates
    else:
        df_sample = df_candidates.sample(n=sample_n, random_state=None)

    df_sample.to_csv(out_path, index=False, encoding="utf-8-sig")
    print(f"已输出人工校验样本：{out_path}")


if __name__ == "__main__":
    main()


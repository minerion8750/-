import re
from typing import Dict, Any, Tuple, List
import pandas as pd
import yaml

def load_rules(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        rules = yaml.safe_load(f)
    return rules

def _norm_text(x) -> str:
    if pd.isna(x):
        return ""
    return str(x).strip()

def _norm_ipc(x) -> str:
    if pd.isna(x):
        return ""
    # 统一大写并去除空白
    return re.sub(r"\s+", "", str(x).upper())

def _build_regex_from_terms(terms: List[str]) -> str:
    # 将关键词转义并用 | 连接成正则
    escaped = [re.escape(t) for t in terms if t]
    if not escaped:
        return r"$^"  # 永不匹配
    return "(" + "|".join(escaped) + ")"

class PatentClassifier:
    def __init__(self, rules: Dict[str, Any]):
        self.rules = rules
        cols = rules.get("columns", {})
        # 列名
        self.col_stock = cols.get("stock_code", "股票代码")
        self.col_ipzlid = cols.get("ipzlid", "ipzlid")
        self.col_year = cols.get("year", "年份")
        self.col_app_date = cols.get("app_date", "申请日")
        self.col_title = cols.get("title", "标题")
        self.col_abstract = cols.get("abstract", "摘要")
        self.col_pub_no = cols.get("pub_no", "公开公告号")
        self.col_type = cols.get("patent_type", "专利类型")
        self.col_ipc = cols.get("ipc_main", "IPC主分类号")

        # 规则集合
        self.allowed_types = set([_norm_text(x) for x in rules.get("allowed_patent_types", [])])
        self.iot_keywords = rules.get("iot_keywords", [])
        self.sensor_keywords_strong = rules.get("sensor_keywords_strong", [])
        self.sensor_keywords_weak = rules.get("sensor_keywords_weak", [])
        self.iot_ipc_prefixes = rules.get("iot_ipc_prefixes", [])
        self.sensor_ipc_prefixes = rules.get("sensor_ipc_prefixes", [])
        self.default_mode = rules.get("default_mode", "union")

        # 预编译正则（忽略大小写）
        self._rx_iot = re.compile(_build_regex_from_terms(self.iot_keywords), flags=re.IGNORECASE)
        self._rx_sensor_strong = re.compile(_build_regex_from_terms(self.sensor_keywords_strong), flags=re.IGNORECASE)
        self._rx_sensor_weak = re.compile(_build_regex_from_terms(self.sensor_keywords_weak), flags=re.IGNORECASE)

        # 内部状态：控制缺失列只告警一次
        self._warned_ipc_missing = False

    def filter_patent_types(self, df: pd.DataFrame) -> pd.DataFrame:
        # 归一化类型再过滤
        types = df[self.col_type].astype(str).map(lambda x: _norm_text(x))
        mask = types.isin(self.allowed_types)
        return df[mask].copy()

    def ensure_year(self, df: pd.DataFrame) -> pd.DataFrame:
        # 优先使用现有“年份”，否则从“申请日”解析（向量化）
        if self.col_year not in df.columns:
            df[self.col_year] = pd.NA
        # 标准化年份
        def _to_int_year(s):
            try:
                s = str(s).strip()
                if len(s) >= 4 and s[:4].isdigit():
                    return int(s[:4])
            except Exception:
                pass
            return pd.NA

        df[self.col_year] = df[self.col_year].apply(_to_int_year)

        # 对缺失年份的行，尝试解析申请日
        need_parse = df[self.col_year].isna()
        if need_parse.any() and self.col_app_date in df.columns:
            dt = pd.to_datetime(df.loc[need_parse, self.col_app_date], errors="coerce", infer_datetime_format=True)
            df.loc[need_parse, self.col_year] = dt.dt.year

        return df

    def _series_text(self, df: pd.DataFrame) -> pd.Series:
        # 保证返回 Series（即使列缺失）
        if self.col_title in df.columns:
            t = df[self.col_title]
        else:
            t = pd.Series("", index=df.index)
        if self.col_abstract in df.columns:
            a = df[self.col_abstract]
        else:
            a = pd.Series("", index=df.index)
        t = t.fillna("").astype(str)
        a = a.fillna("").astype(str)
        return (t + " " + a).str.strip()

    def _series_ipc_norm(self, df: pd.DataFrame) -> pd.Series:
        # 保证返回 Series（即使列缺失）；缺失时仅做关键词匹配，IPC 前缀匹配失效
        if self.col_ipc in df.columns:
            s = df[self.col_ipc]
        else:
            s = pd.Series("", index=df.index)
            if not self._warned_ipc_missing:
                print(f"警告：未找到 IPC 列 `{self.col_ipc}`，将跳过 IPC 前缀匹配，仅基于文本关键词判定。")
                self._warned_ipc_missing = True
        s = s.fillna("").astype(str).str.upper().str.replace(r"\s+", "", regex=True)
        return s

    def _startswith_any(self, s: pd.Series, prefixes: List[str]) -> pd.Series:
        if not prefixes:
            return pd.Series(False, index=s.index)
        m = pd.Series(False, index=s.index)
        for p in prefixes:
            if not p:
                continue
            pn = _norm_ipc(p)
            m |= s.str.startswith(pn, na=False)
        return m

    def apply_classification(self, df: pd.DataFrame, mode: str = None) -> pd.DataFrame:
        # 向量化分类：关键词 + IPC 前缀
        use_mode = (mode or self.default_mode).lower()

        joined = self._series_text(df)
        ipc_norm = self._series_ipc_norm(df)

        iot_hit_kw = joined.str.contains(self._rx_iot, na=False)
        iot_hit_ipc = self._startswith_any(ipc_norm, self.iot_ipc_prefixes)
        iot_hit = iot_hit_kw | iot_hit_ipc

        sensor_hit_strong = joined.str.contains(self._rx_sensor_strong, na=False)
        sensor_hit_ipc = self._startswith_any(ipc_norm, self.sensor_ipc_prefixes)
        sensor_hit_weak = joined.str.contains(self._rx_sensor_weak, na=False)

        sensor_hit = sensor_hit_strong | sensor_hit_ipc | (sensor_hit_weak & (iot_hit | sensor_hit_ipc))

        if use_mode == "intersection":
            target = iot_hit & sensor_hit
        elif use_mode == "iot_only":
            target = iot_hit
        elif use_mode == "sensor_only":
            target = sensor_hit
        else:
            target = iot_hit | sensor_hit

        df["is_iot"] = iot_hit
        df["is_sensor"] = sensor_hit
        df["is_target"] = target
        return df

    def summarize(self, df: pd.DataFrame) -> pd.DataFrame:
        # 统计每年每企业数量（要求年份与股票代码非空）
        group_cols = [self.col_stock, self.col_year]
        df_valid = df[df[self.col_year].notna() & df[self.col_stock].notna()].copy()
        # 年份转 int，忽略无法转换的
        df_valid[self.col_year] = df_valid[self.col_year].astype("Int64")

        agg = df_valid.groupby(group_cols, dropna=False).agg(
            iot_count=("is_iot", "sum"),
            sensor_count=("is_sensor", "sum"),
            target_count=("is_target", "sum"),
            total_after_type_filter=(self.col_type, "count"),
        ).reset_index()

        # 年份输出为 int
        agg[self.col_year] = agg[self.col_year].astype(int, errors="ignore")
        return agg

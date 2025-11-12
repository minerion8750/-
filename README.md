# 企业物联网/传感器/追溯技术专利年度统计（支持大文件分块）

本工具从专利清单中筛选“发明申请”“实用新型”，识别物联网（IoT）与传感器及产品追溯（RFID/二维码/NFC/防伪/序列化）相关专利，并按企业（股票代码）×年份统计数量。支持 8GB 级 CSV 的分块读取与流式汇总。

## 1. 输入字段（默认中文列名，可配置）
- 股票代码, ipzlid, 年份, 申请日, 标题, 摘要, 公开公告号, 专利类型, IPC主分类号, 被引证次数, 家族被引证次数

列名不同可在 `config/rules.yaml` 的 `columns` 段落映射。

## 2. 分类口径
- 仅保留“专利类型 ∈ {发明申请, 实用新型}”
- “IoT/传感器/追溯相关”判定（mode 可选）：
  - union（默认）：IoT 或 传感器 任一命中计入
  - intersection：需同时命中 IoT 与 传感器
  - iot_only / sensor_only：只计对应类
- 追溯相关（RFID/二维码/条码/NFC/GS1/EPC/防伪/序列化/溯源等）已并入 IoT 判定（可在 rules.yaml 配置）

## 3. 安装
```bash
python -m venv .venv
source .venv/bin/activate   # Windows 使用 .venv\\Scripts\\activate
pip install -r requirements.txt
```

## 4. 运行（大文件分块）
```bash
python src/run.py \
  --input "F:\\中国专利数据库1985-2025.2\\1985~2024年上市公司与专利数据匹配结果\\1985~2024年上市公司与专利数据匹配结果.csv" \
  --output-dir outputs \
  --config config/rules.yaml \
  --mode union \
  --encoding utf-8-sig \
  --chunksize 200000 \
  --no-labeled
```

参数说明：
- --chunksize：每块读取的行数（>0 则启用分块）。建议 100k~300k，根据内存调整。
- --no-labeled：仅输出年度汇总，不输出逐条标注（节省磁盘与时间）。
- --encoding：CSV 编码（常见 utf-8-sig 或 gbk）。

Excel 文件不支持分块读取，如需处理大体量，请先转换为 CSV。

## 5. 输出
- outputs/summary_by_company_year.csv
  - 字段：股票代码, 年份, target_count（按 mode 确定）, iot_count, sensor_count, total_after_type_filter
- 可选：outputs/labeled_patents.csv（可能体量很大，建议在大文件时禁用）

## 6. 性能与内存建议
- 使用分块与向量化分类，避免一次性加载 8GB 到内存。
- 先用较小 chunksize（如 100k）试跑，观察峰值内存后再增大。
- 如果“申请日”格式复杂，日期解析会开销较大；建议在源数据保证一致格式。

## 7. 精度校准
- 先跑一版，抽样检查命中样本（尤其“二维码/防伪/序列化/GS1/EPC/NFC”）是否过宽或漏检，再微调 `rules.yaml`。
- 如需将“追溯”独立为第三类（is_trace），可在后续版本中扩展分类器输出。
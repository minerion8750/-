"""
运行配置（可选）

你可以在这里为 run.py 设置默认参数，这样每次直接运行即可，无需在命令行输入参数。
如需临时覆盖其中某个值，在命令行传入对应 --参数 即可（命令行优先级更高）。

字段说明：
- INPUT:           输入文件路径（CSV/Excel）。例如 r"D:\数据\专利.csv"。留空则运行时弹窗选择。
- OUTPUT_DIR:      输出目录。留空使用项目下 outputs。
- CONFIG:          规则文件路径 rules.yaml，留空使用项目下 config/rules.yaml。
- MODE:            union / intersection / iot_only / sensor_only。留空使用 rules.yaml 的 default_mode。
- ENCODING:        CSV 编码，常见 utf-8-sig 或 gbk。
- CHUNKSIZE:       CSV 分块行数。设为 None 或 -1 表示未指定（程序会自动给出稳妥默认）。
- NO_LABELED:      是否跳过逐条标注输出（True/False）。
"""

# 示例：请根据你的实际情况修改。字符串建议使用原始字符串 r"..." 以避免反斜杠转义。

INPUT = None  # 例如：r"D:\数据\上市公司专利.csv"；不填则运行时选择
OUTPUT_DIR = None  # 例如：r"D:\输出\溯源专利"
CONFIG = None  # 例如：r"D:\MyEcoProjects\溯源专利\config\rules.yaml"

# 分类模式（可留空交给 rules.yaml 的 default_mode）
MODE = None  # 可选："union" / "intersection" / "iot_only" / "sensor_only"

# CSV 编码
ENCODING = "utf-8-sig"  # 若你的 CSV 是 GBK，可改为 "gbk"

# 分块行数：大 CSV 建议 100_000 ~ 300_000；设为 -1 表示未指定（程序将自动设置）
CHUNKSIZE = -1

# 是否跳过逐条标注输出（默认 True 更省时省空间）。设为 False 则输出 labeled_patents.csv
NO_LABELED = True


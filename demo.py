# -*- coding: utf-8 -*-
"""示例脚本：统计并展示指定目录下的文件类型分布。

用法：
    python demo.py            # 默认统计脚本所在目录
    python demo.py D:/代码    # 统计指定目录
"""

import sys
from collections import Counter
from pathlib import Path


def scan(directory: Path) -> Counter:
    """遍历目录，统计各类扩展名的文件数量。"""
    counts = Counter()
    for item in directory.rglob("*"):
        if item.is_file():
            suffix = item.suffix.lower() or "(无扩展名)"
            counts[suffix] += 1
    return counts


def main() -> None:
    if len(sys.argv) > 1:
        target = Path(sys.argv[1])
    else:
        target = Path(__file__).resolve().parent

    if not target.is_dir():
        print(f"找不到目录：{target}")
        return

    print(f"目录：{target}\n")
    counts = scan(target)
    if not counts:
        print("目录下没有文件。")
        return

    for suffix, num in counts.most_common():
        bar = "#" * min(num, 30)
        print(f"{suffix:<12}{num:>4}  {bar}")

    print(f"\n共 {sum(counts.values())} 个文件，{len(counts)} 种类型。")


if __name__ == "__main__":
    main()

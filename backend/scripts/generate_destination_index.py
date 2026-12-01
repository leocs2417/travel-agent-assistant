# /// script
# requires-python = ">=3.12"
# dependencies = ["pypinyin==0.55.0"]
# ///
"""Print the deterministic frontend search index for the shared city dataset."""

import json
from collections import defaultdict
from pathlib import Path

from pypinyin import lazy_pinyin, load_phrases_dict

PROVINCES = {
    "11": "北京",
    "12": "天津",
    "13": "河北",
    "14": "山西",
    "15": "内蒙古",
    "21": "辽宁",
    "22": "吉林",
    "23": "黑龙江",
    "31": "上海",
    "32": "江苏",
    "33": "浙江",
    "34": "安徽",
    "35": "福建",
    "36": "江西",
    "37": "山东",
    "41": "河南",
    "42": "湖北",
    "43": "湖南",
    "44": "广东",
    "45": "广西",
    "46": "海南",
    "50": "重庆",
    "51": "四川",
    "52": "贵州",
    "53": "云南",
    "54": "西藏",
    "61": "陕西",
    "62": "甘肃",
    "63": "青海",
    "64": "宁夏",
    "65": "新疆",
}

# Preserve local readings where the general-purpose dictionary differs.
load_phrases_dict(
    {
        "六安": [["lù"], ["ān"]],
        "乐清": [["yuè"], ["qīng"]],
        "铅山": [["yán"], ["shān"]],
        "蚌埠": [["bèng"], ["bù"]],
        "亳州": [["bó"], ["zhōu"]],
        "衢州": [["qú"], ["zhōu"]],
        "涪陵": [["fú"], ["líng"]],
        "台州": [["tāi"], ["zhōu"]],
        "丽水": [["lí"], ["shuǐ"]],
        "长安": [["cháng"], ["ān"]],
        "朝阳": [["cháo"], ["yáng"]],
        "单县": [["shàn"], ["xiàn"]],
        "东阿": [["dōng"], ["ē"]],
    }
)


def main() -> None:
    source = Path(__file__).resolve().parents[1] / "app/domain/data/cities.json"
    cities = json.loads(source.read_text(encoding="utf-8"))
    aliases: dict[str, set[str]] = defaultdict(set)
    for name, matches in cities["aliases"].items():
        for city in matches:
            aliases[city].add(name)

    index: dict[str, dict[str, str | list[str]]] = {}
    for city, target in sorted(cities["targets"].items()):
        if cities["aliases"].get(city) != [city]:
            raise ValueError(f"Destination has no unambiguous API value: {city}")

        province = PROVINCES[target["code"][:2]]
        # Unqualified aliases cover both colloquial and official spellings.
        names = {city, target["name"]} | {
            name for name in aliases[city] if not name.startswith(province)
        }
        words = [lazy_pinyin(name) for name in sorted(names)]
        index[city] = {
            "province": province,
            "pinyin": sorted({"".join(parts) for parts in words}),
            "initials": sorted({"".join(part[0] for part in parts) for parts in words}),
        }

    print(json.dumps(index, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()

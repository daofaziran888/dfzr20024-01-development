"""损坏页段解析与损坏种类归一化。

接单流程以「古籍编号 + 损坏种类 + 页段」作为受理与占用的最小粒度：
- 数字页段展开为整数页号集合，支持 ``10-13``、``10至13页``、``10,11,12`` 等写法；
- 非数字部位（如 ``封面``）保留为字符串页键，与数字页天然不相交；
- 同类损坏按归一化种类判定，例如 ``虫蛀穿孔`` 与 ``虫蛀`` 视为同一种类，
  而 ``封面脱落`` 的占用不会影响虫蛀页段。
"""
from __future__ import annotations

import re
from typing import Any

RANGE_RE = re.compile(r"(\d+)\s*(?:-|–|—|~|～|至|到)\s*(\d+)")
INT_RE = re.compile(r"\d+")
SPLIT_RE = re.compile(r"[,;；、\n]+")
STRIP_WORDS = ("页码范围", "页号范围", "页面范围", "页码", "页号", "页段", "范围", "第", "页", "：", ":", " ")


def canonical_kind(damage_type: Any) -> str:
    """把五花八门的损坏类型写法归一到受理工作台分组用的种类。"""
    text = str(damage_type or "").strip()
    if not text:
        return "未分类损坏"
    if "封面" in text or "封皮" in text:
        return "封面脱落"
    if "虫" in text or "蛀" in text:
        return "虫蛀"
    if "粘连" in text or "黏连" in text or "粘连" in text:
        return "书叶粘连"
    if "脆化" in text or "酸化" in text:
        return "纸张脆化"
    if "水渍" in text or "霉" in text:
        return "水渍霉变"
    if "开裂" in text or "书脊" in text or "断线" in text:
        return "书脊开裂"
    return text


def _as_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    match = INT_RE.search(str(value))
    return int(match.group(0)) if match else None


def num_segment(start: int, end: int | None = None) -> dict[str, Any]:
    if end is None:
        end = start
    if start > end:
        start, end = end, start
    pages = list(range(start, end + 1))
    if start == end:
        label = f"{start}页"
    else:
        label = f"{start}-{end}页"
    return {
        "label": label,
        "start": start,
        "end": end,
        "pages": pages,
        "keys": list(pages),
        "kind": "page",
    }


def label_segment(label: str) -> dict[str, Any]:
    label = str(label).strip() or "未标明部位"
    return {
        "label": label,
        "start": None,
        "end": None,
        "pages": [],
        "keys": [label],
        "kind": "part",
    }


def parse_token(token: str) -> dict[str, Any] | None:
    """解析单个页段记号，如 ``10-13页``、``第12页``、``封面``。"""
    raw = str(token or "").strip()
    if not raw:
        return None
    match = RANGE_RE.search(raw)
    if match:
        return num_segment(int(match.group(1)), int(match.group(2)))
    numbers = INT_RE.findall(raw)
    if len(numbers) == 1:
        return num_segment(int(numbers[0]))
    if len(numbers) >= 2 and not RANGE_RE.search(raw):
        # 形如 10 11 12 的散页
        return num_segment(int(numbers[0]), int(numbers[-1]))
    cleaned = raw
    for word in STRIP_WORDS:
        cleaned = cleaned.replace(word, "")
    cleaned = cleaned.strip(" -–—~～")
    if cleaned:
        return label_segment(cleaned)
    return None


def parse_segments(*values: Any, start: Any = None, end: Any = None) -> list[dict[str, Any]]:
    """把任意来源的页段描述归一为去重后的段列表。

    支持：位置参数中的字符串/列表、``起始页/结束页`` 显式字段，
    以及 dict 形式的段（``{"start":10,"end":13}`` 或 ``{"label":"封面"}``）。
    """
    segments: list[dict[str, Any]] = []

    def add(seg: dict[str, Any] | None) -> None:
        if not seg:
            return
        signature = (seg.get("kind"), tuple(seg.get("keys", [])))
        if not any((s.get("kind"), tuple(s.get("keys", []))) == signature for s in segments):
            segments.append(seg)

    s_int = _as_int(start)
    e_int = _as_int(end)
    if s_int is not None or e_int is not None:
        add(num_segment(s_int or e_int or 0, e_int if e_int is not None else s_int))

    for value in values:
        if value is None or value == "":
            continue
        if isinstance(value, dict):
            if value.get("start") is not None or value.get("end") is not None:
                add(num_segment(
                    _as_int(value.get("start")) or _as_int(value.get("end")) or 0,
                    _as_int(value.get("end")),
                ))
            elif value.get("keys"):
                keys = list(value["keys"])
                if all(isinstance(k, int) for k in keys):
                    add(num_segment(min(keys), max(keys)))
                else:
                    add(label_segment(str(value.get("label") or keys[0])))
            elif value.get("label") or value.get("页段"):
                add(parse_token(str(value.get("label") or value.get("页段"))))
            continue
        if isinstance(value, (list, tuple, set)):
            for item in value:
                if isinstance(item, dict):
                    parsed = parse_segments(item)
                    if parsed:
                        add(parsed[0])
                elif isinstance(item, int):
                    add(num_segment(item))
                else:
                    add(parse_token(str(item)))
            continue
        text = str(value)
        # 形如 JSON 数组的字符串
        stripped = text.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            try:
                import json

                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    for item in parsed:
                        if isinstance(item, int):
                            add(num_segment(item))
                        elif isinstance(item, str):
                            add(parse_token(item))
                        elif isinstance(item, dict):
                            item_segments = parse_segments(item)
                            if item_segments:
                                add(item_segments[0])
                    continue
            except (ValueError, TypeError):
                pass
        for token in SPLIT_RE.split(text):
            add(parse_token(token))

    return segments


def all_keys(segments: list[dict[str, Any]]) -> set[Any]:
    keys: set[Any] = set()
    for seg in segments:
        keys.update(seg.get("keys", []))
    return keys


def segment_display(segments: list[dict[str, Any]]) -> str:
    if not segments:
        return ""
    return "、".join(str(seg.get("label", "")) for seg in segments)


def contiguous_segments(keys: set[Any]) -> list[dict[str, Any]]:
    """把空闲页键集合切成最大连续数字段 + 非数字部位段。"""
    numeric = sorted(k for k in keys if isinstance(k, int))
    parts = sorted(k for k in keys if not isinstance(k, int))
    result: list[dict[str, Any]] = []
    if numeric:
        run_start = prev = numeric[0]
        for page in numeric[1:]:
            if page == prev + 1:
                prev = page
                continue
            result.append(num_segment(run_start, prev))
            run_start = prev = page
        result.append(num_segment(run_start, prev))
    for part in parts:
        result.append(label_segment(str(part)))
    result.sort(key=lambda seg: (seg.get("start") is None, seg.get("start") or 0, str(seg.get("label"))))
    return result


def pages_overlap(a: list[dict[str, Any]], b: list[dict[str, Any]]) -> set[Any]:
    return all_keys(a) & all_keys(b)

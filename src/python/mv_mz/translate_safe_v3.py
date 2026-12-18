#!/usr/bin/env python3
"""安全补齐 MTool 翻译到 RPG Maker MV/MZ 数据（safe v3）。

特点：
- 支持英文与日文。
- 处理完整匹配、保守的规范化匹配和安全片段匹配。
- 处理 401/405 对话、102/402 选项，以及 MV 的 ShowInfo 插件命令。
- 不翻译事件标签、变量/开关名、脚本、文件名和普通插件命令。
- 避免“体力10 -> 消耗体力10”一类自增替换。
- 支持 --dry-run，只统计而不写入。
- 跳过空/损坏/结构异常的游戏 JSON，汇总警告；不改动失败文件。
- 英文短词使用词边界、整字段支持唯一的大小写兼容匹配。
- 原子写入，备份目录 data.before-safe-v3。
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
import re
import shutil
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Callable

FRAGMENT_PREFIX_LEN = 2
# 字母、数字、下划线属于同一个英文词，不能在其中截断匹配。
_ASCII_WORD_RE = re.compile(r"[A-Za-z0-9_]")


def english_key(text: str) -> str | None:
    """仅英文（无汉字/假名）的全字段大小写兼容键。"""
    normalized = normalize_for_match(text)
    if contains_ascii_letters(normalized) and not (contains_han(normalized) or contains_kana(normalized)):
        return normalized.casefold()
    return None


def english_fragment(text: str) -> bool:
    visible = visible_text(text)
    return contains_ascii_letters(visible) and not (contains_han(visible) or contains_kana(visible))


# RPG Maker 常见控制码：
# \C[2]、\V[1]、\N[3]、\I[12]、\{、\}、\.、\|
_RPG_CONTROL_RE = re.compile(
    r"""\\(?:[A-Za-z]+\[[^\]]*\]|[A-Za-z]+|[{}.$|!><^\\])"""
)

# 目前只允许修改明确用于显示提示文本的插件命令。
_SHOW_INFO_RE = re.compile(
    r"^(\s*ShowInfo\s+)(.*)$",
    re.DOTALL,
)


def visible_text(text: str) -> str:
    """移除 RPG Maker 控制码。"""
    return _RPG_CONTROL_RE.sub("", text)


def normalize_for_match(text: str) -> str:
    """用于保守匹配的规范化，不用于写回。"""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("’", "'").replace("‘", "'")
    text = text.replace("“", '"').replace("”", '"')
    text = text.replace("…", "...")
    text = visible_text(text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def contains_kana(text: str) -> bool:
    return any("\u3040" <= ch <= "\u30ff" for ch in text)


def contains_han(text: str) -> bool:
    return any(
        "\u3400" <= ch <= "\u4dbf"
        or "\u4e00" <= ch <= "\u9fff"
        or "\uf900" <= ch <= "\ufaff"
        for ch in text
    )


def contains_ascii_letters(text: str) -> bool:
    return bool(re.search(r"[A-Za-z]", text))


def is_source_language_text(text: str) -> bool:
    """是否明确包含可安全做片段匹配的源语言。

    - 日文：必须有平假名或片假名。
    - 英文：必须有英文字母，并且不混有汉字。
    - 纯汉字文本不做片段匹配，避免把中文译文二次处理。
    """
    visible = visible_text(text)

    if contains_kana(visible):
        return True

    if contains_ascii_letters(visible) and not contains_han(visible):
        return True

    return False


class Translator:
    def __init__(self, translations: dict[str, str]) -> None:
        self.translations = translations
        self.targets = {
            value.strip()
            for value in translations.values()
            if isinstance(value, str) and value.strip()
        }
        self.normalized_targets = {
            normalize_for_match(value)
            for value in translations.values()
            if isinstance(value, str) and value.strip()
        }

        self.english_targets = {key for value in self.targets if (key := english_key(value)) is not None}
        self.english_index: dict[str, set[str]] = {}
        self.fragment_index: dict[str, list[tuple[str, str]]] = {}
        self.literal_fragment_index: dict[
            str, list[tuple[str, str]]
        ] = {}
        self.normalized_index: dict[str, list[tuple[str, str]]] = {}
        self.match_stats: Counter[str] = Counter()

        self._build_indexes()

    def _build_indexes(self) -> None:
        for source, target in self.translations.items():
            if not source or not target or source == target:
                continue

            source_stripped = source.strip()
            target_stripped = target.strip()

            if not source_stripped or not target_stripped:
                continue

            normalized_source = normalize_for_match(source_stripped)
            normalized_target = normalize_for_match(target_stripped)

            if not normalized_source:
                continue

            # 某个原文若同时已经作为任意译文出现，不再建立二次匹配。
            if normalized_source in self.normalized_targets:
                continue

            # 规范化后没有实际变化的映射，不需要再次应用。
            if normalized_source != normalized_target:
                self.normalized_index.setdefault(
                    normalized_source,
                    [],
                ).append((source, target))

            # 英文整段大小写兼容：仅在候选译文唯一时使用。
            key = english_key(source_stripped)
            if key is not None and key not in self.english_targets and not _RPG_CONTROL_RE.search(source_stripped) and not _RPG_CONTROL_RE.search(target):
                self.english_index.setdefault(key, set()).add(target)

            # 安全片段索引。
            if source_stripped in self.targets:
                continue

            # 所有语言的安全字面片段候选，供明确的显示插件载荷使用。
            literal_visible = visible_text(source_stripped)
            literal_min_length = 2 if re.fullmatch(r"[A-Z]{2}", literal_visible) else 3
            if (
                len(literal_visible) >= literal_min_length
                and len(source_stripped) >= FRAGMENT_PREFIX_LEN
                and not (
                    normalized_source
                    and normalized_source in normalized_target
                )
                and not (key is not None and (key in self.english_targets or key in normalized_target.casefold()))
            ):
                literal_prefix = source_stripped[:FRAGMENT_PREFIX_LEN]
                self.literal_fragment_index.setdefault(
                    literal_prefix,
                    [],
                ).append((source_stripped, target))

            if key is not None and key in self.english_targets:
                continue

            if not is_source_language_text(source_stripped):
                continue

            visible_source = visible_text(source_stripped)
            min_length = 2 if re.fullmatch(r"[A-Z]{2}", visible_source) else 3

            if len(visible_source) < min_length:
                continue

            # 关键防护：
            # 如果译文仍包含规范化后的原文，片段替换可能每次运行都增长。
            # 例如：体力10 -> 消耗体力10。
            if (
                normalized_source
                and normalized_source in normalized_target
            ):
                continue

            fragment_source = source_stripped

            if len(fragment_source) < FRAGMENT_PREFIX_LEN:
                continue

            if key is not None and key in normalized_target.casefold():
                continue
            prefix = fragment_source[:FRAGMENT_PREFIX_LEN]
            self.fragment_index.setdefault(prefix, []).append(
                (fragment_source, target)
            )

        for bucket in self.fragment_index.values():
            bucket.sort(key=lambda item: len(item[0]), reverse=True)

        for bucket in self.literal_fragment_index.values():
            bucket.sort(key=lambda item: len(item[0]), reverse=True)

    def _record(self, reason: str) -> None:
        self.match_stats[reason] += 1

    def translate_exact(self, text: str) -> tuple[str, str | None]:
        if not isinstance(text, str) or not text:
            return text, None

        if text.strip() in self.targets:
            return text, None

        if text in self.translations:
            target = self.translations[text]
            if target != text:
                return target, "exact"

        # 保留首尾括号的兼容逻辑。
        stripped = text.lstrip("(（").rstrip(")）")
        if stripped != text and stripped in self.translations:
            prefix = text[: len(text) - len(text.lstrip("(（"))]
            suffix = text[len(text.rstrip(")）")) :]
            target = prefix + self.translations[stripped] + suffix
            if target != text:
                return target, "exact_brackets"

        return text, None

    def translate_normalized_whole(
        self,
        text: str,
    ) -> tuple[str, str | None]:
        r"""仅对整个可见文本做唯一且无控制码的规范化匹配。

        有控制码时跳过，防止把 \V[18]日目 错改成 \V[18]第X天。
        """
        if not isinstance(text, str) or not text:
            return text, None

        normalized_text = normalize_for_match(text)
        if (
            text.strip() in self.targets
            or normalized_text in self.normalized_targets
        ):
            return text, None

        if _RPG_CONTROL_RE.search(text):
            return text, None

        leading_len = len(text) - len(text.lstrip())
        trailing_len = len(text) - len(text.rstrip())

        leading = text[:leading_len]
        trailing = text[len(text) - trailing_len :] if trailing_len else ""
        core_end = len(text) - trailing_len if trailing_len else len(text)
        core = text[leading_len:core_end]

        normalized = normalize_for_match(core)
        if not normalized:
            return text, None

        candidates = self.normalized_index.get(normalized, [])
        if not candidates:
            return text, None

        unique_targets = {
            target
            for _, target in candidates
            if normalize_for_match(target) != normalized
        }

        # 多个冲突译文时保持原文。
        if len(unique_targets) != 1:
            return text, None

        target = next(iter(unique_targets))
        if _RPG_CONTROL_RE.search(target) or any(_RPG_CONTROL_RE.search(source) for source, _ in candidates):
            return text, None
        result = leading + target + trailing

        if result != text:
            return result, "normalized_exact"

        return text, None

    def translate_english_whole(self, text: str) -> tuple[str, str | None]:
        if _RPG_CONTROL_RE.search(text):
            return text, None
        key = english_key(text)
        if key is None or key in self.english_targets:
            return text, None
        candidates = self.english_index.get(key, set())
        if len(candidates) != 1:
            return text, None
        target = next(iter(candidates))
        leading = text[:len(text) - len(text.lstrip())]
        trailing = text[len(text.rstrip()):]
        result = leading + target.strip() + trailing
        return (result, "english_casefold") if result != text else (text, None)

    @staticmethod
    def _english_boundary(text: str, start: int, end: int, source: str) -> bool:
        if not english_fragment(source):
            return True
        if _ASCII_WORD_RE.fullmatch(source[0]) and start > 0 and _ASCII_WORD_RE.fullmatch(text[start - 1]):
            return False
        if _ASCII_WORD_RE.fullmatch(source[-1]) and end < len(text) and _ASCII_WORD_RE.fullmatch(text[end]):
            return False
        return True

    def _replace_fragments(self, text: str, *, literal: bool = False) -> tuple[str, str | None]:
        if not isinstance(text, str) or not text or text.strip() in self.targets:
            return text, None
        if normalize_for_match(text) in self.normalized_targets:
            return text, None
        key = english_key(text)
        if key is not None and key in self.english_targets:
            return text, None
        # 混有汉字的可见文本只补英文，不重新匹配纯中文片段。
        allow_japanese = contains_kana(visible_text(text))
        allow_english = contains_ascii_letters(visible_text(text))
        if not (literal or allow_japanese or allow_english):
            return text, None
        index = self.literal_fragment_index if literal else self.fragment_index
        controls = list(_RPG_CONTROL_RE.finditer(text))
        # 只在原文上匹配；最长优先，同长度冲突时保留原文，不串联替换。
        output: list[str] = []
        pos = 0
        while pos < len(text):
            prefix = text[pos:pos + FRAGMENT_PREFIX_LEN]
            options: dict[str, set[str]] = {}
            for source, target in index.get(prefix, ()):
                if not text.startswith(source, pos):
                    continue
                if not literal and not english_fragment(source) and not allow_japanese:
                    continue
                end = pos + len(source)
                if not self._english_boundary(text, pos, end, source):
                    continue
                # 不能改动控制码内部，或在片段替换时增删控制码。
                if any(m.start() < end and m.end() > pos and not (pos <= m.start() and m.end() <= end) for m in controls):
                    continue
                if _RPG_CONTROL_RE.findall(source) != _RPG_CONTROL_RE.findall(target):
                    continue
                # 避免空白差异造成的自增匹配。
                options.setdefault(source, set()).add(target)
            if options:
                source = max(options, key=len)
                targets = options[source]
                output.append(next(iter(targets)) if len(targets) == 1 else source)
                pos += len(source)
            else:
                output.append(text[pos])
                pos += 1
        result = "".join(output)
        reason = "literal_fragment" if literal else "fragment"
        return (result, reason) if result != text else (text, None)

    def translate_fragment(self, text: str) -> tuple[str, str | None]:
        return self._replace_fragments(text)

    def translate_literal_fragment(self, text: str) -> tuple[str, str | None]:
        return self._replace_fragments(text, literal=True)

    def translate_controlled_whole(self, text: str) -> tuple[str, str | None]:
        """控制码只位于可见文本两侧时，翻译中间整段（含 1–2 字符词）。"""
        if not _RPG_CONTROL_RE.search(text):
            return text, None
        if text.strip() in self.targets or normalize_for_match(text) in self.normalized_targets:
            return text, None
        matches = list(_RPG_CONTROL_RE.finditer(text))
        start, end = 0, len(text)
        for m in matches:
            if not text[start:m.start()].strip():
                start = m.end()
            else:
                break
        for m in reversed(matches):
            if m.start() >= start and not text[m.end():end].strip():
                end = m.start()
            else:
                break
        core = text[start:end]
        if not core.strip() or _RPG_CONTROL_RE.search(core):
            return text, None
        for handler in (self.translate_exact, self.translate_normalized_whole, self.translate_english_whole):
            result, _ = handler(core)
            if result != core and not _RPG_CONTROL_RE.search(result):
                return text[:start] + result + text[end:], "controlled_whole"
        return text, None

    def translate_plugin_payload(
        self,
        text: str,
    ) -> tuple[str, str | None]:
        new, reason = self.translate_exact(text)
        if new != text:
            return new, reason

        for handler in (self.translate_normalized_whole, self.translate_english_whole, self.translate_controlled_whole):
            new, reason = handler(text)
            if new != text:
                return new, reason
        # 插件载荷往往带控制码，直接做安全字面片段替换。
        return self.translate_literal_fragment(text)

    def translate_visible(
        self,
        text: str,
    ) -> tuple[str, str | None]:
        """翻译玩家可见文本。"""
        new, reason = self.translate_exact(text)
        if new != text:
            return new, reason

        new, reason = self.translate_normalized_whole(text)
        if new != text:
            return new, reason

        for handler in (self.translate_english_whole, self.translate_controlled_whole):
            new, reason = handler(text)
            if new != text:
                return new, reason
        return self.translate_fragment(text)

    def translate_battle_message(
        self,
        text: str,
    ) -> tuple[str, str | None]:
        """处理 Skills.message1 中日文语序。

        RPG Maker 日文常见：
            は%1を使った！
        如果翻译表只有：
            を使った！ -> 使用了！
        则生成：
            使用了%1！
        而不是错误的：
            は%1使用了！
        """
        new, reason = self.translate_exact(text)
        if new != text:
            return new, reason

        new, reason = self.translate_normalized_whole(text)
        if new != text:
            return new, reason

        match = re.fullmatch(r"(\s*)は%1(.+?)(\s*)", text, re.DOTALL)
        if match:
            leading, suffix, trailing = match.groups()

            suffix_new, suffix_reason = self.translate_exact(suffix)
            if suffix_new == suffix:
                suffix_new, suffix_reason = (
                    self.translate_normalized_whole(suffix)
                )

            if suffix_new != suffix:
                punct_match = re.fullmatch(
                    r"(.*?)([！!。．.?？…]+)?",
                    suffix_new,
                    re.DOTALL,
                )
                if punct_match:
                    body = punct_match.group(1)
                    punctuation = punct_match.group(2) or ""
                    result = (
                        leading
                        + body
                        + "%1"
                        + punctuation
                        + trailing
                    )
                    if result != text:
                        return result, "battle_message"

        return self.translate_visible(text)

    def apply(
        self,
        text: str,
        handler: Callable[[str], tuple[str, str | None]],
    ) -> str:
        new, reason = handler(text)

        if new != text and reason:
            self._record(reason)

        return new


def load_translation(path: Path) -> dict[str, str]:
    with path.open("r", encoding="utf-8-sig") as file:
        data = json.load(file)

    if not isinstance(data, dict):
        raise TypeError("翻译 JSON 顶层必须是对象。")

    return {
        source: target
        for source, target in data.items()
        if isinstance(source, str)
        and isinstance(target, str)
        and source
        and target
        and source != target
    }


def patch_text_group(
    cmd_list: list,
    group_start: int,
    lines: list[str],
    translated: str,
) -> None:
    new_lines = translated.split("\n")

    for offset in range(len(lines)):
        index = group_start + offset

        if offset < len(new_lines):
            cmd_list[index]["parameters"][0] = new_lines[offset]
        else:
            cmd_list[index]["parameters"][0] = ""

    if len(new_lines) > len(lines):
        last_index = group_start + len(lines) - 1
        extra = "\n".join(new_lines[len(lines) - 1 :])
        cmd_list[last_index]["parameters"][0] = extra


def patch_show_info_command(
    command: str,
    translator: Translator,
) -> str:
    match = _SHOW_INFO_RE.match(command)
    if not match:
        return command

    prefix, payload = match.groups()
    new_payload = translator.apply(
        payload,
        translator.translate_plugin_payload,
    )

    if new_payload != payload:
        translator.match_stats["plugin_showinfo"] += 1
        return prefix + new_payload

    return command


def patch_event_list(
    cmd_list: list,
    translator: Translator,
    stats: Counter[str],
) -> None:
    if not cmd_list:
        return
    if not isinstance(cmd_list, list):
        raise TypeError("事件 list 必须是数组")

    index = 0

    while index < len(cmd_list):
        command = cmd_list[index]

        if not isinstance(command, dict):
            index += 1
            continue

        code = command.get("code", 0)
        params = command.get("parameters")

        if not isinstance(params, list) or not params:
            index += 1
            continue

        if (
            code == 101
            and len(params) >= 5
            and isinstance(params[4], str)
            and params[4]
        ):
            old = params[4]
            new = translator.apply(old, translator.translate_visible)
            if new != old:
                params[4] = new
                stats["replaced"] += 1
            index += 1

        elif code in (401, 405) and isinstance(params[0], str):
            group_code = code
            group_start = index
            lines: list[str] = []

            while index < len(cmd_list):
                current = cmd_list[index]

                if (
                    isinstance(current, dict)
                    and current.get("code") == group_code
                    and isinstance(current.get("parameters"), list)
                    and current["parameters"]
                    and isinstance(current["parameters"][0], str)
                ):
                    current_params = current.get("parameters", [])
                    lines.append(
                        current_params[0]
                        if current_params
                        and isinstance(current_params[0], str)
                        else ""
                    )
                    index += 1
                else:
                    break

            joined = "\n".join(lines)
            whole_handlers = (
                translator.translate_exact,
                translator.translate_normalized_whole,
                translator.translate_english_whole,
                translator.translate_controlled_whole,
            )
            translated = joined
            for handler in whole_handlers:
                translated = translator.apply(joined, handler)
                if translated != joined:
                    break

            # 优先保留单行的整段译文（例如独立的 HP / 人名）；
            # 没有单行整段命中时，仍支持 v2 的跨行片段匹配。
            if translated == joined and len(lines) > 1:
                has_whole_line = any(
                    handler(line)[0] != line
                    for line in lines if line
                    for handler in whole_handlers
                )
                if not has_whole_line:
                    translated = translator.apply(joined, translator.translate_fragment)

            if translated != joined:
                patch_text_group(
                    cmd_list,
                    group_start,
                    lines,
                    translated,
                )
                stats["replaced"] += 1
            else:
                for offset, line in enumerate(lines):
                    if not line:
                        continue

                    new = translator.apply(
                        line,
                        translator.translate_visible,
                    )
                    if new != line:
                        cmd_list[
                            group_start + offset
                        ]["parameters"][0] = new
                        stats["replaced"] += 1

        elif (
            code == 102
            and len(params) >= 1
            and isinstance(params[0], list)
        ):
            for choice_index, choice in enumerate(params[0]):
                if not isinstance(choice, str) or not choice:
                    continue

                new = translator.apply(
                    choice,
                    translator.translate_visible,
                )
                if new != choice:
                    params[0][choice_index] = new
                    stats["replaced"] += 1

            index += 1

        elif (
            code == 402
            and len(params) >= 2
            and isinstance(params[1], str)
        ):
            old = params[1]
            new = translator.apply(old, translator.translate_visible)

            if new != old:
                params[1] = new
                stats["replaced"] += 1

            index += 1

        elif (
            code in (108, 408)
            and len(params) >= 1
            and isinstance(params[0], str)
        ):
            # 注释可能包含插件控制信息，只允许完整匹配。
            old = params[0]
            new = translator.apply(old, translator.translate_exact)

            if new != old:
                params[0] = new
                stats["replaced"] += 1

            index += 1

        elif (
            code == 356
            and len(params) >= 1
            and isinstance(params[0], str)
        ):
            # 只处理明确用于显示文本的 ShowInfo 命令。
            old = params[0]
            new = patch_show_info_command(old, translator)

            if new != old:
                params[0] = new
                stats["replaced"] += 1

            index += 1

        elif (
            code in (320, 324, 325)
            and len(params) >= 2
            and isinstance(params[1], str)
        ):
            old = params[1]
            new = translator.apply(old, translator.translate_visible)

            if new != old:
                params[1] = new
                stats["replaced"] += 1

            index += 1

        else:
            # 故意不处理：
            # 118/119 标签与跳转
            # 122 变量操作
            # 231 图片文件名
            # 241/245/249/250 音频文件名
            # 355/655 JavaScript
            # 其他插件命令
            index += 1


def patch_map(
    data: dict,
    translator: Translator,
    stats: Counter[str],
) -> None:
    display_name = data.get("displayName")
    if isinstance(display_name, str) and display_name:
        new = translator.apply(
            display_name,
            translator.translate_visible,
        )
        if new != display_name:
            data["displayName"] = new
            stats["replaced"] += 1

    for event in data.get("events") or []:
        if not isinstance(event, dict):
            continue

        # event.name 是编辑器内部名称，不翻译。
        for page in event.get("pages") or []:
            if isinstance(page, dict):
                patch_event_list(
                    page.get("list"),
                    translator,
                    stats,
                )


def patch_common_events(
    data: list,
    translator: Translator,
    stats: Counter[str],
) -> None:
    for entry in data:
        if not isinstance(entry, dict):
            continue

        # Common Event 的 name 通常是编辑器内部名称，不翻译。
        patch_event_list(
            entry.get("list"),
            translator,
            stats,
        )


def patch_named_list(
    data: list,
    translator: Translator,
    stats: Counter[str],
) -> None:
    for entry in data:
        if not isinstance(entry, dict):
            continue

        for field in ("name", "nickname"):
            value = entry.get(field)
            if isinstance(value, str) and value:
                new = translator.apply(value, translator.translate_visible)

                if new != value:
                    entry[field] = new
                    stats["replaced"] += 1

        for field in (
            "description",
            "profile",
            "message2",
            "message3",
            "message4",
        ):
            value = entry.get(field)
            if isinstance(value, str) and value:
                new = translator.apply(
                    value,
                    translator.translate_visible,
                )
                if new != value:
                    entry[field] = new
                    stats["replaced"] += 1

        message1 = entry.get("message1")
        if isinstance(message1, str) and message1:
            new = translator.apply(
                message1,
                translator.translate_battle_message,
            )
            if new != message1:
                entry["message1"] = new
                stats["replaced"] += 1

        for page in entry.get("pages") or []:
            if isinstance(page, dict):
                patch_event_list(
                    page.get("list"),
                    translator,
                    stats,
                )


def patch_system(
    data: dict,
    translator: Translator,
    stats: Counter[str],
) -> None:
    for field in ("gameTitle", "currencyUnit"):
        value = data.get(field)
        if isinstance(value, str) and value:
            new = translator.apply(
                value,
                translator.translate_visible,
            )
            if new != value:
                data[field] = new
                stats["replaced"] += 1

    terms = data.get("terms") or {}
    if not isinstance(terms, dict):
        raise TypeError("System.terms 必须是对象")

    for key in ("basic", "commands", "params"):
        values = terms.get(key)
        if not isinstance(values, list):
            continue

        for index, value in enumerate(values):
            if not isinstance(value, str) or not value:
                continue

            new = translator.apply(
                value,
                translator.translate_visible,
            )
            if new != value:
                values[index] = new
                stats["replaced"] += 1

    messages = terms.get("messages", {})
    if isinstance(messages, dict):
        for key, value in list(messages.items()):
            if not isinstance(value, str) or not value:
                continue

            new = translator.apply(
                value,
                translator.translate_visible,
            )
            if new != value:
                messages[key] = new
                stats["replaced"] += 1

    for key in (
        "armorTypes",
        "weaponTypes",
        "skillTypes",
        "elements",
        "equipTypes",
    ):
        values = data.get(key)
        if not isinstance(values, list):
            continue

        for index, value in enumerate(values):
            if not isinstance(value, str) or not value:
                continue

            new = translator.apply(
                value,
                translator.translate_visible,
            )
            if new != value:
                values[index] = new
                stats["replaced"] += 1

    # switches / variables 是编辑器内部标识，不翻译。


def patch_mapinfos(
    data: list,
    translator: Translator,
    stats: Counter[str],
) -> None:
    for entry in data:
        if not isinstance(entry, dict):
            continue

        name = entry.get("name")
        if not isinstance(name, str) or not name:
            continue

        # MapInfos.name 通常是编辑器地图树名称，只做完整匹配。
        new = translator.apply(
            name,
            translator.translate_exact,
        )
        if new != name:
            entry["name"] = new
            stats["replaced"] += 1


_NAMED_FILES = {"Actors.json", "Items.json", "Skills.json", "Armors.json", "Weapons.json", "Enemies.json", "Classes.json", "States.json", "Troops.json"}


def select_handler(name: str):
    if name == "System.json":
        return patch_system, dict
    if name == "CommonEvents.json":
        return patch_common_events, list
    if name == "MapInfos.json":
        return patch_mapinfos, list
    if re.fullmatch(r"Map[0-9]+\.json", name):
        return patch_map, dict
    if name in _NAMED_FILES:
        return patch_named_list, list
    return None


def atomic_write_json(path: Path, data: object) -> None:
    # 先在同一目录完整写入，再原子替换；写入失败不会截断原文件。
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temp = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        shutil.copymode(path, temp)
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("translation_file", type=Path)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只统计，不写入 JSON 文件",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    translation_file = args.translation_file.resolve()
    game_dir = Path(__file__).resolve().parent
    data_dir = game_dir / "data"
    backup_dir = game_dir / "data.before-safe-v3"

    if not translation_file.is_file():
        print(f"错误：找不到翻译文件：{translation_file}")
        sys.exit(1)

    if not data_dir.is_dir():
        print(f"错误：找不到游戏数据目录：{data_dir}")
        sys.exit(1)

    try:
        translations = load_translation(translation_file)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError) as exc:
        print(f"错误：无法加载翻译文件：{exc}")
        sys.exit(1)

    translator = Translator(translations)

    print(f"加载翻译文件：{translation_file}")
    print(f"有效翻译条目：{len(translations)}")
    print(
        "安全片段索引："
        f"{sum(len(v) for v in translator.fragment_index.values())} 条"
    )
    print(
        "规范化匹配索引："
        f"{sum(len(v) for v in translator.normalized_index.values())} 条"
    )

    if args.dry_run:
        print("模式：只读预演，不会写入文件")
    else:
        if not backup_dir.exists():
            shutil.copytree(data_dir, backup_dir)
            print(f"已备份当前 data：{backup_dir}")
        else:
            print(f"保留已有补丁前备份：{backup_dir}")

    stats: Counter[str] = Counter()

    skipped: list[tuple[str, str]] = []
    ignored = 0
    for json_file in sorted(data_dir.glob("*.json")):
        name = json_file.name
        selection = select_handler(name)
        if selection is None:
            ignored += 1
            continue
        handler, expected_type = selection
        local_stats: Counter[str] = Counter()
        old_match_stats = translator.match_stats.copy()
        print(f"处理 {name}...", flush=True)
        try:
            raw = json_file.read_text(encoding="utf-8-sig")
            if not raw.strip():
                skipped.append((name, "空文件或仅有空白/BOM"))
                print("  跳过：空文件或仅有空白/BOM")
                continue
            data = json.loads(raw)
            if data is None or data == [] or data == {} or data == "":
                skipped.append((name, "空 JSON 数据"))
                print("  跳过：空 JSON 数据")
                continue
            if not isinstance(data, expected_type):
                raise TypeError(f"顶层应为 {expected_type.__name__}，实际为 {type(data).__name__}")
            handler(data, translator, local_stats)
            count = local_stats["replaced"]
            if count:
                if not args.dry_run:
                    atomic_write_json(json_file, data)
                stats["files"] += 1
                stats["replaced"] += count
                print(f"  {name}: {count} 处替换")
        except (OSError, UnicodeError, ValueError, TypeError, AttributeError, KeyError, IndexError) as exc:
            # 失败的文件不提交，撤销匹配统计，其他文件继续处理。
            translator.match_stats = old_match_stats
            skipped.append((name, f"{type(exc).__name__}: {exc}"))
            print(f"  警告：跳过 {name}：{type(exc).__name__}: {exc}", file=sys.stderr, flush=True)

    if ignored:
        print(f"忽略非白名单 JSON：{ignored} 个（未读取或写入）")
    if skipped:
        print(f"跳过 {len(skipped)} 个文件（保持原样，请检查异常项）：")
        for name, reason in skipped:
            print(f"  {name}: {reason}")

    print()
    if args.dry_run:
        print(
            f"预演完成：预计修改 {stats['files']} 个文件，"
            f"替换 {stats['replaced']} 处文本。"
        )
    else:
        print(
            f"完成：共修改 {stats['files']} 个文件，"
            f"替换 {stats['replaced']} 处文本。"
        )

    if translator.match_stats:
        print("匹配方式：")
        for reason, count in translator.match_stats.most_common():
            print(f"  {reason}: {count}")


if __name__ == "__main__":
    main()

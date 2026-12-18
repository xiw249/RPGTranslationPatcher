#!/usr/bin/env python3
"""Local RPG Maker XP/VX/VX Ace dictionary patcher, Python 3.10+, no dependencies.
Game code is never loaded. Patch selected string payloads in Ruby Marshal 4.8
and keep all other data opaque. Output always goes to a new folder.
"""
from __future__ import annotations

import argparse
import array
import base64
from collections import Counter
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import sys
import tempfile
import unicodedata

ENGINES = {".rgssad": ("XP", ".rxdata", 1), ".rgss2a": ("VX", ".rvdata", 1),
           ".rgss3a": ("VX Ace", ".rvdata2", 3)}
LOOSE = {ext: name for name, ext, ver in ENGINES.values()}
MASK = 0xffffffff
LIMIT = 64 << 20  # limit per database member, not per archive
MAX_FILES = 200_000
WORD = struct.Struct("<I")


class Invalid(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise Invalid(message)


def readn(f, n):
    data = f.read(n)
    require(len(data) == n, "归档提前结束")
    return data


def word(f):
    return WORD.unpack(readn(f, 4))[0]


def crypt(data, key):
    # Payload keys advance once per dword. File headers use a separate state.
    tail = (-len(data)) % 4
    buf = array.array('I')
    buf.frombytes(data + b'\0' * tail)
    if sys.byteorder != "little":
        buf.byteswap()
    for i, v in enumerate(buf):
        buf[i] = v ^ key
        key = (key * 7 + 3) & MASK
    if sys.byteorder != "little":
        buf.byteswap()
    return buf.tobytes()[:len(data)]


@dataclass(frozen=True, slots=True)
class Member:
    name: bytes
    pos: int
    size: int
    key: int
    header: int
    mask: int


def index(f, version):
    size = os.fstat(f.fileno()).st_size
    f.seek(0)
    require(readn(f, 8) == b"RGSSAD\0" + bytes([version]),
            "归档头与扩展名不符，可能是自定义格式。未修改游戏。")
    items = []
    if version == 1:
        state = 0xdeadcafe

        def take():
            nonlocal state
            old = state
            state = (state * 7 + 3) & MASK
            return old

        while f.tell() < size:
            n = word(f) ^ take()
            require(0 < n <= 4096, "文件名长度异常，可能使用了非标准归档")
            name = bytes(v ^ (take() & 255) for v in readn(f, n))
            at, mask = f.tell(), take()
            length = word(f) ^ mask
            require(f.tell() + length <= size, "归档成员超出文件边界")
            items.append(Member(name, f.tell(), length, state, at, mask))
            require(len(items) <= MAX_FILES, "归档成员过多")
            f.seek(length, 1)
    else:
        mask = (word(f) * 9 + 3) & MASK
        name_key = WORD.pack(mask)
        while True:
            at = f.tell()
            pos = word(f) ^ mask
            if pos == 0:
                break
            length, key, n = (word(f) ^ mask for _ in range(3))
            require(0 < n <= 4096 and pos + length <= size, "VX Ace 归档索引异常")
            name = bytes(v ^ name_key[i % 4] for i, v in enumerate(readn(f, n)))
            items.append(Member(name, pos, length, key, at, mask))
            require(len(items) <= MAX_FILES, "归档成员过多")
        end = f.tell()
        for item in sorted(items, key=lambda m: (m.pos, m.size)):
            require(item.pos >= end, "归档数据与索引或其他文件重叠")
            end = item.pos + item.size
    require(items, "归档没有内容")
    return items


def member_data(f, item):
    require(item.size <= LIMIT, "数据库文件超过 64 MiB")
    f.seek(item.pos)
    return crypt(readn(f, item.size), item.key)


def copy_range(src, out, n):
    require(n >= 0, "归档偏移无效")
    while n:
        chunk = readn(src, min(1 << 20, n))
        out.write(chunk)
        n -= len(chunk)


def rebuild(src, dst, version, items, changes):
    """Preserve original paths, metadata, gaps and all unmodified ciphertext."""
    def modify(out, item, new):
        pos = out.tell()
        if version == 1:
            out.seek(-4, 1)
            out.write(WORD.pack(len(new) ^ item.mask))
        else:
            require(pos <= MASK, "VX Ace 归档偏移超限")
            out.seek(item.header)
            out.write(WORD.pack(pos ^ item.mask) + WORD.pack(len(new) ^ item.mask))
            out.seek(pos)
        out.write(crypt(new, item.key))

    with src.open("rb") as inp, dst.open("xb") as out:
        for i in sorted(range(len(items)), key=lambda k: (items[k].pos, items[k].size)):
            item = items[i]
            copy_range(inp, out, item.pos - inp.tell())
            if i in changes:
                modify(out, item, changes[i])
                inp.seek(item.size, 1)
            else:
                if version == 3:
                    pos = out.tell()
                    require(pos <= MASK, "VX Ace 归档偏移超限")
                    out.seek(item.header)
                    out.write(WORD.pack(pos ^ item.mask))
                    out.seek(pos)
                copy_range(inp, out, item.size)
        shutil.copyfileobj(inp, out, 1 << 20)
    # Re-open independently and check every payload, including untouched assets.
    with src.open("rb") as inp, dst.open("rb") as out:
        after = index(out, version)
        require(len(after) == len(items), "复核失败：归档条目数量变化")
        for i, (old, new) in enumerate(zip(items, after)):
            require((old.name, old.key) == (new.name, new.key), "复核失败：成员顺序或标识变化")
            if i in changes:
                require(member_data(out, new) == changes[i], "复核失败：译文写入异常")
            else:
                require(new.size == old.size, "复核失败：资源长度变化")
                inp.seek(old.pos)
                out.seek(new.pos)
                left = old.size
                while left:
                    n = min(left, 1 << 20)
                    require(readn(inp, n) == readn(out, n), "复核失败：非目标资源变化")
                    left -= n


# Non-executing Marshal reader. No Ruby interpreter, class loading, script
# evaluation, _load callbacks, or archive-controlled destination filenames.
@dataclass(slots=True, eq=False)
class Text:
    start: int              # position of the original length prefix
    end: int
    raw: bytes
    enc: str = "utf-8"
    ascii_marker: int = -1
    refs: int = 1


@dataclass(slots=True, eq=False)
class Obj:
    name: bytes
    fields: dict = field(default_factory=dict)


def packed(n):
    require(0 <= n < 2**31, "字符串长度异常")
    if n == 0:
        return b"\x00"
    if n <= 122:
        return bytes([n + 5])
    k = (n.bit_length() + 7) // 8
    return bytes([k]) + n.to_bytes(k, "little")


class Reader:
    def __init__(self, data):
        self.data = data
        self.p = 0
        self.symbols = []
        self.table = []
        self.arrays = []
        self.objects = []
        self.tokens = 0
        require(self.take(2) == b"\x04\x08", "不是标准 Ruby Marshal 4.8 数据")
        self.root = self.read()
        require(self.p == len(data), "数据库末尾存在未识别数据")

    def take(self, n):
        end = self.p + n
        require(n >= 0 and end <= len(self.data), "Marshal 数据被截断")
        val = self.data[self.p:end]
        self.p = end
        return val

    def num(self):
        x = self.take(1)[0]
        if x > 127:
            x -= 256
        if x == 0:
            return 0
        if abs(x) > 4:
            return x - 5 if x > 0 else x + 5
        value = int.from_bytes(self.take(abs(x)), "little")
        return value if x > 0 else value - (1 << (-8 * x))

    def count(self):
        n = self.num()
        require(0 <= n <= min(2_000_000, len(self.data) - self.p), "容器大小异常")
        return n

    def blob(self):
        return self.take(self.num())

    def add(self, obj):
        self.table.append(obj)
        return obj

    def sym(self, depth):
        result = self.read(depth + 1)
        require(isinstance(result, bytes), "无效的 Ruby 符号")
        return result

    def fields(self, obj, depth):
        for _ in range(self.count()):
            key = self.sym(depth)
            start = self.p
            val = self.read(depth + 1)
            if isinstance(obj, Obj):
                obj.fields[key] = val
            if isinstance(obj, Text):
                if key == b"E" and val is False:
                    obj.ascii_marker = start
                if key == b"encoding":
                    obj.enc = val.raw.decode("ascii", "replace").lower() if isinstance(val, Text) else "unknown"

    def read(self, d=0):
        self.tokens += 1
        require(d < 160 and self.tokens <= 3_000_000, "Marshal 结构过深或过大")
        t = self.take(1)
        if t == b"0":
            return None
        if t in (b"T", b"F"):
            return t == b"T"
        if t == b"i":
            return self.num()
        if t == b":":
            sym = self.blob()
            self.symbols.append(sym)
            return sym
        if t in (b";", b"@"):
            idx = self.num()
            tab = self.symbols if t == b";" else self.table
            require(0 <= idx < len(tab), "引用索引越界")
            item = tab[idx]
            if isinstance(item, Text):
                item.refs += 1
            return item
        if t == b'I':
            obj = self.read(d + 1)
            self.fields(obj, d)
            return obj
        if t == b'"':
            start = self.p
            raw = self.blob()
            return self.add(Text(start, self.p, raw))
        if t == b'[':
            a = self.add([])
            self.arrays.append(a)
            for _ in range(self.count()):
                a.append(self.read(d + 1))
            return a
        if t in (b'{', b'}'):
            obj = self.add(Obj(b"Hash"))
            for _ in range(2 * self.count() + (t == b'}')):
                self.read(d + 1)
            return obj
        if t in (b'o', b'S'):
            obj = self.add(Obj(self.sym(d)))
            self.objects.append(obj)
            self.fields(obj, d)
            return obj
        if t in (b'f', b'c', b'm', b'M', b'/'):
            self.blob()
            if t == b'/':
                self.take(1)
            return self.add(None)
        if t == b'l':
            self.take(1)
            self.take(2 * self.num())
            return self.add(None)
        if t in (b'u', b'U', b'd'):
            self.sym(d)
            self.add(None)
            if t == b'u':
                self.blob()
            else:
                self.read(d + 1)
            return None
        if t in (b'C', b'e'):
            self.sym(d)
            return self.read(d + 1)
        raise Invalid(f"不支持的 Marshal 类型 0x{t.hex()}，位置 {self.p-1}")


# Only database records and visible event parameters. Never scan raw bytes.
DB = re.compile(r"(?:Actors|Classes|Skills|Items|Weapons|Armors|Enemies|States|Troops|CommonEvents|System|Map\d+)", re.I)
FIELDS = {
    b"Actor": "name nickname description",
    b"Class": "name", b"Enemy": "name",
    b"Weapon": "name description", b"Armor": "name description",
    b"Item": "name description", b"Skill": "name description message1 message2",
    b"State": "name message1 message2 message3 message4",
    b"Map": "display_name",
    b"System": "game_title currency_unit elements skill_types weapon_types armor_types",
    b"System::Terms": "basic params etypes commands level level_a hp hp_a mp mp_a sp sp_a "
                      "atk def spi agi weapon1 weapon2 weapon armor1 armor2 armor3 armor4 "
                      "armor5 attack skill guard item equip status save game_end fight escape "
                      "new_game continue shutdown to_title cancel gold",
    b"System::Words": "gold hp sp str dex agi int atk pdef mdef weapon armor1 armor2 "
                      "armor3 armor4 attack skill guard item equip",
}
CONTROL = re.compile(r"\\(?:[A-Za-z]+(?:\[[^\]\r\n]*\])?|[{}.$|!><^\\])|%(?:\d+\$[a-zA-Z]|\d+|[sdf])")
EDGE = re.compile(r"(?:\s|\\(?:[A-Za-z]+\[[^\]\r\n]*\]|[{}.$|!><^]))+")
BAD = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def norm(s):
    return " ".join(unicodedata.normalize("NFC", s).split())


def controls(s):
    return CONTROL.findall(s)


def load_dict(path):
    def unique(pairs):
        result = {}
        for k, v in pairs:
            require(k not in result or v == result[k], "字典中存在同一原文的不同译文，请先消除冲突")
            result[k] = v
        return result

    with path.open(encoding="utf-8-sig") as fp:
        data = json.load(fp, object_pairs_hook=unique)
    require(isinstance(data, dict), '翻译 JSON 顶层应为对象，如 {"Hello":"你好"}')
    valid = {k: v for k, v in data.items()
             if isinstance(v, str) and k.strip() and v.strip() and k != v}
    require(valid, "没有有效的原文和译文，请检查字典格式")
    return valid


class Dictionary:
    def __init__(self, entries):
        self.exact = entries
        self.folded = {}
        for src, dst in entries.items():
            key = norm(src)
            if self.folded.setdefault(key, dst) != dst:
                self.folded[key] = None

    def lookup(self, s):
        if not s or not s.strip():
            return None
        if s in self.exact:
            return self.exact[s]
        key = norm(s)
        translated = self.folded.get(key)
        if translated is not None:
            return s[:len(s)-len(s.lstrip())] + translated.strip() + s[len(s.rstrip()):]
        return None

    def find(self, s):
        dest = self.lookup(s)
        if dest is not None:
            return dest
        # Match the visible text inside a color/format wrapper without
        # stripping or moving in-line variables and placeholders.
        start, end = 0, len(s)
        for m in EDGE.finditer(s):
            if m.start() == 0:
                start = m.end()
            if m.end() == len(s):
                end = m.start()
        if (start or end < len(s)) and start < end:
            core = self.lookup(s[start:end])
            if core is not None:
                return s[:start] + core + s[end:]
        return None


def event(cmd):
    if isinstance(cmd, Obj) and cmd.name == b"RPG::EventCommand":
        p = cmd.fields.get(b"@parameters")
        if isinstance(p, list):
            return cmd.fields.get(b"@code"), p
    return None, []


class Editor:
    def __init__(self, dic, engine, reader):
        self.dic = dic
        self.engine = engine
        self.reader = reader
        self.edits = {}
        self.stats = Counter()
        self.seen = set()
        self.used = set()
        self.added_bytes = 0

    def decode(self, text):
        if not isinstance(text, Text) or not text.raw:
            return None
        if text not in self.seen:
            self.stats["visible"] += 1
            self.seen.add(text)
        if text.enc not in ("utf-8", "utf8", "ascii-8bit"):
            self.stats["encoding"] += 1
            return None
        try:
            return text.raw.decode("utf-8")
        except UnicodeError:
            self.stats["encoding"] += 1
            return None

    def plan(self, nodes, src, dst):
        if dst is None:
            return False
        dst = dst.replace("\r\n", "\n").replace("\r", "\n")
        if len(nodes) == 1 and "\n" in src[0]:
            chunks = [dst]
        else:
            chunks = dst.split("\n")
        if len(chunks) != len(nodes):
            self.stats["lines"] += 1
            return False
        if any(controls(x) != controls(y) or BAD.search(y) or (x.strip() and not y.strip())
               for x, y in zip(src, chunks)):
            self.stats["control"] += 1
            return False
        if any(t.refs > 1 for t in nodes):
            self.stats["linked"] += 1
            return False
        try:
            values = [y.encode("utf-8") for y in chunks]
        except UnicodeError:
            self.stats["encoding"] += 1
            return False
        for t, val in zip(nodes, values):
            self.used.add(t)
            if val != t.raw:
                self.added_bytes += max(0, len(val) - len(t.raw))
                require(self.added_bytes <= LIMIT, "译文使数据文件超过上限")
                self.edits[t] = val
        return True

    def single(self, text):
        if not isinstance(text, Text) or text in self.used:
            return
        value = self.decode(text)
        if value:
            self.plan([text], [value], self.dic.find(value))

    def group(self, texts):
        if len(texts) < 2:
            return
        lines = [self.decode(t) for t in texts]
        if any(x is None for x in lines):
            return
        translated = self.dic.find("\n".join(lines))
        if translated is None:
            translated = self.dic.lookup("".join(lines))
        self.plan(texts, lines, translated)

    def dialogue(self, arr):
        # XP uses 101 for the first line. In VX/Ace it holds face metadata.
        lines = []
        last = None
        for cmd in arr:
            code, p = event(cmd)
            if not p or not isinstance(p[0], Text) or (code not in (401, 405)
                    and not (code == 101 and self.engine == "XP")):
                self.group(lines)
                lines = []
                last = None
                continue
            if code == 101 or (last is not None and last != code):
                self.group(lines)
                lines = []
            lines.append(p[0])
            last = 401 if code == 101 else code
        self.group(lines)

    def collect(self):
        for arr in self.reader.arrays:
            if len(arr) > 1 and any(isinstance(o, Obj) and o.name == b"RPG::EventCommand" for o in arr):
                self.dialogue(arr)
        for obj in self.reader.objects:
            if not obj.name.startswith(b"RPG::"):
                continue
            for name in FIELDS.get(obj.name[5:], "").split():
                v = obj.fields.get(b"@" + name.encode())
                if isinstance(v, list):
                    for item in v:
                        self.single(item)
                else:
                    self.single(v)
            code, p = event(obj)
            if not p:
                continue
            if code in (401, 405) or (self.engine == "XP" and code == 101):
                self.single(p[0])
            elif code == 102 and isinstance(p[0], list):
                for choice in p[0]:
                    self.single(choice)
            elif code in (320, 324, 325, 402) and len(p) >= 2:
                self.single(p[1])
        self.stats["changed"] = len(self.edits)

    def render(self):
        src = self.reader.data
        edits = []
        for t, raw in self.edits.items():
            edits.append((t.start, t.end, packed(len(raw)) + raw))
            if t.ascii_marker >= 0 and not raw.isascii():
                edits.append((t.ascii_marker, t.ascii_marker + 1, b"T"))
        out = bytearray()
        pos = 0
        for start, end, payload in sorted(edits):
            require(pos <= start, "重叠的修改，拒绝写入")
            out.extend(src[pos:start])
            out.extend(payload)
            pos = end
        out.extend(src[pos:])
        require(len(out) <= LIMIT, "译文使单个数据文件超过上限")
        result = bytes(out)
        checked = Reader(result)
        before = self.reader
        require(len(checked.table) == len(before.table) and
                before.symbols == checked.symbols and before.tokens == checked.tokens,
                "译文导致结构变化")
        for t, new in zip(before.table, checked.table):
            if isinstance(t, Text):
                require(isinstance(new, Text) and new.refs == t.refs and
                        new.raw == self.edits.get(t, t.raw), "字符串复核失败")
        return result


def patch_bytes(raw, dic, engine):
    r = Reader(raw)
    editor = Editor(dic, engine, r)
    editor.collect()
    return (editor.render() if editor.edits else None), editor.stats


def valid_name(name, ext):
    return (name.lower().endswith(ext) and DB.fullmatch(name[:-len(ext)]) is not None)


def loose_files(folder):
    return sorted((p for p in folder.iterdir() if p.is_file() and not p.is_symlink()
                   and p.suffix.lower() in LOOSE and DB.fullmatch(p.stem)),
                  key=lambda p: p.name.lower())


def find_game(path):
    """Accept the selected archive, the game root, or a loose Data folder."""
    path = Path(path).expanduser().resolve(strict=True)
    if path.is_dir() and path.name.lower() != "data":
        matches = [p for p in path.iterdir() if p.is_file() and not p.is_symlink()
                   and p.suffix.lower() in ENGINES]
        if not matches:
            matches = [p for p in path.iterdir() if p.is_dir() and not p.is_symlink()
                       and p.name.lower() == "data" and loose_files(p)]
        require(len(matches) == 1, "请明确选择一份 RGSS 归档或含旧版数据的 Data 目录")
        path = matches[0]
    if path.is_file() and path.suffix.lower() in ENGINES:
        engine, ext, ver = ENGINES[path.suffix.lower()]
        return path, engine, ext, ver
    require(path.is_dir() and path.name.lower() == "data", "不支持的旧版数据路径")
    files = loose_files(path)
    exts = {p.suffix.lower() for p in files}
    require(len(exts) == 1, "Data 中没有旧版数据库或包含多代引擎数据")
    ext = exts.pop()
    require(not any(p.suffix.lower() in ENGINES for p in path.parent.iterdir()),
            "同目录还存在归档，请从游戏根目录选择归档，以免散装数据未被读取")
    return path, LOOSE[ext], ext, None


def stamp(p):
    s = p.stat()
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns


def copy_tree(src, dst, exclude):
    """Copy regular files without following symlinks or traversing outside src."""
    for p in src.iterdir():
        if p == exclude:
            continue
        mode = p.lstat().st_mode
        require(not stat.S_ISLNK(mode), f"副本包含符号链接，已停止：{p.name}")
        new = dst / p.name
        if stat.S_ISDIR(mode):
            new.mkdir()
            copy_tree(p, new, exclude)
        elif stat.S_ISREG(mode):
            shutil.copy2(p, new)
        else:
            raise Invalid(f"发现特殊文件，已停止：{p.name}")


def emit_copy(target, ver, items, changes, stamps):
    root = target.parent
    # A lone database on the desktop is not permission to duplicate the desktop.
    names = {p.name.lower() for p in root.iterdir() if p.is_file() and not p.is_symlink()}
    base = target.stem.lower() if ver else "game"
    full = bool({base + ".exe", base + ".ini", "game.exe", "game.ini"} & names)
    require(root != Path.home() and root != root.parent, "请将游戏放进单独的文件夹后重试")
    parent = root.parent if full else root
    stem = root.name if full else target.stem
    if full:
        require(parent != root and root.name.lower() not in {"desktop", "downloads", "documents", "applications"},
                "请选择单独的游戏目录")
    for p, before in stamps.items():
        require(stamp(p) == before, "扫描后游戏文件已改变，请重新运行")
    with tempfile.TemporaryDirectory(prefix=".rpg-work-", dir=parent) as temp:
        work = Path(temp) / "output"
        work.mkdir()
        if full:
            print("正在复制游戏文件，原目录保持不变…", flush=True)
            copy_tree(root, work, target if ver else None)
        if ver:
            print("正在生成译版归档并逐项校验…", flush=True)
            rebuild(target, work / target.name, ver, items, changes)
            shutil.copymode(target, work / target.name)
        else:
            if not full:
                (work / target.name).mkdir()
                copy_tree(target, work / target.name, None)
            for p, raw in changes.items():
                dst = work / target.name / p.name
                with tempfile.NamedTemporaryFile(dir=dst.parent, delete=False) as tmp:
                    tmp.write(raw)
                os.replace(tmp.name, dst)
                require(dst.read_bytes() == raw, "数据写回校验失败")
        for p, before in stamps.items():
            require(stamp(p) == before, "写入期间原数据有变化，已取消输出")
        base_name = stem + (" [Patched]" if full else " [Patch only]")
        final = parent / base_name
        repeat = 1
        while os.path.lexists(final):
            repeat += 1
            final = parent / f"{base_name} {repeat}"
        work.rename(final)
    if not full:
        print("未发现游戏启动文件，仅输出译版归档或 Data，请放入另备的对应游戏副本。")
    print(f"输出目录：{final}", flush=True)
    return final


def run(game, dictionary, dry=True):
    target, engine, ext, ver = find_game(game)
    jp = Path(dictionary).expanduser().resolve(strict=True)
    require(jp.is_file() and jp.suffix.lower() == ".json" and not jp.is_relative_to(target),
            "请提供 Data 目录外的翻译 JSON")
    dic = Dictionary(load_dict(jp))
    print(f"RPG Maker {engine} · {target.name} · 有效词条 {len(dic.exact)}", flush=True)
    stats, changes, stamps, items = Counter(), {}, {}, []
    errors = []

    def visit(key, name, read):
        stats['files'] += 1
        try:
            raw = read()
            if not raw:
                raise Invalid("空文件")
            new, counts = patch_bytes(raw, dic, engine)
        except (Invalid, RecursionError) as exc:
            errors.append(name)
            print(f"警告：{name} 保持原样（{exc}）", flush=True)
            return
        stats.update(counts)
        if new is not None:
            if not dry:
                changes[key] = new
            stats["edited"] += 1
            print(f"  {name}  →  {counts['changed']} 处", flush=True)
        elif stats['files'] % 50 == 0:
            print(f"  已检查 {stats['files']} 个数据库文件…", flush=True)

    if ver:
        stamps[target] = stamp(target)
        with target.open("rb") as f:
            items = index(f, ver)
            print(f"识别到归档 v{ver}，共 {len(items)} 项。只读入可翻译的数据库。", flush=True)
            known = set()
            for i, item in enumerate(items):
                name = item.name.replace(b"\\", b"/").decode("ascii", "replace")
                folder, _, leaf = name.rpartition("/")
                if folder.lower() != "data" or not valid_name(leaf, ext):
                    continue
                require(leaf.lower() not in known, "发现重复数据库路径，已停止")
                known.add(leaf.lower())
                visit(i, leaf, lambda: member_data(f, item))
    else:
        for p in loose_files(target):
            stamps[p] = stamp(p)
            def get_file():
                require(p.stat().st_size <= LIMIT, "数据库文件超过 64 MiB")
                return p.read_bytes()
            visit(p, p.name, get_file)

    require(stats["files"], f"未发现标准的 Data/*{ext} 数据库")
    print(f"扫描 {stats['files']} 个文件，可见文本 {stats['visible']} 处，"
          f"可修改 {stats['edited']} 个文件 / {stats['changed']} 处，跳过文件 {len(errors)} 个。")
    for k, why in [('control', '控制码或占位符不一致'), ('lines', '对话行数不一致'),
                   ('encoding', '非 UTF-8 或不明编码'), ('linked', '字符串有共享引用')]:
        if stats[k]:
            print(f"保守跳过：{why}（{stats[k]} 次）")
    if not stats['changed']:
        print("没有可安全写入的匹配，未生成文件。请检查字典原文和游戏版本。")
        return 2, None
    output = None if dry else emit_copy(target, ver, items, changes, stamps)
    print(("预演结束，未写入。" if dry else "副本校验完成，未改动原游戏。"), flush=True)
    if errors:
        print("存在跳过项，请查看上方警告。")
    return 0, output


def main():
    parser = argparse.ArgumentParser(description="XP/VX/VX Ace · 只读预演或输出译版副本")
    parser.add_argument("game", type=Path, help="游戏目录、归档文件或 Data")
    parser.add_argument("dictionary", type=Path, help="原文到译文的 JSON 字典")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--apply", action="store_true", help="生成独立副本")
    action.add_argument("--dry-run", action="store_true", help="预演，不写入（默认）")
    parser.add_argument("--ui-result", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        status, output = run(args.game, args.dictionary, not args.apply)
        if args.ui_result and status == 0 and output is not None:
            # Stable single-line path record for Swing, independent of localized log text.
            path = base64.b64encode(str(output).encode("utf-8")).decode("ascii")
            print("RPGTP-OUTPUT " + path, flush=True)
        return status
    except (OSError, ValueError, RecursionError, struct.error, OverflowError) as e:
        print(f"停止：{e}。原游戏未修改。", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

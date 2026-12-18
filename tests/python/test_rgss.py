"""Synthetic RGSS fixtures. The encoders here do not use patcher writers."""
import os
import contextlib
import io
import json
from pathlib import Path
from struct import pack
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src/python"))
from rgss import rgss_patch as r


def long(n):
    if not n:
        return b"\0"
    if 0 < n < 123:
        return bytes([n+5])
    if -123 < n < 0:
        return bytes([n+251])
    val = pack("<I", n).rstrip(b"\0")
    return bytes([len(val)]) + val


def blob(s):
    b = s if isinstance(s, bytes) else s.encode()
    return long(len(b)) + b


def sym(s):
    return b":" + blob(s)


def txt(s, enc=None):
    body = b'"' + blob(s)
    return body if enc is None else b'I'+body+b'\x06:\x06E'+enc


def obj(cls, **attrs):
    return b'o'+sym("RPG::"+cls)+long(len(attrs))+b''.join(
        sym('@'+k)+v for k,v in attrs.items())


def arr(*nodes):
    return b'['+long(len(nodes))+b''.join(nodes)


def cmd(n, *args):
    return obj("EventCommand", code=b'i'+long(n), indent=b'i\0', parameters=arr(*args))


def db(*nodes):
    return b'\x04\x08'+arr(b'0', *nodes)


def payload(data, k):
    out = bytearray()
    for i, c in enumerate(data):
        if i and i%4 == 0:
            k = (7*k+3) % (1<<32)
        out.append(c ^ ((k >> (8*(i%4))) & 255))
    return bytes(out)


def archive1(files):
    # Independent byte-by-byte encoding of a small RGSSAD stream.
    data = bytearray(b"RGSSAD\x00\x01")
    x = 0xDEADCAFE
    for name, body in files:
        keychain = [x]
        for _ in range(len(name)+2):
            keychain.append((keychain[-1]*7+3) % 4294967296)
        data += pack("<I", len(name)^x)
        data += bytes(c ^ (k&255) for c,k in zip(name,keychain[1:]))
        data += pack("<I", len(body)^keychain[-2])
        x = keychain[-1]
        data += payload(body,x)
    return bytes(data)


def archive3(files):
    seed = 0x13579BDF
    m = (seed*9+3)%4294967296
    pointer = 12 + sum(16+len(k) for k,v in files) + 16
    head = bytearray(b"RGSSAD\x00\x03"+pack('<I',seed))
    data = bytearray()
    for i,(k,v) in enumerate(files):
        secret = 0x72506BFE+i
        head += pack('<IIII', (pointer+len(data))^m,len(v)^m,secret^m,len(k)^m)
        head += bytes(a^b for a,b in zip(k, pack('<I',m)*len(k)))
        data += payload(v,secret)
    return bytes(head)+pack('<IIII',m,m,m,m)+bytes(data)


def fixture(translated=False, ext="rvdata"):
    name, line, choice = ("小夜","欢迎回来！","继续") if translated else ("さよ","おかえり！","続ける")
    actors = db(obj("Actor", name=txt(name), character_name=txt("さよ"),
                    face_name=txt("さよ"), note=txt("さよ"), id=b'i\x06'))
    commands = arr(cmd(101,txt("さよ"), b'i\0', b'i\0', b'i\0'),
                   cmd(401,txt(line)),cmd(102,arr(txt(choice),txt("Cancel")),b'i\0'),
                   cmd(402,b'i\0',txt(choice)),cmd(355,txt("さよ")),cmd(118,txt("さよ")),
                   cmd(231,b'i\6',txt("さよ")),cmd(108,txt("さよ")),cmd(0))
    ev = obj("Event", name=txt("さよ"), pages=arr(obj("Event::Page",list=commands)))
    tile = b'u'+sym('Table')+blob(bytes(range(96)))
    mp = b"\x04\x08"+obj("Map",data=tile,events=b'{\x06i\x06'+ev)
    def path(n):
        return ("Data\\"+n+"."+ext).encode()
    return [(path("Actors"),actors), (b"Graphics\\Pictures\\x.png",b"\x89PNG"+bytes(range(250))),
            (path("Scripts"),b"NOT_EXECUTABLE\x00\xff"),(path("Map001"),mp),
            (path("Map002"),b""),(path("Map003"),b"\x04\x08\xff"),(b"Audio/SE/test.ogg",b"odd")]


WORDS = {"さよ":"小夜", "おかえり！":"欢迎回来！", "続ける":"继续"}


def make_game(folder, engine=".rgss2a"):
    root=Path(folder)
    root.mkdir(parents=True, exist_ok=True)
    for name in ("Game.exe","Game.ini","RGSS202J.dll"):
        (root/name).write_bytes(b"placeholder")
    (root/"Fonts").mkdir()
    (root/"Graphics").mkdir()
    (root/"Audio").mkdir()
    (root/"Audio"/"original.mp3").write_bytes(b"same audio")
    ext = {".rgssad":"rxdata",".rgss2a":"rvdata",".rgss3a":"rvdata2"}[engine]
    writer = archive3 if engine==".rgss3a" else archive1
    game = root/("Game"+engine)
    game.write_bytes(writer(fixture(False,ext)))
    (root/"汉化 字典.json").write_text(json.dumps(WORDS,ensure_ascii=False),encoding='utf-8-sig')
    return game


class TestLegacy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="RGSS test ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.game = self.root/"游戏 test"
        self.p = make_game(self.game)
        self.dict = self.game/"汉化 字典.json"
        self.log = io.StringIO()
        ctx = contextlib.redirect_stdout(self.log)
        ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)

    def test_vx_copy_exact_full_archive(self):
        original = self.p.read_bytes()
        code,out = r.run(self.game,self.dict,False)
        self.assertEqual((0,"游戏 test [Patched]"),(code,out.name))
        self.assertEqual(original,self.p.read_bytes())
        self.assertEqual(archive1(fixture(True)),(out/self.p.name).read_bytes())
        self.assertIn("跳过文件 2 个", self.log.getvalue())
        self.assertIn("4 处", self.log.getvalue())
        self.assertEqual((out/"Audio/original.mp3").read_bytes(),b"same audio")
        self.assertFalse((out/"Data").exists())

    def test_repeat_output(self):
        out=r.run(self.p,self.dict,False)[1]
        p2=r.run(self.p,self.dict,False)[1]
        self.assertNotEqual(out,p2)
        self.assertEqual((out/self.p.name).read_bytes(),(p2/self.p.name).read_bytes())

    def test_read_only(self):
        before = {f:f.read_bytes() for f in self.root.rglob("*") if f.is_file()}
        self.assertEqual(r.run(self.p,self.dict),(0,None))
        self.assertEqual(before,{f:f.read_bytes() for f in self.root.rglob("*") if f.is_file()})
        self.assertEqual(list(self.root.iterdir()),[self.game])

    def test_no_matches(self):
        self.dict.write_text('{"X":"Y"}')
        self.assertEqual(r.run(self.p,self.dict,False),(2,None))
        self.assertEqual(list(self.root.iterdir()),[self.game])

    def test_ace(self):
        game=make_game(self.root/"Ace",".rgss3a")
        items=fixture(True,"rvdata2")
        code,out=r.run(game,self.dict,False)
        self.assertEqual((out/game.name).read_bytes(),archive3(items))

    def test_xp_and_first_line(self):
        game=make_game(self.root/"XP",".rgssad")
        code,out=r.run(game,self.dict,False)
        expected=fixture(True,"rxdata")
        # XP first line, unlike VX's face metadata, is translatable.
        old=cmd(101,txt("さよ"),b'i\0',b'i\0',b'i\0')
        new=cmd(101,txt("小夜"),b'i\0',b'i\0',b'i\0')
        expected[3]=(expected[3][0],expected[3][1].replace(old,new))
        self.assertEqual((out/game.name).read_bytes(),archive1(expected))

    def test_loose(self):
        self.p.unlink()
        data=self.game/"Data"
        data.mkdir()
        for name,raw in fixture():
            if name.startswith(b"Data"):
                (data/name.split(b"\\")[1].decode()).write_bytes(raw)
        code,out=r.run(self.game,self.dict,False)
        self.assertEqual((out/"Data/Actors.rvdata").read_bytes(),fixture(True)[0][1])
        self.assertEqual((data/"Actors.rvdata").read_bytes(),fixture()[0][1])

    def test_archive_only(self):
        lone=self.root/"Only.rgss2a"
        lone.write_bytes(self.p.read_bytes())
        code,out=r.run(lone,self.dict,False)
        self.assertEqual(list(out.iterdir()),[out/lone.name])
        self.assertEqual((out/lone.name).read_bytes(),archive1(fixture(True)))

    def test_broken(self):
        for bad in (b"garbage",self.p.read_bytes()[:-3],b"RGSSAD\0\x01"+b'\xff'*24):
            self.p.write_bytes(bad)
            with self.assertRaises(r.Invalid):
                r.run(self.game,self.dict,False)
            self.assertEqual(list(self.root.iterdir()),[self.game])

    def test_symlink(self):
        (self.game/"link").symlink_to(self.root)
        with self.assertRaises(r.Invalid):
            r.run(self.game,self.dict,False)
        self.assertEqual(list(self.root.iterdir()),[self.game])

    def test_bad_dictionary(self):
        for text in ("[]","{}",'{"x":false}', '{"a":"b","a":"c"}'):
            self.dict.write_text(text)
            with self.assertRaises(ValueError):
                r.run(self.p,self.dict,False)

    def test_length_boundaries(self):
        for size in (1,121,122,123,255,256,285,65535,65536):
            val="a"*size
            raw=db(obj("Actor",name=txt("Hi",b"T")))
            target,_=r.patch_bytes(raw,r.Dictionary({"Hi":val}),"VX Ace")
            self.assertEqual(target,db(obj("Actor",name=txt(val,b"T"))))

    def test_symbol_links_ivar_and_ascii(self):
        # Symbol table: 0 RPG::Actor, 1 @name, 2 E; repeat via symbol links.
        data=b'\x04\x08[\x07'+obj("Actor",name=txt("Ann",b"F"))+b'o;\0\x06;\x06I"\x08Bob\x06;\x07T'
        new,_=r.patch_bytes(data,r.Dictionary({"Ann":"安","Bob":"小鲍"}),"VX Ace")
        self.assertEqual(new,b'\x04\x08[\x07'+obj("Actor",name=txt("安",b"T"))+b'o;\0\x06;\x06I"'+blob("小鲍")+b'\x06;\x07T')

    def test_shared_strings(self):
        data=db(obj("Actor",name=txt("さよ"),face_name=b"@\x07"))
        new,stats=r.patch_bytes(data,r.Dictionary(WORDS),"VX")
        self.assertIsNone(new)
        self.assertEqual(stats['linked'],1)

    def test_map_controls(self):
        dic=r.Dictionary({"Hi":"你好",r"A\V[2]":"错误","Damage %1":"伤害 %2"})
        body=db(cmd(401,txt(r"\C[2]Hi\C[0]")),cmd(401,txt(r"A\V[2]")),cmd(401,txt("Damage %1")))
        new,stats=r.patch_bytes(body,dic,"VX")
        self.assertEqual(new,body.replace(txt(r"\C[2]Hi\C[0]"),txt(r"\C[2]你好\C[0]")))
        self.assertEqual(stats['control'],2)

    def test_dialogue_group(self):
        data=db(cmd(401,txt("Hello")),cmd(401,txt("friend.")))
        new,_=r.patch_bytes(data,r.Dictionary({"Hello\nfriend.":"你好\n朋友。"}),"VX")
        self.assertEqual(new,db(cmd(401,txt("你好")),cmd(401,txt("朋友。"))))

    def test_cli(self):
        out=subprocess.run([sys.executable,"-I","-X","utf8",str(Path(r.__file__).resolve()),
            str(self.p),str(self.dict)],cwd=self.root,capture_output=True,timeout=20)
        self.assertEqual(out.returncode,0,out.stderr)
        self.assertIn("预演结束",out.stdout.decode())

    def test_unknown_encoding_and_invalid_links(self):
        self.assertIsNone(r.patch_bytes(db(obj("Actor",name=txt(b"\x82\xa0"))),r.Dictionary(WORDS),"VX")[0])
        for payload in [b"@\x07",b'o;\0',b'[\x03\xff\xff\xfe',b'I"\x06x\x06']:
            with self.assertRaises(r.Invalid):
                r.Reader(b"\x04\x08"+payload)


if __name__ == "__main__":
    unittest.main()

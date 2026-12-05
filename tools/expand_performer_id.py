#!/usr/bin/env python3
"""展開 KncSend.h 的 ePerformerID（TWHK profile），算出每個 PI_* 的實際值與路由組成。

PI_* = 伺服器類別(SC_, 0xF00) | performer 類別(PC_, 0xFF) | 傳送類型(ST_, 0xF000)

用法: python3 tools/expand_performer_id.py
"""
import importlib.util
import os
import re

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(BASE)

_s = importlib.util.spec_from_file_location('aud', os.path.join(BASE, 'tools', 'audit_message_paths.py'))
# 只取 walk / D，不執行 main
_src = open(os.path.join(BASE, 'tools', 'audit_message_paths.py')).read().split('def main()')[0]
_g = {'__file__': os.path.join(BASE, 'tools', 'audit_message_paths.py'), '__name__': 'x'}
exec(compile(_src, 'aud', 'exec'), _g)
D = _g['D']

src = open('KncWX2Server/Common/KncSend.h', encoding='latin-1', errors='replace').read()
# 剝註解，但保留 //#ifdef 的語意（這裡的 //#ifdef 是真的註解掉 => 巨集不受條件控制）
body = re.sub(r'/\*.*?\*/', '', src, flags=re.S)
body = re.sub(r'//[^\n]*', '', body)

consts = {}
for m in re.finditer(r'#define\s+([PS][C]_[A-Z0-9_]+|ST_[A-Z0-9_]+)\s+(0[xX][0-9A-Fa-f]+)', body):
    consts[m.group(1)] = int(m.group(2), 16)

m = re.search(r'enum\s+ePerformerID\s*\{(.*?)\};', body, re.S)
enum_body = m.group(1)

entries = []
for mm in re.finditer(r'([A-Z][A-Z0-9_]*)\s*=\s*([^,\n]+)', enum_body):
    entries.append((mm.group(1), mm.group(2).strip()))


def eval_expr(e):
    toks = [t.strip() for t in e.split('|')]
    v = 0
    for t in toks:
        if t in consts:
            v |= consts[t]
        elif re.fullmatch(r'0[xX][0-9A-Fa-f]+', t):
            v |= int(t, 16)
        else:
            return None
    return v


SC_NAMES = {0x100: 'SC_CLIENT', 0x200: 'SC_GAME', 0x300: 'SC_CENTER', 0x400: 'SC_CHANNEL',
            0x500: 'SC_LOGIN', 0x600: 'SC_SIMULATION', 0x700: 'SC_GLOBAL', 0: '(無 SC_)'}
PC_NAMES = {v: k for k, v in consts.items() if k.startswith('PC_')}

rows = []
for name, expr in entries:
    v = eval_expr(expr)
    if v is None:
        print('!! 無法解析', name, expr)
        continue
    sc = v & 0xF00
    pc = v & 0xFF
    st = v & 0xF000
    rows.append((name, v, SC_NAMES.get(sc, hex(sc)), PC_NAMES.get(pc, hex(pc)), st))

if __name__ == '__main__':
    print(f'PI_* 常數：{len(rows)} 個（ePerformerID）\n')
    print(f'{"名稱":34s} {"值":>8s}  {"SC_":12s} {"PC_":26s} ST')
    print('-' * 96)
    for name, v, sc, pc, st in rows:
        print(f'{name:34s} 0x{v:06X}  {sc:12s} {pc:26s} {"ST_SAME_SERV_GROUP" if st else "-"}')
    print()
    import collections
    print('依伺服器類別統計:')
    for k, n in collections.Counter(r[2] for r in rows).most_common():
        print(f'  {k:14s} {n}')
    print()
    # 別名偵測（同值不同名）
    byval = collections.defaultdict(list)
    for name, v, *_ in rows:
        byval[v].append(name)
    dup = {v: n for v, n in byval.items() if len(n) > 1}
    print(f'同值別名（{len(dup)} 組）:')
    for v, n in sorted(dup.items()):
        print(f'  0x{v:06X}  {n}')

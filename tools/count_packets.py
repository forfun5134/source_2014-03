#!/usr/bin/env python3
"""嚴謹計數 DECL_PACKET / DECL_DATA：分別統計「原始碼出現」「TWHK 活」「死分支」。

用法: python3 tools/count_packets.py
"""
import glob
import os
import re

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(BASE)

PACKET_HDRS = [
    'KncWX2Server/Common/ClientPacket.h',
    'KncWX2Server/Common/CommonPacket.h',
    'KncWX2Server/Common/ServerPacket.h',
    'KncWX2Server/Common/OnlyGlobal/Packet/ClientPacket_Global.h',
    'KncWX2Server/Common/OnlyGlobal/Packet/CommonPacket_Global.h',
    'KncWX2Server/Common/OnlyGlobal/Packet/ServerPacket_Global.h',
]

# ---- TWHK macro set ----
D = set()
for f in ['KncWX2Server/Common/ServerDefine.h',
          'KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_Global.h',
          'KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_TWHK.h']:
    for line in open(f, encoding='latin-1', errors='replace'):
        t = line.strip()
        m = re.match(r'#\s*define\s+(\w+)', t)
        if m:
            D.add(m.group(1))
            continue
        m = re.match(r'#\s*undef\s+(\w+)', t)
        if m:
            D.discard(m.group(1))
D.add('SERV_COUNTRY_TWHK')


def ev(expr):
    e = re.sub(r'defined\s*\(\s*(\w+)\s*\)', lambda m: str(m.group(1) in D), expr)
    e = re.sub(r'\b([A-Za-z_]\w*)\b', lambda m: str(m.group(1) in D), e)
    e = e.replace('&&', ' and ').replace('||', ' or ')
    e = re.sub(r'!(?!=)', ' not ', e)
    try:
        return bool(eval(e, {'__builtins__': {}}))
    except Exception:
        return True


def strip_comments(s):
    s = re.sub(r'/\*.*?\*/', '', s, flags=re.S)
    return re.sub(r'//[^\n]*', '', s)


def scan(path):
    lines = strip_comments(open(path, encoding='latin-1', errors='replace').read()).split('\n')
    stack = []
    rec = {'DECL_PACKET': [0, 0], 'DECL_DATA': [0, 0]}   # [live, dead]
    for line in lines:
        t = line.strip()
        m = re.match(r'#\s*ifdef\s+(\w+)', t)
        if m:
            stack.append(m.group(1) in D)
            continue
        m = re.match(r'#\s*ifndef\s+(\w+)', t)
        if m:
            stack.append(m.group(1) not in D)
            continue
        m = re.match(r'#\s*if\s+(.*)', t)
        if m:
            stack.append(ev(m.group(1)))
            continue
        m = re.match(r'#\s*elif\s+(.*)', t)
        if m:
            if stack:
                stack[-1] = ev(m.group(1)) and not stack[-1]
            continue
        if re.match(r'#\s*else\b', t):
            if stack:
                stack[-1] = not stack[-1]
            continue
        if re.match(r'#\s*endif', t):
            if stack:
                stack.pop()
            continue
        for mm in re.finditer(r'\b(DECL_PACKET|DECL_DATA)\s*\(\s*[A-Za-z_]\w*\s*\)', t):
            rec[mm.group(1)][0 if all(stack) else 1] += 1
    return rec


def main():
    tot = {'DECL_PACKET': [0, 0], 'DECL_DATA': [0, 0]}
    print(f'{"檔案":52s} {"PKT 活":>7s} {"PKT 死":>7s} {"DATA 活":>8s} {"DATA 死":>8s}')
    for h in PACKET_HDRS:
        r = scan(h)
        print(f'{os.path.basename(h):52s} {r["DECL_PACKET"][0]:7d} {r["DECL_PACKET"][1]:7d} '
              f'{r["DECL_DATA"][0]:8d} {r["DECL_DATA"][1]:8d}')
        for k in tot:
            tot[k][0] += r[k][0]
            tot[k][1] += r[k][1]
    print('-' * 90)
    for k in ('DECL_PACKET', 'DECL_DATA'):
        t = tot[k][0] + tot[k][1]
        print(f'{k:12s} 總出現 {t:5d}  活 {tot[k][0]:5d}  死 {tot[k][1]:5d}')
    print(f'{"合計":12s} 總出現 {sum(sum(v) for v in tot.values()):5d}  '
          f'活 {sum(v[0] for v in tot.values()):5d}  死 {sum(v[1] for v in tot.values()):5d}')

    # 全 repo（不只 6 個封包標頭）
    allp = allc = 0
    for f in glob.glob('**/*.h', recursive=True):
        try:
            s = strip_comments(open(f, encoding='latin-1', errors='replace').read())
        except Exception:
            continue
        allp += len(re.findall(r'\bDECL_PACKET\s*\(', s))
        allc += len(re.findall(r'\bDECL_DATA\s*\(', s))
    print(f'\n全 repo（全部 .h）：DECL_PACKET {allp}  DECL_DATA {allc}  合計 {allp + allc}')


if __name__ == '__main__':
    main()

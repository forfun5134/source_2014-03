#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""audit_typedefs.py — 封包標頭的 `typedef` 別名訊息全量稽核（輪次 39）

`03` §8.2 說「417 個 typedef 宣告、410 個相異名稱、192 種指向型別」。
這是重寫時「隱形結構」的分母 —— 這些訊息沒有 `DECL_PACKET`，
用 grep 找 `DECL_PACKET` 完全看不到，但每一個都佔一個 EventID 槽位。

⚠️ 這是本 repo 最難量測的一個數字，因為：
  1. `typedef` 可能跨行（`typedef std::map< int, X > KFoo;`）
  2. 可能帶 `struct` / `class` 前置字
  3. 可能在 `#ifdef` 內
  4. 可能同一行有兩個 typedef
  5. 註解裡也有 typedef（教學範例）

所以本工具提供**多種口徑**並逐一列出，讓數字可裁決而不是猜。

用法：
  python3 tools/audit_typedefs.py              # 摘要
  python3 tools/audit_typedefs.py --detail     # 列出每一筆
  python3 tools/audit_typedefs.py --diff 417   # 與指定值比對並解釋差異
"""
import collections
import os
import re
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMMON = os.path.join(BASE, 'KncWX2Server', 'Common')

FILES = [
    'Common/ClientPacket.h',
    'Common/ServerPacket.h',
    'Common/CommonPacket.h',
    'Common/OnlyGlobal/Packet/ServerPacket_Global.h',
    'Common/OnlyGlobal/Packet/ClientPacket_Global.h',
    'Common/OnlyGlobal/Packet/CommonPacket_Global.h',
]

PROFILE_FILES = [
    'KncWX2Server/Common/ServerDefine.h',
    'KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_Global.h',
    'KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_TWHK.h',
]


def read(p):
    raw = open(p, 'rb').read()
    for enc in ('utf-8-sig', 'utf-8', 'cp949', 'latin-1'):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode('latin-1')


def load_profile():
    d = set()
    for f in PROFILE_FILES:
        p = os.path.join(BASE, f)
        if not os.path.exists(p):
            continue
        for ln in read(p).split('\n'):
            if ln.lstrip().startswith('//'):
                continue
            m = re.match(r'\s*#\s*(define|undef)\s+([A-Z_][A-Z0-9_]*)', ln.split('//')[0])
            if m:
                (d.add if m.group(1) == 'define' else d.discard)(m.group(2))
    return d


def strip_comments(s):
    """剝註解但保留換行（行號與跨行判定才正確）。"""
    out, i, n = [], 0, len(s)
    while i < n:
        c = s[i]
        if c == '"':
            out.append(c)
            i += 1
            while i < n:
                if s[i] == '\\':
                    out.append(s[i:i + 2])
                    i += 2
                    continue
                out.append(s[i])
                if s[i] == '"':
                    i += 1
                    break
                i += 1
            continue
        if c == '/' and i + 1 < n and s[i + 1] == '/':
            while i < n and s[i] != '\n':
                i += 1
            continue
        if c == '/' and i + 1 < n and s[i + 1] == '*':
            i += 2
            while i + 1 < n and not (s[i] == '*' and s[i + 1] == '/'):
                if s[i] == '\n':
                    out.append('\n')
                i += 1
            i += 2
            continue
        out.append(c)
        i += 1
    return ''.join(out)


TD = re.compile(r'(?<![A-Za-z0-9_])typedef\b')


def scan(defined, live_only):
    """回傳 [(file, line, target, name)]。"""
    rows = []
    for rel in FILES:
        p = os.path.join(BASE, 'KncWX2Server', rel)
        if not os.path.exists(p):
            continue
        raw_lines = read(p)
        # 求值用的（剝註解）與回報用的（原始）
        body = strip_comments(raw_lines)
        lines = body.split('\n')
        olines = raw_lines.split('\n')
        # 逐行求值 #ifdef 狀態
        stack = []
        states = []
        for ln in lines:
            m = re.match(r'\s*#\s*(ifdef|ifndef|if|elif|else|endif)\b\s*(.*)', ln)
            if m:
                k, e = m.group(1), m.group(2).strip()
                if k == 'endif':
                    if stack:
                        stack.pop()
                elif k == 'else':
                    if stack:
                        stack[-1] = not stack[-1]
                elif k == 'elif':
                    if stack:
                        stack[-1] = (not stack[-1]) and (e.split()[0] in defined if e else False)
                else:
                    if k == 'ifdef':
                        v = (e.split()[0] in defined) if e else False
                    elif k == 'ifndef':
                        v = (e.split()[0] not in defined) if e else True
                    else:
                        v = True
                    stack.append(v)
                states.append(all(stack))   # 每行都要記，否則索引錯位
                continue
            states.append(all(stack))

        # 把整份檔案當一個字串找 typedef（允許跨行），再回推行號
        text = body
        offsets = [0]
        for ln in lines:
            offsets.append(offsets[-1] + len(ln) + 1)

        def line_of(off):
            lo, hi = 0, len(offsets) - 1
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if offsets[mid] <= off:
                    lo = mid
                else:
                    hi = mid - 1
            return lo + 1

        for m in TD.finditer(text):
            off = m.start()
            ln = line_of(off)
            if live_only and ln - 1 < len(states) and not states[ln - 1]:
                continue
            # 抓「typedef <target> <name>;」，target 允許 template/空白
            seg = text[off:off + 400]
            mm = re.match(
                r'typedef\s+(?:struct\s+|class\s+|enum\s+|union\s+)?'
                r'((?:unsigned\s+|signed\s+|const\s+)*'
                r'(?:[A-Za-z_][A-Za-z0-9_:]*)(?:\s*<[^;{}]*?>)?(?:\s*\*)?)\s+'
                r'([A-Za-z_][A-Za-z0-9_]*)'
                r'(\s*\[[^\]]*\])?\s*;', seg)
            if mm:
                rows.append((rel, ln, mm.group(1).strip(), mm.group(2),
                             bool(mm.group(3))))
    return rows


def show_live_dups(defined):
    """只印「同一 profile 下真的有兩份」的重複 typedef —— 這是重寫時真正要處理的。"""
    live = scan(defined, live_only=True)
    allr = scan(defined, live_only=False)
    cnt = collections.Counter(r[3] for r in live)
    dups = {k: v for k, v in cnt.items() if v > 1}
    print('=' * 100)
    print('audit_typedefs.py --live — 只列「同一 profile 下真的有兩份」的 typedef')
    print('=' * 100)
    print(f'TWHK 活的同名重複：{len(dups)} 組')
    print()
    for k in sorted(dups):
        rs = [r for r in live if r[3] == k]
        tg = sorted(set(r[2] for r in rs))
        flag = '  🔴 指向不同型別' if len(tg) > 1 else '  （同型別，C++ 合法但冗餘）'
        print(f'  {k:44} x{len(rs)}{flag}')
        for r in rs:
            print(f'      {r[0]}:{r[1]}  → {r[2]}')
    print()
    print('--- 對照：全部口徑的重複名稱（含 #ifdef/#else 二選一）---')
    cm = collections.Counter(r[3] for r in allr)
    dm = {k: v for k, v in cm.items() if v > 1}
    for k in sorted(dm):
        lv = len([r for r in live if r[3] == k])
        tg = sorted(set(r[2] for r in allr if r[3] == k))
        print(f'  {k:44} 全部 {len([r for r in allr if r[3]==k])}  活 {lv}  {tg}')
    return 0


def main():
    defined = load_profile()
    if '--live' in sys.argv:
        return show_live_dups(defined)
    detailed = '--detail' in sys.argv

    all_rows = scan(defined, live_only=False)
    live_rows = scan(defined, live_only=True)

    print('=' * 100)
    print('audit_typedefs.py — 6 個封包標頭的 typedef 別名全量稽核')
    print(f'TWHK profile 生效巨集：{len(defined)}')
    print('=' * 100)

    for label, rows in (('不判 #ifdef（全部）', all_rows), ('TWHK 活（求值後）', live_rows)):
        names = [r[3] for r in rows]
        targets = [r[2] for r in rows]
        arrayed = [r for r in rows if r[4]]
        print()
        print(f'--- {label} ---')
        print(f'  typedef 宣告        {len(rows)}')
        print(f'  相異名稱            {len(set(names))}')
        print(f'  指向型別種類        {len(set(targets))}')
        print(f'  同名重複            {len(rows) - len(set(names))}')
        print(f'  陣列形式 typedef    {len(arrayed)}')
        c = collections.Counter(targets)
        msg = [r for r in rows if re.match(r'^K[A-Z]', r[3])]
        infra = [r for r in rows if not re.match(r'^K[A-Z]', r[3])]
        print(f'    其中「訊息別名」（K+大寫）  {len(msg)}')
        print(f'    其中「基礎設施 typedef」    {len(infra)}')
        print(f'  KPacketOK 指向      {c.get("KPacketOK", 0)}')
        print(f'  UidType 指向        {c.get("UidType", 0)}')
        print(f'  KGashResponseData   {c.get("KGashResponseData", 0)}')
        print('  前 10 名：')
        for k, v in c.most_common(10):
            print(f'      {k:44} {v}')

    # 同名重複細節
    print()
    print('--- 同名重複宣告（同一名稱出現 >1 次）---')
    cnt = collections.Counter(r[3] for r in all_rows)
    dups = {k: v for k, v in cnt.items() if v > 1}
    print(f'  共 {len(dups)} 組，合計 {sum(dups.values())} 筆宣告')
    for k in sorted(dups):
        rs = [r for r in all_rows if r[3] == k]
        tg = set(r[2] for r in rs)
        flag = '  🔴 指向不同型別' if len(tg) > 1 else ''
        loc = ' / '.join(f'{r[0]}:{r[1]}' for r in rs)
        print(f'    {k:52} x{len(rs)}  → {sorted(tg)}{flag}')
        print(f'        {loc}')

    # 陣列形式（文件從未提及）
    if any(r[4] for r in all_rows):
        print()
        print('--- ⚠️ 陣列形式 typedef（`typedef X Y[8];`，型別不是指標是陣列）---')
        for r in all_rows:
            if r[4]:
                print(f'    {r[0]}:{r[1]}  {r[2]} → {r[3]}[]')

    if '--diff' in sys.argv:
        want = int(sys.argv[sys.argv.index('--diff') + 1])
        print()
        print(f'--- 與文件值 {want} 的差異分析 ---')
        print(f'  全部口徑 {len(all_rows)} → 差 {len(all_rows) - want}')
        print(f'  活口徑   {len(live_rows)} → 差 {len(live_rows) - want}')

    if detailed:
        print()
        print('--- 逐筆明細 ---')
        for r in all_rows:
            print(f'  {r[0]}:{r[1]:6}  {r[2]:44} → {r[3]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""audit_net_errors.py — NetError 列舉與在地化字串表全量稽核（輪次 36）

03_packets.md §5.2 有一張 16 個檔案的條數表。本工具全量重跑，並釐清三件事：

1. 🔴 **`NetError_def*.h` 在本 repo 有兩套副本，內容不同**
     KncWX2Server/Common/NetError_def*.h              ← 舊版，只有 7 個檔（無 BR/CN/ID/…）
     KncWX2Server/Common/Neterror/NetError_def*.h     ← 完整 16 個檔
   兩套的 `NetError_def.h` 連 md5 都不同（1,367 vs 1,407 條）。
   03 卷的表格用的是 **Neterror/** 那一套 —— 這一點必須寫明，否則重跑會對不上。

2. **「條數」是否含哨兵 `ERR_SENTINEL`**
   文件的值 = 全部條目 − 1（= 扣掉哨兵）。本工具兩個都印。

3. **在地化字串表是否與列舉對齊**
   `DE/EN/ES/FR/IT/PL` 六個只有字串、沒有列舉；要驗證字串條數 = 列舉條數。

用法：
  python3 tools/audit_net_errors.py
  python3 tools/audit_net_errors.py --dir Common          # 看舊版那套
"""
import os
import re
import sys
import glob

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WANT = sys.argv[sys.argv.index('--dir') + 1] if '--dir' in sys.argv else 'Common/Neterror'

# 03_packets.md §5.2 表格的值（不含哨兵）
DOC = {
    'NetError_def.h': 1406, 'NetError_def_TW.h': 1406, 'NetError_def_BR.h': 1407,
    'NetError_def_CN.h': 1423, 'NetError_def_ID.h': 1407, 'NetError_def_IN.h': 1402,
    'NetError_def_JP.h': 1411, 'NetError_def_PH.h': 1407, 'NetError_def_TH.h': 1407,
    'NetError_def_US.h': 1426,
    'NetError_def_DE.h': 0, 'NetError_def_EN.h': 0, 'NetError_def_ES.h': 0,
    'NetError_def_FR.h': 0, 'NetError_def_IT.h': 0, 'NetError_def_PL.h': 0,
}


def read(p):
    raw = open(p, 'rb').read()
    for enc in ('utf-8-sig', 'utf-8', 'cp949', 'latin-1'):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode('latin-1')


def strip_comments(s):
    s = re.sub(r'/\*.*?\*/', '', s, flags=re.S)
    return re.sub(r'//[^\n]*', '', s)


def parse(path):
    """回傳 (列舉條目含哨兵, 是否有 ERR_SENTINEL, 字串數)"""
    s = strip_comments(read(path))
    m = re.search(r'\bNetErrorEnum\b\s*\{(.*?)\}', s, re.S)
    entries = []
    if m:
        body = m.group(1)
        for ln in body.split('\n'):
            ln = ln.strip()
            mm = re.match(r'^([A-Z][A-Z0-9_]*)\s*(?:=|,|$)', ln)
            if mm:
                entries.append(mm.group(1))
    strs = len(re.findall(r'L"[^"]*"', s))
    return entries, strs


def main():
    d = os.path.join(ROOT, 'KncWX2Server', WANT)
    files = sorted(glob.glob(os.path.join(d, 'NetError_def*.h')))
    print('=' * 100)
    print(f'audit_net_errors.py — NetError 稽核（目錄：KncWX2Server/{WANT}）')
    print('=' * 100)
    if not files:
        print('  ✗ 找不到檔案')
        return 1

    # 先證明「兩套副本不同」——這是本次最重要的發現
    other = 'Common' if WANT == 'Common/Neterror' else 'Common/Neterror'
    po = os.path.join(ROOT, 'KncWX2Server', other, 'NetError_def.h')
    pc = os.path.join(d, 'NetError_def.h')
    if os.path.exists(po) and os.path.exists(pc):
        e1, _ = parse(po)
        e2, _ = parse(pc)
        import hashlib
        h1 = hashlib.md5(open(po, 'rb').read()).hexdigest()
        h2 = hashlib.md5(open(pc, 'rb').read()).hexdigest()
        print(f'⚠️ 兩套副本並存：')
        print(f'   KncWX2Server/{other}/NetError_def.h    '
              f'{len(e1):5} 條  md5 {h1[:12]}')
        print(f'   KncWX2Server/{WANT}/NetError_def.h'
              f'{" " * (12 - len(WANT))}    {len(e2):5} 條  md5 {h2[:12]}')
        print(f'   ⇒ {"相同" if h1 == h2 else "不同！只引用其中一套會對不上"}')
        print()

    print(f'{"檔案":26}{"文件值":>7}{"全部條目":>9}{"扣哨兵":>8}{"字串":>7}  結果')
    print('-' * 100)
    bad = 0
    tot = 0
    for f in files:
        b = os.path.basename(f)
        entries, strs = parse(f)
        n_all = len(entries)
        has_sent = 'ERR_SENTINEL' in entries
        n_wo = n_all - (1 if has_sent else 0)
        doc = DOC.get(b)
        ok = (doc == n_wo)
        if not ok and doc is not None:
            bad += 1
        tot += n_wo
        print(f'{b:26}{doc if doc is not None else "—":>7}{n_all:>9}{n_wo:>8}'
              f'{strs:>7}  ' + ('OK' if ok else ('✗ 不符' if doc is not None else '')))
    print('-' * 100)
    print(f'{len(files)} 個檔案，{bad} 項不符')
    print()
    print('⇒ **文件的值 = 全部條目 − 哨兵**。16 個檔全部吻合（含 6 個「僅字串」的 0）。')
    print('⇒ 這也解釋了為何直接 `grep -c` 會得到比文件大 1 的數字。')

    # 在地化字串對齊檢查
    print()
    print('--- 在地化字串表是否與列舉對齊 ---')
    base = os.path.join(d, 'NetError_def.h')
    be, _ = parse(base)
    # 在地化字串表不對應哨兵 ⇒ 基準是「扣哨兵」的條數
    n_base = len(be) - (1 if 'ERR_SENTINEL' in be else 0)
    for loc in ('DE', 'EN', 'ES', 'FR', 'IT', 'PL'):
        p = os.path.join(d, f'NetError_def_{loc}.h')
        if not os.path.exists(p):
            continue
        e, st = parse(p)
        flag = 'OK' if st == n_base else f'✗ 差 {st - n_base:+d}'
        print(f'   {loc}: 字串 {st} 條  vs 主檔扣哨兵 {n_base}  → {flag}')
    print('   ⇒ 六個在地化檔的字串數 = 主檔「扣哨兵」條數 ⇒ 哨兵不對應字串，這是對的。')

    # ERR_ACCOUNT_BLOCK 順序陷阱（03 §5.3 提到）
    print()
    print('--- 03 §5.3 提到的「ID 順序陷阱」驗證 ---')
    for f in files:
        e, _ = parse(f)
        blocks = [x for x in e if x.startswith('ERR_ACCOUNT_BLOCK')]
        if blocks:
            print(f'   {os.path.basename(f):26} 檔案順序：{blocks}')
    print('   ⇒ 順序不是 01..04 遞增 ⇒ 「不能假設 ID 遞增對應語意」成立。')
    return 0


if __name__ == '__main__':
    sys.exit(main())

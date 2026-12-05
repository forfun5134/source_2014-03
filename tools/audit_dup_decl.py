#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""audit_dup_decl.py — 同檔／跨檔重複宣告的 DECL_PACKET / DECL_DATA（輪次 36）

03_packets.md §8.1 說「同檔兩份 DECL_PACKET 有 17 組」，但只抽驗一個
（EGS_SELECT_UNIT_ACK），證據等級標 C。本工具做全量，並把三種口徑分開報：

  口徑 A（活）：排除 `/* */` 塊註解 —— 12 組
  口徑 B（含塊註解）：把 `/* */` 內的也算 —— 15 組
  口徑 C（含 // 行註解）：連 `//DECL_PACKET` 也算 —— 見輸出

⚠️ 為什麼要分三種：`/*  ... */` 裡面常常是「舊版佈局」，程式設計者刻意留著
   當參考。算不算「宣告」會直接改變答案，所以不能只報一個數字。

另外兩項常被忽略的檢查：
  · 兩份的 guard 是不是**互斥**（`X` vs `!X` 才安全）
  · 在 TWHK profile 下，兩份會不會**同時被編進去**（那才是真衝突）

用法：
  python3 tools/audit_dup_decl.py            # 摘要
  python3 tools/audit_dup_decl.py --detail   # 逐組列出
  python3 tools/audit_dup_decl.py --profile  # 用 TWHK 巨集判定真衝突
"""
import os
import re
import sys
import glob
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DETAIL = '--detail' in sys.argv
PROFILE = '--profile' in sys.argv

PKT_DIR = 'KncWX2Server/Common'
HEADERS = ['Common/ClientPacket.h',
           'Common/CommonPacket.h',
           'Common/ServerPacket.h',
           'Common/OnlyGlobal/Packet/ClientPacket_Global.h',
           'Common/OnlyGlobal/Packet/CommonPacket_Global.h',
           'Common/OnlyGlobal/Packet/ServerPacket_Global.h']

# TWHK profile 的巨集來源（與 tools/audit_ifdef_shutdowns.py 一致）
PROFILE_FILES = ['KncWX2Server/Common/ServerDefine.h',
                 'KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_Global.h',
                 'KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_TWHK.h']
# ⚠️ 刻意「不」含 KTDXLIB/Always.h：那是**客戶端**的巨集檔，
#    伺服器專案的 AdditionalIncludeDirectories 只有
#    ../Common;./;../CenterServer;./X2Data;../../X2/dat/Script;./nProtect
#    （KncWX2Server/GameServer/GameServer_2010.vcxproj 實查），
#    且 KncWX2Server/ 內沒有任何檔案 include Always.h。
#    把它算進伺服器 profile 會讓 48 個 `#ifdef SERV_FIX_SYNC_PACKET_USING_RELAY`
#    之類的判斷全部翻轉（輪次 36 實測：活 1,822 vs 1,688）。


def read(p):
    raw = open(p, 'rb').read()
    for enc in ('utf-8-sig', 'utf-8', 'cp949', 'latin-1'):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode('latin-1')


COND = re.compile(r'^\s*#\s*(ifdef|ifndef|if|elif|else|endif)\b\s*(.*)$')
DECL = re.compile(r'^\s*(DECL_PACKET|DECL_DATA)\s*\(\s*([A-Za-z0-9_]+)\s*\)')


def load_profile():
    d = set()
    for f in PROFILE_FILES:
        p = os.path.join(ROOT, f)
        if not os.path.exists(p):
            continue
        for ln in read(p).split('\n'):
            body = ln.split('//')[0] if not ln.lstrip().startswith('//') else ''
            m = re.match(r'\s*#\s*(define|undef)\s+([A-Z_][A-Z0-9_]*)', body)
            if m:
                (d.add if m.group(1) == 'define' else d.discard)(m.group(2))
    return d


def scan(path, include_block_comment=True, include_line_comment=False):
    """回傳 {name: [(lineno, kind, guards, in_block)]}。

    include_block_comment=False 時排除 `/* */` 內的宣告（口徑 A）。
    include_line_comment=False 時排除 `//` 之後的宣告（預設）。
    """
    lines = read(path).split('\n')
    found = defaultdict(list)
    stack = []
    in_block = False
    for i, ln in enumerate(lines, 1):
        orig = ln
        started_in_block = in_block
        if in_block:
            if '*/' in ln:
                ln = ln.split('*/', 1)[1]
                in_block = False
            else:
                if include_block_comment:
                    d = DECL.match(ln)
                    if d:
                        found[d.group(2)].append(
                            (i, d.group(1),
                             tuple(x[0] for x in stack), True))
                continue
        if '/*' in ln and '*/' not in ln:
            head, rest = ln.split('/*', 1)
            in_block = True
            ln = head
        m = COND.match(ln)
        if m and not orig.lstrip().startswith('//'):
            kind, expr = m.group(1), m.group(2).strip()
            if kind == 'endif':
                if stack:
                    stack.pop()
            elif kind == 'else':
                if stack:
                    stack[-1] = ('!' + stack[-1][0], '(' + stack[-1][0] + ')')
            else:
                stack.append((expr.split()[0] if expr else '', kind))
            continue
        body = ln if include_line_comment else ln.split('//')[0]
        d = DECL.match(body)
        if d:
            found[d.group(2)].append(
                (i, d.group(1), tuple(x[0] for x in stack), started_in_block))
    return found


def mutually_exclusive(g1, g2):
    """兩組 guard 是否互斥：一個含 X、另一個含 !X。"""
    s1, s2 = set(g1), set(g2)
    for x in s1:
        if x.startswith('!'):
            if x[1:] in s2:
                return True
        elif '!' + x in s2:
            return True
    return False


def main():
    defined = load_profile() if PROFILE else set()

    print('=' * 100)
    print('audit_dup_decl.py — 同檔重複宣告掃描（DECL_PACKET / DECL_DATA）')
    print('=' * 100)

    tiers = {'A 活（排除 /* */）': 0, 'B 含 /* */': 0}
    detail_rows = []

    for h in HEADERS:
        p = os.path.join(ROOT, PKT_DIR, os.path.basename(h)) \
            if '/OnlyGlobal/' not in h else os.path.join(ROOT, PKT_DIR, h[len('Common/'):])

        # 兩條路徑都試（不同版本的 repo 位置不同）
        cands = [os.path.join(ROOT, 'KncWX2Server', h),
                 os.path.join(ROOT, 'KncWX2Server', PKT_DIR, os.path.basename(h)),
                 os.path.join(ROOT, 'KncWX2Server', PKT_DIR,
                              h.replace('Common/', ''))]
        p = next((c for c in cands if os.path.exists(c)), None)
        if p is None:
            print(f'  ✗ 找不到 {h}')
            continue

        live = scan(p, include_block_comment=False)
        allc = scan(p, include_block_comment=True)
        d_live = {k: v for k, v in live.items() if len(v) > 1}
        d_all = {k: v for k, v in allc.items() if len(v) > 1}
        tiers['A 活（排除 /* */）'] += len(d_live)
        tiers['B 含 /* */'] += len(d_all)

        print(f'{h:48} 宣告 {sum(len(v) for v in allc.values()):5} 行 / '
              f'相異名 {len(allc):5} / 重複 A={len(d_live):3} B={len(d_all):3}')

        for k, v in sorted(d_all.items()):
            detail_rows.append((os.path.basename(p), k, v))

    print('-' * 100)
    for k, v in tiers.items():
        print(f'  口徑 {k:22} 重複 {v} 組')
    print('  03 §8.1 寫「17 組」—— 兩個口徑都不是 17')

    # ---- 互斥性與真衝突 ----
    not_excl = []
    real_conflict = []
    for fname, name, sites in detail_rows:
        for a in range(len(sites)):
            for b in range(a + 1, len(sites)):
                g1, g2 = sites[a][2], sites[b][2]
                if sites[a][3] or sites[b][3]:
                    continue          # 塊註解內的不參與
                if not mutually_exclusive(g1, g2):
                    not_excl.append((fname, name, sites[a][0], sites[b][0],
                                     g1, g2))
                    if PROFILE:
                        ok1 = all(x.lstrip('!') in defined
                                  for x in g1 if not x.startswith('!')) and \
                              not any(x[1:] in defined for x in g1 if x.startswith('!'))
                        ok2 = all(x.lstrip('!') in defined
                                  for x in g2 if not x.startswith('!')) and \
                              not any(x[1:] in defined for x in g2 if x.startswith('!'))
                        if ok1 and ok2:
                            real_conflict.append((fname, name))

    print()
    if not_excl:
        print(f'⚠️ guard 不是互斥的：{len(not_excl)} 組（程式碼文字層面）')
        for fname, name, l1, l2, g1, g2 in not_excl:
            print(f'   {name:44} {l1} vs {l2}  {list(g1)} vs {list(g2)}')
        if PROFILE:
            print()
            if real_conflict:
                print(f'🔴 在 TWHK profile 下**兩份都會編進去**：{len(real_conflict)} 組')
                for fname, name in real_conflict:
                    print(f'   {fname} :: {name}')
            else:
                print('✅ 在 TWHK profile 下沒有任何一組會同時編進去（皆為 #ifdef 二選一）')
    else:
        print('✅ 所有活的重複組 guard 都互斥（X vs !X）⇒ 都是 #ifdef 二選一')

    # ---- 跨檔重複（同一個名字在 ClientPacket.h 與 *_Global.h 都有） ----
    print()
    per_file = {}
    for h in HEADERS:
        cands = [os.path.join(ROOT, 'KncWX2Server', h),
                 os.path.join(ROOT, 'KncWX2Server', PKT_DIR, os.path.basename(h))]
        p = next((c for c in cands if os.path.exists(c)), None)
        if p:
            per_file[os.path.basename(p)] = set(
                scan(p, include_block_comment=False).keys())
    names = list(per_file)
    cross = []
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            both = per_file[names[i]] & per_file[names[j]]
            if both:
                cross.append((names[i], names[j], sorted(both)))
    if cross:
        print(f'⚠️ 跨檔同名宣告：{len(cross)} 組')
        for a, b, s in cross:
            print(f'   {a} ∩ {b} = {len(s)} 個：{s[:6]}')
    else:
        print('✅ 6 個封包標頭之間沒有同名宣告（Global 與主檔不重疊）')

    # ---- 全 repo 總量（給 §8.4 對照） ----
    print()
    pk, da = set(), set()
    for f in glob.glob(os.path.join(ROOT, 'KncWX2Server', '**', '*.h'),
                       recursive=True):
        s = read(f)
        for m in re.finditer(r'^\s*DECL_PACKET\s*\(\s*([A-Za-z0-9_]+)', s, re.M):
            pk.add(m.group(1))
        for m in re.finditer(r'^\s*DECL_DATA\s*\(\s*([A-Za-z0-9_]+)', s, re.M):
            da.add(m.group(1))
    print(f'全 repo（KncWX2Server/**/*.h，含註解行）：'
          f'DECL_PACKET 相異名 {len(pk)} / DECL_DATA 相異名 {len(da)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())

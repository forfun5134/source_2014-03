#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""audit_packet_shadow.py — 封包 struct 的「跨檔遮蔽／互補宣告」全量檢查（輪次 36）

為什麼需要這支工具
------------------
`03_packets.md` §8.1 只檢查「**同一檔案內**的重複 `DECL_PACKET`」（17 組），
但真正的危險在**跨檔**：

    ClientPacket.h:4593   #ifdef SERV_TRADE_LOGIC_CHANGE_LETTER
                          #else
                          DECL_PACKET( EGS_GET_ITEM_FROM_LETTER_ACK ) { 8 欄位 }
                          #endif
    CommonPacket.h:9157   #ifdef SERV_TRADE_LOGIC_CHANGE_LETTER
                          DECL_PACKET( EGS_GET_ITEM_FROM_LETTER_ACK ) { 10 欄位 }
                          #endif

兩份宣告在**不同檔案**、**互斥的 `#ifdef` 分支**裡。單檔掃描完全看不到；
`grep` 會看到兩次但無法判斷哪一份是活的。

本工具做三件事：
  1. 對 6 個封包標頭做**帶 preprocessor 求值**的掃描，得到每個名字「活的宣告」
  2. 找出**活躍宣告 > 1** 的名字（真衝突：同一翻譯單元會重複定義）
  3. 找出**跨檔互補**的名字（一份活、一份死，分散在不同檔案）—— 這是地雷不是錯誤

巨集來源與 `tools/audit_ifdef_shutdowns.py` 一致（TWHK profile）。

用法：
  python3 tools/audit_packet_shadow.py           # 摘要
  python3 tools/audit_packet_shadow.py --detail  # 逐個列出所有多宣告名字
"""
import os
import re
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DETAIL = '--detail' in sys.argv

HEADERS = [
    'KncWX2Server/Common/ClientPacket.h',
    'KncWX2Server/Common/CommonPacket.h',
    'KncWX2Server/Common/ServerPacket.h',
    'KncWX2Server/Common/OnlyGlobal/Packet/ClientPacket_Global.h',
    'KncWX2Server/Common/OnlyGlobal/Packet/CommonPacket_Global.h',
    'KncWX2Server/Common/OnlyGlobal/Packet/ServerPacket_Global.h',
]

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

COND = re.compile(r'^\s*#\s*(ifdef|ifndef|if|elif|else|endif)\b\s*(.*)$')
DECL = re.compile(r'^\s*(DECL_PACKET|DECL_DATA)\s*\(\s*([A-Za-z0-9_]+)\s*\)')


def read(p):
    raw = open(p, 'rb').read()
    for enc in ('utf-8-sig', 'utf-8', 'cp949', 'latin-1'):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode('latin-1')


def load_profile(extra_files=()):
    d = set()
    for f in list(PROFILE_FILES) + list(extra_files):
        p = f if os.path.isabs(f) else os.path.join(ROOT, f)
        if not os.path.exists(p):
            continue
        for ln in read(p).split('\n'):
            if ln.lstrip().startswith('//'):
                continue
            m = re.match(r'\s*#\s*(define|undef)\s+([A-Z_][A-Z0-9_]*)',
                         ln.split('//')[0])
            if m:
                (d.add if m.group(1) == 'define' else d.discard)(m.group(2))
    return d


def eval_if(expr, defined):
    e = re.sub(r'defined\s*\(\s*([A-Z_][A-Z0-9_]*)\s*\)',
               lambda m: '1' if m.group(1) in defined else '0', expr)
    e = re.sub(r'defined\s+([A-Z_][A-Z0-9_]*)',
               lambda m: '1' if m.group(1) in defined else '0', e)
    e = re.sub(r'\b([A-Z_][A-Z0-9_]*)\b',
               lambda m: '1' if m.group(1) in defined else '0', e)
    e = re.sub(r'!(?!=)', ' not ', e).replace('&&', ' and ').replace('||', ' or ')
    try:
        return bool(eval(e, {'__builtins__': {}}, {}))
    except Exception:
        return True          # 求值失敗時保守地當成「活」


def scan(path, defined):
    """回傳 [(name, kind, lineno, is_live, guard_repr, in_block)]"""
    lines = read(path).split('\n')
    out = []
    stack = []            # [(cond_bool, kind, expr)]
    in_block = False
    for i, ln in enumerate(lines, 1):
        if in_block:
            if '*/' in ln:
                ln = ln.split('*/', 1)[1]
                in_block = False
            else:
                continue
        if '/*' in ln and '*/' not in ln:
            ln, in_block = ln.split('/*', 1)[0], True

        raw_line = lines[i - 1]
        m = COND.match(ln)
        if m and not raw_line.lstrip().startswith('//'):
            kind, expr = m.group(1), m.group(2).strip()
            if kind == 'endif':
                if stack:
                    stack.pop()
            elif kind == 'else':
                if stack:
                    ok, k, e = stack.pop()
                    stack.append((not ok, 'else', '!' + e))
            elif kind == 'elif':
                if stack:
                    ok, k, e = stack.pop()
                    stack.append((not ok and eval_if(expr, defined), 'elif', expr))
            else:
                if kind == 'ifdef':
                    v = expr.split()[0] in defined if expr else False
                elif kind == 'ifndef':
                    v = expr.split()[0] not in defined if expr else True
                else:
                    v = eval_if(expr, defined)
                stack.append((v, kind, expr))
            continue

        d = DECL.match(ln.split('//')[0])
        if d:
            live = all(x[0] for x in stack)
            guard = ' & '.join(('' if x[0] else '!') + x[1] for x in stack) or '<無>'
            out.append((d.group(2), d.group(1), i, live, guard, False))
    return out


def main():
    defined = load_profile()
    print('=' * 100)
    print('audit_packet_shadow.py — 跨檔遮蔽／互補宣告檢查')
    print(f'TWHK profile 生效巨集：{len(defined)} 個')
    print('=' * 100)

    decls = defaultdict(list)        # name -> [(file, kind, line, live, guard)]
    per_file = {}
    for h in HEADERS:
        p = os.path.join(ROOT, h)
        if not os.path.exists(p):
            print(f'  ✗ 缺檔 {h}')
            continue
        rows = scan(p, defined)
        per_file[os.path.basename(h)] = rows
        n_live = sum(1 for r in rows if r[3])
        print(f'{os.path.basename(h):30} 宣告 {len(rows):4} 行  活 {n_live:4}  死 {len(rows)-n_live:4}')
        for name, kind, line, live, guard, _ in rows:
            decls[name].append((os.path.basename(h), kind, line, live, guard))

    print('-' * 100)

    # 1) 活的宣告 > 1 ⇒ 真衝突（同一個 TU 會重複定義）
    real = {k: v for k, v in decls.items() if sum(1 for x in v if x[3]) > 1}
    # 2) 跨檔互補：兩份分在不同檔案，且一活一死
    comp = {}
    for k, v in decls.items():
        if len(v) < 2:
            continue
        files = {x[0] for x in v}
        lives = [x[3] for x in v]
        if len(files) > 1 and any(lives) and not all(lives):
            comp[k] = v
    # 3) 同檔內重複（不論死活）
    same = {k: v for k, v in decls.items()
            if len({x[0] for x in v}) == 1 and len(v) > 1}

    print(f'🔴 真衝突（活的宣告 > 1）            : {len(real)} 個')
    for k, v in sorted(real.items()):
        print(f'   {k}')
        for f, kind, line, live, guard in v:
            if live:
                print(f'      {f}:{line}  guard={guard}')

    print(f'⚠️  跨檔互補（一活一死，分散在不同檔案）: {len(comp)} 個')
    for k, v in sorted(comp.items()):
        print(f'   {k}')
        for f, kind, line, live, guard in v:
            print(f'      {f}:{line}  {"活" if live else "死"}  guard={guard}')

    print(f'ℹ️  同檔重複（含死碼）                : {len(same)} 個'
          f'（詳見 tools/audit_dup_decl.py）')

    # ---- include 展開後同一 TU 的重複（真正的 ODR 風險） ----
    # ClientPacket.h:3      #include "CommonPacket.h"
    # CommonPacket.h:9940   #include "OnlyGlobal/Packet/CommonPacket_Global.h"
    # ⇒ 三者同屬一個翻譯單元，跨檔同名就是（潛在的）重複定義
    print()
    print('--- include 關係（決定「同一 TU」的範圍）---')
    incs = {}
    for h in ('ClientPacket.h', 'CommonPacket.h', 'ServerPacket.h'):
        p2 = os.path.join(ROOT, 'KncWX2Server/Common', h)
        if os.path.exists(p2):
            incs[h] = [m.group(1) for m in re.finditer(
                r'^[ \t]*#[ \t]*include[ \t]+"([^"]+)"', read(p2), re.M)]
    for h, v in incs.items():
        tgt = [x for x in v if 'Packet' in x]
        if tgt:
            print(f'   {h} → {tgt}')

    tu_dup = [(k, [x for x in v if x[3]]) for k, v in decls.items()
              if sum(1 for x in v if x[3]) > 1]
    if tu_dup:
        print(f'🔴 同一 TU 內有兩份「活的」宣告（重複定義）：{len(tu_dup)} 個')
        for k, live in tu_dup:
            print(f'   {k}: ' + ', '.join(f'{f}:{l}' for f, _, l, _, _ in live))
    else:
        print('✅ 同一 TU 內沒有任何名字有兩份「活的」宣告')

    # ---- 國別差異：證明「TWHK 安全」不等於「所有國別都安全」 ----
    print()
    print('--- 國別差異：額外定義某些巨集後，同 TU 會不會真的撞名 ---')
    pg = os.path.join(ROOT, 'KncWX2Server/Common/OnlyGlobal/Packet/'
                            'CommonPacket_Global.h')
    cm = os.path.join(ROOT, 'KncWX2Server/Common/CommonPacket.h')
    for extra in ('SERV_EVENT_DB_CONTROL_SYSTEM', 'SERV_CHANGE_EVENT_INFO_SCRIPT_TO_DB'):
        alt = set(defined) | {extra}
        rows_g = scan(pg, alt)
        rows_c = scan(cm, alt)
        live_g = {r[0] for r in rows_g if r[3]}
        live_c = {r[0] for r in rows_c if r[3]}
        clash = sorted(live_g & live_c)
        who = {'SERV_EVENT_DB_CONTROL_SYSTEM': '（BR 版才會定義）',
               'SERV_CHANGE_EVENT_INFO_SCRIPT_TO_DB': '（ServerDefine.h:3001 已被 //#define 關閉）',
               }.get(extra, '')
        print(f'   額外定義 {extra}{who}')
        print(f'     ⇒ CommonPacket.h ∩ CommonPacket_Global.h 同時活的同名宣告：{clash}')
        if clash:
            print(f'     ⇒ **該國別的編譯會直接 ODR 失敗**，不是警告')

    if DETAIL:
        print()
        print('--- 全部多宣告名字 ---')
        for k in sorted(decls):
            v = decls[k]
            if len(v) > 1:
                print(f'  {k}: ' + '; '.join(
                    f'{f}:{l}({"活" if lv else "死"})' for f, _, l, lv, _ in v))

    print()
    print(f'總計：6 個封包標頭、{len(decls)} 個相異名字')
    return 0


if __name__ == '__main__':
    sys.exit(main())

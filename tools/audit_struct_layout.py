#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""audit_struct_layout.py — 逐欄位比對「文件表格 vs 原始碼 struct」（輪次 37）

03_packets.md §3.7 有一張 `KUnitInfo` 的完整編號欄位表（33 列，含 #ifdef 分支）。
這是全卷最可驗證、也最容易悄悄漂移的部分 —— 因為它列的是**欄位順序**，
而序列化（`SERIALIZE_DEFINE_PUT` / `PutInto` / `GetFrom`）就是照這個順序寫的。
少一個欄位或多一個，重寫出來的協定就整支錯位。

本工具做四件事：
  1. 從 .h 把指定的 `DECL_DATA`/`DECL_PACKET`/`struct` 的成員（含 #ifdef 求值）抽出來
  2. 跟文件表格裡出現的欄位名逐一比對（雙向：文件有原始碼沒有、原始碼有文件沒有）
  3. 比對**順序**（不是只有集合）
  4. 印出兩邊都有但型別不一致的

用法：
  python3 tools/audit_struct_layout.py KUnitInfo
  python3 tools/audit_struct_layout.py KUnitInfo --doc docs/03_packets.md
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

TARGET = sys.argv[1] if len(sys.argv) > 1 else 'KUnitInfo'
DOC = 'docs/03_packets.md'
if '--doc' in sys.argv:
    DOC = sys.argv[sys.argv.index('--doc') + 1]

SRC_CANDIDATES = [
    'KncWX2Server/Common/CommonPacket.h',
    'KncWX2Server/Common/ClientPacket.h',
    'KncWX2Server/Common/ServerPacket.h',
    'KncWX2Server/Common/OnlyGlobal/Packet/CommonPacket_Global.h',
    'KncWX2Server/Common/OnlyGlobal/Packet/ClientPacket_Global.h',
    'KncWX2Server/Common/OnlyGlobal/Packet/ServerPacket_Global.h',
]

PROFILE_FILES = ['KncWX2Server/Common/ServerDefine.h',
                 'KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_Global.h',
                 'KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_TWHK.h']

COND = re.compile(r'^\s*#\s*(ifdef|ifndef|if|elif|else|endif)\b\s*(.*)$')
OPEN = re.compile(r'^\s*(?:DECL_DATA|DECL_PACKET)\s*\(\s*' + TARGET.replace('K', '') +
                  r'\s*\)|^\s*(?:DECL_DATA|DECL_PACKET)\s*\(\s*' + TARGET + r'\s*\)')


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
        p = os.path.join(ROOT, f)
        if not os.path.exists(p):
            continue
        for ln in read(p).split('\n'):
            if ln.lstrip().startswith('//'):
                continue
            m = re.match(r'\s*#\s*(define|undef)\s+([A-Z_][A-Z0-9_]*)', ln.split('//')[0])
            if m:
                (d.add if m.group(1) == 'define' else d.discard)(m.group(2))
    return d


def strip_comments_keep_lines(text):
    out = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            out.append(c); i += 1
            while i < n:
                if text[i] == '\\':
                    out.append(text[i:i + 2]); i += 2; continue
                out.append(text[i])
                if text[i] == '"':
                    i += 1; break
                i += 1
            continue
        if c == '/' and i + 1 < n and text[i + 1] == '/':
            while i < n and text[i] != '\n':
                i += 1
            continue
        if c == '/' and i + 1 < n and text[i + 1] == '*':
            i += 2
            while i + 1 < n and not (text[i] == '*' and text[i + 1] == '/'):
                if text[i] == '\n':
                    out.append('\n')
                i += 1
            i += 2
            continue
        out.append(c)
        i += 1
    return ''.join(out)


def extract_struct(name, defined):
    """回傳 [(field, type, live)]，只含活的欄位（按順序）。"""
    pat = re.compile(r'^\s*(?:DECL_DATA|DECL_PACKET)\s*\(\s*' + name + r'\s*\)\s*$')
    for rel in SRC_CANDIDATES:
        p = os.path.join(ROOT, rel)
        if not os.path.exists(p):
            continue
        lines = strip_comments_keep_lines(read(p)).split('\n')
        for i, ln in enumerate(lines):
            if not pat.match(ln):
                continue
            # 收集到配對的 };
            depth = 0
            body = []
            for j in range(i, min(len(lines), i + 800)):
                depth += lines[j].count('{') - lines[j].count('}')
                if j > i:
                    body.append(lines[j])
                if depth == 0 and j > i:
                    break
            # 逐行走 #ifdef + 抓成員
            stack = []
            out = []
            for b in body:
                cm = COND.match(b)
                if cm:
                    k, e = cm.group(1), cm.group(2).strip()
                    if k == 'endif':
                        if stack:
                            stack.pop()
                    elif k == 'else':
                        if stack:
                            stack[-1] = not stack[-1]
                    elif k == 'elif':
                        if stack:
                            stack[-1] = (not stack[-1]) and (e.split()[0] in defined)
                    else:
                        if k == 'ifdef':
                            v = e.split()[0] in defined if e else False
                        elif k == 'ifndef':
                            v = e.split()[0] not in defined if e else True
                        else:
                            v = True
                        stack.append(v)
                    continue
                if not all(stack):
                    continue
                t = b.strip()
                if not t or t in ('{', '}', '};') or '(' in t:
                    continue
                if not t.endswith(';') or '=' in t:
                    continue          # 排除 `m_x = false;` 這種初始化式
                if re.search(r'\b(return|if|else|for|while|switch|case)\b', t):
                    continue          # 排除 inline 函式體
                mm = re.match(r'^(.+?)\s+([A-Za-z_][A-Za-z0-9_]*)'
                              r'\s*(?:\[[^\]]*\])?\s*;$', t)
                if mm:
                    out.append((mm.group(2), mm.group(1).strip(), True))
            return out, rel
    return [], None


def doc_fields(docpath, header_hint):
    """從文件表格抓欄位名與型別。表格列形如 | 1 | `m_iOwnerUserUID` | `UidType` | ..."""
    s = read(os.path.join(ROOT, docpath)) if os.path.exists(os.path.join(ROOT, docpath)) else ''
    if not s:
        return []
    # 只取目標 struct 那一節到下一節。
    # ⚠️ 「第一次出現」常是**別人的表格裡**把 TARGET 當型別引用
    #    （例：KUnitInfo 表有一列 `m_kUserGuildInfo | KUserGuildInfo`）。
    #    所以優先找「## 標題裡就寫著 TARGET」的那一節。
    idx = -1
    for m in re.finditer(r'^#{2,4} .*`?' + re.escape(TARGET) + r'`?', s, re.M):
        idx = m.start()
        break
    if idx < 0:
        idx = s.find('`' + TARGET + '`')
    if idx < 0:
        return []
    # 從 ### 標題起，到下一個同級或更高級標題為止（避免吃到後面的 struct）
    head = s.rfind('\n###', 0, idx)
    head = head + 1 if head >= 0 else idx
    nxt = s.find('\n###', idx)
    seg = s[head:nxt if nxt > 0 else len(s)]
    out = []
    # 文件有兩種呈現：表格（| # | `m_x` | 型別 |）與 cpp 區塊（`型別 m_x;`）
    declre = re.compile(r'(?:DECL_DATA|DECL_PACKET|struct)\s*\(?\s*([A-Za-z_][A-Za-z0-9_]*)\s*\)?\s*\{?')
    inside = None            # 目前在哪個 struct 的 cpp 區塊內
    for ln in seg.split('\n'):
        if not ln.strip().startswith('|'):
            dm = declre.search(ln)
            if dm:
                inside = dm.group(1)
                continue
            if ln.strip() in ('};', '}'):
                inside = None
                continue
            # cpp 區塊形式 —— 只有在目標 struct 內才收
            if inside != TARGET:
                continue
            mm2 = re.match(r'^\s*(?:std::)?([A-Za-z_][A-Za-z0-9_:<>,\s\*]*?)\s+'
                           r'(m_[A-Za-z0-9_]+)\s*(?:\[[^\]]*\])?\s*;', ln)
            if mm2 and mm2.group(2) not in [x[0] for x in out]:
                out.append((mm2.group(2), mm2.group(1).strip()))
            continue
        cells = [c.strip() for c in ln.strip().strip('|').split('|')]
        if len(cells) < 3:
            continue
        # ⚠️ 文件常把兩個欄位寫在同一格：`m_iWin` / `m_iLose` ⇒ 整列抓所有 m_ 名
        names = re.findall(r'`(m_[A-Za-z0-9_]+)\s*(?:\[[^\]]*\])?`', ln)
        if not names:
            continue
        tm = re.search(r'`([A-Za-z_][A-Za-z0-9_:]*)`',
                       cells[2]) if len(cells) > 2 else None
        for nm in names:
            out.append((nm, tm.group(1) if tm else '?'))
    return out


def show_traps():
    """列出「先 #define 後 #undef」的巨集 —— 只看 define 會誤判的來源。"""
    defined = load_profile()
    ever, final = set(), set()
    for f in PROFILE_FILES:
        p = os.path.join(ROOT, f)
        if not os.path.exists(p):
            continue
        for ln in read(p).split('\n'):
            c = ln.split('//')[0]
            m = re.match(r'\s*#\s*(define|undef)\s+([A-Z_][A-Z0-9_]*)', c)
            if not m:
                continue
            ever.add(m.group(2))
            (final.add if m.group(1) == 'define' else final.discard)(m.group(2))
    wasdef = set()
    for f in PROFILE_FILES:
        q = os.path.join(ROOT, f)
        if not os.path.exists(q):
            continue
        for ln in read(q).split('\n'):
            c = ln.split('//')[0]
            m = re.match(r'\s*#\s*define\s+([A-Z_][A-Z0-9_]*)', c)
            if m:
                wasdef.add(m.group(1))
    traps = sorted(n for n in wasdef if n not in defined)
    still_on = sorted(n for n in ever if n in defined)
    print('=' * 100)
    print('audit_struct_layout.py --traps — 「先 #define 後 #undef」的巨集')
    print('=' * 100)
    print(f'曾被 #define 過的巨集：{len(ever)}')
    print(f'TWHK 最終仍生效：{len(still_on)}')
    print(f'⚠️ 陷阱（define 過但最終關閉）：{len(traps)}')
    print()
    for n in traps:
        print('   ', n)
    print()
    print('⚠️ 判準：必須把 ServerDefine.h → ServerDefine_Global.h → ServerDefine_TWHK.h')
    print('   整條鏈讀完並累計 define/undef，不能只看「有沒有 #define」。')
    return 0


def main():
    if '--traps' in sys.argv:
        return show_traps()
    defined = load_profile()
    src, where = extract_struct(TARGET, defined)
    doc = doc_fields(DOC, TARGET)

    print('=' * 100)
    print(f'audit_struct_layout.py — {TARGET} 佈局比對')
    print(f'原始碼：{where or "找不到"}')
    print(f'文件：{DOC}')
    print(f'TWHK profile 生效巨集：{len(defined)}')
    print('=' * 100)

    if not src:
        print('  ✗ 原始碼裡找不到這個 struct / 抓不到成員')
        return 1
    if not doc:
        print('  ✗ 文件裡找不到欄位表')
        return 1

    src_names = [x[0] for x in src]
    doc_names = [x[0] for x in doc]

    print(f'原始碼（TWHK 活的）成員：{len(src_names)}')
    print(f'文件表格列出的欄位：{len(doc_names)}')
    print()

    only_src = [x for x in src_names if x not in doc_names]
    only_doc = [x for x in doc_names if x not in src_names]

    if only_src:
        print(f'🔴 原始碼有、文件沒有（{len(only_src)} 個）：')
        for n in only_src:
            t = dict((a, b) for a, b, *_ in src)[n]
            print(f'   {n:36} {t}')
    else:
        print('✅ 原始碼的每個成員文件都列了')

    if only_doc:
        print(f'🔴 文件有、原始碼沒有（{len(only_doc)} 個）：')
        for n in only_doc:
            print(f'   {n}')
    else:
        print('✅ 文件列的每個欄位原始碼都有')

    # 順序
    common_src = [n for n in src_names if n in doc_names]
    common_doc = [n for n in doc_names if n in src_names]
    if common_src == common_doc:
        print(f'✅ 兩邊共同 {len(common_src)} 個欄位的**順序完全一致**')
    else:
        print('🔴 順序不一致：')
        for a, b in zip(common_src, common_doc):
            if a != b:
                print(f'   原始碼 {a:34} vs 文件 {b}')
                break

    # 型別
    st = {a: b for a, b, *_ in src}
    dt = {a: b for a, b in doc}
    mism = [(n, st[n], dt[n]) for n in common_src
            if dt.get(n) not in ('?', st[n]) and st[n] not in dt.get(n, '')]
    if mism:
        print(f'⚠️ 型別標示不同（{len(mism)} 個，多為別名縮寫，需人工判斷）：')
        for n, a, b in mism:
            print(f'   {n:34} 原始碼 {a:24} 文件 {b}')
    else:
        print('✅ 型別標示一致')
    return 0


if __name__ == '__main__':
    sys.exit(main())

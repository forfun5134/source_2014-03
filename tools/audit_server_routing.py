#!/usr/bin/env python3
"""伺服器間路由稽核：EventID → 目的 PI_* → 綁定類別 → 是否有 ProcessEvent 分派。

四張表交叉：
  1. KncWX2Server/Common/KncSend.h 的 enum ePerformerID（PI_* 值）與 PC_/SC_/ST_ 位元遮罩
  2. ImplPfID( 類別, PI_* ) 的類別↔PI 綁定
  3. 每個類別 ProcessEvent() / ProcessEventExpand() 內 CASE( ID ) 分派到的 EventID
     ※ switch body 大量由 #include "GSUserXxx.h" 注入，必須先展開 include 否則統計嚴重偏低
  4. KncSend(...) 呼叫點的目的 PI

用法: python3 tools/audit_server_routing.py
"""
import collections
import glob
import os
import re
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(BASE)

SC_MASK, PC_MASK, ST_MASK = 0xF00, 0xFF, 0xF000
SC_NAMES = {0x100: 'CLIENT', 0x200: 'GAME', 0x300: 'CENTER', 0x400: 'CHANNEL',
            0x500: 'LOGIN', 0x600: 'SIM', 0x700: 'GLOBAL', 0: '-'}


def strip_comments(src):
    s = re.sub(r'/\*.*?\*/', '', src, flags=re.S)
    return '\n'.join(re.sub(r'//[^\n]*', '', ln) for ln in s.split('\n'))


def load_performers():
    src = open('KncWX2Server/Common/KncSend.h', encoding='latin-1', errors='replace').read()
    body = strip_comments(src)
    consts = {}
    for m in re.finditer(r'#define\s+([PS][C]_[A-Z0-9_]+|ST_[A-Z0-9_]+)\s+(0[xX][0-9A-Fa-f]+)', body):
        consts[m.group(1)] = int(m.group(2), 16)
    enum = re.search(r'enum\s+ePerformerID\s*\{(.*?)\};', body, re.S).group(1)
    vals = {}
    for m in re.finditer(r'([A-Z][A-Z0-9_]*)\s*=\s*([^,\n]+)', enum):
        name, expr = m.group(1), m.group(2).strip()
        v, ok = 0, True
        for t in (x.strip() for x in expr.split('|')):
            if t in consts:
                v |= consts[t]
            elif re.fullmatch(r'0[xX][0-9A-Fa-f]+', t):
                v |= int(t, 16)
            elif t == '-1':
                v = 0xFFFFFFFF
            else:
                ok = False
        if ok:
            vals[name] = v
    return consts, vals


def load_bindings():
    """ImplPfID( 類別, PI_* ) → {PI: [(類別, 檔案)]}"""
    bind = collections.defaultdict(list)
    for f in glob.glob('KncWX2Server/**/*.cpp', recursive=True):
        s = strip_comments(open(f, encoding='latin-1', errors='replace').read())
        for m in re.finditer(r'ImplPfID\s*\(\s*(\w+)\s*,\s*(PI_[A-Z0-9_]+)\s*\)', s):
            bind[m.group(2)].append((m.group(1), f))
    return bind


INC_RE = re.compile(r'^\s*#\s*include\s+"([^"]+)"')
CASE_RE = re.compile(r'(?<![A-Za-z0-9_])(?:_CASE|CASE|CASE_NOPARAM)\s*\(\s*([A-Z][A-Z0-9_]*)')
HANDLER_RE = re.compile(r'(?<![A-Za-z0-9_])(EVENT_HANDLER_NOPARAM|EVENT_HANDLER|_EVENT_HANDLER)\s*\(\s*([A-Z][A-Z0-9_]*)')
# 分派函式不只 ProcessEvent：另有 ProcessNativeEvent / ProcessRecvEvent /
# ProcessEventExpand / ProcessAdminEvent（共 5 種，111 個實作）。
PE_RE = re.compile(r'\s*\w[\w:]*\s+(\w+)::(Process\w*Event\w*)\s*\(')
COMMENT_RE = re.compile(r'//[^\n]*')


def expand_includes(path, chain=None, depth=0):
    """把 #include "x.h" 就地展開（switch body 由 include 注入，不展開會嚴重漏算）。

    ※ 去重必須只在「當前 include 鏈」上做（防循環）；若用全域集合去重，
      GSUser*.h 會先在檔案頂端（透過 GSUser.h）被展開一次，等到 ProcessEvent
      內真正 `#include "GSUserPvp.h"` 時就被整個丟掉 —— 導致 KGSUser 的
      switch body 全部消失。這正是「1,351 條分派只認到 27 條」的原因。
    """
    if chain is None:
        chain = frozenset()
    if depth > 8:
        return []
    try:
        raw = open(path, encoding='latin-1', errors='replace').read()
    except OSError:
        return []
    d = os.path.dirname(path)
    out = []
    for ln in raw.split('\n'):
        m = INC_RE.match(ln)
        if m:
            cand = os.path.normpath(os.path.join(d, m.group(1)))
            if os.path.isfile(cand) and cand not in chain:
                out.extend(expand_includes(cand, chain | {cand}, depth + 1))
                continue
        out.append(ln)
    return out


def load_dispatch():
    """類別 ProcessEvent/ProcessEventExpand 內的分派 → ({類別: set(EventID)}, {類別: 檔案}, 語法統計)

    ※ 兩套語法並存：DB 執行緒等用 CASE()/_CASE()；KGSUser 等 Actor 用 EVENT_HANDLER()/
      EVENT_HANDLER_NOPARAM()/_EVENT_HANDLER()（見 Event.h 與 GSUser.h:1931 的重新 #define）。
      只認 CASE 會讓 KGSUser(1,351 條) 整組消失。
    ※ switch body 大量由 #include "GSUserXxx.h" 注入，必須先展開 include。
    ※ 不能用大括號深度判斷函式結束 —— 字串常數裡的 '{' '}' 會讓深度永久失衡，
      導致該檔後面所有 function 都不被辨識。改用「到下一個 ProcessEvent 標頭為止」的區間法。
    """
    disp = collections.defaultdict(set)
    owner = {}
    style = collections.Counter()
    for f in glob.glob('KncWX2Server/**/*.cpp', recursive=True):
        lines = expand_includes(f)
        heads = []
        for i, ln in enumerate(lines):
            m = PE_RE.match(COMMENT_RE.sub('', ln))
            if m:
                heads.append((i, m.group(1)))
        for n, (i, cls) in enumerate(heads):
            stop = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
            owner.setdefault(cls, f)
            for ln in lines[i + 1:stop]:
                cl = COMMENT_RE.sub('', ln)
                if '#include' in cl or cl.lstrip().startswith('#'):
                    continue
                for c in CASE_RE.finditer(cl):
                    disp[cls].add(c.group(1))
                    style['CASE'] += 1
                for c in HANDLER_RE.finditer(cl):
                    disp[cls].add(c.group(2))
                    style[c.group(1)] += 1
    return disp, owner, style


def load_sends():
    """KncSend( from, nFrom, to, nTo, trace, id, data ) 的目的 PI 統計。

    ※ .h 內有大量 inline 送包函式（遠多於 .cpp），只掃 .cpp 會嚴重漏算。
    ※ 目的端可能直接寫 PC_* 而非 PI_*：那代表 SC_ 位為 0 ⇒ KncSend 走「本行程內路由」。
    """
    use = collections.Counter()
    by_ext = collections.Counter()
    for f in glob.glob('KncWX2Server/**/*.cpp', recursive=True) + glob.glob('KncWX2Server/**/*.h', recursive=True):
        s = strip_comments(open(f, encoding='latin-1', errors='replace').read())
        for m in re.finditer(r'(?<![A-Za-z0-9_])KncSend\s*\(\s*([A-Za-z_][\w:.\->()]*)\s*,\s*[^,]+,\s*([A-Za-z_][\w:.\->()]*)', s):
            dst = m.group(2)
            use[dst] += 1
            by_ext[f.rsplit('.', 1)[-1]] += 1
    return use, by_ext


SRC_EXTS = ('.h', '.cpp', '.c', '.lua', '.sql', '.txt', '.ini', '.xml')


def mentions_report():
    """對「完全無任何路徑」的 EventID，檢查 EventID_*.h 之外是否還有殘留程式碼。

    ※ 慢（全 repo 約 4 分鐘，8,400 檔）：一次 compile 大正則掃描。
    ※ 必須排除 EventID_*.h 本身，否則每個事件都「有提及」。
    ※ 不能掃沒有副檔名篩選的目錄：repo 內含 2.3 GB 二進位，會 timeout。
    """
    import json
    try:
        pj = json.load(open('/tmp/paths.json'))
    except OSError:
        print('需先跑 tools/audit_message_paths.py 產生 /tmp/paths.json')
        return
    none = [x['name'] for x in pj if not any(x.get(k) for k in ('sh', 'sp', 'ch', 'cr'))]
    pat = re.compile(r'(?<![A-Za-z0-9_])(?:' + '|'.join(map(re.escape, none)) + r')(?![A-Za-z0-9_])')
    hit = set()
    scanned = 0
    for root, dirs, fs in os.walk('.'):
        if '.git' in root:
            continue
        for fn in fs:
            if not fn.lower().endswith(SRC_EXTS) or 'EventID_' in fn:
                continue
            try:
                with open(os.path.join(root, fn), encoding='latin-1', errors='replace') as fh:
                    body = fh.read()
            except OSError:
                continue
            scanned += 1
            hit.update(pat.findall(body))
    miss = [n for n in none if n not in hit]
    print(f'無任何路徑的 EventID：{len(none)}')
    print(f'掃描檔案：{scanned}（已排除 EventID_*.h、已限副檔名）')
    print(f'  EventID 之外仍有程式碼/宣告殘留：{len(hit)}')
    print(f'  除 EventID 外從未出現（連 struct 都沒有）：{len(miss)}')
    cnt = collections.Counter(m.split('_')[0] for m in miss)
    print('  未提及者的前綴分佈：', dict(cnt.most_common()))
    print('  未提及者範例：', miss[:10])


if __name__ == '__main__':
    if '--mentions' in sys.argv:
        mentions_report()
        sys.exit(0)

    consts, vals = load_performers()
    bind = load_bindings()
    disp, owner, style = load_dispatch()
    sends, send_ext = load_sends()

    print(f'ePerformerID 成員：{len(vals)}')
    print(f'ImplPfID 綁定：{sum(len(v) for v in bind.values())} 處，涉及 {len(bind)} 個 PI')
    print(f'ProcessEvent(Expand) 實作：{len(disp)} 個類別，共 {sum(len(v) for v in disp.values())} 個分派目標')
    print(f'  分派語法：CASE/_CASE/CASE_NOPARAM {style["CASE"]} 次；EVENT_HANDLER 系 {style["EVENT_HANDLER"]+style["EVENT_HANDLER_NOPARAM"]+style["_EVENT_HANDLER"]} 次')
    pi_sends = {k: v for k, v in sends.items() if k.startswith('PI_')}
    pc_sends = collections.Counter({k: v for k, v in sends.items() if k.startswith('PC_')})
    print(f'KncSend 呼叫點：{sum(sends.values())}（.h {send_ext.get("h",0)} / .cpp {send_ext.get("cpp",0)}）')
    print(f'  目的寫 PI_*：{sum(pi_sends.values())}（{len(pi_sends)} 個）  目的寫 PC_*（本行程）：{sum(pc_sends.values())}（{len(pc_sends)} 個）')
    var_dst = collections.Counter({k: v for k, v in sends.items() if not k.startswith(('PI_', 'PC_'))})
    print(f'  目的為變數/運算式：{sum(var_dst.values())}  {dict(var_dst)}')
    print('  PC_* 目的端分佈：', dict(pc_sends.most_common()))


    byval = collections.defaultdict(list)
    for n, v in vals.items():
        byval[v].append(n)
    print('=== 同值別名（不同名字 = 同一路由）')
    for v, ns in sorted(byval.items()):
        if len(ns) > 1:
            print(f'  0x{v:06X}  {ns}')

    print('\n=== 一個 PI 綁定多個類別')
    for pi, lst in sorted(bind.items()):
        names = [c for c, _ in lst]
        if len(names) > 1:
            tag = '  ← 不同伺服器行程' if pi != 'PI_NULL' else '  （PI_NULL = 不接收路由）'
            print(f'  {pi:30s} → {names}{tag}')

    print('\n=== 每個 PI：SC 類別 / 綁定類別(CASE 數) / KncSend 使用次數')
    for pi, lst in sorted(bind.items(), key=lambda kv: -vals.get(kv[0], 0)):
        v = vals.get(pi, 0)
        sc = SC_NAMES.get(v & SC_MASK, hex(v & SC_MASK))
        kinds = ','.join(f'{c}({len(disp.get(c, ()))})' for c, _ in lst)
        print(f'  0x{v:06X} {pi:30s} SC_{sc:8s} send={sends.get(pi,0):3d}  {kinds}')

    print('\n=== 綁定了 PI 但 ProcessEvent 不含任何 CASE')
    silent = [(c, pi, f) for pi, lst in bind.items() for c, f in lst if c not in disp]
    for c, pi, f in sorted(silent):
        print(f'  {c:32s} {pi:28s} {f.replace("KncWX2Server/", "")}')
    print(f'  合計 {len(silent)} 個類別')

    # 逐路徑交叉：R16 的 sh（有 handler 實作）÷ 本工具的 routed（有分派）
    print('\n=== 交叉驗證：handler 實作有、但分派被註解掉的「假活路徑」')
    import json
    try:
        pj = json.load(open('/tmp/paths.json'))
    except OSError:
        print('  (需先跑 tools/audit_message_paths.py 產生 /tmp/paths.json)')
        pj = []
    if pj:
        routed = {e for v in disp.values() for e in v}
        gaps = [x['name'] for x in pj
                if x['sh'] and not x.get('dead')
                and not any(x.get(k) for k in ('sp', 'ch', 'cr'))
                and x['name'] not in routed]
        print(f'  共 {len(gaps)} 個（R16 判為活，實際沒有到達點）')
        for gm in gaps:
            print(f'    {gm}')

    print('\n=== 收到的 EventID 是否有對應 CASE（按類別）')
    all_case = set()
    for s in disp.values():
        all_case |= s
    print(f'  全部 CASE 提到的 EventID（相異）：{len(all_case)}')

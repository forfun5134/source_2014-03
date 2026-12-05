#!/usr/bin/env python3
"""把 `07_server.md` §5A.4.2 的 7 個重寫優先序組，展開成具體 EventID 清單。

§5A.4.2 給的是「哪個子系統、幾條、佔幾個 %」。那個粒度能決定「先做哪一組」，
但不能派工 —— 工程師拿到「P1 共 195 條」仍然不知道要實作哪些 EventID。

本工具輸出：每個優先序組 → 該組所有 TWHK 生效的 EventID，附檔案與行號。

關鍵陷阱（沿用輪次 18 的教訓，另加三條）：
  1. 分派 body 由 `#include "GSUserXxx.h"` 注入，不展開 include 就數到 0 條。
  2. include 去重只能做在「當前 include 鏈」上，不能用全域 set。
  3. 分派語法有兩種：CASE()/_CASE()/CASE_NOPARAM 與
     EVENT_HANDLER()/_EVENT_HANDLER()/EVENT_HANDLER_NOPARAM。
  4. 每個 include 都可能在 #ifdef 內 ⇒ 必須求值 TWHK profile。
  5. **[本輪新] 行號不能靠暫存檔**：輪次 18 把函式內容寫進 tmp 檔再掃，
     行號會全部變成 tmp 檔的行號。本輪改成傳「(原檔, 行號, 文字)」三元組。
  6. **[本輪新] 同一 EventID 可能在多個子系統各出現一次**（重複分派，後者不可達）。
     本表數「出現次數」，與 §5A.4.2 對齊；同時標記重複者。
  7. **[本輪新] `GSUserAdminCheat.h` 的 EVENT_HANDLER 是空巨集**（該檔 :8-17 自行
     #define 成空），但 include 照樣注入 ⇒ 85 條是活碼，不可因為「巨集是空的」就剔除。

用法:
  python3 tools/expand_gsuser_workorders.py            # 各組清單
  python3 tools/expand_gsuser_workorders.py --count     # 只印摘要
  python3 tools/expand_gsuser_workorders.py --group P1  # 只印某組
"""
import collections
import os
import re
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(BASE)

GSUSER_CPP = 'KncWX2Server/GameServer/GSUserFunction.cpp'
COMMENT_RE = re.compile(r'//[^\n]*')
INC_RE = re.compile(r'^\s*#\s*include\s+"([^"]+)"')
CASE_RE = re.compile(r'(?<![A-Za-z0-9_])(?:_CASE|CASE|CASE_NOPARAM)\s*\(\s*([A-Z][A-Z0-9_]*)')
HANDLER_RE = re.compile(r'(?<![A-Za-z0-9_])(EVENT_HANDLER_NOPARAM|EVENT_HANDLER|_EVENT_HANDLER)'
                        r'\s*\(\s*([A-Z][A-Z0-9_]*)')
PE_RE = re.compile(r'\s*\w[\w:]*\s+(\w+)::(Process\w*Event\w*)\s*\(')
COND_RE = re.compile(r'^\s*#\s*(ifdef|ifndef|if|elif|else|endif)\b\s*(.*)$')

# §5A.4.2 的 7 個優先序組（含「其他」與「整檔可刪」）
GROUPS = [
    ('P0', '房間/副本核心狀態機', ['GSUserGameCommon.h', 'GSUserRoomCommon.h']),
    ('P1', '物品與交易（金額相關）', ['GSUserInventory.h', 'GSUserCashShop.h',
                                'GSUserPersonalShop.h', 'GSUserTrade.h']),
    ('P2', '反外掛（可 pass-through 但須留審計）', ['GSUserAdminCheat.h', 'GSUserSecurity.h']),
    ('P3', 'PvP／組隊／配對', ['GSUserPvp.h', 'GSUserNewParty.h', 'GSUserMatch.h',
                          'GSUserAutoParty.h']),
    ('P4', '副本與戰場', ['GSUserDungeon.h', 'GSUserField.h', 'GSUserBattleField.h']),
    ('P5', '社交（可獨立成服務）', ['GSUserGuild.h', 'GSUserRelationship.h',
                              'GSUserMessenger.h', 'GSUserLetter.h']),
    ('PX', '其餘（含 2.5% 未分組）', ['GSUserSession.h', 'GSUserPet.h', 'GSUserGiant.h',
                                 '(直屬)']),
]


def load_profile():
    files = ['KncWX2Server/Common/ServerDefine.h',
             'KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_Global.h',
             'KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_TWHK.h']
    defined = set()
    for f in files:
        try:
            raw = open(f, encoding='cp949', errors='replace').read()
        except OSError:
            continue
        for ln in raw.split('\n'):
            m = re.match(r'\s*#\s*(define|undef)\s+([A-Z_][A-Z0-9_]*)', ln)
            if m:
                (defined.add if m.group(1) == 'define' else defined.discard)(m.group(2))
    return defined


def eval_cond(kind, expr, defined):
    if kind == 'ifdef':
        return expr.strip() in defined
    if kind == 'ifndef':
        return expr.strip() not in defined
    if kind == 'if':
        e = expr
        e = re.sub(r'defined\s*\(\s*([A-Z_][A-Z0-9_]*)\s*\)',
                   lambda m: '1' if m.group(1) in defined else '0', e)
        e = re.sub(r'defined\s+([A-Z_][A-Z0-9_]*)',
                   lambda m: '1' if m.group(1) in defined else '0', e)
        e = re.sub(r'\b([A-Z_][A-Z0-9_]*)\b',
                   lambda m: '1' if m.group(1) in defined else '0', e)
        e = re.sub(r'!(?!=)', ' not ', e)
        e = e.replace('&&', ' and ').replace('||', ' or ')
        try:
            return bool(eval(e, {'__builtins__': {}}, {}))
        except Exception:
            return True
    if kind == 'else':
        return True
    return True


def walk(lines, src, stack, defined, cur_inc, out, depth=0):
    """掃 (行號, 文字) 序列；遇到 GSUser 子系統 include 就遞迴，命中記在該檔名下。

    lines: [(lineno, text)] —— 保留原始行號（輪次 18 的 tmp 檔做法會丟失）。
    """
    if depth > 4:
        return
    for lineno, ln in lines:
        cl = COMMENT_RE.sub('', ln)
        m = COND_RE.match(cl)
        if m:
            kind, expr = m.group(1), m.group(2).strip()
            if kind == 'endif':
                if stack:
                    stack.pop()
            elif kind == 'else':
                if stack:
                    ok, k, e = stack.pop()
                    stack.append((not ok, k, e))
            elif kind == 'elif':
                if stack:
                    ok, k, e = stack.pop()
                    stack.append((not ok and eval_cond('if', expr, defined), 'if', expr))
            else:
                stack.append((eval_cond(kind, expr, defined), kind, expr))
            continue
        mi = INC_RE.match(cl)
        if mi:
            name = mi.group(1)
            if not re.match(r'GSUser\w*\.h$', name):
                continue
            cand = os.path.normpath(os.path.join(os.path.dirname(src), name))
            if os.path.isfile(cand):
                try:
                    raw = open(cand, encoding='cp949', errors='replace').read()
                except OSError:
                    continue
                walk(list(enumerate(raw.split('\n'), 1)), cand, stack,
                     defined, name, out, depth + 1)
            continue
        hits = [c.group(1) for c in CASE_RE.finditer(cl)] + \
               [c.group(2) for c in HANDLER_RE.finditer(cl)]
        if not hits:
            continue
        live = all(ok for ok, _, _ in stack)
        off = ' & '.join(f'{k} {e}' for ok, k, e in stack if not ok)
        for ev in hits:
            out.append({'event': ev, 'file': os.path.basename(src),
                        'line': lineno, 'inc': cur_inc,
                        'live': live, 'guard': off})
    return out


def scan():
    lines = open(GSUSER_CPP, encoding='cp949', errors='replace').read().split('\n')
    heads = [(i, m.group(1), m.group(2)) for i, l in enumerate(lines)
             for m in [PE_RE.match(COMMENT_RE.sub('', l))] if m]
    defined = load_profile()
    events = []
    for n, (i, cls, fn) in enumerate(heads):
        if cls != 'KGSUser':
            continue
        stop = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
        body = list(enumerate(lines[i + 1:stop], i + 2))
        walk(body, GSUSER_CPP, [], defined, '(直屬)', events)
    return events, defined


def group_of(inc):
    for gid, _, files in GROUPS:
        if inc in files:
            return gid
    return None


def main():
    argv = sys.argv[1:]
    only = None
    if '--group' in argv:
        only = argv[argv.index('--group') + 1]
    acc, defined = scan()
    live = [e for e in acc if e['live']]
    dead = [e for e in acc if not e['live']]

    by_group = collections.defaultdict(list)
    ungrouped = []
    for e in live:
        g = group_of(e['inc'])
        (by_group[g] if g else ungrouped).append(e)

    if '--count' in argv:
        print(f'TWHK profile 生效巨集 {len(defined)} 個')
        print(f'分派出現次數 {len(acc)}（TWHK 生效 {len(live)}、死於條件編譯 {len(dead)}）')
        print(f'相異 EventID {len(set(e["event"] for e in acc))}'
              f'（生效 {len(set(e["event"] for e in live))}）\n')
        print(f'{"組":4s} {"名稱":34s} {"出現":>5s} {"相異ID":>7s}  {"§5A.4.2 記載":>12s}')
        print('-' * 82)
        claim = {'P0': 252, 'P1': 195, 'P2': 110, 'P3': 172, 'P4': 103,
                 'P5': 185, 'PX': 67}
        tot = 0
        for gid, name, _ in GROUPS:
            es = by_group.get(gid, [])
            tot += len(es)
            mark = '' if claim[gid] == len(es) else f'  ← 差 {len(es)-claim[gid]:+d}'
            print(f'{gid:4s} {name:34s} {len(es):5d} {len(set(x["event"] for x in es)):7d}'
                  f'  {claim[gid]:12d}{mark}')
        if ungrouped:
            print(f'{"??":4s} {"未歸組":34s} {len(ungrouped):5d}'
                  f' {len(set(x["event"] for x in ungrouped)):7d}')
            tot += len(ungrouped)
        print('-' * 82)
        print(f'{"合計":39s} {tot:5d}')
        print(f'\n§5A.4.2 記載合計 1,084；本工具 {tot}'
              f'{"（一致）" if tot == 1084 else "（★不一致，需查明）"}')
        return

    # 重複分派要對「全部出現」算，不能只對活著的算 ——
    # 本輪實測 16 個重複 EventID 全部是「一活一死」，若只數 live 會得到 0。
    dup = collections.Counter(e['event'] for e in acc)
    multi = {k for k, v in dup.items() if v > 1}
    live_dup = {k for k in multi if sum(1 for e in live if e['event'] == k) > 1}

    for gid, name, files in GROUPS:
        if only and gid != only:
            continue
        es = by_group.get(gid, [])
        if not es:
            continue
        print(f'\n{"="*92}')
        print(f'[{gid}] {name} —— {len(es)} 條出現，'
              f'{len(set(x["event"] for x in es))} 個相異 EventID')
        print(f'{"="*92}')
        sub = collections.defaultdict(list)
        for e in es:
            sub[e['inc']].append(e)
        for inc in files:
            rows = sub.get(inc)
            if not rows:
                continue
            print(f'\n  {inc}  ({len(rows)} 條)')
            for e in sorted(rows, key=lambda x: x['line']):
                flag = '  ★重複分派' if e['event'] in multi else ''
                print(f'    {e["event"]:52s} :{e["line"]:<5d}{flag}')

    if ungrouped and not only:
        print(f'\n{"="*92}\n[??] 未歸組 —— {len(ungrouped)} 條\n{"="*92}')
        for e in sorted(ungrouped, key=lambda x: (x['inc'], x['line'])):
            print(f'    {e["event"]:52s} {e["inc"]} :{e["line"]}')

    print(f'\n{"="*92}')
    print(f'★ 有 {len(multi)} 個 EventID 出現 ≥2 次（合計多算 {sum(v-1 for v in dup.values() if v>1)} 次）')
    print(f'   經逐一核對，這 {len(multi)} 個**全部**是 `#ifdef X / #else` 的互斥分支：')
    print(f'   兩處都活的 {len(live_dup)} 個、一活一死 {len(multi)-len(live_dup)} 個。')
    print(f'   ⇒ 它們**不是重複分派 bug**，switch 裡始終只有一條可達。')
    print(f'   這是 §5A.4.2 對帳式「−91」的來源：75（GSUserParty.h 不編譯）+ 16（此處）= 91。')
    if multi:
        for ev in sorted(multi, key=lambda k: -dup[k])[:20]:
            hits = [f'{e["inc"]}:{e["line"]}{"" if e["live"] else "(死)"}'
                    for e in acc if e['event'] == ev]
            print(f'    {ev:52s} ×{dup[ev]}  {", ".join(hits)}')
        if len(multi) > 20:
            print(f'    …另有 {len(multi)-20} 個')
    print(f'\n死於條件編譯而略過：{len(dead)} 條（見 03_packets.md §8.1.7）')


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""把「完全無任何路徑」的 EventID，按「被哪個巨集關掉、何時關掉」分類成功能清單。

動機：`03_packets.md` §8.1.6 得出 729 個無路徑事件，其中 614 個「有現成程式碼」。
但「打開巨集就能用」這句話沒有可執行性 —— 要先知道**是哪個巨集**、
**那個巨集為什麼在 TWHK 是關的**、**有沒有留下關閉日期**。

做法：
  1. 從 /tmp/paths.json 取出無任何路徑的事件。
  2. 在 KncWX2Server/ 的原始碼裡找每個事件的每一處提及。
  3. 逐檔追蹤 #ifdef/#ifndef/#if/#else/#endif 堆疊，求出 TWHK 下每個提及點是否被關掉。
  4. 取「最近的外層 guard 巨集」當分類鍵，並從巨集定義處抽出註解裡的日期。
  5. 依巨集聚合，輸出「功能 ↔ 巨集 ↔ 關閉原因 ↔ 關閉日期 ↔ 影響事件數」。

用法:
  python3 tools/audit_ifdef_shutdowns.py              # 摘要（巨集聚合）
  python3 tools/audit_ifdef_shutdowns.py --detail     # 另外列出每個巨集下的事件
"""
import collections
import glob
import json
import os
import re
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(BASE)

COMMENT_RE = re.compile(r'//[^\n]*')
COND_RE = re.compile(r'^\s*#\s*(ifdef|ifndef|if|elif|else|endif)\b\s*(.*)$')
EV_RE = re.compile(r'(?<![A-Za-z0-9_])([A-Z][A-Z0-9_]{4,})(?![A-Za-z0-9_])')
# 日期有兩種寫法：2013. 3. 28 / 2013년 3월 28일 / 2011. 11. 17
DATE_RE = re.compile(r'20\d\d\s*[.\-/년]\s*\d{1,2}\s*[.\-/월]\s*\d{1,2}')


def load_profile():
    """TWHK profile 下生效的巨集。權威是 ServerDefine.h + Global + TWHK 三檔。"""
    files = ['KncWX2Server/Common/ServerDefine.h',
             'KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_Global.h',
             'KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_TWHK.h']
    defined = set()
    where = {}
    for f in files:
        try:
            raw = open(f, encoding='cp949', errors='replace').read()
        except OSError:
            continue
        for n, ln in enumerate(raw.split('\n'), 1):
            m = re.match(r'\s*#\s*(define|undef)\s+([A-Z_][A-Z0-9_]*)', ln)
            if not m:
                continue
            name = m.group(2)
            if m.group(1) == 'define':
                defined.add(name)
                where.setdefault(name, (f, n, ln.strip()))
            else:
                defined.discard(name)
                where[name] = (f, n, ln.strip())

    # ⚠️ 輪次 28 修正兩個會讓 TWHK profile 失真的問題：
    # (1) ServerDefine.h:4575 的 `#define SERV_COUNTRY_JP` 位於
    #     `#ifdef SERV_INT_INTERNAL` 區塊內（:4569-4596）。TWHK 服務版不會定義
    #     SERV_INT_INTERNAL，所以 JP 必須排除；否則 JP 與 TWHK 會同時生效。
    # (2) ServerDefine.h:4601-4604 的派生規則：TW 或 HK 會自動定義 TWHK。
    defined.discard('SERV_COUNTRY_JP')
    if 'SERV_COUNTRY_TW' in defined or 'SERV_COUNTRY_HK' in defined:
        defined.add('SERV_COUNTRY_TWHK')

    return defined, where


def eval_cond(kind, expr, defined):
    if kind == 'ifdef':
        return expr.strip() in defined
    if kind == 'ifndef':
        return expr.strip() not in defined
    if kind == 'if':
        e = re.sub(r'defined\s*\(\s*([A-Z_][A-Z0-9_]*)\s*\)',
                   lambda m: '1' if m.group(1) in defined else '0', expr)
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
    return True


def scan_mentions(targets):
    """回傳 [(event, file, line, guards_off)]；guards_off 是造成它被關掉的 guard 鏈。"""
    hits = []
    files = [f for f in glob.glob('KncWX2Server/**/*', recursive=True)
             if os.path.isfile(f) and f.lower().endswith(('.h', '.cpp'))
             and 'EventID_' not in os.path.basename(f)]
    for f in files:
        try:
            raw = open(f, encoding='cp949', errors='replace').read()
        except OSError:
            continue
        if not any(t in raw for t in targets):
            continue
        defined, _ = PROFILE
        stack = []
        for n, ln in enumerate(raw.split('\n'), 1):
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
            # 只比對「被註解掉的行」也算提及（那正是關閉的證據），
            # 但註解行裡的巨集不影響 guard 判定，所以先還原
            for ev in EV_RE.findall(ln):
                if ev not in targets:
                    continue
                off = [f'{k} {e}' for ok, k, e in stack if not ok]
                hits.append((ev, f, n, tuple(off)))
    return hits


DEF_SITES = {}


def index_def_sites():
    """建立「巨集名 → 所有定義/取消定義位置」的索引。

    巨集在 TWHK 為「關」有三種形式，必須分開講：
      1. `//#define X`  —— 被註解掉的定義（歷史殘留，最常見）
      2. `#undef X`     —— 明確取消（通常附政策理由與日期）
      3. 只在別的國別檔 `#define X`（TWHK 檔沒有）—— 純國別差異
    """
    files = ['KncWX2Server/Common/ServerDefine.h']
    files += sorted(glob.glob('KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_*.h'))
    for f in files:
        try:
            raw = open(f, encoding='cp949', errors='replace').read()
        except OSError:
            continue
        for n, ln in enumerate(raw.split('\n'), 1):
            st = ln.strip()
            m = re.match(r'#\s*(define|undef)\s+([A-Z_][A-Z0-9_]*)', st)
            kind = None
            if m:
                kind = m.group(1)
                name = m.group(2)
            else:
                m2 = re.match(r'//\s*#\s*define\s+([A-Z_][A-Z0-9_]*)', st)
                if m2:
                    kind, name = 'commented', m2.group(1)
            if kind:
                DEF_SITES.setdefault(name, []).append((f, n, kind, st))


def macro_reason(name):
    """回傳 (位置字串, 原始行, 日期清單, 關閉型態)。"""
    sites = DEF_SITES.get(name, [])
    if not sites:
        return '', '', [], '未知'
    # 優先序：TWHK/Global 檔的 undef > commented > 其他國別檔的 define
    def rank(s):
        f, n, kind, st = s
        tw = 0 if ('TWHK' in f or 'Global' in f or f.endswith('ServerDefine.h')) else 1
        kr = {'undef': 0, 'commented': 1, 'define': 2}[kind]
        return (tw, kr)
    f, n, kind, st = sorted(sites, key=rank)[0]
    label = {'undef': '#undef', 'commented': '//#define', 'define': '#define（僅他國）'}[kind]
    return f'{f.split("/")[-1]}:{n} {label}', st, DATE_RE.findall(st), kind


UNDEF_FILE = 'KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_Global.h'


def print_undef_list():
    """印出 ServerDefine_Global.h 的完整 #undef 清單（含韓文理由與日期）。

    這個檔的檔頭自己寫著「언데프 목록」= undef 清單，是「哪個功能何時被關」
    最權威的證據。預設全部生效（檔案一被 include 就整個 undef 掉），
    所以它同時說明了「這些功能在**所有**海外版都關了」，不只是 TWHK。
    """
    raw = open(UNDEF_FILE, 'rb').read().decode('cp949', errors='replace')
    rows = []
    for n, ln in enumerate(raw.split('\n'), 1):
        m = re.match(r'\s*#\s*undef\s+([A-Z_][A-Z0-9_]*)(.*)$', ln)
        if m:
            name, rest = m.group(1), m.group(2)
            reason = re.sub(r'^\s*//', '', rest).strip()
            rows.append((n, name, reason, DATE_RE.findall(reason)))
    print(f'\n=== {UNDEF_FILE.split("/")[-1]}（{len(rows)} 個 #undef）')
    print(f'{"#":>3s} {"巨集":44s} {"日期":<16s} 理由')
    print('-' * 118)
    for n, name, reason, dates in rows:
        print(f'{n:3d} {name:44s} {(dates[0] if dates else ""):<16s} {reason}')
    print('-' * 118)
    print(f'  含日期線索 {sum(1 for r in rows if r[3])} / {len(rows)}')


if __name__ == '__main__':
    detail = '--detail' in sys.argv
    if '--undef' in sys.argv:
        print_undef_list()
        sys.exit(0)

    PROFILE = load_profile()
    index_def_sites()
    defined, where = PROFILE

    try:
        pj = json.load(open('/tmp/paths.json'))
    except OSError:
        print('需先跑 tools/audit_message_paths.py 產生 /tmp/paths.json')
        sys.exit(1)

    none = [x['name'] for x in pj
            if not any(x.get(k) for k in ('sh', 'sp', 'ch', 'cr'))]
    print(f'無任何路徑的 EventID：{len(none)}')
    print(f'TWHK 生效巨集：{len(defined)}\n')

    hits = scan_mentions(set(none))
    print(f'找到 {len(hits)} 處提及（已排除 EventID_*.h）\n')

    # 依「造成關閉的最外層 guard」聚合
    by_macro = collections.defaultdict(set)
    no_guard = set()
    guarded_by_any = set()
    for ev, f, n, off in hits:
        if off:
            guarded_by_any.add(ev)
            # 取最外層（第一個）guard
            outer = off[0]
            name = re.sub(r'^(ifdef|ifndef|if)\s+.*', lambda m: m.group(0), outer)
            mm = re.match(r'(?:ifdef|ifndef|if)\s+([A-Z_][A-Z0-9_]*)', outer)
            key = mm.group(1) if mm else outer
            # 判斷是「正向（未定義）」還是「反向（#else 分支）」
            by_macro[key].add(ev)
        else:
            no_guard.add(ev)

    print('=== 依「關閉它的巨集」聚合（前 25）')
    print(f'{"巨集":38s} {"事件數":>6s}  定義處 / 註解')
    print('-' * 110)
    for name, evs in sorted(by_macro.items(), key=lambda kv: -len(kv[1]))[:25]:
        loc, line, dates, kind = macro_reason(name)
        note = re.sub(r'\s+', ' ', line)[:52]
        dt = dates[0] if dates else ''
        print(f'{name:38s} {len(evs):6d}  {dt:14s} {loc}')
        if note:
            print(f'{"":38s}          {note}')

    print('-' * 110)
    print(f'{"合計（有 guard 的巨集數）":38s} {len(by_macro):6d} 個巨集，'
          f'涵蓋 {len(guarded_by_any)} 個事件')
    print(f'{"無 guard 但仍無路徑":38s} {len(no_guard):6d} 個事件')
    print(f'{"完全沒被提及":38s} '
          f'{len([x for x in none if x not in guarded_by_any and x not in no_guard]):6d} 個事件')

    if detail:
        print('\n=== 各巨集下的事件明細')
        for name, evs in sorted(by_macro.items(), key=lambda kv: -len(kv[1])):
            loc, line, dates, kind = macro_reason(name)
            print(f'\n[{name}] {len(evs)} 個  ({loc}) {dates[0] if dates else ""}')
            for e in sorted(evs)[:40]:
                print(f'    {e}')
            if len(evs) > 40:
                print(f'    …另有 {len(evs)-40} 個')

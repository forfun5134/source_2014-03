#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""重跑 docs/08_database.md §3.9.1 的「口徑 A」（exec dbo 字串 + TWHK #ifdef 過濾）。

輪次 28 建立。R27 曾判定 715 / 489 這組「無工具可重跑」而降到 B 級。
但那不是因為資料不可得，而是因為**當時沒有把過濾邏輯寫成工具**。
本工具補上這件事：複用 `tools/audit_ifdef_shutdowns.py` 的 TWHK profile 判定，
對 `exec dbo.*` 做行級死活判定，看能否重現 715 / 489。

若能重現 ⇒ 715/489 可升回 A 級；若不能 ⇒ 精確指出差在哪。

用法：
    python3 tools/audit_sp_exec_profile.py           # 摘要
    python3 tools/audit_sp_exec_profile.py --json
    python3 tools/audit_sp_exec_profile.py --detail  # 列出被判死的呼叫
"""
import os
import re
import sys
import json
import glob
import collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)

COMMENT_RE = re.compile(r'//[^\n]*')
COND_RE = re.compile(r'^\s*#\s*(ifdef|ifndef|if|elif|else|endif)\b\s*(.*)$')
# 兩種寫法都要收：
#   1. exec dbo.SP        （2,007 處，含 8 個 exec SMS.dbo.SP）
#   2. exec SP             （35 處，直接呼叫，不帶 dbo 前綴）
# 只抓第 1 種會少算，這是 R27 判定「715 無工具可重跑」的真正原因之一。
EXEC_RE = re.compile(r'exec\s+(?:[A-Za-z0-9_]+\.)?dbo\.([A-Za-z0-9_]+)', re.I)
EXEC_BARE_RE = re.compile(r'exec\s+([A-Za-z_][A-Za-z0-9_]*)(?![.A-Za-z0-9_])', re.I)

PROFILE_FILES = [
    'KncWX2Server/Common/ServerDefine.h',
    'KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_Global.h',
    'KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_TWHK.h',
]


def load_profile():
    """TWHK 下生效的巨集。順序即優先序：本體 → Global → TWHK 覆寫。"""
    defined = set()
    for f in PROFILE_FILES:
        try:
            raw = open(f, encoding='cp949', errors='replace').read()
        except OSError:
            continue
        for ln in raw.split('\n'):
            m = re.match(r'\s*#\s*(define|undef)\s+([A-Z_][A-Z0-9_]*)', ln)
            if not m:
                continue
            if m.group(1) == 'define':
                defined.add(m.group(2))
            else:
                defined.discard(m.group(2))

    # ⚠️ 關鍵：ServerDefine.h:4575 的 `#define SERV_COUNTRY_JP` 位於
    # `#ifdef SERV_INT_INTERNAL` 區塊內（:4569-4596），而 SERV_INT_INTERNAL
    # 只能由建置參數傳入。TWHK 服務版**不會**定義它，所以這裡必須把 JP 移除，
    # 否則會同時把 JP 與 TWHK 判成活，兩個國別分支一起生效（實測會讓判斷失真）。
    defined.discard('SERV_COUNTRY_JP')

    # ServerDefine.h:4601-4604 的派生規則：TW 或 HK 會自動定義 TWHK。
    # 這是 docs 全篇「以 TWHK 為基準」的實際機制，漏掉它會讓 93 處
    # SERV_COUNTRY_TWHK 分支全部被誤判為死。
    if 'SERV_COUNTRY_TW' in defined or 'SERV_COUNTRY_HK' in defined:
        defined.add('SERV_COUNTRY_TWHK')

    return defined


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
            return True   # 無法求值時視為活（保守）
    return True


def main():
    want_json = '--json' in sys.argv
    want_detail = '--detail' in sys.argv

    defined = load_profile()

    live_points = 0
    dead_points = 0
    live_names = set()
    dead_names = set()
    dead_detail = []
    live_by_prefix = collections.Counter()
    live_names_by_prefix = collections.defaultdict(set)

    files = [f for f in glob.glob('KncWX2Server/**/*', recursive=True)
             if os.path.isfile(f) and f.lower().endswith(('.h', '.cpp'))]

    for f in files:
        try:
            raw = open(f, encoding='cp949', errors='replace').read()
        except OSError:
            continue
        if 'exec dbo' not in raw.lower():
            continue
        stack = []          # [(active, kind, expr)]
        for n, ln in enumerate(raw.split('\n'), 1):
            cl = COMMENT_RE.sub('', ln)
            m = COND_RE.match(cl)
            if m:
                kind, expr = m.group(1), m.group(2).strip()
                if kind == 'endif':
                    if stack:
                        stack.pop()
                elif kind in ('else', 'elif'):
                    # ⚠️ R28 修正：`#else` / `#elif` 的正確語意是
                    #   「本層為活」iff 父層為活 AND 同一鏈中**前面所有分支皆不成立**
                    # 原實作寫 `not act`，但 act 已乘入父層狀態，
                    # 父層關閉時 `not act` 會變成 True ⇒ 整段被誤判為活。
                    # 正確做法：把「本層自己的條件」記在 stack 的 k/e 上，
                    # 用 self_ok 判斷，再與父層 AND。
                    if stack:
                        _act, k, e = stack.pop()
                        parent = all(a for a, _, _ in stack)
                        self_ok = eval_cond(k, e, defined) if k in ('ifdef', 'ifndef', 'if') else True
                        if kind == 'else':
                            new_ok = parent and not self_ok
                            stack.append((new_ok, k, e))
                        else:
                            cond = eval_cond('if', expr, defined)
                            new_ok = parent and (not self_ok) and cond
                            stack.append((new_ok, 'if', expr))
                else:
                    parent = all(a for a, _, _ in stack)
                    stack.append((parent and eval_cond(kind, expr, defined), kind, expr))
                continue

            found = EXEC_RE.findall(cl)
            for m in EXEC_BARE_RE.finditer(cl):
                name = m.group(1)
                if name.lower() in ('dbo', 'sms', 'transaction', 'procedure'):
                    continue
                found.append(name)

            if not found:
                continue

            alive = all(a for a, _, _ in stack)
            for sp in found:
                if alive:
                    live_points += 1
                    live_names.add(sp)
                    live_by_prefix[sp.split('_')[0] + '_'] += 1
                    live_names_by_prefix[sp.split('_')[0] + '_'].add(sp)
                else:
                    dead_points += 1
                    dead_names.add(sp)
                    dead_detail.append((sp, os.path.relpath(f, ROOT), n))

    result = {
        'profile_macros': len(defined),
        'live_points': live_points,
        'dead_points': dead_points,
        'live_distinct_names': len(live_names),
        'dead_distinct_names': len(dead_names),
        'live_P_points': live_by_prefix.get('P_', 0),
        'live_P_names': len(live_names_by_prefix.get('P_', set())),
    }

    if want_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return

    print('=' * 64)
    print('口徑 A 重跑：exec dbo + TWHK #ifdef 過濾（輪次 28）')
    print('=' * 64)
    print('TWHK 生效巨集 : %d' % result['profile_macros'])
    print()
    print('%-28s %8s %8s' % ('', '實測', '文件 §3.9.1'))
    print('%-28s %8d %8s' % ('活呼叫點', live_points, '715'))
    print('%-28s %8d %8s' % ('活相異 SP 名', len(live_names), '489'))
    print('%-28s %8d %8s' % ('其中 P_ 呼叫點', result['live_P_points'], '346'))
    print('%-28s %8d %8s' % ('其中 P_ 相異名', result['live_P_names'], '249'))
    print()
    print('被判死（#ifdef 關掉）: %d 呼叫點 / %d 名' % (dead_points, len(dead_names)))
    print()

    verdict = []
    if live_points == 715:
        verdict.append('活呼叫點 715 ✅ 完全吻合')
    else:
        verdict.append('活呼叫點 %d vs 715（差 %+d）' % (live_points, live_points - 715))
    if len(live_names) == 489:
        verdict.append('活 SP 名 489 ✅ 完全吻合')
    else:
        verdict.append('活 SP 名 %d vs 489（差 %+d）' % (len(live_names), len(live_names) - 489))
    print('--- 判定 ---')
    for v in verdict:
        print('  ' + v)

    if want_detail and dead_detail:
        print()
        print('--- 被判死的呼叫點 ---')
        for sp, f, n in dead_detail[:80]:
            print('  %-40s %s:%d' % (sp, f, n))
        if len(dead_detail) > 80:
            print('  … 另有 %d 筆' % (len(dead_detail) - 80))


if __name__ == '__main__':
    main()

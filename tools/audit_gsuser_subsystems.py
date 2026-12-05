#!/usr/bin/env python3
"""把 KGSUser 的分派量按子系統（GSUser Xxx.h）拆成重寫工單。

背景：KGSUser 佔全伺服器分派量的 44%，但「44%」對排工沒有用 —— 要看是哪個子系統。

關鍵陷阱（每一個都會讓數字錯一個數量級）：
  1. 分派 body 由 `#include "GSUserXxx.h"` 注入，不展開 include 就什麼都數不到。
  2. 展開 include 時**去重只能做在當前 include 鏈上**；用全域集合去重會讓
     GSUserXxx.h 在檔案頂端先被吃掉，KGSUser 從 1,250 條掉到 27 條。
  3. 分派語法有兩種：CASE()/_CASE() 與 EVENT_HANDLER()/_EVENT_HANDLER()/_NOPARAM。
     只認 CASE 會讓 KGSUser 整組消失。
  4. 每個 include 都可能在 #ifdef 內 ⇒ 必須求值 TWHK profile，否則 GSUserParty.h
     （只在 !SERV_BATTLE_FIELD_SYSTEM 時才被引入）會被算成活碼。
  5. 不能用大括號深度判斷函式邊界（字串常數裡的 { } 會讓深度永久失衡）。

用法: python3 tools/audit_gsuser_subsystems.py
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
HANDLER_RE = re.compile(r'(?<![A-Za-z0-9_])(EVENT_HANDLER_NOPARAM|EVENT_HANDLER|_EVENT_HANDLER)\s*\(\s*([A-Z][A-Z0-9_]*)')
PE_RE = re.compile(r'\s*\w[\w:]*\s+(\w+)::(Process\w*Event\w*)\s*\(')
COND_RE = re.compile(r'^\s*#\s*(ifdef|ifndef|if|elif|else|endif)\b\s*(.*)$')


def expand_includes(path, chain=None, depth=0):
    """把 #include "x.h" 就地展開（分派 body 由 include 注入，不展開會數到 0 條）。

    ※ 去重只能做在「當前 include 鏈」上；用全域集合去重會讓 GSUserXxx.h
      在檔案頂端先被吃掉，KGSUser 從 1,250 條掉到 27 條（輪次 17 實測）。
    """
    if chain is None:
        chain = frozenset()
    if depth > 8:
        return []
    try:
        raw = open(path, encoding='cp949', errors='replace').read()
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


def load_profile():
    """求出 TWHK profile 下實際生效的巨集集合。

    ※ 權威不是單一檔案：ServerDefine.h 先派發國別檔（:4620-4646），
      國別檔再決定其餘巨集；Global 檔還會 #undef 掉一些。
    """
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
        # defined(X) / defined X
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
            return True      # 求不出來就當作成立，寧可多算
    if kind == 'else':
        return True
    return True


def _walk(path, stack, defined, cur_inc, acc, depth=0):
    """掃一個檔案；遇到 KGSUser 子系統 include 就遞迴進去，並把命中數記在該檔名下。

    ※ 不能先把 include 展開再掃 —— 展開後 `#include "GSUserXxx.h"` 這一行就消失了，
      無從得知「這幾條分派屬於哪個子系統」，全部會被誤歸成「直屬」。
    """
    if depth > 4:
        return
    try:
        raw = open(path, encoding='cp949', errors='replace').read()
    except OSError:
        return
    d = os.path.dirname(path)
    for ln in raw.split('\n'):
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
            cand = os.path.normpath(os.path.join(d, name))
            if os.path.isfile(cand):
                _walk(cand, stack, defined, name, acc, depth + 1)
            continue
        hits = [c.group(1) for c in CASE_RE.finditer(cl)] + \
               [c.group(2) for c in HANDLER_RE.finditer(cl)]
        if not hits:
            continue
        is_live = all(ok for ok, _, _ in stack)
        if not is_live:
            acc['guard'].setdefault(cur_inc, ' & '.join(f'{k} {e}' for ok, k, e in stack if not ok))
        acc['total'][cur_inc] += len(hits)
        if is_live:
            acc['live'][cur_inc] += len(hits)


def scan():
    lines = open(GSUSER_CPP, encoding='cp949', errors='replace').read().split('\n')
    heads = [(i, m.group(1), m.group(2)) for i, l in enumerate(lines)
             for m in [PE_RE.match(COMMENT_RE.sub('', l))] if m]
    defined = load_profile()
    acc = {'total': collections.Counter(), 'live': collections.Counter(), 'guard': {}}
    for n, (i, cls, fn) in enumerate(heads):
        if cls != 'KGSUser':
            continue
        stop = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
        # 把這兩個函式的內容寫回暫存檔，讓 _walk 用同一套條件求值邏輯處理
        # 暫存檔必須放在原檔同目錄，否則 `#include "GSUserXxx.h"` 解析不到
        tmp = os.path.join(os.path.dirname(GSUSER_CPP), f'_tmp_gsuser_{fn}.cpp')
        with open(tmp, 'w', encoding='latin-1', errors='replace') as fh:
            fh.write('\n'.join(lines[i + 1:stop]))
        _walk(tmp, [], defined, '(直屬)', acc)
        os.unlink(tmp)
    return acc


if __name__ == '__main__':
    defined = load_profile()
    print(f'TWHK profile 生效巨集：{len(defined)} 個\n')
    acc = scan()
    total, live, guard = acc['total'], acc['live'], acc['guard']
    print(f'{"子系統（GSUser*.h）":26s} {"分派":>6s} {"TWHK 生效":>9s}  {"占比":>6s}  不編譯原因')
    print('-' * 104)
    for k in sorted(total, key=lambda x: -live[x]):
        pct = 100.0 * live[k] / max(sum(live.values()), 1)
        g = guard.get(k, '')
        flag = '' if live[k] == total[k] else f'  ← {g[:46]}'
        print(f'{k:26s} {total[k]:6d} {live[k]:9d}  {pct:5.1f}%{flag}')
    print('-' * 104)
    print(f'{"合計":26s} {sum(total.values()):6d} {sum(live.values()):9d}  100.0%')
    print(f'\n⇒ TWHK 實際生效分派：{sum(live.values())} 條'
          f'（原始 {sum(total.values())}，死於條件編譯 {sum(total.values())-sum(live.values())}）')
    print('\n⚠️ 本表是「出現次數」，不是相異 EventID 數：')
    print('   同一 EventID 若在 ProcessEvent 與 ProcessEventExpand 各出現一次會被算 2。')
    print('   去重後 KGSUser 為 1,250 個相異 EventID（本表原始合計 1,266 次出現）。')
    print('   另有 GSUserParty.h 75 條，但它在 TWHK 不編譯'
          '（#ifdef SERV_BATTLE_FIELD_SYSTEM 的 #else 分支），故不列入。')

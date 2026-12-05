#!/usr/bin/env python3
"""把 `KGSSimLayer::Tick()` 的每個呼叫點逐項對到 TWHK 編譯結果。

`07_server.md` §1.2 那張「16 個呼叫點 / 12 個生效」的表是手工判讀的。
本工具把它自動化，避免「手工算錯」與「改了 profile 但表沒更新」。

關鍵陷阱（每一個都曾讓人算錯）：
  1. **`#ifdef` 反向邏輯**：`#ifdef SERV_CHANNEL_PARTY` 的 `#else` 才是活的
     ⇒ `SiKPartyManager()->Tick()` 在 GameServer **不執行**（隊伍已搬到 CenterServer）。
     只讀縮排必定弄反。
  2. **`#if defined(A) ... #elif defined(B) ... #else` 三段**：TWHK 走第一段。
  3. **`if( ... elapsed() > 120.0 )` 是定時動作，不是 Tick** ⇒ 要分開算。
  4. **執行期旗標**（`IsConnectionMornitoringEnable()`）不是編譯期條件，
     工具只能標註「還有一個執行期開關」，不能判死活。
  5. 縮排用 tab 與空格混雜，`#` 前可能有空白。

用法:
  python3 tools/audit_simlayer_ticks.py        # 一覽表 + 對帳
  python3 tools/audit_simlayer_ticks.py --md   # 輸出 markdown 表格
"""
import os
import re
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(BASE)

TARGET = 'KncWX2Server/GameServer/GSSimLayer.cpp'
FUNC_RE = re.compile(r'void\s+KGSSimLayer::Tick\s*\(\s*\)')
COND_RE = re.compile(r'^\s*#\s*(ifdef|ifndef|if|elif|else|endif)\b\s*(.*)$')
# 呼叫點：Xxx()->Tick() 或 Xxx()->Tick_Yyy()
CALL_RE = re.compile(r'\b(Si\w+|KSimLayer)\s*\(\s*\)\s*->\s*(Tick\w*)\s*\(\s*\)')
TIMER_RE = re.compile(r'elapsed\s*\(\s*\)\s*>\s*([\d.]+)')

PROFILE_FILES = ['KncWX2Server/Common/ServerDefine.h',
                 'KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_Global.h',
                 'KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_TWHK.h']


def load_profile():
    defined = set()
    for f in PROFILE_FILES:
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
        return expr.split()[0] in defined if expr else False
    if kind == 'ifndef':
        return expr.split()[0] not in defined if expr else False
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


def strip_line_comments(text):
    return '\n'.join(l.split('//')[0] for l in text.split('\n'))


def scan():
    raw = open(TARGET, encoding='cp949', errors='replace').read()
    lines = strip_line_comments(raw).split('\n')
    start = next(i for i, l in enumerate(lines) if FUNC_RE.search(l))
    # 找函式結束（大括號配對；此函式內無字串含大括號，安全）
    depth = 0
    end = start
    for i in range(start, len(lines)):
        depth += lines[i].count('{') - lines[i].count('}')
        if depth == 0 and i > start:
            end = i
            break
    defined = load_profile()
    stack = []
    rows = []
    for i in range(start, end + 1):
        l = lines[i]
        m = COND_RE.match(l)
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
                    # #elif 只在前面「不成立」時才被考慮
                    stack.append(((not ok) and eval_cond('if', expr, defined), 'if', expr))
            else:
                stack.append((eval_cond(kind, expr, defined), kind, expr))
            continue
        cm = CALL_RE.search(l)
        tm = TIMER_RE.search(l)
        if not cm and not tm:
            continue
        live = all(ok for ok, _, _ in stack)
        guards = [f'{k} {e}'.strip() for ok, k, e in stack if e]
        rows.append({
            'line': i + 1,
            'call': f'{cm.group(1)}()->{cm.group(2)}()' if cm else '（定時動作）',
            'kind': 'tick' if cm else 'timer',
            'timer': tm.group(1) if tm else None,
            'live': live,
            'guards': guards,
            'runtime_flag': 'IsConnectionMornitoringEnable' in l or
                            ('runtime_flag' in l),
            'text': l.strip(),
        })
    return rows, defined


def main():
    rows, defined = scan()
    ticks = [r for r in rows if r['kind'] == 'tick']
    timers = [r for r in rows if r['kind'] == 'timer']
    live_ticks = [r for r in ticks if r['live']]
    live_timers = [r for r in timers if r['live']]

    md = '--md' in sys.argv

    if not md:
        print(f'TWHK profile 生效巨集 : {len(defined)}')
        print(f'`KGSSimLayer::Tick()` 區間呼叫點 : {len(rows)}'
              f'（Tick {len(ticks)} + 定時 {len(timers)}）')
        print(f'TWHK 生效 : {len(live_ticks) + len(live_timers)}'
              f'（Tick {len(live_ticks)} + 定時 {len(live_timers)}）')
        print(f'TWHK 不編譯 : {len(rows) - len(live_ticks) - len(live_timers)}\n')

    print('| # | 行 | 呼叫 | TWHK | 條件 | 週期 |')
    print('|---|---|---|---|---|---|')
    for n, r in enumerate(rows, 1):
        st = '✅' if r['live'] else '❌'
        cond = ' & '.join(r['guards']) if r['guards'] else '—'
        if len(cond) > 62:
            cond = cond[:59] + '…'
        period = f"每 tick" if r['kind'] == 'tick' else f"{r['timer']} 秒"
        if r['runtime_flag']:
            period += '（另有執行期旗標）'
        print(f"| {n} | {r['line']} | `{r['call']}` | {st} | `{cond}` | {period} |")

    if not md:
        dead = [r for r in rows if not r['live']]
        print(f'\n⇒ 不編譯的 {len(dead)} 項（重寫時不應實作）：')
        for r in dead:
            print(f"    :{r['line']:<6d} {r['call']:44s} {' & '.join(r['guards'])}")


if __name__ == '__main__':
    main()

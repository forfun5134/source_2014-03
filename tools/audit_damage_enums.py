#!/usr/bin/env python3
"""量測 `X2DamageManager.h` 三個主要 enum 的「宣告值數」與「TWHK 生效值數」。

為什麼需要分開量：`HIT_TYPE` 的部分值包在 `#ifdef` 裡（`GROUND_HIT`、
`AREA_HIT`、`ARA_CHARACTER_BASE`），所以「enum 有幾個識別字」≠「TWHK 會編譯幾個」。

⚠️ 陷阱：
  1. `HIT_TYPE_COUNT` 是**哨兵**，不是值 ⇒ 要扣掉（55 而非 56）。
  2. `REACT_TYPE` 與 `REACTER_TYPE` 是**不同的 enum**，名稱相似容易混。
  3. `EXTRA_DAMAGE_TYPE` 的很多值外面包著 `#ifdef`，但那些巨集**多數在全 repo 未定義**
     ⇒ 值仍留在 enum 裡（因為 `#ifdef` 被寫成 `//#ifdef`，即註解掉的）。
     這種情況要算「生效」，不能算「被關掉」。
  4. 不能只數到第一個 `};` —— enum 內有巢狀註解的 `{ }` 不會影響，但註解掉的
     `//#ifdef` 會讓行數判斷失誤。

用法:
  python3 tools/audit_damage_enums.py
"""
import os
import re

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(BASE)

HDR = 'X2Lib/X2DamageManager.h'
TARGETS = [('HIT_TYPE', 'HIT_TYPE_COUNT'), ('REACT_TYPE', None),
           ('EXTRA_DAMAGE_TYPE', None)]
COND_RE = re.compile(r'^\s*#\s*(ifdef|ifndef|if|elif|else|endif)\b\s*(.*)$')
ENUM_START_RE = re.compile(r'^\s*enum\s+([A-Z_][A-Z0-9_]*)\s*$')
VALUE_RE = re.compile(r'^\s*([A-Z][A-Z0-9_]*)\s*(?:=\s*([^,]+?))?\s*,?\s*$')

PROFILE_FILES = ['KncWX2Server/Common/ServerDefine.h',
                 'KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_Global.h',
                 'KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_TWHK.h']


def load_profile():
    d = set()
    for f in PROFILE_FILES:
        try:
            raw = open(f, encoding='cp949', errors='replace').read()
        except OSError:
            continue
        for ln in raw.split('\n'):
            m = re.match(r'\s*#\s*(define|undef)\s+([A-Z_][A-Z0-9_]*)', ln)
            if m:
                (d.add if m.group(1) == 'define' else d.discard)(m.group(2))
    return d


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


def strip_comments_keep_lines(text):
    """去 `//` 與 `/* */`，但**保留行號**（`//#ifdef` 必須變成空行，不算條件）。"""
    masked = [False] * (text.count('\n') + 2)
    for m in re.finditer(r'/\*.*?\*/', text, re.S):
        a = text.count('\n', 0, m.start())
        b = text.count('\n', 0, m.end())
        for i in range(a, b + 1):
            masked[i] = True
    out = re.sub(r'/\*.*?\*/', lambda m: '\n' * m.group(0).count('\n'), text, flags=re.S)
    lines = []
    for i, l in enumerate(out.split('\n')):
        lines.append('' if masked[i] else l.split('//')[0])
    return lines


def main():
    raw = open(HDR, encoding='cp949', errors='replace').read()
    lines = strip_comments_keep_lines(raw)
    defined = load_profile()
    print(f'檔案: {HDR}')
    print(f'TWHK profile 生效巨集: {len(defined)}\n')
    print(f'{"enum":22s} {"宣告值":>7s} {"哨兵":>5s} {"實際值":>7s} '
          f'{"TWHK生效":>9s} {"被關掉":>7s}')
    print('-' * 70)

    for name, sentinel in TARGETS:
        start = None
        for i, l in enumerate(lines):
            m = ENUM_START_RE.match(l)
            if m and m.group(1) == name:
                start = i
                break
        if start is None:
            print(f'{name:22s} 找不到')
            continue
        stack = []
        values, dead, seen_sentinel = [], [], False
        depth = 0
        for i in range(start, len(lines)):
            l = lines[i]
            cm = COND_RE.match(l)
            if cm:
                kind, expr = cm.group(1), cm.group(2).strip()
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
                        stack.append(((not ok) and eval_cond('if', expr, defined), 'if', expr))
                else:
                    stack.append((eval_cond(kind, expr, defined), kind, expr))
                continue
            opened = '{' in l
            depth += l.count('{') - l.count('}')
            vm = VALUE_RE.match(l)
            if vm and not opened:
                val = vm.group(1)
                if sentinel and val == sentinel:
                    seen_sentinel = True
                    live = all(ok for ok, _, _ in stack)
                    (values if live else dead).append(val)
                else:
                    live = all(ok for ok, _, _ in stack)
                    (values if live else dead).append(val)
            if depth == 0 and i > start and not opened:
                break
        # 分離哨兵；「宣告值」要含被關掉的（那才是 enum 原始碼裡寫了幾個）
        allvals = values + dead
        real_all = [v for v in allvals if v != sentinel]
        real_live = [v for v in values if v != sentinel]
        sent = 1 if (sentinel and sentinel in allvals) else 0
        print(f'{name:22s} {len(allvals):7d} {sent:5d} {len(real_all):7d} '
              f'{len(real_live):9d} {len(dead):7d}')
        if dead:
            print(f'{"":22s} 被關掉 ({len(dead)}): {dead}')

    print('\n⇒ 「實際值」= 宣告值 − 哨兵。「被關掉」的值不計入 TWHK 生效。')


if __name__ == '__main__':
    main()

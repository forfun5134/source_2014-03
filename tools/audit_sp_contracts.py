#!/usr/bin/env python3
"""為「沒有定義檔」的 SP（`P_*` / `mup_*` / `EBP_*` / `lup_*`）從呼叫端反推契約。

背景（`08_database.md` §3.9）：TWHK 活路徑上 436 個 SP 名「有呼叫、無定義」，
其中 `P_` 系列 249 個名字是最大宗，`DataBase/Database2/` 裡一支定義檔都沒有。

**為什麼還能做事**：`Common/SubThread.h:86` 的 `DO_QUERY` 是

    boost::str( boost::wformat( query L" " argtype ) arg )

也就是「SQL 字串 + 格式字串 + 參數」在**編譯期**就完全決定了送出去的 SQL 文字。
所以即使沒有 SP 本體，也能從呼叫端反推出**每個 SP 被用什麼 arity 呼叫**。

反推得出的是「契約」（誰用幾個參數、什麼型別），**不是 SP 的實作**。
實作需要資料庫備份或執行中的 SQL Server，原始碼無法回答 —— 這一點必須在文件裡寫明。

⚠️ 陷阱：
  1. `DO_QUERY(q, "%d", % x)` 的格式字串會與 query 用空格串接；
     格式字串可能是 `L"%d"` 或 `L"%d, %d, %s"`，要按 `%` 的數量算 arity。
  2. `%%` 是跳脫的百分號，不算一個參數。
  3. `DO_QUERY_NO_ARG` 沒有參數 ⇒ arity 0。
  4. `DO_QUERY_NO_PROFILE` 與 `DO_QUERY` 的 arity 算法相同。
  5. **格式字串與參數個數不一致時 boost::wformat 會拋 `format_error`**，
     呼叫端 catch 後只 log 並 goto end_proc ⇒ 該查詢靜默失敗。
     靜態上可以抓出「格式佔位符數 ≠ 實際傳入參數數」的疑點。
  6. 同一個 SP 名可能被不同 arity 呼叫（不同呼叫端），這通常是 bug。

用法:
  python3 tools/audit_sp_contracts.py             # 摘要 + 各家族統計
  python3 tools/audit_sp_contracts.py --detail P_ # 印某家族的完整契約表
  python3 tools/audit_sp_contracts.py --conflict  # 只印 arity 衝突的 SP
"""
import collections
import os
import re
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(BASE)

DB_DIRS = ['DataBase/Database2/Database1/Schema Objects/Stored Procedures',
           'DataBase/Database2/Database2/Schema Objects/Stored Procedures']

# DO_QUERY( query, argtype, arg )  —— 三個引數，用配對括號抓
DQ_RE = re.compile(r'(?<![A-Za-z0-9_])(DO_QUERY|DO_QUERY_NO_PROFILE)\s*\(')
DQNA_RE = re.compile(r'(?<![A-Za-z0-9_])(DO_QUERY_NO_ARG)\s*\(')
SPNAME_RE = re.compile(r'exec\s+dbo\.([A-Za-z_]\w*)', re.I)


COND_RE = re.compile(r'^\s*#\s*(ifdef|ifndef|if|elif|else|endif)\b\s*(.*)$')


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


def strip_comments(text):
    """去註解但保留行號。

    ⚠️ 只做 `//` 與 `/* */` 替換**不夠**：塊註解若跨多行且內容本身以 `*` 開頭，
    替換成空行後再看不出那是註解。實測因此漏報 3 個死呼叫
    （`ChannelAccountDBThread.cpp` 的 `mup_auth_gash_user` 等，
    它們在一個 `/*` 開頭、數十行長的註解區塊內）。
    ⇒ 這裡額外回報「這一行是否在塊註解內」。
    """
    masked = [''] * len(text)
    # 標記塊註解覆蓋的行
    for m in re.finditer(r'/\*.*?\*/', text, re.S):
        a = text.count('\n', 0, m.start())
        b = text.count('\n', 0, m.end())
        for i in range(a, b + 1):
            masked[i] = 'COMMENT'
    out = re.sub(r'/\*.*?\*/', lambda m: '\n' * m.group(0).count('\n'), text, flags=re.S)
    lines = []
    for i, l in enumerate(out.split('\n')):
        if masked[i] == 'COMMENT':
            lines.append('')
        else:
            lines.append(l.split('//')[0])
    return '\n'.join(lines)


def grab(text, start):
    """從開括號之後抓到配對的 `)`，回傳引數字串。"""
    depth, i = 1, start
    while i < len(text) and depth:
        ch = text[i]
        if ch in '([{':
            depth += 1
        elif ch in ')]}':
            depth -= 1
            if depth == 0:
                return text[start:i]
        elif ch == '"':
            i += 1
            while i < len(text) and text[i] != '"':
                i += 2 if text[i] == '\\' else 1
            if i >= len(text):
                return None
        i += 1
    return None


def split_top(s):
    """按頂層逗號切引數，**但字串字面值內的逗號不算**。

    ⚠️ 這裡曾出錯：`DO_QUERY( q, L"%d, %d, %d", % a % b % c )` 的格式字串
    本身含逗號，若不追蹤引號就會在字串內部切斷，arity 被算成 1。
    實測後果：574 個呼叫點全被誤算成 arity 1，看起來像是「所有 SP 都只收一個參數」。
    """
    out, depth, cur = [], 0, []
    in_str = False
    i = 0
    while i < len(s):
        ch = s[i]
        if in_str:
            cur.append(ch)
            if ch == '\\' and i + 1 < len(s):
                cur.append(s[i + 1])
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            cur.append(ch)
        elif ch in '([{':
            depth += 1
            cur.append(ch)
        elif ch in ')]}':
            depth -= 1
            cur.append(ch)
        elif ch == ',' and depth == 0:
            out.append(''.join(cur).strip())
            cur = []
        else:
            cur.append(ch)
        i += 1
    if cur:
        out.append(''.join(cur).strip())
    return out


def arity(typedef):
    """從格式字串算參數數（`%%` 不算）。"""
    if not typedef:
        return 0
    t = typedef.replace('%%', '')
    return len(re.findall(r'%[-+ #0]*\d*(?:\.\d+)?[hlL]*[diouxXeEfgGscp]', t))


def load_defined():
    names = set()
    for d in DB_DIRS:
        if not os.path.isdir(d):
            continue
        for fn in os.listdir(d):
            if fn.lower().endswith('.proc.sql') and fn.startswith('dbo.'):
                names.add(fn[4:-9])
    return names


def scan_files():
    for dp, dns, fns in os.walk('KncWX2Server'):
        dns[:] = [d for d in dns if d != '.git']
        for fn in fns:
            if fn.lower().endswith(('.cpp', '.h')):
                yield os.path.join(dp, fn)


# 第三種寫法：名稱存進變數，參數用 += 追加
#   std::wstring wstrQuerySP = L"exec dbo.P_Xxx ";
#   ...
#   wstrQuerySP += boost::str( boost::wformat( L"%d, %d" ) % a % b );
ASSIGN_RE = re.compile(r'std::wstring\s+(\w+)\s*=\s*L"exec\s+dbo\.([A-Za-z_]\w*)', re.I)
APPEND_RE = re.compile(r'(\w+)\s*\+=\s*boost::str\s*\(\s*boost::wformat\s*\(\s*L"')


def scan_manual(text, rel):
    """解析「名稱存變數 + += 追加參數」的寫法：**一個變數算一次查詢**。

    ⚠️ 這種寫法有兩個特性，直接 grep 或逐個 += 計數都會錯：
      1. 同一個變數名在不同 `#ifdef` 分支被賦予**不同 SP 名**
         （`wstrQuerySP` 在 SERV_NEW_ITEM_SYSTEM_2013_05 開/關時指向不同 SP）。
      2. 參數是在**迴圈裡**逐個 `+=` 追加的（`P_GItem_Total_Trade` 有 36 處 +=），
         若每個 += 都算一次呼叫，會把一次查詢算成 36 次。
    ⇒ 以「變數」為單位輸出，arity 取「該變數所有 += 的合計」。
    """
    out = []
    assigns = {}
    for m in ASSIGN_RE.finditer(text):
        assigns.setdefault(m.group(1), []).append((m.group(2),
                                                   text.count('\n', 0, m.start()) + 1,
                                                   m.start()))
    for var, lst in assigns.items():
        # 該變數的所有 += 位置
        appends = []
        for am in re.finditer(re.escape(var) + r'\s*\+=\s*boost::str\s*\(\s*boost::wformat\s*\(',
                              text):
            fmt = re.match(r'\s*L"([^"]*)"', text[am.end():])
            appends.append((arity(fmt.group(1)) if fmt else 0,
                            text.count('\n', 0, am.start()) + 1))
        total = sum(a for a, _ in appends)
        for sp, line, _pos in lst:
            out.append((sp, total, rel, line))
    return out


def live_mask(text, defined):
    """逐行求值 TWHK 條件，回傳「這一行是否編譯」的布林陣列。

    ⚠️ 沒有這一步會產生假 bug：`P_LEvent_GlobalMission_SEL` 在
    `#ifdef SERV_COUNTRY_CN` 分支用 1 個參數、`#else` 用 0 個。
    TWHK 走 `#else`，若不求值就會誤報「同 SP 兩種 arity」。
    """
    live = []
    stack = []
    for ln in text.split('\n'):
        m = COND_RE.match(ln)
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
            live.append(False)
            continue
        live.append(all(ok for ok, _, _ in stack))
    return live


def scan():
    """回傳 calls: [(sp, arity, file, line)]，只收 TWHK 會編譯的呼叫。"""
    defined = load_profile()
    calls = []
    for path in scan_files():
        try:
            raw = open(path, encoding='cp949', errors='replace').read()
        except OSError:
            continue
        text = strip_comments(raw)
        rel = os.path.relpath(path, BASE)
        live = live_mask(text, defined)
        mark_dynamic(text)

        def is_live(pos):
            n = text.count('\n', 0, pos)
            return live[n] if n < len(live) else True

        for m in DQ_RE.finditer(text):
            if not is_live(m.start()):
                continue
            body = grab(text, m.end())
            if body is None:
                continue
            args = split_top(body)
            if len(args) < 2:
                continue
            sm = SPNAME_RE.search(args[0])
            if not sm:
                continue
            line = text.count('\n', 0, m.start()) + 1
            calls.append((sm.group(1), arity(args[1]), rel, line))
        for c in scan_manual(text, rel):
            if is_live(text.find(c[0])):
                calls.append(c)
        for m in DQNA_RE.finditer(text):
            if not is_live(m.start()):
                continue
            body = grab(text, m.end())
            if body is None:
                continue
            args = split_top(body)
            if not args:
                continue
            sm = SPNAME_RE.search(args[0])
            if not sm:
                continue
            line = text.count('\n', 0, m.start()) + 1
            calls.append((sm.group(1), 0, rel, line))
    return calls


DYNAMIC = set()


def mark_dynamic(text):
    """記錄「同一變數 += 超過一次」的 SP —— 它們的參數數量由迴圈決定。"""
    ap = APPEND_RE.findall(text)
    if len(ap) <= 1:
        return
    for var, sp in ASSIGN_RE.findall(text):
        if ap.count(var) > 1:
            DYNAMIC.add(sp)


def family(name):
    for pre in ('P_', 'gup_', 'mup_', 'lup_', 'up_', 'EBP_', 'ADBILL'):
        if name.startswith(pre):
            return pre
    return 'other'


def main():
    argv = sys.argv[1:]
    defined = load_defined()
    calls = scan()
    by_sp = collections.defaultdict(list)
    for sp, a, f, ln in calls:
        by_sp[sp].append((a, f, ln))

    print(f'SP 定義檔（.proc.sql）        : {len(defined)}')
    print(f'DO_QUERY 解析出的呼叫          : {len(calls)}')
    print(f'相異 SP 名                     : {len(by_sp)}')
    missing = {k: v for k, v in by_sp.items() if k not in defined}
    print(f'呼叫但無定義檔                 : {len(missing)}'
          f'（{sum(len(v) for v in missing.values())} 個呼叫點）\n')

    fam = collections.defaultdict(lambda: [0, 0, 0])   # 名, 呼叫點, 無定義名
    for sp, v in by_sp.items():
        f = family(sp)
        fam[f][0] += 1
        fam[f][1] += len(v)
        if sp not in defined:
            fam[f][2] += 1
    print(f'{"家族":8s} {"SP名":>6s} {"呼叫點":>7s} {"無定義":>7s}')
    print('-' * 34)
    for f, v in sorted(fam.items(), key=lambda x: -x[1][0]):
        print(f'{f:8s} {v[0]:6d} {v[1]:7d} {v[2]:7d}')

    conflicts = {sp: sorted({a for a, _, _ in v}) for sp, v in by_sp.items()
                 if len({a for a, _, _ in v}) > 1 and sp not in DYNAMIC}
    print(f'\n同一 SP 被不同 arity 呼叫（真衝突）: {len(conflicts)}')
    print(f'參數數量由迴圈決定（動態 arity）  : {len(DYNAMIC)}')
    for sp in sorted(DYNAMIC):
        print(f'    {sp:44s} ← 名稱存變數，參數用 += 逐個追加')
    for sp, ar in sorted(conflicts.items())[:20]:
        print(f'    {sp:44s} {ar}')

    if '--conflict' in argv:
        return
    want = None
    if '--detail' in argv:
        want = argv[argv.index('--detail') + 1]
    if not want:
        print('\n（用 --detail P_ 印出完整契約表）')
        return

    rows = sorted((sp, v) for sp, v in missing.items() if family(sp) == want)
    print(f'\n=== {want} 家族：{len(rows)} 個 SP 名、'
          f'{sum(len(v) for _, v in rows)} 個呼叫點 ===\n')
    print(f'{"SP 名":44s} {"arity":>5s}  {"呼叫點":>5s}  位置')
    print('-' * 100)
    for sp, v in rows:
        ars = sorted({a for a, _, _ in v})
        ar = ars[0] if len(ars) == 1 else f'{ars}'
        f0, l0 = v[0][1], v[0][2]
        print(f'{sp:44s} {str(ar):>5s} {len(v):5d}     {f0}:{l0}')


if __name__ == '__main__':
    main()

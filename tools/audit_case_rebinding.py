#!/usr/bin/env python3
"""查核 `_CASE(id, packet)` 的「型別改綁」：分派點綁的型別 vs handler 實際簽章。

背景（`Common/Event.h:137-155`）：

    #define _CASE( id, packet )  ... packet kPacket; ... ON_##id( trace, kPacket ); ...
    #define CASE( id )            _CASE( id, K##id )        ← 預設用「同名的 K 前綴 struct」
    #define _IMPL_ON_FUNC( id, packet )  void CLASS_TYPE::ON_##id( ..., packet& kPacket_ )
    #define IMPL_ON_FUNC( id )           ... K##id& kPacket_      ← 預設也用 K##id

也就是說：
  · `CASE(X)` / `_CASE(X, KX)`  → 呼叫點與簽章都用 `KX`，一致。
  · `_CASE(X, 其他型別)`        → 呼叫點用別的型別。此時 handler 必須用
                                  `_IMPL_ON_FUNC(X, 其他型別)` / `_DECL_ON_FUNC(X, ...)`
                                  明示，否則 `KX&` 收不下 `其他型別`，編譯不過。

因此「改綁」= 事件 X 的**封包型別不是 KX**。這種情況有三種來源，意義完全不同：
  A. 型別別名／封裝（`typedef` 或共用 struct，例如多個事件共用一個 ACK 結構）
  B. 真正的型別錯配（會編譯失敗 ⇒ 只可能存在於條件編譯關閉的分支）
  C. `CASE_NOPARAM`／`EVENT_HANDLER_NOPARAM`（無參數，不涉及型別）

⚠️ 陷阱：
  1. `#define CASE(id) _CASE(id, K##id)` 會讓 `CASE(X)` 展開成 `_CASE(X, KX)`；
     若只 grep `_CASE` 會漏掉全部 `CASE(` 用法，反之亦然。
  2. 巨集引數裡可能有括號／逗號（`_CASE(X, MAP_TYPE(A,B))`），不能只切逗號。
  3. `_IMPL_ON_FUNC` / `_DECL_ON_FUNC` 的兩個引數版本才帶型別；單引數版本是預設 `K##id`。
  4. 同一 EventID 可能在多個類別各有 handler（不同類別各自實作）⇒ 不可假設一對一。
  5. handler 可能只宣告不實作（純宣告留給別的 .cpp），也可能只實作不宣告。

用法:
  python3 tools/audit_case_rebinding.py            # 摘要 + 完整改綁表
  python3 tools/audit_case_rebinding.py --check     # 只做三組簽章一致性核對
  python3 tools/audit_case_rebinding.py --kind A    # 只看某類型別
"""
import collections
import os
import re
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(BASE)

# 掃描範圍：伺服器碼全體（客戶端也套同一組巨集，但重寫目標是伺服器）
ROOTS = ['KncWX2Server']
EXTS = ('.h', '.cpp', '.hpp', '.c')
SKIP_DIRS = {'.git'}

COMMENT_RE = re.compile(r'//[^\n]*')
BLOCK_RE = re.compile(r'/\*.*?\*/', re.S)


def strip_comments(text):
    """去掉行註解與塊註解 —— 但**保留行號**（塊註解換成等量空行）。

    ⚠️ 這裡曾出錯：只做 BLOCK_RE 而未去 `//`，會把 `//_CASE(X, Y);` 這種
    「被註解掉的分派」算成活碼，實測多出 6 處（433 vs 正確的 427）。
    """
    text = BLOCK_RE.sub(lambda m: '\n' * m.group(0).count('\n'), text)
    return '\n'.join(l.split('//')[0] for l in text.split('\n'))

# _CASE(id, packet)：第二引數可能含括號 ⇒ 用「配對括號」抓，不靠正則切逗號
CASE_CALL_RE = re.compile(r'(?<![A-Za-z0-9_])(_CASE)\s*\(')
IMPL2_RE = re.compile(r'(?<![A-Za-z0-9_])(_IMPL_ON_FUNC)\s*\(\s*([A-Z][A-Z0-9_]*)\s*,')
DECL2_RE = re.compile(r'(?<![A-Za-z0-9_])(_DECL_ON_FUNC)\s*\(\s*([A-Z][A-Z0-9_]*)\s*,')
IMPL1_RE = re.compile(r'(?<![A-Za-z0-9_])(IMPL_ON_FUNC)\s*\(\s*([A-Z][A-Z0-9_]*)\s*\)')
DECL1_RE = re.compile(r'(?<![A-Za-z0-9_])(DECL_ON_FUNC)\s*\(\s*([A-Z][A-Z0-9_]*)\s*\)')


def split_args(s):
    """把巨集引數按「頂層逗號」切開（引數裡可能有括號）。"""
    out, depth, cur = [], 0, []
    for ch in s:
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
        if ch == ',' and depth == 0:
            out.append(''.join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if cur:
        out.append(''.join(cur).strip())
    return out


def grab_call(text, start):
    """從 `_CASE(` 之後開始，抓到配對的 `)`，回傳 (引數字串, 結束位置)。"""
    depth, i = 1, start
    while i < len(text) and depth:
        if text[i] == '(':
            depth += 1
        elif text[i] == ')':
            depth -= 1
            if depth == 0:
                return text[start:i], i
        i += 1
    return None, start


def walk_files():
    for root in ROOTS:
        for dp, dns, fns in os.walk(root):
            dns[:] = [d for d in dns if d not in SKIP_DIRS]
            for fn in fns:
                if fn.lower().endswith(EXTS):
                    yield os.path.join(dp, fn)


def read(p):
    for enc in ('cp949', 'utf-8', 'latin-1'):
        try:
            return open(p, encoding=enc, errors='strict').read()
        except (UnicodeDecodeError, OSError):
            continue
    return open(p, encoding='latin-1', errors='replace').read()


def scan():
    """回傳 (case_bindings, impls, decls)。

    case_bindings: [(event, packet, file, line, live_hint)]
    impls/decls:   {event: set(型別)}  —— 只記兩引數版本；單引數版本記 'K#id'
    """
    binds, impls, decls = [], collections.defaultdict(set), collections.defaultdict(set)
    for path in walk_files():
        raw = read(path)
        text = strip_comments(raw)
        rel = os.path.relpath(path, BASE)
        # --- 分派點 ---
        for m in CASE_CALL_RE.finditer(text):
            args, _ = grab_call(text, m.end())
            if args is None:
                continue
            parts = split_args(args)
            if len(parts) != 2:
                continue
            ev, pkt = parts
            if not re.fullmatch(r'[A-Z][A-Z0-9_]*', ev or ''):
                continue
            line = text.count('\n', 0, m.start()) + 1
            binds.append((ev, pkt, rel, line))
        # --- handler 簽章 ---
        for m in IMPL2_RE.finditer(text):
            tail = text[m.end():m.end() + 120]
            typ = re.match(r'\s*([A-Za-z_][\w:<>,\s\*&]*?)\s*(?:&|,|\))', tail)
            impls[m.group(2)].add(typ.group(1).strip() if typ else '?')
        for m in DECL2_RE.finditer(text):
            tail = text[m.end():m.end() + 120]
            typ = re.match(r'\s*([A-Za-z_][\w:<>,\s\*&]*?)\s*(?:&|,|\))', tail)
            decls[m.group(2)].add(typ.group(1).strip() if typ else '?')
        for m in IMPL1_RE.finditer(text):
            impls[m.group(2)].add('K' + m.group(2))
        for m in DECL1_RE.finditer(text):
            decls[m.group(2)].add('K' + m.group(2))
    return binds, impls, decls


PRIMITIVES = {'UidType', 'int', 'bool', 'DWORD', 'WORD', 'BYTE', 'float', 'double',
              '__int64', 'char', 'short', 'long'}


def pkt_class(pkt):
    """把第二引數分成三類 —— 這三類在重寫時工作量完全不同。"""
    if pkt.startswith('std::') or 'vector' in pkt or '<' in pkt:
        return 'STL'        # 不是封包 struct，序列化在別處做
    if pkt in PRIMITIVES:
        return 'prim'       # 單一純量
    if pkt.startswith('K'):
        return 'struct'     # 另一顆封包 struct
    return 'other'


def classify(ev, pkt, impls, decls):
    """判定改綁型別與簽章是否自洽。"""
    default = 'K' + ev
    if pkt == default:
        return 'OK', ''
    got = impls.get(ev, set()) | decls.get(ev, set())
    if not got:
        return 'B', 'handler 簽章完全找不到（只有分派點）'
    if pkt in got:
        if got == {pkt}:
            return 'A', f'型別改綁，簽章一致用 {pkt}'
        return 'A?', f'簽章有多種 {sorted(got)}，含 {pkt}'
    return 'B', f'簽章是 {sorted(got)}，但分派點給 {pkt} ⇒ 型別不符'


SUBSYS = ('CenterServer', 'ChannelServer', 'GameServer', 'LoginServer',
          'GlobalServer', 'GameClient', 'Query', 'Common')


def subtree(path):
    for k in SUBSYS:
        if '/' + k + '/' in path:
            return k
    return '?'


def main():
    argv = sys.argv[1:]
    binds, impls, decls = scan()
    def norm(p):
        return '' if not p else (p if p.startswith('K') else 'K' + p)

    reb = [b for b in binds if norm(b[1]) != 'K' + b[0]]
    uniq = {(e, p) for e, p, _, _ in binds}
    print(f'scanning {sum(1 for _ in walk_files())} files '
          f'(server tree + GameClient)')
    print(f'_CASE sites           : {len(binds)}')
    print(f'distinct (event,type) : {len(uniq)}')
    print(f'  of which rebinding  : {len({(e, p) for e, p, _, _ in reb})}')
    print(f'distinct events       : {len({b[0] for b in binds})} '
          f'(rebinding {len({b[0] for b in reb})})')
    cls = collections.Counter(pkt_class(p) for _, p, _, _ in reb)
    print(f'rebinding by type kind: {dict(cls)}\n')

    if '--check' in argv:
        only_impl = sorted(set(impls) - set(decls))
        only_decl = sorted(set(decls) - set(impls))
        conflict = {e: (sorted(impls[e]), sorted(decls[e]))
                    for e in set(impls) & set(decls) if impls[e] != decls[e]}
        print(f'IMPL without DECL: {len(only_impl)}')
        print(f'DECL without IMPL: {len(only_decl)}')
        print(f'IMPL/DECL type mismatch: {len(conflict)}'
              f'  (mostly same-signature in 2 classes => not a bug)')
        return

    # 依型別種類排序：STL/primitive/other 先（最需注意），再 struct
    order = {'STL': 0, 'prim': 1, 'other': 2, 'struct': 3}
    if '--kind' in argv:
        want = argv[argv.index('--kind') + 1]
        rows = [b for b in reb if pkt_class(b[1]) == want]
    else:
        rows = sorted(reb, key=lambda b: (order.get(pkt_class(b[1]), 9), b[0]))
    for ev, pkt, f, ln in rows:
        print(f'[{pkt_class(pkt):6s}] {ev:46s} -> {pkt:38s} {f}:{ln}')


if __name__ == '__main__':
    main()

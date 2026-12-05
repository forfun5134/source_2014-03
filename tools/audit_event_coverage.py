#!/usr/bin/env python3
"""逐一對照 3,384 個 EventID：(struct 宣告) × (handler 宣告/實作) × (_CASE 綁定型別)。

要點：handler 巨集有「有底線 / 無底線 / 空巨集」三套，且 `_CASE` 會把事件
      改綁到非同名型別。只看 DECL_PACKET 會嚴重高估「幽靈包」。

用法: python3 tools/audit_event_coverage.py
"""
import collections
import glob
import importlib.util
import os
import re

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(BASE)

_spec = importlib.util.spec_from_file_location('eid', os.path.join(BASE, 'tools', 'expand_eventid.py'))
_eid = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_eid)

EVENTS = {}
for p in ('EventID_System.h', 'EventID_Client.h', 'EventID_Server.h'):
    for n in _eid.enum_body(os.path.join(_eid.COMMON, p)):
        EVENTS.setdefault(n[0], p)

# handler 巨集：名稱 -> 是否帶 packet 參數
HANDLER_MACROS = {
    'IMPL_ON_FUNC': False, 'IMPL_ON_FUNC_NOPARAM': True,
    'DECL_ON_FUNC': False, 'DECL_ON_FUNC_NOPARAM': True,
    'EVENT_HANDLER': False, 'EVENT_HANDLER_NOPARAM': True,
    '_IMPL_ON_FUNC': False, '_DECL_ON_FUNC': False, '_EVENT_HANDLER': False,
    '_IMPL_ON_FUNC_NOPARAM': True, '_DECL_ON_FUNC_NOPARAM': True,
    'CASE': True, 'CASE_NOPARAM': True, '_CASE': True, '_CASE_NOPARAM': True,
}


def nocomment(src):
    s = re.sub(r'/\*.*?\*/', '', src, flags=re.S)
    return '\n'.join(l.split('//')[0] for l in s.split('\n'))


decl, params_on, params_off, casebind, case_on = set(), set(), set(), {}, set()

for f in glob.glob('**/*.h', recursive=True) + glob.glob('**/*.cpp', recursive=True):
    if '/docs/' in f:
        continue
    try:
        s = nocomment(open(f, encoding='latin-1', errors='replace').read())
    except Exception:
        continue
    for mm in re.finditer(r'\bDECL_PACKET\s*\(\s*([A-Za-z_]\w*)\s*\)', s):
        decl.add('K' + mm.group(1))
    for mm in re.finditer(r'\bDECL_DATA\s*\(\s*([A-Za-z_]\w*)\s*\)', s):
        decl.add(mm.group(1))
    # 巨集名可用「字母或底線」開頭（_CASE / EVENT_HANDLER ...），但  對底線不起作用，
    # 所以左邊界必須自己寫成 (?<![A-Za-z0-9_])
    for mname in HANDLER_MACROS:
        pat = (r'(?<![A-Za-z0-9_])' + re.escape(mname) +
               r'\s*\(\s*([A-Z][A-Z0-9_]*)\s*(?:,\s*([A-Za-z_]\w*)\s*)?\)')
        for mm in re.finditer(pat, s):
            eid, pkt = mm.group(1), mm.group(2)
            if eid not in EVENTS:
                continue
            if pkt and not pkt.startswith('K'):
                pkt = 'K' + pkt
            if mname == '_CASE':
                casebind.setdefault(eid, set()).add(pkt or '')
            elif mname in ('CASE', 'CASE_NOPARAM'):
                case_on.add(eid)
            if pkt:
                params_on.add(eid)
            else:
                params_off.add(eid)


def main():
    has_handler = params_on | params_off | case_on
    both = [n for n in EVENTS if ('K' + n) in decl and n in has_handler]
    struct_only = [n for n in EVENTS if ('K' + n) in decl and n not in has_handler]
    handler_only = [n for n in EVENTS if ('K' + n) not in decl and n in has_handler]
    neither = [n for n in EVENTS if ('K' + n) not in decl and n not in has_handler]

    print(f'EventID 總數                : {len(EVENTS)}')
    print(f'  struct + handler 都有      : {len(both)}')
    print(f'  有 struct、無 handler      : {len(struct_only)}')
    print(f'  有 handler、無同名 struct  : {len(handler_only)}')
    print(f'  兩者皆無                  : {len(neither)}')
    print()
    rebound = [(k, sorted(v)) for k, v in casebind.items() if v and v != {'K' + k}]
    print(f'_CASE 改綁到「非同名」型別的事件: {len(rebound)}')
    for k, v in rebound[:20]:
        print(f'   {k:46s} -> {v}')
    print()
    print('「有 handler 無同名 struct」的前綴分佈（= 真正的跨型別別名）:')
    for k, v in collections.Counter(n.split('_')[0] for n in handler_only).most_common(12):
        print(f'   {k:10s} {v}')
    print()
    print(f'「兩者皆無」清單（前 20）: {sorted(neither)[:20]}')


if __name__ == '__main__':
    main()


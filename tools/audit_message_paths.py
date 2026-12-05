#!/usr/bin/env python3
"""把 3,384 個 EventID 分類成「它到底走哪條路徑」。

四條路徑（先前的稽核只涵蓋第 1 條，導致 475 個被誤判為死訊息）：
  1. 伺服器 handler   : _IMPL_ON_FUNC / IMPL_ON_FUNC / EVENT_HANDLER / _CASE / CASE ...
  2. 伺服器發送端     : SendPacket / SendTo* / KncSend / QueueingEvent...
  3. 客戶端 handler   : X2Lib 的 `Handler_<去掉前綴的名字>()`（EGS_ 等前綴會剝除）
  4. 客戶端封包註冊   : g_pMain->AddServerPacket( EGS_XXX ) / switch case

用法: python3 tools/audit_message_paths.py
"""
import collections
import glob
import importlib.util
import json
import os
import re

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(BASE)

_spec = importlib.util.spec_from_file_location('eid', os.path.join(BASE, 'tools', 'expand_eventid.py'))
_e = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_e)

EVENTS = {}
for p in ('EventID_System.h', 'EventID_Client.h', 'EventID_Server.h'):
    for n in _e.enum_body(os.path.join(_e.COMMON, p)):
        EVENTS.setdefault(n[0], p)

# ---- TWHK profile ----
D = set()
for f in ['KncWX2Server/Common/ServerDefine.h',
          'KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_Global.h',
          'KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_TWHK.h']:
    for line in open(f, encoding='latin-1', errors='replace'):
        t = line.strip()
        m = re.match(r'#\s*define\s+(\w+)', t)
        if m:
            D.add(m.group(1))
            continue
        m = re.match(r'#\s*undef\s+(\w+)', t)
        if m:
            D.discard(m.group(1))
D.add('SERV_COUNTRY_TWHK')


def nocomment(src):
    s = re.sub(r'/\*.*?\*/', '', src, flags=re.S)
    return '\n'.join(l.split('//')[0] for l in s.split('\n'))


def walk(path):
    """逐行回傳 (lineno, active, line)。"""
    lines = nocomment(open(path, encoding='latin-1', errors='replace').read()).split('\n')
    stack = []
    for i, line in enumerate(lines, 1):
        t = line.strip()
        m = re.match(r'#\s*ifdef\s+(\w+)', t)
        if m:
            stack.append(m.group(1) in D)
            continue
        m = re.match(r'#\s*ifndef\s+(\w+)', t)
        if m:
            stack.append(m.group(1) not in D)
            continue
        m = re.match(r'#\s*if\s+(.*)', t)
        if m:
            stack.append(True)
            continue
        if re.match(r'#\s*else\b', t):
            if stack:
                stack[-1] = not stack[-1]
            continue
        if re.match(r'#\s*endif', t):
            if stack:
                stack.pop()
            continue
        yield i, all(stack), line


SERVER_HANDLER = re.compile(
    r'(?<![A-Za-z0-9_])'
    r'(IMPL_ON_FUNC|IMPL_ON_FUNC_NOPARAM|DECL_ON_FUNC|DECL_ON_FUNC_NOPARAM|'
    r'EVENT_HANDLER|EVENT_HANDLER_NOPARAM|_IMPL_ON_FUNC|_DECL_ON_FUNC|_EVENT_HANDLER|'
    r'_IMPL_ON_FUNC_NOPARAM|_DECL_ON_FUNC_NOPARAM|CASE|CASE_NOPARAM|_CASE|CASE_FOR_REDIRECT)'
    r'\s*\(\s*([A-Z][A-Z0-9_]*)')

SEND_POINT = re.compile(
    r'(?<![A-Za-z0-9_])'
    r'(SendPacket|SendID|SendToGS|SendToChannel|SendToCenter|SendToLogin|SendToGlobal|'
    r'SendToGameDB|SendToAccountDB|SendToLogDB|SendToEventDB|SendToChatLogDB|'
    r'SendToGameDB2nd|SendToLogDB2nd|QueueingEventTo|KncSend)'
    r'\s*\(\s*([A-Z][A-Z0-9_]*)')

CLIENT_HANDLER = re.compile(r'(?<![A-Za-z0-9_])Handler_([A-Z][A-Z0-9_]*)')
CLIENT_REG = re.compile(r'AddServerPacket\s*\(\s*([A-Z][A-Z0-9_]*)')

# 客戶端剝前綴表（依長度遞減，避免 EGS_ 先於 E 匹配）
PREFIXES = ['EGS_', 'EGB_', 'ENX_', 'EGASH_', 'EGIANT_', 'ELG_', 'ECH_', 'ETR_', 'EPM_', 'ESR_',
            'ELOG_', 'EBILL_', 'ECN_', 'ERM_', 'DBE_', 'E_']


def strip_prefix(name):
    for p in PREFIXES:
        if name.startswith(p):
            return name[len(p):]
    return name


srv_handler = collections.defaultdict(list)   # event -> [(active, file, line)]
send_point = collections.defaultdict(list)
cli_handler = collections.defaultdict(list)   # 剝掉前綴的名字 -> [(active, file, line)]
cli_reg = collections.defaultdict(list)

for f in glob.glob('**/*.cpp', recursive=True) + glob.glob('**/*.h', recursive=True):
    if '/docs/' in f:
        continue
    try:
        for lineno, active, line in walk(f):
            for mm in SERVER_HANDLER.finditer(line):
                if mm.group(2) in EVENTS:
                    srv_handler[mm.group(2)].append((active, f, lineno))
            for mm in SEND_POINT.finditer(line):
                if mm.group(2) in EVENTS:
                    send_point[mm.group(2)].append((active, f, lineno))
            for mm in CLIENT_HANDLER.finditer(line):
                cli_handler[mm.group(1)].append((active, f, lineno))
            for mm in CLIENT_REG.finditer(line):
                if mm.group(1) in EVENTS:
                    cli_reg[mm.group(1)].append((active, f, lineno))
    except Exception:
        continue


def main():
    rows = []
    for name in EVENTS:
        short = strip_prefix(name)
        sh = any(x[0] for x in srv_handler.get(name, []))
        sp = any(x[0] for x in send_point.get(name, []))
        ch = any(x[0] for x in cli_handler.get(short, []))
        cr = any(x[0] for x in cli_reg.get(name, []))
        sh_d = bool(srv_handler.get(name))
        sp_d = bool(send_point.get(name))
        ch_d = bool(cli_handler.get(short))
        rows.append(dict(name=name, src=EVENTS[name], sh=sh, sp=sp, ch=ch, cr=cr,
                         dead=(sh_d or sp_d or ch_d) and not (sh or sp or ch or cr)))

    def cls(r):
        live = [k for k in ('sh', 'sp', 'ch', 'cr') if r[k]]
        if not live:
            return 'F. 完全無任何路徑（真死訊息）' if not r['dead'] else 'G. 只有死分支'
        if len(live) >= 2:
            return 'A. 多路徑（' + '+'.join(live) + '）'
        return {'sh': 'B. 僅伺服器 handler', 'sp': 'C. 僅發送端（不需 handler）',
                'ch': 'D. 僅客戶端 Handler_', 'cr': 'E. 僅客戶端註冊'}[live[0]]

    cats = collections.Counter(cls(r) for r in rows)
    print(f'EventID 總數: {len(rows)}\n')
    for k, v in sorted(cats.items()):
        print(f'  {k:44s} {v}')
    print()
    dead = [r['name'] for r in rows if cls(r).startswith(('F.', 'G.'))]
    print(f'完全無任何路徑的事件: {len(dead)}')
    print('  前綴分佈:', dict(collections.Counter(n.split('_')[0] for n in dead).most_common(10)))
    print('  範例:', sorted(dead)[:15])
    json.dump(rows, open('/tmp/paths.json', 'w'), ensure_ascii=False)


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""展開 EventID enum（正確處理 OnlyGlobal include 的插入位置與別名），
算出每個名字的實際值。

用法（repo 根目錄）: python3 tools/expand_eventid.py
"""
import os
import re

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMMON = os.path.join(BASE, 'KncWX2Server', 'Common')


def strip_comments(s):
    s = re.sub(r'/\*.*?\*/', '', s, flags=re.S)
    return re.sub(r'//[^\n]*', '', s)


def resolve(inc):
    """include 的字面大小寫與磁碟上的檔名不一致，需要 case-insensitive 比對。"""
    rel = os.path.dirname(inc)
    base = os.path.basename(inc).lower()
    for d in (os.path.join(COMMON, rel), os.path.join(COMMON, 'OnlyGlobal'), COMMON):
        if os.path.isdir(d):
            for f in os.listdir(d):
                if f.lower() == base:
                    return os.path.join(d, f)
    raise FileNotFoundError(inc)


def enum_body(path):
    """回傳 [(name, explicit_value_or_None)]，include 就地展開以保留順序。"""
    src = strip_comments(open(path, encoding='latin-1', errors='replace').read())
    src = re.sub(r'^\s*#\s*define\s*_ENUM.*$', '', src, flags=re.M)
    out = []
    for line in src.split('\n'):
        m = re.search(r'#\s*include\s+"([^"]+)"', line)
        if m:
            out.extend(enum_body(resolve(m.group(1))))
            continue
        # ⚠️ 輪次 40 修 bug：原 regex 是 `_ENUM\(`，不容許 `_ENUM ( X )` 的空格形式。
        #      EventID_Client_Global.h 有 2 個這樣寫的（EGS_XTRAP_REQ/ACK），
        #      漏掉後槽位數會少 2（3,384 vs 正確的 3,386），且 CLIENT_EVENT_ID_END 會少 2。
        for em in re.finditer(r'_ENUM\s*\(\s*([A-Za-z_]\w*)\s*(?:=\s*([^)]*))?\)', line):
            out.append((em.group(1), em.group(2)))
    return out


def main():
    tab = {}
    v = 0
    for n, ex in enum_body(os.path.join(COMMON, 'EventID_System.h')):
        if ex:
            v = int(ex.strip())
        tab[n] = v
        v += 1
    sys_end = v - 1

    tab['E_CLIENT_EVENT_ID_BEGIN'] = sys_end          # 別名，不佔新槽
    v = sys_end + 1
    for n, ex in enum_body(os.path.join(COMMON, 'EventID_Client.h')):
        tab[n] = v
        v += 1
    client_end = v - 1

    tab['E_SERVER_EVENT_ID_BEGIN'] = client_end       # 別名
    v = client_end + 1
    for n, ex in enum_body(os.path.join(COMMON, 'EventID_Server.h')):
        tab[n] = v
        v += 1
    server_end = v - 1

    sentinels = ['E_SYSTEM_EVENT_ID_END', 'EGS_CLIENT_EVENT_ID_END', 'EVENT_EVENTID_SENTINEL']
    aliases = ['E_CLIENT_EVENT_ID_BEGIN', 'E_SERVER_EVENT_ID_BEGIN']

    print(f'槽位數（0..{server_end}）= {server_end + 1}')
    print(f'system 0..{sys_end} | client {sys_end + 1}..{client_end} | server {client_end + 1}..{server_end}')
    print(f'哨兵 {len(sentinels)} 個、別名 {len(aliases)} 個（別名不佔槽）')
    print(f'真實訊息 ID = {len(tab) - len(sentinels) - len(aliases)}')
    print()
    for p in ['E_HEART_BEAT', 'E_SYSTEM_EVENT_ID_END', 'E_CLIENT_EVENT_ID_BEGIN',
              'EGS_GOOD_JOB_1_REQ', 'EGS_CLIENT_EVENT_ID_END', 'E_SERVER_EVENT_ID_BEGIN',
              'DBE_SERVER_ON_REQ', 'EVENT_EVENTID_SENTINEL', 'EGS_NEW_USER_JOIN_REQ',
              'EGS_SELECT_UNIT_ACK', 'EGS_END_GAME_REQ', 'ERM_JOIN_ROOM_REQ',
              'DBE_GAME_SELECT_UNIT_REQ']:
        print(f'  {p:28s} {tab.get(p, "MISSING")}')


if __name__ == '__main__':
    main()

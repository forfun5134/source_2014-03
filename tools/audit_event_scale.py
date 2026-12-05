#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""稽核 docs/00_overview.md §8 的「訊息規模」斷言。

輪次 26 建立。起因：00:141 寫「EGS_* 728 個、SC_*/E_* 合計 3383 個 EventID 槽、
DBE_* 744 個」，三個數字在 repo 內實測都對不上，且疑似互相錯位
（744 實際是 EGS 在 ClientPacket.h 的 DECL_PACKET 相異數，卻被寫在 DBE 頭上）。

本工具區分兩種完全不同的集合，這正是原本混淆的來源：
  1. EventID 槽 = EventID_*.h 內的 `_ENUM(...)` 成員（訊息編號，含無封包的系統事件）
  2. 封包實作 = `DECL_PACKET(...)` 宣告（有 C++ 類別可序列化者）

用法：python3 tools/audit_event_scale.py [--json]
"""
import os
import re
import sys
import json
import glob
import collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

RE_ENUM = re.compile(r'_ENUM\s*\(\s*([A-Z0-9_]+)\s*\)')
RE_DECL = re.compile(r'DECL_PACKET\s*\(\s*([A-Z][A-Z0-9_]+)')

BASE_EVENTID = [
    'KncWX2Server/Common/EventID_Client.h',
    'KncWX2Server/Common/EventID_Server.h',
    'KncWX2Server/Common/EventID_System.h',
]
GLOBAL_EVENTID = [
    'KncWX2Server/Common/OnlyGlobal/EventID_Client_Global.h',
    'KncWX2Server/Common/OnlyGlobal/EventID_Server_Global.h',
    'KncWX2Server/Common/OnlyGlobal/EventID_System_Global.h',
]


def read(rel):
    return open(os.path.join(ROOT, rel), encoding='latin-1').read()


def all_sources():
    for p in glob.glob(os.path.join(ROOT, '**', '*.h'), recursive=True) + \
             glob.glob(os.path.join(ROOT, '**', '*.cpp'), recursive=True):
        if '/.git/' in p or '/.svn/' in p:
            continue
        yield p


def main():
    as_json = '--json' in sys.argv

    enum_by_file = {}
    enum_base, enum_global = set(), set()
    for f in BASE_EVENTID:
        s = set(RE_ENUM.findall(read(f)))
        enum_by_file[os.path.basename(f)] = len(s)
        enum_base |= s
    for f in GLOBAL_EVENTID:
        s = set(RE_ENUM.findall(read(f)))
        enum_by_file[os.path.basename(f)] = len(s)
        enum_global |= s
    enum_union = enum_base | enum_global

    def pref(s, p):
        return {n for n in s if n.startswith(p)}

    # DECL_PACKET 全 repo
    decl_all = set()
    for p in all_sources():
        try:
            decl_all |= set(RE_DECL.findall(open(p, encoding='latin-1').read()))
        except OSError:
            pass

    decl_client = set(RE_DECL.findall(read('KncWX2Server/Common/ClientPacket.h')))

    cnt = collections.Counter(n.split('_')[0] for n in enum_union)

    result = {
        'eventid_enum_by_file': enum_by_file,
        'eventid_enum_union': len(enum_union),
        'eventid_enum_base_only': len(enum_base),
        'eventid_global_new': len(enum_global - enum_base),
        'eventid_prefix_counts': dict(cnt.most_common()),
        'eventid_EGS': len(pref(enum_union, 'EGS_')),
        'eventid_DBE': len(pref(enum_union, 'DBE_')),
        'decl_packet_all_repo': len(decl_all),
        'decl_packet_EGS_all_repo': len(pref(decl_all, 'EGS_')),
        'decl_packet_EGS_clientpacket_h': len(pref(decl_client, 'EGS_')),
        'decl_packet_DBE_all_repo': len(pref(decl_all, 'DBE_')),
    }

    if as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return

    print('=' * 66)
    print('訊息規模稽核（輪次 26）')
    print('=' * 66)
    print('【集合 1】_ENUM 相異名 ⚠️ 這不是「槽位數」！')
    print('    本集合用 re.findall 抓，會包含 (a) 被 // 註解掉的行 (b) 巨集定義行。')
    print('    「EventID 槽位」的權威值是 tools/expand_eventid.py 的 3,386（生效行 + include 展開）。')
    print('    ⚠️ 輪次 40：原本是 3,384，因為 expand_eventid 的 regex 漏掉 `_ENUM ( X )`')
    print('       （括號前有空格）的形式少算 2 個，已修正。')
    print('    輪次 31 已因此在 00/03 造成一次誤更正，勿再混用。')
    for k, v in enum_by_file.items():
        print('  %-38s %5d' % (k, v))
    print('  %-38s %5d' % ('本體三檔相異', result['eventid_enum_base_only']))
    print('  %-38s %5d' % ('Global 新增', result['eventid_global_new']))
    print('  %-38s %5d' % ('★ 聯集（全部 EventID 槽）', result['eventid_enum_union']))
    print('  %-38s %5d' % ('其中 EGS_', result['eventid_EGS']))
    print('  %-38s %5d' % ('其中 DBE_', result['eventid_DBE']))
    print()
    print('【集合 2】封包實作 = DECL_PACKET(...)')
    print('  %-38s %5d' % ('全 repo 相異', result['decl_packet_all_repo']))
    print('  %-38s %5d' % ('其中 EGS_', result['decl_packet_EGS_all_repo']))
    print('  %-38s %5d' % ('EGS_ 在 ClientPacket.h', result['decl_packet_EGS_clientpacket_h']))
    print('  %-38s %5d' % ('其中 DBE_', result['decl_packet_DBE_all_repo']))
    print()
    print('--- EventID 前綴分佈（前 12）---')
    for k, v in list(cnt.most_common())[:12]:
        print('  %-16s %5d' % (k + '_*', v))
    print()
    print('對照文件斷言（00:141）：EGS_* 728 / SC_+E_ 合計 3383 / DBE_* 744')


if __name__ == '__main__':
    main()

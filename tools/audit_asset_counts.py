#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""稽核 docs/04_assets.md 的資產計數斷言。

輪次 25 建立。起因：文件 :767 寫「repo 內實際存在的 .lua（排除 luajitLib/）= 308」，
但同一段 :772-773 自己列的分項相加已經是 465 + 35 + 90 = 590 > 308，屬內部矛盾。
本工具把每個分項獨立量測，並輸出互斥分割（partition）以便核對總數。

用法：python3 tools/audit_asset_counts.py [--json]
"""
import os
import sys
import json
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {'.git'}


def walk_files(ext):
    out = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            if fn.lower().endswith(ext):
                out.append(os.path.relpath(os.path.join(dirpath, fn), ROOT))
    return out


def partition_lua(files):
    """互斥分割：每個 .lua 只歸一類，總和必等於總數。"""
    cats = Counter()
    detail = {}
    for f in files:
        if 'luajitLib' in f:
            cat = 'luajitLib'
        elif '/ServerResource/' in f:
            cat = 'ServerResource'
        elif '/RobotPattern/' in f:
            cat = 'RobotPattern'
        elif '/config/' in f and f.startswith('KncWX2Server/'):
            cat = 'server_config_dir'
        elif f.startswith('KncWX2Server/') and '/config_' in f:
            cat = 'server_config_flat'
        else:
            cat = 'tools_and_other'
        cats[cat] += 1
        detail.setdefault(cat, []).append(f)
    return cats, detail


def main():
    as_json = '--json' in sys.argv

    kom = walk_files('.kom')
    lua_all = walk_files('.lua')
    lua_nolua = [f for f in lua_all if 'luajitLib' not in f]
    cats, detail = partition_lua(lua_all)

    # .kom 只計「資料檔」，專案內 .kom 相關原始碼不算
    result = {
        'kom_files': len(kom),
        'kom_total_bytes': sum(os.path.getsize(os.path.join(ROOT, f)) for f in kom),
        'lua_all': len(lua_all),
        'lua_excluding_luajitLib': len(lua_nolua),
        'lua_partition': dict(cats),
        'partition_sum': sum(cats.values()),
        'serverresource_top_level': len([f for f in lua_all
                                         if f.startswith('KncWX2Server/ServerResource/')
                                         and f.count('/') == 2]),
        'serverresource_by_region': {},
        'server_config_by_server': {},
    }

    for region in ('CN', 'EU', 'JP', 'TW', 'US'):
        pre = 'KncWX2Server/ServerResource/%s/' % region
        result['serverresource_by_region'][region] = len([f for f in lua_all if f.startswith(pre)])

    for srv in ('GameServer', 'LoginServer', 'GlobalServer', 'ChannelServer', 'CenterServer'):
        pre = 'KncWX2Server/%s/config/' % srv
        result['server_config_by_server'][srv] = len([f for f in lua_all if f.startswith(pre)])

    if as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return

    print('=' * 62)
    print('資產計數稽核（輪次 25）')
    print('=' * 62)
    print('%-42s %6d' % ('.kom 資料檔數', result['kom_files']))
    print('%-42s %6.2f GB' % ('.kom 總位元組', result['kom_total_bytes'] / 1024**3))
    print()
    print('%-42s %6d' % ('.lua 全部', result['lua_all']))
    print('%-42s %6d' % ('.lua 排除 luajitLib/', result['lua_excluding_luajitLib']))
    print()
    print('--- 互斥分割（總和必須等於 .lua 全部）---')
    for k in sorted(cats, key=lambda x: -cats[x]):
        print('%-42s %6d' % (k, cats[k]))
    print('%-42s %6d' % ('合計', result['partition_sum']))
    assert result['partition_sum'] == len(lua_all), '分割不互斥或有遺漏'
    print()
    print('--- ServerResource 明細 ---')
    print('%-42s %6d' % ('頂層（非語系目錄）', result['serverresource_top_level']))
    for r, n in result['serverresource_by_region'].items():
        print('%-42s %6d' % ('  /' + r, n))
    sr_sum = (result['serverresource_top_level']
              + sum(result['serverresource_by_region'].values()))
    print('%-42s %6d' % ('ServerResource 合計', sr_sum))
    print()
    print('--- config/ 目錄明細 ---')
    for s, n in result['server_config_by_server'].items():
        print('%-42s %6d' % ('  ' + s, n))
    print('%-42s %6d' % ('config/ 合計', sum(result['server_config_by_server'].values())))


if __name__ == '__main__':
    main()

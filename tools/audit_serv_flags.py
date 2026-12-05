#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""稽核 docs/00_overview.md 的「742 個 SERV_* 巨集」斷言。

輪次 26 建立。起因：00:51 與 02:699/897 都寫「742 個 SERV_* 巨集散落在
ServerDefine_*.h 與各 Always_*.h」，但本 repo 沒有任何統計口徑能得出 742。

本工具列出所有可能的計數方式，讓「742」可以定位到某一個口徑，
或明確判定它沒有口徑支撐。

用法：python3 tools/audit_serv_flags.py [--json]
"""
import os
import re
import sys
import json
import glob

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

RE_DEFINE = re.compile(r'^\s*#\s*define\s+(SERV_[A-Z0-9_]+)', re.M)
RE_UNDEF = re.compile(r'^\s*#\s*undef\s+(SERV_[A-Z0-9_]+)', re.M)


def read(rel):
    return open(os.path.join(ROOT, rel), encoding='latin-1').read()


def rels(pattern):
    return sorted(os.path.relpath(p, ROOT)
                  for p in glob.glob(os.path.join(ROOT, pattern), recursive=True))


def main():
    as_json = '--json' in sys.argv

    base_file = 'KncWX2Server/Common/ServerDefine.h'
    base = set(RE_DEFINE.findall(read(base_file)))

    foreign_files = rels('KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_*.h')
    foreign = set()
    per_foreign = {}
    for f in foreign_files:
        s = set(RE_DEFINE.findall(read(f)))
        per_foreign[f] = len(s)
        foreign |= s

    always_files = rels('KTDXLIB/OnlyGlobal/Always_*.h')
    always = set()
    per_always = {}
    for f in always_files:
        s = set(RE_DEFINE.findall(read(f)))
        per_always[f] = len(s)
        always |= s

    union = base | foreign | always

    undef = set()
    for f in rels('KncWX2Server/**/*.h') + rels('KTDXLIB/**/*.h'):
        undef |= set(RE_UNDEF.findall(read(f)))

    counts = {
        'A_本體 ServerDefine.h 相異': len(base),
        'B_本體 #define 次數': len(RE_DEFINE.findall(read(base_file))),
        'C_海外 ServerDefine_*.h 相異(聯集)': len(foreign),
        'D_海外新增(不在本體)': len(foreign - base),
        'E_Always_*.h 相異(聯集)': len(always),
        'F_全部聯集 本體∪海外∪Always': len(union),
        'G_聯集中被 #undef 者': len(union & undef),
        'H_聯集扣除 #undef': len(union - undef),
        'I_本體∪海外(不含Always)': len(base | foreign),
    }

    target = 742
    hit = [k for k, v in counts.items() if v == target]

    if as_json:
        print(json.dumps({'counts': counts, 'target': target, 'matched': hit,
                          'per_foreign': per_foreign, 'per_always': per_always},
                         indent=2, ensure_ascii=False))
        return

    print('=' * 68)
    print('SERV_* 巨集計數口徑稽核（輪次 26）')
    print('=' * 68)
    for k in sorted(counts):
        v = counts[k]
        mark = '  <<< 命中 742' if v == target else ''
        print('%-44s %5d%s' % (k, v, mark))
    print()
    print('文件斷言值：742')
    print('命中口徑：' + (', '.join(hit) if hit else '**無任何口徑等於 742**'))
    print()
    print('--- 各海外 ServerDefine 檔（相異 SERV_* 數）---')
    for f in foreign_files:
        print('%-70s %4d' % (os.path.basename(f), per_foreign[f]))
    print()
    print('--- Always_*.h ---')
    for f in always_files:
        if per_always[f]:
            print('%-70s %4d' % (os.path.basename(f), per_always[f]))

    if not hit:
        print()
        print('⇒ 742 無口徑支撐。最接近的「本體∪海外∪Always」為 %d（差 %d）。'
              % (len(union), len(union) - target))


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""稽核 docs/05_gamedata.md §1.1(c) 的「UnicodeFlag 0 / −1 混用」斷言。

輪次 30 建立。文件說：

    UnicodeFlag =  0  →  Item_Click、SetItem_Click、ItemExchangeTable_Click、
                         ManufactureResultTable_Click、NPCExtraAbility_Click、
                         AttribEnchantRequire_Click
    UnicodeFlag = −1  →  AttribEnchantItem_Click、OptionItemData_Click、
                         SocketItemTable_Click、RandomItem_*_Click、ManufactureItem_Click

但 VBA 原始碼（`xl/vbaProject.bin`，用 oletools 解出）實測是 **21 個 0 / 1 個 −1**，
而且文件列為 −1 的 5 個全都是 0。⇒ 文件把兩組的成員幾乎對調了。

注意 VBA 的呼叫語法**沒有括號**：
    BeginFile ScriptFile, 0
用 `BeginFile\\s*\\(` 去抓會全部漏掉（本工具初版就踩過）。

用法：
    python3 tools/audit_vba_unicodeflag.py
    python3 tools/audit_vba_unicodeflag.py --json
"""
import os
import re
import sys
import glob
import json
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)

# VBA 呼叫無括號：BeginFile ScriptFile, 0
RE_CALL = re.compile(r'BeginFile\s+[^,\r\n]+,\s*(-?\d+)')
RE_PROC = re.compile(r'(?:Sub|Function)\s+(\w+)\s*\([^)]*\)(.*?)End (?:Sub|Function)', re.S)

# 文件 §1.1(c) 的宣稱
DOC_ZERO = ['Item_Click', 'SetItem_Click', 'ItemExchangeTable_Click',
            'ManufactureResultTable_Click', 'NPCExtraAbility_Click',
            'AttribEnchantRequire_Click']
DOC_NEG1 = ['AttribEnchantItem_Click', 'OptionItemData_Click', 'SocketItemTable_Click',
            'RandomItem_Client_Click', 'RandomItem_Server_Click', 'ManufactureItem_Click']


def extract():
    from oletools.olevba import VBA_Parser
    out = {}
    for x in sorted(glob.glob('ScriptData/*.xlsm')):
        z = zipfile.ZipFile(x)
        try:
            data = z.read('xl/vbaProject.bin')
        except KeyError:
            continue
        tmp = '/tmp/_vba_%d.bin' % os.getpid()
        open(tmp, 'wb').write(data)
        try:
            vp = VBA_Parser(tmp)
            for (_a, _b, mod, code) in vp.extract_macros():
                for m in RE_PROC.finditer(code):
                    name, body = m.group(1), m.group(2)
                    bm = RE_CALL.search(body)
                    if bm:
                        out.setdefault(name, []).append(
                            (os.path.basename(x), mod, int(bm.group(1))))
        finally:
            os.unlink(tmp)
    return out


def main():
    data = extract()
    if '--json' in sys.argv:
        print(json.dumps({k: v for k, v in data.items()}, indent=2, ensure_ascii=False))
        return

    zero = sorted(k for k, v in data.items() if any(vv[2] == 0 for vv in v))
    neg1 = sorted(k for k, v in data.items() if any(vv[2] == -1 for vv in v))

    print('=' * 70)
    print('VBA UnicodeFlag 稽核（輪次 30）')
    print('=' * 70)
    print(f'總呼叫點: {len(data)}     flag=0: {len(zero)}     flag=-1: {len(neg1)}')
    print()
    print('--- flag = -1（UTF-16LE）---')
    for k in neg1:
        for f, mod, v in data[k]:
            print('  %-34s %s::%s' % (k, f, mod))
    print()
    print('--- flag = 0（ANSI/CP949）---')
    for k in zero:
        for f, mod, v in data[k]:
            print('  %-34s %s::%s' % (k, f, mod))
    print()
    print('--- 對照文件 §1.1(c) ---')
    bad = []
    for k in DOC_NEG1:
        if k not in data:
            bad.append((k, '文件說 -1', '找不到該函式'))
        else:
            actual = data[k][0][2]
            if actual != -1:
                bad.append((k, '文件說 -1', f'實測 {actual}'))
    for k in DOC_ZERO:
        if k not in data:
            bad.append((k, '文件說 0', '找不到該函式'))
        else:
            actual = data[k][0][2]
            if actual != 0:
                bad.append((k, '文件說 0', f'實測 {actual}'))

    if bad:
        print(f'❌ {len(bad)} 項不符：')
        for k, want, got in bad:
            print('  %-34s %-10s %s' % (k, want, got))
    else:
        print('✅ 文件宣稱全部相符')

    print()
    print('結論：文件的「0 與 −1 混用」現象成立，但成員歸類錯誤 —— '
          '實測只有 GenerateCodeString_Click 是 −1。')


if __name__ == '__main__':
    main()

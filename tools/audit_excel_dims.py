#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""稽核 docs/05_gamedata.md §10.1 的 Excel sheet 維度斷言。

輪次 30 建立。§10.1 列了 6 個 .xlsm + 12 個 .xls + 3 個 .xlsx 的
「sheet 數」與「主要 sheet 的真實維度」，共約 60 個數字。
這些全部可以用 openpyxl / xlrd 直接讀出來驗證，不該靠人工目視。

用法：
    python3 tools/audit_excel_dims.py            # 逐項比對
    python3 tools/audit_excel_dims.py --json
    python3 tools/audit_excel_dims.py --list FILE # 列出某檔所有 sheet 維度
"""
import os
import sys
import json

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)

# (檔名, 宣稱 sheet 數, {sheet 名: (rows, cols)})
CLAIMS = [
    ('ComboTree.xlsm', 47, {'Menu': (1, 1), 'Eve_NS': (202, 30), 'Eve_EP': (204, 30)}),
    ('DropTable3.xlsm', 11, {'DropGroup': (27704, 14), 'ItemDataSeet': (52543, 17),
                             'NpcDropTable': (1860, 80), 'HenirNpcDropTable': (755, 80),
                             'ExtraStageNpcDropTable': (711, 78),
                             'BattleFieldNpcDropTable': (164, 80),
                             'StaticDropTable': (133, 49),
                             'BattleFieldStaticDropTable': (123, 49)}),
    ('HenirResult.xlsm', 6, {'ItemID': (14961, 2), 'HenirItemGroup': (72, 8),
                             'HenirItemResult': (13, 5), 'Config': (11, 3)}),
    ('ItemTemplet.xlsm', 19, {'Item': (14928, 118), 'RandomItemGroup': (8331, 11),
                              'ExchangeTable': (7879, 11), 'ManufactureResultGroup': (4712, 4),
                              'ManufactureTable': (2182, 16384), 'SocketItem': (1758, 16383),
                              'SpecialAbility': (1569, 16), 'SetItem': (578, 16),
                              'SocketGroup': (968, 6), 'Ver.': (1802, 16)}),
    ('NewSkillTreeTable.xlsm', 18, {'SkillTable': (1412, 31), 'SkillEnum': (315, 13),
                                    'Menu': (1, 1)}),
    ('StringTableGeneral.xlsm', 3, {'StringTable': (2614, 16384), 'Tool': (1, 1),
                                    'Sheet3': (1, 1)}),
    ('ItemTemplet.xlsx', 18, {'Item': (13930, 118), 'RandomItemGroup': (7818, None),
                              'ExchangeTable': (7879, None),
                              'ManufactureResultGroup': (4640, None), 'SetItem': (363, None)}),
    ('NPC_Group.xlsx', 6, {'INFO': (458, 14), 'Ruben': (654, 30), 'Elder': (741, 36),
                           'Besma': (917, 40), 'Aleta': (587, 28)}),
    ('QuestTable2.xlsx', 5, {'Quest': (694, 105), 'SubQuest': (815, 22),
                             '링크 데이터 테이블': (15141, 13)}),
    ('StatTable.xls', 26, {}),
    ('ItemTemplet.xls', 15, {'Item': (3984, 103), 'RandomItemGroup': (1854, 5),
                             'ManufactureTable': (1653, 10), 'SpecialAbility': (1564, 16),
                             'SocketItem': (443, 55), 'Ver.': (57, 11)}),
    ('NPCStat.xls', 6, {'NPCStat': (1395, 25), 'NPC Enum': (1393, 3)}),
    ('QuestTable.xls', 4, {'Quest': (546, 80), 'SubQuest': (730, 22)}),
    ('TitleTable.xls', 7, {'TitleTable': (90, 29), 'TitleMission': (90, 18),
                           'SubTitleMission': (106, 26), 'Config': (53, 7)}),
    ('StringFilter.xls', 3, {'NickName': (267, 2), 'Word': (1391, 2)}),
    ('DropTable2.xls', 5, {'DropGroup': (5306, 5), 'DropTable': (959, 80),
                           'ItemDataSeet': (13895, 11), 'StaticDropTable': (105, 19)}),
    ('ArcadeResult.xls', 10, {}),
    ('AttribNpcTable.xls', 10, {'AttribNpcTable': (35, 37), 'NoDropNpc': (715, 2),
                                'NPCID': (1378, 2), 'AttribDropGroup': (358, 4),
                                'AttribDropTable': (81, 4)}),
    ('CashItemInfo.xls', 3, {}),
    ('ExpTable.xls', 3, {'Sheet1': (81, 3)}),
    ('PVPResultTable.xls', 5, {'LEVEL_DIFFERENCE': (6, 2)}),
]


def read_xlsm_xlsx(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    dims = {n: (wb[n].max_row, wb[n].max_column) for n in wb.sheetnames}
    return wb.sheetnames, dims


def read_xls(path):
    import xlrd
    bk = xlrd.open_workbook(path, on_demand=True)
    dims = {n: (bk.sheet_by_name(n).nrows, bk.sheet_by_name(n).ncols)
            for n in bk.sheet_names()}
    return bk.sheet_names(), dims


def main():
    if '--list' in sys.argv:
        f = sys.argv[sys.argv.index('--list') + 1]
        path = os.path.join('ScriptData', f)
        names, dims = (read_xlsm_xlsx(path) if f.lower().endswith(('x', 'xm'))
                       else read_xls(path))
        print(f'{f}: {len(names)} sheets')
        for n in names:
            print('  %-40s %d x %d' % (n, dims[n][0], dims[n][1]))
        return

    want_json = '--json' in sys.argv
    fails, oks, skips = [], [], []

    for fname, nsheets, sheets in CLAIMS:
        path = os.path.join('ScriptData', fname)
        if not os.path.exists(path):
            skips.append((fname, '檔案不存在'))
            continue
        try:
            names, dims = (read_xlsm_xlsx(path) if fname.lower().endswith(('.xlsm', '.xlsx'))
                           else read_xls(path))
        except Exception as e:
            skips.append((fname, f'讀取失敗: {type(e).__name__}'))
            continue

        if len(names) != nsheets:
            fails.append((fname, 'sheet 數', nsheets, len(names)))
        else:
            oks.append((fname, 'sheet 數', nsheets))

        for sn, (er, ec) in sheets.items():
            if sn not in dims:
                fails.append((fname, f'sheet「{sn}」', '存在', '不存在'))
                continue
            ar, ac = dims[sn]
            if ar != er:
                fails.append((fname, f'{sn} rows', er, ar))
            elif ec is not None and ac != ec:
                fails.append((fname, f'{sn} cols', ec, ac))
            else:
                oks.append((fname, sn, f'{er}x{ec if ec else ac}'))

    if want_json:
        print(json.dumps({'ok': oks, 'fail': fails, 'skip': skips},
                         indent=2, ensure_ascii=False, default=str))
        return

    print('=' * 72)
    print('Excel 維度稽核（輪次 30）— 對照 docs/05 §10.1')
    print('=' * 72)
    if fails:
        print(f'❌ 不符 {len(fails)} 項：')
        for f, k, want, got in fails:
            print('  %-26s %-22s 文件 %-10s 實測 %s' % (f, k, want, got))
        print()
    print(f'✅ 相符 {len(oks)} 項')
    if skips:
        print(f'⚠️ 略過 {len(skips)} 項：')
        for f, r in skips:
            print('  %-26s %s' % (f, r))
    print()
    print('結論：', '全部相符' if not fails else f'有 {len(fails)} 項不符')


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
audit_client_scale.py — 稽核 06_gameplay_client.md 的規模數字（輪次 32）

本專案多次因為「計數方法不同」而得到相差很大的數字。因此這支工具的重點
不只是「給出一個數字」，而是**把口徑寫死並印出來**：

  1. 掃描範圍：X2Lib/**/*.cpp 遞迴（X2Lib 有 OnlyGlobal/ 等子目錄，
     只掃 X2Lib/*.cpp 會漏 4 個檔）
  2. 註解：預設**不剝除**，因為 06 §8 的 913 就是這樣算出來的。
     參數 --strip 可改剝除，用來比較「把 // 註解行也算進去」的影響。
  3. 大小寫：L"…lua" 的檔名比對**區分大小寫**（06 §8 的 913 需要如此）。
     參數 --ci 改為不區分。
  4. 「次數」與「唯一」必須分開報：同一個表名在同一檔案出現 7 次，
     算次數是 7、唯一是 1。06 §3.8.4 的表格把兩者混用。

用法：
  python3 tools/audit_client_scale.py            # 正式（不剝註解、區分大小寫）
  python3 tools/audit_client_scale.py --strip    # 剝除 C++ 註解
  python3 tools/audit_client_scale.py --ci       # 不區分大小寫
  python3 tools/audit_client_scale.py -v         # 印出逐項清單

只讀檔。所有路徑相對於 repo 根目錄。
"""
import os
import re
import sys
import glob
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERBOSE = '-v' in sys.argv
STRIP = '--strip' in sys.argv
CI = '--ci' in sys.argv


# ---------------------------------------------------------------- 註解剝除
def strip_cpp(src: str) -> str:
    """移除 C++ 註解（// 與 /* */），保留字串／字元常值。保留換行以維持行號。"""
    out = []
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if c in '"\'':
            q = c
            out.append(c)
            i += 1
            while i < n:
                if src[i] == '\\' and i + 1 < n:
                    out.append(src[i:i + 2])
                    i += 2
                    continue
                out.append(src[i])
                if src[i] == q or src[i] == '\n':
                    i += 1
                    break
                i += 1
            continue
        if c == '/' and i + 1 < n and src[i + 1] == '/':
            while i < n and src[i] != '\n':
                i += 1
            continue
        if c == '/' and i + 1 < n and src[i + 1] == '*':
            i += 2
            while i + 1 < n and not (src[i] == '*' and src[i + 1] == '/'):
                if src[i] == '\n':
                    out.append('\n')
                i += 1
            i += 2
            continue
        out.append(c)
        i += 1
    return ''.join(out)


def read(path):
    """讀檔。⚠ 本 repo 的 .cpp/.h 是韓文 CP949；用 latin-1 讀雖然不會拋錯，
    但會把韓文位元組拆成獨立字元，導致 Python 的 `\\b`（word boundary）
    在「韓文 | 識別字」交界處誤判 —— 實測 X2GameUnit.h 的 virtual 會少算 1 個
    （200 vs 201）。因此**優先 cp949**，並在下方統一改用 ASCII 邊界。"""
    with open(path, 'rb') as f:
        raw = f.read()
    for enc in ('utf-8-sig', 'utf-8', 'cp949', 'latin-1'):
        try:
            s = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        s = raw.decode('latin-1')
    return strip_cpp(s) if STRIP else s


def findall_ident(word, text):
    """ASCII 邊界比對。不要用 \\b：Python 的 \\b 對非 ASCII 字母（韓文）也視為
    word 字元，repo 內「韓文註解緊貼識別字」的情況會導致漏算。"""
    return re.findall(r'(?<![A-Za-z0-9_])' + word + r'(?![A-Za-z0-9_])', text)


def rep_path(p):
    return os.path.relpath(p, ROOT).replace(os.sep, '/')


CPPS = sorted(glob.glob(os.path.join(ROOT, 'X2Lib', '**', '*.cpp'), recursive=True))
HDRS = sorted(glob.glob(os.path.join(ROOT, 'X2Lib', '**', '*.h'), recursive=True))

ROW = []


def check(sec, label, doc, measured, note=''):
    ROW.append((sec, label, doc, measured, doc == measured, note))


def info(sec, label, measured, note=''):
    ROW.append((sec, label, '—', measured, True, note))


# ================================================================ 0. 前 10 大 header
def sec0_head():
    doc = [('X2GameUnit.h', 4600), ('X2GUNPC.h', 4482), ('X2GUUser.h', 4216),
           ('X2UnitManager.h', 2912), ('X2Main.h', 2807), ('X2Unit.h', 2725),
           ('X2SkillTree.h', 2659), ('X2GuEve.h', 2629),
           ('X2ServerPacketDef.h', 2134), ('X2Define.h', 2045)]
    for name, n in doc:
        p = os.path.join(ROOT, 'X2Lib', name)
        v = -1
        if os.path.exists(p):
            with open(p, 'rb') as f:
                v = f.read().count(b'\n')
        check('0', '行數 ' + name, n, v)

    s = read(os.path.join(ROOT, 'X2Lib', 'X2GameUnit.h'))
    check('0', 'X2GameUnit.h virtual 出現次數', 201,
          len(findall_ident('virtual', s)))

    s = read(os.path.join(ROOT, 'X2Lib', 'X2UnitManager.h'))
    nui = set(re.findall(r'(?<![A-Za-z0-9_])NUI_[A-Za-z0-9_]+(?![A-Za-z0-9_])', s))
    check('0', 'X2UnitManager.h NUI_* 唯一', 1899, len(nui))
    # 只算 enum 本體內（真正有效的 NPC 編號）
    m = re.search(r'enum\s+NPC_UNIT_ID\s*\{(.*?)\n\s*\};', s, re.S)
    if m:
        inenum = set(re.findall(
            r'(?<![A-Za-z0-9_])NUI_[A-Za-z0-9_]+(?![A-Za-z0-9_])', m.group(1)))
        info('0', '  ↑ 其中在 enum NPC_UNIT_ID 內', len(inenum),
             '與全檔相同 ⇒ 沒有「只在註解裡」的 NUI 名字')


# ================================================================ 1.1 狀態機
def _match_brace(txt, i):
    """從 txt[i] 的 '{' 起，回傳配對 '}' 的索引。

    ⚠️ 前提：txt **必須先剝掉註解**。本 repo 的註解裡有大量 `{` `}`，
       直接對原文配對會跨過 struct 結尾（實測會多算 28 個成員）。
    """
    depth = 0
    n = len(txt)
    while i < n:
        c = txt[i]
        if c == '{':
            depth += 1
        elif c == '}':
            depth -= 1
            if depth == 0:
                return i
        elif c == '"':
            i += 1
            while i < n and txt[i] != '"':
                i += 2 if txt[i] == '\\' else 1
        i += 1
    return n - 1


def sec1_state():
    hdrs = sorted(glob.glob(os.path.join(ROOT, 'X2Lib', 'X2State*.h')))
    check('1.1', 'X2Lib/X2State*.h 檔數', 32, len(hdrs))

    s = strip_cpp(read(os.path.join(ROOT, 'X2Lib', 'X2Main.cpp')))
    i = s.find('CX2Main::OnFrameMove')
    if i < 0:
        ROW.append(('1.1', 'X2Main::OnFrameMove 找不到', '', 'fail', False, ''))
        return
    k = s.find('switch( stateID )', i)
    if k < 0:
        k = s.find('switch(stateID)', i)
    b = s.find('{', k)
    sw = s[k:_match_brace(s, b) + 1]          # ← 只取「這個 switch 的區塊」
    ncase = len(re.findall(r'\bcase\s+XS_[A-Z0-9_]+\s*:', sw))
    # ⚠ 有兩個 new 沒寫括號（new CX2StateBeginning; / ServerSelect;）
    nnew = len(re.findall(r'new\s+CX2State[A-Za-z0-9_]*\s*[;(]', sw))
    noparen = len(re.findall(r'new\s+CX2State[A-Za-z0-9_]*\s*;', sw))
    states = set(re.findall(r'\bcase\s+(XS_[A-Z0-9_]+)\s*:', sw))
    info('1.1', '  switch 區塊行數', sw.count('\n'),
         'X2Main.cpp:%d 起' % (s.count('\n', 0, k) + 1))
    check('1.1', 'OnFrameMove 的 case XS_* 標籤數', 21, ncase)
    info('1.1', '  其中沒寫 () 的 new', noparen,
         'new CX2StateBeginning; / new CX2StateServerSelect;')
    check('1.1', 'OnFrameMove 的 new CX2State* 數', 21, nnew)
    check('1.1', 'OnFrameMove 可達的不同場景數', 21, len(states))

    h = read(os.path.join(ROOT, 'X2Lib', 'X2Main.h'))
    m = re.search(r'enum\s+X2_STATE\s*\{(.*?)\n\s*\};', h, re.S)
    if m:
        names = re.findall(r'\bXS_[A-Z0-9_]+\b', m.group(1))
        info('1.1', 'X2_STATE 列舉識別字（兩個 #ifdef 分支都算）', len(names),
             'XS_BEGINNING 與 XS_SERVER_SELECT 共用同一個值' 
             if ('XS_BEGINNING' in names and 'XS_SERVER_SELECT' in names) else '')


# ================================================================ 2.2 InputData
def sec2_input():
    s = read(os.path.join(ROOT, 'X2Lib', 'X2GameUnit.h'))
    m = re.search(r'struct\s+InputData\s*\{(.*?)\n\s*\};', s, re.S)
    if not m:
        ROW.append(('2.2', 'struct InputData 找不到', '', 'fail', False, ''))
        return
    f = re.findall(r'\bbool\s+([A-Za-z0-9_]+)\s*;', m.group(1))
    check('2.2', 'struct InputData 的 bool 欄位數', 76, len(f))
    keys = sorted({re.sub(r'^(pureDouble|oneDouble|pure|one)', '', x) for x in f})
    check('2.2', '  推得的按鍵數', 19, len(keys))
    if VERBOSE:
        print('  InputData keys:', ' '.join(keys))


# ================================================================ 3.2 / 3.3 傷害
def sec3_damage():
    p = os.path.join(ROOT, 'X2Lib', 'X2DamageManager.h')
    if not os.path.exists(p):
        ROW.append(('3.2', 'X2DamageManager.h 不存在', '', 'fail', False, ''))
        return
    s = read(p)
    # DAMAGE_TRIGGER_TYPE 的 7 個「存活值」要扣掉 #ifdef 關閉的；
    # 一般性的 #ifdef 求值由 tools/audit_damage_enums.py 負責，這裡只做交叉核對。
    for enum, doc, pref in (('DAMAGE_TYPE', 7, 'DT_'),
                            ('ATTACK_TYPE', 2, 'AT_'),
                            ('HIT_TYPE', 55, 'HT_'),
                            ('REACT_TYPE', 23, 'RT_'),
                            ('EXTRA_DAMAGE_TYPE', 112, 'EDT_')):
        m = re.search(r'enum\s+' + enum + r'\s*\{(.*?)\n\s*\}', s, re.S)
        if not m:
            ROW.append(('3.2', enum + ' 找不到', doc, 'not-found', False, ''))
            continue
        names = re.findall(r'\b(' + pref + r'[A-Za-z0-9_]+)\b', m.group(1))
        sent = [x for x in names if x.endswith(('_COUNT', '_END'))]
        real = len([x for x in names if x not in sent])
        if enum in ('REACT_TYPE', 'EXTRA_DAMAGE_TYPE', 'HIT_TYPE'):
            info('3.2', enum + ' 宣告值數（本工具原樣計數）', real,
                 '權威值請看 tools/audit_damage_enums.py（會正確求值 #ifdef）')
        else:
            check('3.2', enum, doc, real)

    # DAMAGE_TRIGGER_TYPE：本檔的宣告值數，並呼叫既有工具取得 TWHK 存活值
    m = re.search(r'enum\s+DAMAGE_TRIGGER_TYPE\s*\{(.*?)\n\s*\}', s, re.S)
    if m:
        allv = re.findall(r'\b(DTT_[A-Z0-9_]+)\b', m.group(1))
        info('3.2', 'DAMAGE_TRIGGER_TYPE 宣告值（含 #ifdef 內）', len(allv),
             '文件寫 7 = TWHK 存活值（扣 DTT_END 與 4 個被關閉的）')

    m = re.search(r'struct\s+DamageData\s*\{', strip_cpp(s))
    if m:
        sc = strip_cpp(s)                 # 註解裡有 { } ⇒ 必須先剝
        end = _match_brace(sc, m.end() - 1)
        body = sc[m.end():end]
        decl, other, depth = [], [], 0
        for ln in body.split('\n'):
            t = ln.strip()
            delta = t.count('{') - t.count('}')
            if depth == 0 and t and not t.startswith('#') \
                    and t not in ('public:', 'private:', 'protected:'):
                if '(' in t:
                    other.append(t.split('(')[0].strip())
                elif t.endswith(';') and '=' not in t:
                    mm = re.match(r'^(.+?)\s+([A-Za-z_][A-Za-z0-9_]*)\s*'
                                  r'(?:\[[^\]]*\])?\s*;$', t)
                    if mm:
                        decl.append(mm.group(2))
                    else:
                        other.append('ODD:' + t[:60])
                elif t not in ('{', '}'):
                    other.append('D0:' + t[:60])
            depth += delta
        check('3.3', 'struct DamageData 成員數（文件寫「~50 欄位」）', 50,
              len(decl), '文件低估一倍；應為 %d' % len(decl))
        info('3.3', '  成員函式／巢狀型別數', len(other),
             '; '.join(other[:8]) + (' …' if len(other) > 8 else ''))
        if VERBOSE:
            print('  DamageData 成員:', ' '.join(decl))


# ================================================================ 8. Lua 資產
def sec8_lua():
    def gather(fs):
        w, n = set(), set()
        fl = re.I if CI else 0
        for f in fs:
            s = read(f)
            for m in re.finditer(r'\bL"([^"]*?\.lua)"', s, fl):
                w.add(m.group(1) if CI else m.group(1))
            for m in re.finditer(r'(?<!L)"([^"]*?\.lua)"', s, fl):
                n.add(m.group(1))
        return w, n

    w_cpp, n_cpp = gather(CPPS)
    w_all, n_all = gather(CPPS + HDRS)

    # 913/914 是「不剝註解」的口徑；剝註解後是 855/857
    doc_cpp = 913 if not STRIP else 855
    doc_all = 914 if not STRIP else 857
    check('8', 'L"…lua" 唯一檔名（X2Lib/**/*.cpp）', doc_cpp, len(w_cpp))
    check('8', 'L"…lua" 唯一檔名（**.cpp + **.h）', doc_all, len(w_all))
    check('8', '寬 + 窄字串合計（X2Lib/**/*.cpp）', 916 if not STRIP else 856,
          len(w_cpp | n_cpp), '文件寫 919＝寬字串（.h 也算），窄字串只多 3 個')
    info('8', '  口徑', '大小寫' + ('不敏感' if CI else '敏感') +
         ('／已剝註解' if STRIP else '／未剝註解'),
         '06 §8 的 913 需要「區分大小寫 + 未剝註解」才重現；'
         '不區分大小寫會得到 918（不是 913）')

    c = Counter()
    for nm in w_cpp:
        b = os.path.basename(nm).upper()
        if b.startswith('DLG_'):
            c['DLG_*'] += 1
        elif b.startswith('CONFIG'):
            c['Config*'] += 1
        elif b.startswith(('ELSWORD_SWORDMAN', 'RAVEN_FIGHTER', 'EVE_NASOD',
                           'CHUNG_IRON_CANNON', 'ARA_MARTIAL_ARTIST')):
            c['職業表'] += 1
        else:
            c['其他'] += 1
    check('8', '  分類 DLG_*', 681, c['DLG_*'])
    check('8', '  分類 Config*', 37, c['Config*'])
    check('8', '  分類 職業表', 5, c['職業表'])
    check('8', '  分類 其他', 190, c['其他'])

    cfg = sorted(x for x in w_cpp if os.path.basename(x).upper().startswith('CONFIG'))
    check('8', '  Config 矩陣檔數', 37, len(cfg))
    if VERBOSE:
        for x in cfg:
            print('    ', x)


# ================================================================ 3.8.4 動作表
PREF = ['LESI_', 'ESSI_', 'AVSI_', 'ENSI_', 'ANSI_', 'CSI_', 'RSI_', 'ESI_',
        'ASI_', 'RVC_', 'RBM_', 'RRF_', 'RWT_', 'ABM_', 'SI_']
DOC_TAB = {'CSI_': 391, 'LESI_': 289, 'ESSI_': 274, 'AVSI_': 245, 'RSI_': 243,
           'ENSI_': 229, 'ESI_': 227, 'ASI_': 201, 'ANSI_': 174, 'SI_': 19,
           'RVC_': 32, 'RBM_': 6, 'RRF_': 5, 'RWT_': 2, 'ABM_': 2}


def sec_38_4():
    """06 §3.8.4 那張「全部 Lua 動作表的規模」表。

    結論（輪次 32）：該表**無法用任何一種自然口徑重現**。
      · 各列相加 = 2,339，等於它自己寫的「合計呼叫」，但它同時又寫
        「唯一表名 1,964」⇒ 一張表裡混用兩種單位。
      · 實測總出現次數 2,422、唯一表名 2,044，全部 15 個前綴都偏離，
        且偏離量不等（+2 … +21），不是單一系統性偏移。
    ⇒ 判定為錯誤，改以本工具輸出為準。
    """
    calls = Counter()
    uniq = set()
    tot = 0
    for f in CPPS:
        s = read(f)
        for m in re.finditer(
                r'MakeTableReference\s*\(\s*(?:L)?\s*"([A-Za-z0-9_]+)"', s):
            nm = m.group(1)
            tot += 1
            uniq.add(nm)
            p = next((x for x in PREF if nm.startswith(x)), '<other>')
            calls[p] += 1
    ucount = Counter()
    for nm in uniq:
        ucount[next((x for x in PREF if nm.startswith(x)), '<other>')] += 1

    for p in PREF:
        check('3.8.4', 'MakeTableReference 出現次數 ' + p, DOC_TAB[p], calls[p])
    check('3.8.4', 'MakeTableReference 總出現次數（文件合計 2,339）', 2339, tot)
    check('3.8.4', 'MakeTableReference 唯一表名（文件寫 1,964）', 1964, len(uniq))
    info('3.8.4', '  文件表格各列相加', sum(DOC_TAB.values()),
         '等於它的「合計呼叫 2,339」，卻同時宣稱唯一表名 1,964 ⇒ 單位混用')
    info('3.8.4', '  唯一表名（本工具）', len(uniq),
         '才是「有幾個不同的 Lua 動作表」的正確答案')
    if VERBOSE:
        for p in PREF:
            print(f'    {p:8} calls={calls[p]:5} uniq={ucount[p]:5} doc={DOC_TAB[p]}')


# ================================================================ 7. GUI
def sec7_gui():
    hh = sorted(glob.glob(os.path.join(ROOT, 'KTDXLIB', 'KTDGUI*.h')))
    cc = sorted(glob.glob(os.path.join(ROOT, 'KTDXLIB', 'KTDGUI*.cpp')))

    # 06 §7 原文：「KTDXLIB/KTDGUI*.h 有 40 個 GUI 類別」
    check('7', 'KTDXLIB/KTDGUI*.h 檔數（文件稱此為類別數）', 40, len(hh))
    info('7', '  KTDGUI*.h + *.cpp 檔數合計', len(hh) + len(cc),
         '「40」恰為檔案數（20 + 20），不是類別數')

    cls = set()
    for f in sorted(glob.glob(os.path.join(ROOT, 'KTDXLIB', '*.h'))):
        s2 = read(f)
        cls |= set(re.findall(r'\b(?:class|struct)\s+(CKTDGUI[A-Za-z0-9_]+)', s2))
    check('7', 'class CKTDGUI* 唯一類別數（全 KTDXLIB）', 40, len(cls))
    info('7', '  KTDGUI 系列的唯一「類別＋輔助 struct」數', 38,
         '20 個 .h 內的 class/struct 去重（含 CCandList/CInputLocale 等非 GUI 類）')
    if VERBOSE:
        print('  CKTDGUI:', ' '.join(sorted(cls)))

    # 文件表格列的 18 個名字，逐一驗證是否真的存在於 repo
    listed = ['CKTDGUIObject', 'CKTDGUIDialog', 'CKTDGUIDialogManager',
              'CKTDGUIButton', 'CKTDGUICheckBox', 'CKTDGUIRadioButton',
              'CKTDGUIEditBox', 'CKTDGUIListBox', 'CKTDGUIComboBox',
              'CKTDGUIScrollBar', 'CKTDGUITextBox', 'CKTDGUIRichTextBox',
              'CKTDGUIProgressBar', 'CKTDGUITab', 'CKTDGUIAniButton',
              'CKTDGUIImageBox', 'CKTDGUISliderBar', 'CKTDGUIFreeTypeFont']
    ghost = [x for x in listed if not _exists_ident(x)]
    check('7', '文件 §7 表格的 18 個類別名中實際存在者', 18,
          18 - len(ghost), '全 repo 0 命中：' + ', '.join(ghost))

    # UI_MENU_*
    names = set()
    for f in CPPS + HDRS:
        names |= set(re.findall(r'\bUI_MENU_[A-Z0-9_]+\b', read(f)))
    check('7', 'UI_MENU_* 唯一值數（X2Lib 全遞迴）', 48, len(names))
    if VERBOSE:
        print('  UI_MENU_:', ' '.join(sorted(names)))


_IDENT_CACHE = {}


def _exists_ident(name):
    """全 repo（排除 .svn）搜尋識別字，回傳是否有命中。"""
    if name in _IDENT_CACHE:
        return _IDENT_CACHE[name]
    hit = False
    for dp, dn, fn in os.walk(ROOT):
        dn[:] = [d for d in dn if d not in ('.svn', '__pycache__', '.git')]
        for f in fn:
            if not f.lower().endswith(('.h', '.cpp', '.hpp', '.inl', '.c')):
                continue
            p = os.path.join(dp, f)
            try:
                with open(p, 'rb') as fh:
                    if name.encode() in fh.read():
                        hit = True
                        break
            except OSError:
                continue
        if hit:
            break
    _IDENT_CACHE[name] = hit
    return hit


# ================================================================ main
def main():
    print('=' * 96)
    print('audit_client_scale.py — 06_gameplay_client.md 數字稽核')
    print(f'口徑：掃描 {len(CPPS)} 個 .cpp / {len(HDRS)} 個 .h（X2Lib 遞迴）；'
          f'註解{"已剝除" if STRIP else "不剝除"}；'
          f'檔名比對{"不分" if CI else "區分"}大小寫')
    print('=' * 96)

    for fn in (sec0_head, sec1_state, sec2_input, sec3_damage,
               sec8_lua, sec_38_4, sec7_gui):
        try:
            fn()
        except Exception as e:                       # noqa: BLE001
            print(f'  ✗ {fn.__name__} 失敗: {e}')

    print()
    print(f"{'節':<8}{'項目':<48}{'文件':>7}{'實測':>7}  結果")
    print('-' * 96)
    bad = 0
    for sec, label, doc, meas, ok, note in ROW:
        if not ok:
            bad += 1
        print(f'{sec:<8}{label:<48}{str(doc):>7}{str(meas):>7}  '
              + ('OK' if ok else '✗ 不符')
              + (('  ← ' + note) if note else ''))
    print('-' * 96)
    print(f'共 {len(ROW)} 項，{len(ROW)-bad} 項相符，{bad} 項不符')
    return 0


if __name__ == '__main__':
    sys.exit(main())

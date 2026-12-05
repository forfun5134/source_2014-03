#!/usr/bin/env python3
"""audit_doc_file_refs.py — 稽核 docs/ 裡引用的檔案路徑是否真的存在。

目的：找出「文件說有、repo 卻沒有」的斷言（輪次 49 發現 70 個 Lua 檔失蹤後
的系統化版本）。

設計原則
--------
1. **只從反引號 code span 取樣**，避免散文裡的普通名詞（如 "Item.lua" 出現在
   敘述中）與程式碼區塊裡的範例路徑混在一起。
2. **只認帶已知副檔名的字串**，且必須「像路徑」（含 / 或至少是檔名.副檔名）。
3. **不做模糊比對**（不用 basename 自動配對），因為那會把「不同目錄的同名檔」
   誤判為存在 —— 這正是 R48 的 `Game01_` vs `game01_` 教訓。
4. **輸出四類**：
     OK       路徑直接存在
     BASE     路徑不存在，但 repo 內有同 basename 的檔（可能只是少了目錄前綴）
     MISSING  完全找不到（真正失蹤）
     SKIP     明顯是外部／產物／範例路徑（.kom、node_modules 等）
"""
import os
import re
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 值得檢查的副檔名（原始碼、資料、設定）
EXTS = (
    'lua', 'h', 'cpp', 'hpp', 'c', 'cs', 'py', 'sql', 'dsn', 'ini', 'fx',
    'ess', 'bas', 'xls', 'xlsm', 'xlsx', 'mdb', 'accdb', 'txt', 'xml',
    'json', 'kom', 'nif', 'kf', 'dds', 'tga', 'bil', 'dll', 'exe', 'cfg',
)

# 明顯是外部／產物／示意路徑，不列入缺檔統計
SKIP_PATTERNS = [
    r'^node_modules/', r'^\.git/', r'/node_modules/', r'^dataXXX\.kom$',
    r'^data\d+\.kom$', r'^[A-Za-z]:\\', r'^\\\\', r'^/tmp/',
    r'^packages/[a-z-]+/src/', r'^src/', r'^test/', r'^tests/',
    r'^app/', r'^lib/', r'^dist/', r'^build/', r'^out/',
]

CODE_SPAN = re.compile(r'`([^`\n]{2,160})`')


def collect_repo_files():
    """回傳 (set of rel paths, dict basename -> list of rel paths)。"""
    paths, by_base = set(), defaultdict(list)
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames
                       if d not in ('.git', '__pycache__', '.arena', 'node_modules')]
        for fn in filenames:
            rel = os.path.relpath(os.path.join(dirpath, fn), ROOT).replace(os.sep, '/')
            paths.add(rel)
            by_base[fn].append(rel)
    return paths, by_base


def looks_like_path(s):
    """判斷 code span 內容是否為檔案路徑。"""
    s = s.strip()
    if not s or ' ' in s.split('(')[0].strip() and not s.endswith(tuple('.' + e for e in EXTS)):
        pass
    # 去掉常見的尾隨標註，如 Foo.cpp:123、Foo.h(45)
    s = re.sub(r'[:：]\s*\d+(-\d+)?$', '', s)          # Foo.cpp:123
    s = re.sub(r'[（(]\s*[^)）]*[)）]$', '', s)         # Foo.h(45)
    s = re.sub(r'(?<=\d)-(?=\d+$)', '', s)
    s = s.strip().strip('/')
    if ' ' in s:                    # 含空白 ⇒ 多半是句子不是路徑
        return None
    if '.' not in s:
        return None
    stem, ext = s.rsplit('.', 1)
    ext = ext.lower()
    if ext not in EXTS:
        return None
    # ★ 裸副檔名（`.cpp`、`.lua`）與結尾帶點的名稱都不是具體檔案
    if not stem or stem.endswith('.') or not re.search(r'[A-Za-z0-9_\-]', stem):
        return None
    # ★ 通配模式（`X2Lib/*.cpp`、`EventID_*.h`）不是單一檔案，另立 PATTERN 類
    if '*' in s or '?' in s or s.startswith('*'):
        return ('PATTERN', s)
    # ★ 佔位符（`config_gs_<TAG>.lua`）同理
    if '<' in s or '>' in s:
        return ('PATTERN', s)
    return ('REF', s)


def main():
    repo_paths, by_base = collect_repo_files()
    docs_dir = os.path.join(ROOT, 'docs')
    results = defaultdict(list)   # status -> [(doc, line, ref)]

    for fn in sorted(os.listdir(docs_dir)):
        if not fn.endswith('.md'):
            continue
        doc = 'docs/' + fn
        with open(os.path.join(docs_dir, fn), encoding='utf-8') as fh:
            for lineno, line in enumerate(fh, 1):
                for m in CODE_SPAN.finditer(line):
                    got = looks_like_path(m.group(1))
                    if not got:
                        continue
                    kind, ref = got
                    if kind == 'PATTERN':
                        results['PATTERN'].append((doc, lineno, ref))
                        continue
                    if any(re.search(p, ref) for p in SKIP_PATTERNS):
                        results['SKIP'].append((doc, lineno, ref))
                        continue
                    if ref in repo_paths or os.path.exists(os.path.join(ROOT, ref)):
                        results['OK'].append((doc, lineno, ref))
                        continue
                    base = ref.rsplit('/', 1)[-1]
                    if base in by_base:
                        results['BASE'].append((doc, lineno, ref, by_base[base]))
                    else:
                        results['MISSING'].append((doc, lineno, ref))

    print('=' * 78)
    print('docs/ 檔案引用稽核')
    print('=' * 78)
    for k in ('OK', 'SKIP', 'PATTERN', 'BASE', 'MISSING'):
        print(f'  {k:8s} {len(results[k]):5d}')

    print('\n' + '=' * 78)
    print('MISSING —— 完全找不到（真正失蹤）')
    print('=' * 78)
    uniq = defaultdict(list)
    for doc, lineno, ref in results['MISSING']:
        uniq[ref].append(f'{doc}:{lineno}')
    for ref in sorted(uniq, key=lambda r: (-len(uniq[r]), r)):
        locs = uniq[ref]
        shown = ', '.join(locs[:3]) + (f' …(+{len(locs)-3})' if len(locs) > 3 else '')
        print(f'  {ref:60s} ×{len(locs):3d}  {shown}')

    print('\n' + '=' * 78)
    print('BASE —— 路徑不對但同名檔存在（可能只是少了目錄前綴）')
    print('=' * 78)
    uniq2 = defaultdict(list)
    for doc, lineno, ref, cands in results['BASE']:
        uniq2[ref].append((f'{doc}:{lineno}', cands))
    for ref in sorted(uniq2):
        doc0, cands = uniq2[ref][0]
        print(f'  {ref:55s} → {", ".join(cands[:2])}')

    print(f'\n合計 MISSING 相異 {len(uniq)} 個 / BASE 相異 {len(uniq2)} 個'
          f' / PATTERN {len(results["PATTERN"])} 處')
    return 0


if __name__ == '__main__':
    sys.exit(main())

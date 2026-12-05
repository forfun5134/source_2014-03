#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""共用的檔案走訪器：統一排除版本控制與快取目錄。

輪次 29 建立。起因：repo 內有 **687 個 `.svn/` 目錄、1,780 個中繼檔**
（`entries` 687、`all-wcprops` 687、`dir-prop-base` 406）全部被 git 追蹤。
實測這些目錄內**沒有任何 `.cpp` / `.h` / `.lua`**，所以既有的量化斷言
尚未被污染；但 `entries` 是舊檔名清單，含 177 個檔提及 `.cpp`，
一旦有人寫「掃描所有檔案」的工具就會誤收。

本模組提供單一入口，讓所有工具用同一個排除規則，不必各自維護。

用法：
    from _repo_walk import walk_files, source_files

    for p in walk_files('.lua'):
        ...
    for p in source_files():     # .h / .cpp / .inl / .hpp
        ...
"""
import os
import glob

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 必須排除：版本控制、Python 快取、IDE 暫存
EXCLUDE_DIRS = {'.git', '.svn', '__pycache__', '.vs', '.mypy_cache', '.pytest_cache'}

SOURCE_EXTS = ('.h', '.cpp', '.inl', '.hpp', '.cxx')


def _excluded(path):
    parts = path.replace('\\', '/').split('/')
    return any(p in EXCLUDE_DIRS for p in parts)


def walk_files(*exts, subdir=''):
    """回傳符合副檔名的檔案（絕對路徑），已排除 EXCLUDE_DIRS。

    exts 可給 '.lua' 或多個；不給則回傳全部檔案。
    """
    base = os.path.join(ROOT, subdir) if subdir else ROOT
    out = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
        for fn in filenames:
            if exts and not fn.lower().endswith(tuple(e.lower() for e in exts)):
                continue
            full = os.path.join(dirpath, fn)
            if _excluded(os.path.relpath(full, ROOT)):
                continue
            out.append(full)
    return out


def source_files(subdir=''):
    """所有 C/C++ 原始碼檔（絕對路徑）。"""
    return walk_files(*SOURCE_EXTS, subdir=subdir)


def glob_files(pattern):
    """glob 版，同樣套用排除規則。pattern 相對於 repo 根。"""
    out = []
    for p in glob.glob(os.path.join(ROOT, pattern), recursive=True):
        if os.path.isfile(p) and not _excluded(os.path.relpath(p, ROOT)):
            out.append(p)
    return out


def rel(p):
    return os.path.relpath(p, ROOT)


if __name__ == '__main__':
    print('repo 根:', ROOT)
    print('全部檔案      :', len(walk_files()))
    print('.h/.cpp/inl   :', len(source_files()))
    print('.lua          :', len(walk_files('.lua')))
    print('.svn 中繼檔   :',
          len(glob.glob(os.path.join(ROOT, '**', '.svn', '*'), recursive=True)))

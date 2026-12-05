#!/usr/bin/env python3
"""客戶端渲染層的原始碼級驗證（給 09_webgpu_client.md 用）。

驗證四件 09 卷依賴的事實：
  1. 執行期到底載入哪個 .fx（XRenderer.fx 還是 XSkinRenderer.fx）
  2. C++ 要求的 technique 數 vs repo 內 .fx 實際提供的（缺哪幾個）
  3. 全 repo .fx 清單與各自的 technique 數
  4. KTDGManager 的 render state 陣列數與每組的生效 state 數

用法: python3 tools/audit_render_assertions.py
"""
import glob
import os
import re

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(BASE)

# 名稱結尾可能是數字（akRSICKTDXDeviceLayer0~5）⇒ 不能用 [a-zA-Z_]*，
# 那個正則會把 13 個數成 7 個。這是本工具存在的主要理由之一。
STATE_ARR_RE = re.compile(r'KState ([A-Za-z_][A-Za-z0-9_]*)\[\]\s*=\s*\{(.*?)\};', re.S)
STATE_ITEM_RE = re.compile(r'K(?:Render|Sampler)State\(')
TECH_RE = re.compile(r'^\s*technique\s+([A-Za-z0-9_]+)', re.M)


def load_path():
    """從 OnResetDevice() 取出真正的 LoadDataFile 目標與被註解掉的 D3DXCreateEffectFromFileA。"""
    p = 'KTDXLIB/KTDGXRenderer.cpp'
    src = open(p, encoding='cp949', errors='replace').read()
    i = src.index('CKTDGXRenderer::OnResetDevice')
    seg = src[i:i + 4000]
    live = re.findall(r'LoadDataFile\(\s*L"([^"]+)"\s*\)', seg)
    commented = re.findall(r'//.*D3DXCreateEffectFromFileA\([^,]*,\s*"([^"]+)"', seg)
    return live, commented


def technique_names():
    """C++ 端要求的所有 technique 名稱（s_akTechniqueNames）。"""
    src = open('KTDXLIB/KTDGXRenderer.cpp', encoding='cp949', errors='replace').read()
    i = src.index('s_akTechniqueNames[]')
    seg = src[i:src.index('};', i)]
    return re.findall(r'"([A-Z0-9_]+)"', seg)


def rt_end():
    src = open('KTDXLIB/KTDGXRenderer.h', encoding='cp949', errors='replace').read()
    m = re.search(r'enum\s+RENDER_TYPE\s*\{(.*?)\}', src, re.S)
    body = re.sub(r'//[^\n]*', '', m.group(1))
    # 只數「真正的列舉值」：有名稱且不是 RT_END
    names = [x.strip() for x in body.split(',') if x.strip()]
    vals = []
    for x in names:
        nm = x.split('=')[0].strip()
        if nm and nm != 'RT_END':
            vals.append(nm)
    return vals, 'RT_END' in body


def fx_files():
    out = []
    for f in sorted(glob.glob('**/*.fx', recursive=True)):
        if '.git' in f:
            continue
        try:
            body = open(f, encoding='latin-1', errors='replace').read()
        except OSError:
            continue
        out.append((f, TECH_RE.findall(body)))
    return out


def state_arrays():
    src = open('KTDXLIB/KTDGManager.cpp', encoding='cp949', errors='replace').read()
    rows = []
    for m in STATE_ARR_RE.finditer(src):
        name, body = m.group(1), m.group(2)
        line = src[:m.start()].count('\n') + 1
        live_body = re.sub(r'//[^\n]*', '', body)
        dead_body = ''.join(re.findall(r'//[^\n]*', body))
        rows.append((line, name, len(STATE_ITEM_RE.findall(live_body)),
                     len(STATE_ITEM_RE.findall(dead_body))))
    return rows


if __name__ == '__main__':
    live, commented = load_path()
    print('=== 1. 執行期載入路徑（KTDGXRenderer.cpp:OnResetDevice）')
    print(f'  生效的 LoadDataFile      : {live}')
    print(f'  被註解掉的 .fx 載入      : {commented}')

    req = technique_names()
    print(f'\n=== 2. technique：C++ 要求 {len(req)} 個')
    fxs = fx_files()
    xr = [n for f, n in fxs if f.endswith('X2Viewer/dat/System/FX/XRenderer.fx')]
    have = xr[0] if xr else []
    print(f'  repo 內 XRenderer.fx 提供 : {len(have)} 個')
    miss = [n for n in req if n not in have]
    extra = [n for n in have if n not in req]
    print(f'  C++ 要但 .fx 沒有（{len(miss)}）: {miss}')
    print(f'  .fx 有但 C++ 沒登記（{len(extra)}）: {extra}')
    vals, has_end = rt_end()
    print(f'  RENDER_TYPE 列舉值 {len(vals)} 個，含 RT_END 哨兵: {has_end}')

    print(f'\n=== 3. 全 repo .fx（{len(fxs)} 個）')
    for f, n in fxs:
        print(f'  {len(n):2d}  {f}')

    print('\n=== 4. KTDGManager.cpp 的 render state 陣列')
    rows = state_arrays()
    for line, name, l, d in rows:
        print(f'  :{line:<4d} {name:32s} 生效 {l:2d}  註解 {d}')
    print(f'  陣列 {len(rows)} 個；生效 state 合計 {sum(r[2] for r in rows)}；註解合計 {sum(r[3] for r in rows)}')
    total = 0
    for f in glob.glob('**/*.cpp', recursive=True):
        if '.git' in f:
            continue
        total += len(re.findall(r'KState [A-Za-z_][A-Za-z0-9_]*\[\]', open(f, encoding='latin-1', errors='replace').read()))
    print(f'  全 repo 同類陣列總數：{total}')

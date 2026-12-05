# 09 — WebGPU 客戶端

本卷是「用 WebGPU 重寫 `x2.exe`」的實作規格：技術選型、渲染架構、
資產執行期解碼、狀態機移植、以及與 DX9 版的逐項對照。

前置：`04_assets.md`（格式）、`06_gameplay_client.md`（邏輯）。

---

## 0. 不可妥協的技術決策

| 決策 | 理由 |
|---|---|
| **執行期直讀 `.kom` v0.3**（不預轉） | 使用者明確要求；也讓資產更新只需換 KOM |
| **保留原始 ID 與數值** | 協定、DB、EventID 全部依賴 |
| **desktop-first**（Chrome/Edge 113+） | WebGPU 在 Safari/Firefox 仍落後；不為它們降級功能 |
| **Web Worker 解壓/解碼** | KOM 解壓（zlib）與網格解析會卡主執行緒 |
| **單一 render pass 為主** | 卡通著色只有 2–3 個 pass，不需要複雜的 pass graph |
| **不做 WASM 移植既有 C++** | 保留 DX9 的 C++ 在瀏覽器無意義（見 §12） |

---

## 1. 技術棧

```
┌─────────────────────────────────────────────────────┐
│  應用層                                              │
│  TypeScript 5.x + Vite（dev）/ esbuild（prod）        │
├─────────────────────────────────────────────────────┤
│  框架                                                │
│  · 狀態管理：自製（Scene 樹 + EventBus），不用 React  │
│  · UI：HTML/CSS overlay（自製輕量元件）+ WebGPU sprite │
├─────────────────────────────────────────────────────┤
│  渲染                                                │
│  · 原生 WebGPU API（不引入 three.js / babylon.js）    │
│  · 自製 WGSL（由 XSkinRenderer.fx 手工翻譯）          │
├─────────────────────────────────────────────────────┤
│  資產                                                │
│  · KOM 讀取：自製                                    │
│  · zlib：`fflate`（純 JS，快）                        │
│  · 紋理：`createImageBitmap`（瀏覽器內建）            │
│  · 音效：WebAudio + `AudioWorklet`                   │
├─────────────────────────────────────────────────────┤
│  網路                                                │
│  · WebSocket（TCP 等價）                              │
│  · WebTransport / WebRTC DataChannel（UDP 等價）      │
├─────────────────────────────────────────────────────┤
│  儲存                                                │
│  · IndexedDB（KOM 片段快取、設定）                     │
│  · OPFS（Optional：完整 KOM 快取）                     │
└─────────────────────────────────────────────────────┘
```

**為什麼不用 three.js**：艾爾之光的渲染有非常特定的需求（卡通階梯光照、
反向剔除黑邊、20 骨骼 palette、`.xet` 貼圖變換矩陣、線性地圖碰撞），
用框架反而要「繞過」它。自製管線約 3,000 行，比「框架 + 客製」少。

---

## 2. 啟動流程

```
1. index.html 載入 → 顯示 loading
2. navigator.gpu.requestAdapter() → requestDevice()
   · 無 WebGPU → 顯示「請使用 Chrome/Edge 113+」
3. 建立 canvas + configure({ format: 'bgra8unorm', alphaMode: 'opaque' })
4. 啟動 3 個 Worker：
      · asset-worker   （KOM 解壓 + 解析）
      · decode-worker  （紋理解碼、音訊解碼）
      · lua-worker     （Lua → JSON，僅開發期；生產用預轉 JSON）
5. 從 IndexedDB 讀取「KOM 索引快取」（若有）
6. fetch HEAD 每個 dataNNN.kom → 比對 ETag/Last-Modified
   · 有變化 → 重新抓 header + XML 清單
7. 進入 XS_START_UP
```

### 2.1 為什麼「不」一次抓完 3 GB

資產庫是 173 個 `.kom`、共 3.01 GB。但 KOM 的 header（XML 清單）只有幾百 KB。

```ts
// 只抓 header：HTTP Range 請求
async function fetchKomHeader(url: string): Promise<KomHeader> {
  const head = await fetch(url, { headers: { Range: 'bytes=0-71' } });
  const buf = new Uint8Array(await head.arrayBuffer());
  // 52 bytes magic + 5 × u32
  const view = new DataView(buf.buffer);
  const fileCount = view.getUint32(52, true);
  const headerSize = view.getUint32(68, true);

  const xmlRes = await fetch(url, { headers: { Range: `bytes=72-${72 + headerSize - 1}` } });
  const xml = new TextDecoder('utf-8').decode(await xmlRes.arrayBuffer());
  return { fileCount, headerSize, xml: parseKomXml(xml) };
}
```

⚠️ **需要伺服器支援 `Range`**（`Bun.serve` 與大多數 CDN 都支援；見 §7.4）。

### 2.2 延遲載入策略

| 階段 | 載入 | 大小 |
|---|---|---|
| 登入畫面 | `dataINT.kom` 的 UI 部分 + 字型 | ~15 MB |
| 選角 | 各角色的 `KSM` + 待機動畫 | ~5 MB/角色 |
| 進入村莊 | 該村莊的 `.x` 地形 + 貼圖 + `FieldData.lua` | ~40 MB |
| 進副本 | 該副本的地形 + 怪物 KSM | ~60 MB |
| 戰鬥中 | 技能特效（`Effect_*`）按需 | 串流 |

⇒ **首次可操作（村莊）≈ 60 MB**，不是 3 GB。

---

## 3. 渲染架構

### 3.1 整體結構

```
Renderer
 ├─ DeviceContext      （adapter/device/queue/limits）
 ├─ ResourceCache      （GPUBuffer/GPUTexture/GPUSampler 的 key→值 快取）
 ├─ PipelineCache      （key 為 technique+頂點格式+混合狀態）
 ├─ FrameGraph         （簡化的 pass 順序）
 │    ├─ ShadowPass（可選，關閉時省 30%）
 │    ├─ MainPass
 │    │    ├─ OpaqueList      （地形、角色、怪物）
 │    │    ├─ CartoonEdgeList （黑邊，反向剔除）
 │    │    └─ TransparentList （特效）
 │    └─ UIPass         （世界內 UI：血條、傷害數字）
 └─ Present
```

### 3.1.1 ⚠️ 管線必須以 **19 個 technique** 為 key（不是 repo 內 `.fx` 的 14 個）

**這是重寫時最容易少做一半的地方。** 執行期載入的 `XRenderer.fx` **不在 repo 內**
（它在 `dataXXX.kom` 裡），repo 內的 `X2Viewer/dat/System/FX/XRenderer.fx` 只是
**除錯用的部分副本，只有 14 個 technique**。真正的數量來自 C++ 端：

```cpp
// KTDXLIB/KTDGXRenderer.cpp:1193-1199 — 載入特效時「逐一」取得每個 technique
for( int i = 0; i < RT_END; i++ ) {
    m_ahTechniques[ i ] = m_pEffect->GetTechniqueByName(
        CKTDGXRenderer::GetRenderTypeTechniqueName( CKTDGXRenderer::RENDER_TYPE( i ) ) );
    ASSERT( m_ahTechniques[ i ] != NULL );      // ★ 任何一個取不到就 assert
}
```

> ✅ **輪次 50 驗證 —— 這段的三個數字全部正確，而且比文件寫的更硬**：
>
> 1. **19 不是數出來的，是被編譯器強制的**。
>    `KTDXLIB/KTDGXRenderer.cpp:23-44` 有 `s_akTechniqueNames[]` 表格，
>    **逐條列出 19 個 `{ RT_*, "NAME" }`**；緊接著 `:46` 是
>    `BOOST_STATIC_ASSERT( ARRAY_SIZE( s_akTechniqueNames ) == RT_END );`
>    ⇒ **表格長度與 `RT_END` 不一致就編譯不過**。所以 `RT_END == 19` 是
>    **編譯期保證**，不是估計值。
> 2. **`X2Viewer/dat/System/FX/XRenderer.fx` 確實只有 14 個 technique**（`grep -c '^technique'`）。
> 3. **缺的 5 個正是 `ADD_CARTOON`／`ADD_CARTOON_BLACK_EDGE`／`ADD_CARTOON_COLOR_EDGE`／
>    `CARTOON_FADE`／`CARTOON_FADE_NONTEX`** —— 與 §3.1.2 的清單完全一致。
>
> ⚠️ **但 repo 內有「第二份」`XRenderer.fx`，文件沒提**：
>
> | 檔案 | 行數 | technique 數 |
> |---|---|---|
> | `X2Viewer/dat/System/FX/XRenderer.fx` | 563 | **14** |
> | `XFileCompare/Resource/System/FX/XRenderer.fx` | 532 | **12**（少了 `BLACK_EDGE`／`COLOR_EDGE`） |
>
> ⇒ **兩份副本都不完整，且彼此不一致**。看到「repo 內 `.fx` 有幾個 technique」
> 這種說法時，**必須指明是哪一份**。
>
> 📐 全 repo 的 `.fx` 共 **11 個 / 3,685 行**（含 `KOGSkinMesh/CustomUI.fx`、
> `X2/Media/UI/DXUTShared.fx` 等**與渲染器無關**的檔案），
> 而 `X2Viewer/dat/System/FX/` 那 3 個剛好是 **563 + 138 + 946 = 1,647 行** ✅
> —— 這是「3 個 / 1,647 行」這個數字的正確範圍。

`RENDER_TYPE`（`KTDGXRenderer.h:8-36`）共 **19** 個值，名稱表在 `KTDGXRenderer.cpp:16-52`：

| # | 列舉 | technique 名稱 | 混合相關 |
|---|---|---|---|
| 0 | `RT_REAL_COLOR` | `REAL_COLOR` | 不透明 |
| 1 | `RT_CARTOON_BLACK_EDGE` | `CARTOON_BLACK_EDGE` | 2 pass：本體 + 黑邊 |
| 2 | `RT_CARTOON_COLOR_EDGE` | `CARTOON_COLOR_EDGE` | 2 pass：本體 + 彩色邊 |
| 3 | `RT_CARTOON` | `CARTOON` | 不透明（toon ramp） |
| 4 | `RT_ADD_CARTOON_BLACK_EDGE` | `ADD_CARTOON_BLACK_EDGE` | **加法** + 黑邊 |
| 5 | `RT_ADD_CARTOON_COLOR_EDGE` | `ADD_CARTOON_COLOR_EDGE` | **加法** + 彩邊 |
| 6 | `RT_ADD_CARTOON` | `ADD_CARTOON` | **加法** |
| 7 | `RT_BLACK_EDGE` | `BLACK_EDGE` | `{zero,zero}`、`CullMode=CW` |
| 8 | `RT_COLOR_EDGE` | `COLOR_EDGE` | `{zero,zero}`、`CullMode=CW`、彩色 |
| 9-16 | `RT_LIGHT_FLOW_WORLD_X/Y/Z/POINT`、`RT_LIGHT_FLOW_LOCAL_X/Y/Z/POINT` | 同名 | `SrcAlpha` / **`DestAlpha`** |
| 17 | `RT_CARTOON_FADE` | `CARTOON_FADE` | **淡出**（靠 `g_Color.a`，非 blend state） |
| 18 | `RT_CARTOON_FADE_NONTEX` | `CARTOON_FADE_NONTEX` | **淡出**、無貼圖 |

**必須照抄的三組語意**：

1. **`ADD_CARTOON*`（4/5/6）是加法混合**，用於發光／能量體／Buff 光環。
   ⚠️ **三者的參數設定與 `CARTOON` 完全相同**（`KTDGXRenderer.cpp:498-499` 共用同一個 `case`），
   差別**只在 `.fx` 內的 `pass` blend state**。⇒ WebGPU 的 pipeline **必須分成兩條**
   （`ADD_CARTOON` 一條加法、`CARTOON` 一條不透明），不能因為「C++ 參數一樣」就合併。
   WebGPU 對應 `{ srcFactor:'src-alpha', dstFactor:'one', operation:'add' }`。
   若誤做成一般 alpha 混合，所有發光效果會變成灰濁色塊。
   （`ADD_CARTOON_BLACK_EDGE` / `ADD_CARTOON_COLOR_EDGE` 同理：本體加法 + 第二個 pass 黑邊/彩邊。）
2. **`CARTOON_FADE*`（17/18）的「淡出」是靠 `g_Color` 的 alpha，不是靠 technique 的 blend state。**
   ⚠️ 這點很容易寫錯：`KTDGXRenderer.cpp:418-420` 把 `RT_REAL_COLOR`、
   `RT_CARTOON_FADE`、`RT_CARTOON_FADE_NONTEX` **歸在同一個 `case` 分支**，
   只呼叫 `SetColor(InRenderParam_.color)` —— 三者**共用同一組 render state**（`akStates`，不透明）。
   差別只在 `XRenderer.fx` 內部的 pixel shader 是否把 `g_Color.a` 乘進輸出。
   ⇒ **不要**替 `CARTOON_FADE*` 另外配一個 alpha-blend 管線；要改成
   「同一條不透明管線 + uniform `color.a`」，否則會多出排序問題與深度衝突。
   使用的客戶端位置：`X2GUNPC.cpp:23433`、`X2GUUser.cpp:6936`、
   `X2GUArme_VioletMage.cpp:19748`、`X2GUChung.cpp:21668`。
   **repo 內的 `.fx` 副本沒有這兩個 technique** —— 只看 repo 會漏掉。
3. **`LIGHT_FLOW_*`（9-16）用 `DestAlpha` 當目標因子**（`D3DBLEND_DESTALPHA`），
   不是 `InvSrcAlpha`。這 8 個是「光流沿軸向掃過」的效果（世界座標系 4 個 + 模型局部座標系 4 個）。

**WebGPU 的 pipeline key 必須包含**：

```ts
interface PipelineKey {
  technique: RenderTechnique;   // 19 個值
  vertexFormat: 'skinned' | 'static' | 'terrain' | 'sprite';
  numBones: 0 | 1 | 2 | 3 | 4;  // 見 §3.3 的 vsArray[5]
  cartoonTexType: number;       // CTT_*，10 個（§3.4）
  blend: BlendMode;             // technique 已決定，但 ADD_* 與非 ADD_* 必須分開 → 保留在 key 內以防日後擴充
  cullMode: 'none' | 'front' | 'back';
  // ⚠️ 同一 technique 的不同 edge 色（BLACK / COLOR）已是不同 technique，不需再入 key
  depthWrite: boolean;
  alphaTest: boolean;
}
```

⇒ 理論上限 `19 × 4 × 5 × 10 = 3,800` 個管線，但實際常用組合約 **120–160 個**
（`LIGHT_FLOW_*` 只用 terrain/static、`CARTOON_FADE*` 不用 numBones=0）。
**啟動時先建立這 19 個 technique 的「代表管線」，其餘按需建立**，
並在 `PipelineCache` 中以完整的 `PipelineKey` 為 key —— **不要**只用 `technique` 當 key。

**驗收方式**：載入任一角色 KSM 並遍歷所有 `RenderParam.renderType`，
斷言 `GetTechniqueByName` 等價的查表在 19 個值上都回傳非 null。
少一個就會在 `ASSERT( m_ahTechniques[i] != NULL )` 對應處整個渲染器載入失敗。

#### 3.1.2 載入路徑與缺 5 個 technique 的後果（輪次 19 原始碼驗證）

**A 級證據：執行期確實載入 `XRenderer.fx`**
（`KTDXLIB/KTDGXRenderer.cpp:1156`）：

```cpp
Info = g_pKTDXApp->GetDeviceManager()->GetMassFileManager()->LoadDataFile( L"XRenderer.fx" );
if( Info == NULL ) { ErrorLogMsg( KEM_ERROR49, "XRenderer.fx" ); return E_FAIL; }
```

同一個 `OnResetDevice()` 內，`XSkinRenderer.fx` 那行是**被註解掉的**（`:1168`、`:1181`）：

```cpp
//if(FAILED(hr = D3DXCreateEffectFromFileA( g_pKTDXApp->GetDevice(), "dat/System/FX/XSkinRenderer.fx",
```

⇒ `XSkinRenderer.fx` 只是除錯殘留，**不參與執行期**。這一點先前標為 B 級，現已可升為 **A 級**。

**C++ 要求 19 個、repo 內 `.fx` 只有 14 個 —— 精確差異**：

| C++ 要求但 `.fx` 沒有 | 影響 |
|---|---|
| `ADD_CARTOON` | 加法混合的卡通著色（發光/能量體） |
| `ADD_CARTOON_BLACK_EDGE` | 加法 + 黑邊 |
| `ADD_CARTOON_COLOR_EDGE` | 加法 + 彩邊 |
| `CARTOON_FADE` | 淡出 |
| `CARTOON_FADE_NONTEX` | 淡出、無貼圖 |

反向不成立：`.fx` 有的 14 個**全部**都在 C++ 的名稱表內（`extra` 集合為空）。

**序號驗證**：`s_akTechniqueNames[]` 的 19 筆順序與 §3.1.1 的表格**逐項一致**
（0 `REAL_COLOR` … 18 `CARTOON_FADE_NONTEX`），且同一個函式內有
`BOOST_STATIC_ASSERT( ARRAY_SIZE(s_akTechniqueNames) == RT_END )`
⇒ 增刪任何一個 `RENDER_TYPE` 都會**編譯失敗**，不是靠人工同步。

⇒ 這正好反向印證了 §3.1.1 的說法：「repo 內的 `.fx` 是部分副本」。
**缺的 5 個全是「加法混合」與「淡出」這兩類** —— 都是 blend state 相關，
所以最可能在某次 `.fx` 改版時被單獨掉隊。

**失敗模式（必須照抄這個行為，不能「寬容處理」）**：

```cpp
// KTDGXRenderer.cpp:1195-1199
for( int i = 0; i < RT_END; i++ ) {
    m_ahTechniques[i] = m_pEffect->GetTechniqueByName( GetRenderTypeTechniqueName( RENDER_TYPE(i) ) );
    ASSERT( m_ahTechniques[i] != NULL );     // ← 缺任何一個就這裡爆
}
```

| 建置型態 | 行為 |
|---|---|
| `_IN_HOUSE_`（Debug，有 `pErr` 傾印） | `ASSERT` 觸發 ⇒ **渲染器初始化失敗**，並 `MessageBoxA` 印出 effect 編譯錯誤 |
| Release | `ASSERT` 是空巨集 ⇒ 只把 handle 存成 `NULL`，**靜默**；之後 `SetTechnique(nullptr)` 失敗 |

⇒ **WebGPU 重寫時不要在啟動期一次建滿 19 條管線然後靜默跳過缺的**。
要建立「technique 清單 → 已編譯 WGSL 模組」的**顯式對帳表**，
缺任何一條就在啟動期直接報錯，否則會重現 Release 的靜默失敗。

**repo 內 `.fx` 的完整清單（避免再次誤引用）**：

| 檔案 | technique 數 | 是否參與執行期 |
|---|---|---|
| `X2Viewer/dat/System/FX/XRenderer.fx` | **14** | ❌ 只是除錯副本（執行期從 `.kom` 載入） |
| `X2Viewer/dat/System/FX/XSkinRenderer.fx` | 14 | ❌ 載入程式碼被註解掉 |
| `X2Viewer/dat/System/FX/GCSkin.fx` | 2（`GC_SKIN_TECH`、`GC_OUTLINE_TECH`） | ❌ 屬 `KOGSkinMesh` 工具 |
| `XFileCompare/Resource/System/FX/XRenderer.fx` | 12 | ❌ 比對工具用的舊版 |
| `XFileCompare/Resource/System/FX/XSkinRenderer.fx` | 12 | ❌ 同上 |
| `XFileCompare/Resource/System/FX/GCSkin.fx` | 2 | ❌ 同上 |

⇒ 全 repo 共 **11 個 `.fx`**，其中與執行期相關的**只有 1 個，而且不在 repo 內**。
`XFileCompare/` 的那兩份是 **12** 個 technique（比 `X2Viewer/` 少 2 個），
可當作「改版歷史」的旁證，但**不能當規格**。

#### 3.1.3 render state 的真實數量（訂正「13 presets」）

`11_audit.md` 舊版寫「`KTDGManager` 13 presets」。**「13」是對的，但「presets」是錯的**——
它們是 **13 個 render state 陣列**，不是 13 個材質預設。精確清單（`KTDXLIB/KTDGManager.cpp`）：

| # | 行 | 陣列名 | 生效 state 數 | 註解掉的 |
|---|---|---|---|---|
| 1 | 5 | `akStates` | 12 | 2 |
| 2 | 24 | `akRSICKTDXDeviceTexture` | 9 | 0 |
| 3 | 44 | `akRSICKTDGSlashTrace` | 4 | 0 |
| 4 | 57 | `akRSICKTDGTexturedSlashTrace` | 7 | 1 |
| 5 | 87 | `akRSICKTDGLineMap` | 2 | 5 |
| 6 | 107 | `akRSICKTDGPlanShadow` | 2 | 0 |
| 7 | 114 | `akRSICKTDGUIDialog` | 4 | 0 |
| 8 | 133 | `akRSICKTDXDeviceLayer0` | 7 | 0 |
| 9 | 152 | `akRSICKTDXDeviceLayer1` | 7 | 0 |
| 10 | 171 | `akRSICKTDXDeviceLayer2` | 8 | 0 |
| 11 | 191 | `akRSICKTDXDeviceLayer3` | 8 | 0 |
| 12 | 207 | `akRSICKTDXDeviceLayer4` | 7 | 0 |
| 13 | 222 | `akRSICKTDXDeviceLayer5` | 7 | 0 |
| | | **合計** | **84** | **8** |

⚠️ 「生效 state 數」必須逐 `KRenderState(` / `KSamplerState(` **出現次數**算，
不能數「行數」—— 有些一行寫兩條。先前用行數算會把 `akRSICKTDGLineMap` 算成 8，
實際只有 2 條（另 5 條註解）。

**全 repo**同類陣列共 **34 個**（`KTDGManager.cpp` 13、`KTDGParticleSystem.cpp` 4、
字型 4、`X2Lib/` 8、`KTDXLIB/` 其他 5 個）。

⚠️ **求這個數字時的正則陷阱**：用 `CKTDGStateManager::KState [a-zA-Z_]*\[\]` 只會數到 **7 個**，
因為 `akRSICKTDXDeviceLayer0~5` 的**名稱結尾是數字**，`[a-zA-Z_]*` 匹配不到。
正確寫法是 `[A-Za-z_][A-Za-z0-9_]*`。
**這個坑同時影響兩個數字**：`KTDGManager.cpp` 由 7 → **13**、全 repo 由 28 → **34**。

**最基本的 `akStates[]`（`KTDGManager.cpp:5-21`）實測 12 條生效、2 條註解**：

```cpp
static const CKTDGStateManager::KState akStates[] = {
    KRenderState( D3DRS_LIGHTING,        FALSE ),
    KRenderState( D3DRS_SPECULARENABLE,  FALSE ),
    KRenderState( D3DRS_ALPHABLENDENABLE,FALSE ),
    KRenderState( D3DRS_ALPHATESTENABLE, TRUE  ),
    //KRenderState( D3DRS_ALPHAREF,      0x00000001 ),   ← 註解
    //KRenderState( D3DRS_ALPHAFUNC,     D3DCMP_GREATER ), ← 註解
    KRenderState( D3DRS_ZENABLE,         TRUE  ),
    KRenderState( D3DRS_ZWRITEENABLE,    TRUE  ),
    KRenderState( D3DRS_CULLMODE,        D3DCULL_CCW ),
    KRenderState( D3DRS_SRCBLEND,        D3DBLEND_SRCALPHA ),
    KRenderState( D3DRS_DESTBLEND,       D3DBLEND_INVSRCALPHA ),
    KSamplerState( 0, D3DSAMP_MINFILTER, D3DTEXF_LINEAR ),
    KSamplerState( 0, D3DSAMP_MAGFILTER, D3DTEXF_LINEAR ),
    KSamplerState( 0, D3DSAMP_MIPFILTER, D3DTEXF_LINEAR ),
};
```

⚠️ **`ALPHAREF` / `ALPHAFUNC` 被註解掉**是重要事實：alpha test 只開 `ALPHATESTENABLE`，
**參考值走預設**。WebGPU 沒有隱含的 alpha test，重寫時必須**明確指定 `alphaCompare` 的閾值**，
否則透明貼圖（樹葉、頭髮）邊緣會與舊版不同。

### 3.2 頂點格式（對應 `VS_INPUT`）

```ts
// 一個 skinned mesh 的頂點 = 48 bytes
// ★ 佈局由 D3DFVF_XYZB4|NORMAL|TEX1|LASTBETA_UBYTE4 決定（KTDXDeviceXSkinMesh.cpp:2190/2300），
//   不是由 shader 的 struct 順序決定。D3DX 的 FVF 打包順序是
//   POSITION → β1..β4（最後一個 β 是 LASTBETA_UBYTE4）→ NORMAL → TEX0。
const VERTEX_LAYOUT: GPUVertexBufferLayout = {
  arrayStride: 48,
  attributes: [
    { shaderLocation: 0, offset: 0,  format: 'float32x3' }, // POSITION      (12 B)
    { shaderLocation: 1, offset: 12, format: 'float32x3' }, // BLENDWEIGHT β1..β3 (12 B)
    { shaderLocation: 2, offset: 24, format: 'unorm8x4' },  // BLENDINDICES = β4 (4 B)
    { shaderLocation: 3, offset: 28, format: 'float32x3' }, // NORMAL        (12 B)
    { shaderLocation: 4, offset: 40, format: 'float32x2' }, // TEXCOORD0     (8 B)
  ],
};
```

### 3.2.1 頂點佈局的推導（`D3DFVF_XYZB4 | NORMAL | TEX1 | LASTBETA_UBYTE4`）

| 偏移 | 大小 | 語意 | 來源 |
|---|---|---|---|
| 0 | 12 | `POSITION` (`float3`) | `XYZ` |
| 12 | 12 | `BLENDWEIGHT` β1, β2, β3 (`float3`) | `B4` 的前 3 個 β |
| **24** | **4** | **`BLENDINDICES`（第 4 個 β）** (`UBYTE4`) | `LASTBETA_UBYTE4` |
| 28 | 12 | `NORMAL` (`float3`) | `NORMAL` |
| 40 | 8 | `TEXCOORD0` (`float2`) | `TEX1` |
| **合計** | **48** | | |

三個容易搞錯的點：

1. **`BLENDINDICES` 夾在 `BLENDWEIGHT` 與 `NORMAL` 之間**，不是放在最後。
   因為 `LASTBETA_UBYTE4` 的意義是「**β 序列的最後一個**改用 UBYTE4」，
   而 β 序列在 FVF 中緊接 `POSITION` 之後。
2. **`BlendWeights` 只有 3 個 `float`，但 β 有 4 個** —— 第 4 個 β 就是 `BLENDINDICES` 的位置。
   這與 §3.3 `VS_Skin()` 的「`fLastWeight = 1 - Σ前3`」完全對應：
   shader 把第 4 根的權重算出來，而不是從頂點讀。
3. **`.x` 原始檔的宣告順序不同**（`XSkinRenderer.fx` 的 `VS_INPUT` 寫的是
   `Pos, BlendWeights, BlendIndices, Normal, Tex0`——與上表一致，
   但 `XRenderer.fx` 的非骨骼版是 `Pos, Normal, Diffuse, Tex0`）。
   HLSL 的語意綁定是**依 semantic 名稱**，不是 struct 順序，
   所以兩份 `.fx` 都能吃同一份 vertex buffer（非骨骼版只是忽略 BLEND* 欄位）。

#### `BlendIndices` 的位元組順序（**必須在匯入期處理，不能在 GPU 端處理**）

`KTDXLIB/KTDXDeviceXSkinMesh.cpp:2395-2402` 有一段**強制改寫**宣告的程式碼：

```cpp
pDeclCur = pDecl;
while( pDeclCur->Stream != 0xff ) {
    if( ( pDeclCur->Usage == D3DDECLUSAGE_BLENDINDICES ) && ( pDeclCur->UsageIndex == 0 ) )
        pDeclCur->Type = D3DDECLTYPE_D3DCOLOR;      // ← 一律改成 D3DCOLOR
    pDeclCur++;
}
this->MeshData.pMesh->UpdateSemantics( pDecl );
```

**為什麼要改成 `D3DCOLOR`**：因為 shader 裡用 `D3DCOLORtoUBYTE4()` 還原索引（§3.3 的 `VS_Skin`）。
`D3DCOLOR` 在記憶體中是 `A8R8G8B8`（**little-endian 讀出來是 `B,G,R,A`**），
`D3DCOLORtoUBYTE4` 會再把它反轉成 `(B,G,R,A)` → `float4` → `int4`。
⇒ 兩次反轉剛好還原成 `.x` = 第 0 根骨骼。**但這是「兩次交換」的巧合**，不能只看其中一次。

**新架構的處理（重要）**：

- WebGPU 的 `'unorm8x4'` 是**逐位元組照順序**讀（`x` = `byte[0]`），**沒有** `D3DCOLORtoUBYTE4` 的反轉。
- 所以若直接把 `D3DCOLOR` 佈局的記憶體丟給 `unorm8x4`，得到的是 `B,G,R,A` 的**反向順序**。
- 正確做法：**在匯入期把 4 個位元組依 `D3DCOLORtoUBYTE4` 的定義重排一次**，
  之後 GPU 端就只要單純 `unorm8x4` → `vec4<u32>`：

```ts
// 匯入期（x2tool 或 KomMemberReader 的解碼步驟）
// D3DCOLOR 記憶體 = [B, G, R, A]；D3DCOLORtoUBYTE4 產生 (B,G,R,A) 對應到 .x,.y,.z,.w
// 也就是「第 0 根骨骼 = byte[0]」，兩次反轉抵銷 ⇒ 直接照記憶體順序讀即可。
// ⚠️ 但必須在 Shader 端確認：unorm8x4 給的 x,y,z,w 就是 (B,G,R,A)，
//    與 D3DCOLORtoUBYTE4 的輸出「同序」⇒ 不需要再重排。
function decodeJointIndices(raw: Uint8Array /* A8R8G8B8 記憶體序 = B,G,R,A */): [number,number,number,number] {
  return [raw[0], raw[1], raw[2], raw[3]];   // = (B, G, R, A) = D3DCOLORtoUBYTE4 的輸出
}
```

> ⚠️ **這一項必須用「視覺驗證」確認，不能只靠推論**：
> 找一個骨骼編號差異明顯的模型（例如左手劍），確認渲染後左右不顛倒、關節不扭曲。
> 若發現索引順序錯，把上面 4 個位元組改成 `[raw[2], raw[1], raw[0], raw[3]]`
> （即 R,G,B,A）即可 —— 兩種寫法都要留成測試案例。

**另外**：`KTDXDeviceXSkinMesh.cpp:2190` / `:2300` 會把所有 mesh 的 FVF
**強制升級成 `D3DFVF_XYZB4 | NORMAL | TEX1 | LASTBETA_UBYTE4`**：
⇒ 不論原始匯出檔有幾根骨骼權重（`XYZB1..XYZB4`），**執行期一律是 4 個 β（權重）**，
最後一個 β 是 `UBYTE4`（用來存 index）。這解釋了為什麼 `.x` 的原始頂點格式五花八門，
但進入渲染器時**佈局永遠是固定的**（也就本節的 48-byte）。

### 3.3 骨骼蒙皮（取代 DX9 的 shader 陣列）

```wgsl
// skin.wgsl
struct Uniforms {
  world       : mat4x4<f32>,
  viewProj    : mat4x4<f32>,
  worldViewProj: mat4x4<f32>,
  color       : vec4<f32>,
  lightPos    : vec4<f32>,
  outlineColor: vec4<f32>,
  outlineWide : f32,
  numBones    : u32,
  _pad        : vec2<f32>,
};

@group(0) @binding(0) var<uniform> u : Uniforms;
@group(0) @binding(1) var<storage, read> palette : array<mat4x4<f32>, 20>;
@group(0) @binding(2) var texSampler : sampler;
@group(0) @binding(3) var tex : texture_2d<f32>;

struct VSIn {
  @location(0) pos     : vec3<f32>,   // POSITION
  @location(1) weights : vec3<f32>,   // BLENDWEIGHT β1..β3
  @location(2) joints  : vec4<f32>,   // BLENDINDICES（β4，unorm8x4 進來的值是 0..1）
  @location(3) normal  : vec3<f32>,   // NORMAL
  @location(4) uv      : vec2<f32>,   // TEXCOORD0
};

struct VSOut {
  @builtin(position) clip : vec4<f32>,
  @location(0) uv         : vec2<f32>,
  @location(1) normal     : vec3<f32>,
};

@vertex
fn vs_main(in: VSIn) -> VSOut {
  var skinned = vec4<f32>(0.0);
  var normal  = vec4<f32>(0.0);

  if (u.numBones == 0u) {
    skinned = vec4<f32>(in.pos, 1.0);
    normal  = vec4<f32>(in.normal, 0.0);
  } else {
    // ★ 必須完全照抄 VS_Skin()（XSkinRenderer.fx:43-62）
    let weights  = in.weights;                   // 3 個 float
    let joints   = in.joints;                    // unorm8x4 → 0..1，下面還原成索引
    let numBones = u.numBones;

    // ★ 只有 1 根骨骼時，index 存在「第 4 個 β」也就是 joints.x（見 §3.2.1）
    //   VS_Skin() 的迴圈條件 (iBone < iNumBones - 1) 在 numBones==1 時不執行，
    //   接著用 aiIndices[numBones-1] = aiIndices[0] 取矩陣、權重 1.0。
    if (numBones == 1u) {
      let m = palette[u32(joints.x * 255.0 + 0.5)];
      skinned = m * vec4<f32>(in.pos, 1.0);
      normal  = m * vec4<f32>(in.normal, 0.0);
    } else {
      var lastWeight = 1.0;
      for (var i = 0u; i < 3u && i < numBones - 1u; i = i + 1u) {
        let w = weights[i];
        lastWeight -= w;
        let m = palette[u32(joints[i] * 255.0 + 0.5)];
        skinned += (m * vec4<f32>(in.pos, 1.0)) * w;
        normal  += (m * vec4<f32>(in.normal, 0.0)) * w;
      }
      let mLast = palette[u32(joints[numBones - 1u] * 255.0 + 0.5)];
      skinned += (mLast * vec4<f32>(in.pos, 1.0)) * lastWeight;
      normal  += (mLast * vec4<f32>(in.normal, 0.0)) * lastWeight;
    }
  }

  var out: VSOut;
  out.clip   = u.worldViewProj * skinned;
  out.uv     = in.uv;
  out.normal = normalize(normal.xyz);
  return out;
}
```

⚠️ **蒙皮的兩個非直覺細節（照抄 `XSkinRenderer.fx` 的 `VS_Skin()`，`XSkinRenderer.fx:43-62`）**：

1. **第 4 根骨骼的權重是算出來的**，不是從頂點讀的：
   ```hlsl
   float fLastWeight = 1.0;
   for( int iBone = 0; (iBone < 3) && (iBone < iNumBones - 1); ++iBone ) {
       fWeight = afBlendWeights[iBone];
       fLastWeight -= fWeight;          // ← 累減
       ...
   }
   vOutput.vPos.xyz += mul( vInput.vPos, amPalette[ aiIndices[ iNumBones - 1 ] ] ) * fLastWeight;
   ```
   ⇒ 頂點只存 **3 個 weight** + **4 個 index**，第 4 個 weight 由 shader 補足。
   （這正是 `VS_INPUT` 只有 `float3 BlendWeights` 卻有 `float4 BlendIndices` 的原因。）
2. **index 走 `D3DCOLORtoUBYTE4` 還原**：
   ```hlsl
   int aiIndices[4] = (int[4]) D3DCOLORtoUBYTE4( vInput.vBlendIndices );
   ```
   `D3DCOLOR` 是 `A8R8G8B8`，`D3DCOLORtoUBYTE4` 會**反轉順序**成 `(B,G,R,A)`。
   ⇒ 若直接照 WebGPU 的 `unorm8x4` 讀，joint 索引的**位元組順序會相反**。
   在匯入 `.x`/KSM 時就要把索引重排成 `x,y,z,w` 的直觀順序（見 §3.2 的 48-byte 佈局）。
3. **`CurNumBones` 預設值是 3**（`XSkinRenderer.fx:64` 的 `int CurNumBones = 3;`），
   由 C++ 端在每次 `DrawFrame` 前覆寫成 `m_dwNumPaletteEntries`。

**關鍵**：DX9 版為了 vs_1_1 只有 96 個常數暫存器（`c0-c95`）的限制，
**每個 technique 編譯了 5 份 shader 變體**（0/1/2/3/4 骨骼），以 `vsArray*11[5]` 陣列索引。
實測 `XSkinRenderer.fx` 共 **12 組 × 5 = 60 個 `compile`**
（`vsArrayRealColor11`、`vsArrayCartoon11`、`vsArrayBlackEdge11`、`vsArrayColorEdge11`、
`vsArray{X,Y,Z,Point}FlowWorld11`、`vsArray{X,Y,Z,Point}FlowLocal11`）。
WebGPU 用 **storage buffer + 迴圈**，只需 **1 份**，且 `numBones` 是 uniform。

⚠️ **座標系**：D3D 左手 → WebGPU 右手。

```ts
// 投影矩陣乘 diag(1,1,-1,1)（z 軸反轉），並反轉 cullMode
const proj = mat4.perspectiveZO(fovY, aspect, near, far);  // ZO = [0,1] 深度
const flip = mat4.fromValues(1,0,0,0, 0,1,0,0, 0,0,-1,0, 0,0,0,1);
const finalProj = mat4.multiply(proj, flip);
// pipeline.primitive.cullMode = 'front'（因為座標系反轉，原 'back' 變 'front'）
```

### 3.4 卡通著色（`CARTOON` technique）—— **查表式 toon ramp，不是 shader 內量化**

⚠️ **這一節推翻了「在 fragment shader 內把 `ndotl` 量化成 3 階」的常見做法。**
實際的 `XSkinRenderer.fx` / `XRenderer.fx` 用的是**固定功能貼圖階段（texture stage）的查表**：

```hlsl
// 頂點著色器（VertCartoon，XRenderer.fx:87-110）
o.Pos = mul( i.Pos, g_mWorldViewProj );
float4 vNor = normalize( mul( i.Normal, g_mWorld ) );
o.Tex0 = i.Tex0 + g_TexOffSet01.xy;      // 主貼圖 UV（可捲動）
o.Tex1 = dot( vNor, g_LightPos );        // ★ 純量！當成第 2 層貼圖的 U 座標
o.Tex2 = i.Tex0 + float2( g_fTexOffSet2X, g_fTexOffSet2Y );  // 第三層 UV
o.Diffuse = g_Color;
```

```hlsl
// pass p0（CARTOON，XRenderer.fx:348-378）
ColorOp[0] = Modulate; ColorArg1[0] = Texture; ColorArg2[0] = Diffuse;
ColorOp[1] = Modulate; ColorArg1[1] = Current; ColorArg2[1] = Texture;
AddressU[1] = Clamp;                      // ★ 只在 U 方向夾住
ColorArg1[2] = Current; ColorArg2[2] = Texture;   // 第三層（UV 捲動貼圖）
```

DX9 固定功能管線的 `TexCoordIndex[i]` 預設等於 `i`，所以：

| Stage | 取樣座標 | 貼圖 | 作用 |
|---|---|---|---|
| 0 | `Tex0`（+`g_TexOffSet01`） | 角色主貼圖 | `mainTex * g_Color` |
| 1 | `Tex1` = `dot(worldNormal, g_LightPos)`，V 恆為 0，`Clamp` | **`CartoonNormal.bmp`（1D ramp）** | **卡通明暗帶** |
| 2 | `Tex2` = `Tex0 + (g_fTexOffSet2X, g_fTexOffSet2Y)` | 選用貼圖（UV 捲動） | 流動/特效層 |

⇒ **「3 階」不是寫死的常數，而是 `CartoonNormal.bmp` 這張 1D 灰階帶狀圖的內容**。
量化階數、臨界值、明暗比全部由美術在 BMP 裡決定。

**10 張 ramp 貼圖**（`KTDGXRenderer.h` 的 `CARTOON_TEX_TYPE`、`KTDGXRenderer.cpp:1226-1266`）：

| `cartoonTexType` | 檔案 | 用途 |
|---|---|---|
| `CTT_NORMAL` (0) | `CartoonNormal.bmp` | 一般 |
| `CTT_RED` | `CartoonFire.bmp` | 燃燒 |
| `CTT_GREEN` | `CartoonGreen.bmp` | 中毒 |
| `CTT_VIOLET` | `CartoonViolet.bmp` | 暗屬 |
| `CTT_NORMAL_COUNTER` | `CartoonCounterLight.bmp` | 逆光 |
| `CTT_DAMAGE` | `CartoonDamage.bmp` | 受擊閃白 |
| `CTT_INVINCIBLE` | `CartoonInvincible.bmp` | 無敵 |
| `CTT_PETRIFIED` | `CartoonPetrified.bmp` | 石化 |
| `CTT_SKYBLUE` | `CartoonSkyBlue.bmp` | 冰凍 |
| `CTT_SCARLET` | `CartoonScarlet.bmp` | 出血 |

WebGPU 對應（**不要改寫成 if/else 量化**，否則美術要重調所有狀態色）：

```wgsl
struct VOut {
  @builtin(position) clip : vec4<f32>,
  @location(0) uv0        : vec2<f32>,   // Tex0 (+g_TexOffSet01)
  @location(1) ndotl      : f32,         // dot(worldNormal, g_LightPos)
  @location(2) uv2        : vec2<f32>,   // Tex2
};

@group(0) @binding(0) var samp     : sampler;
@group(0) @binding(1) var texMain  : texture_2d<f32>;   // 角色主貼圖
@group(0) @binding(2) var texRamp  : texture_2d<f32>;   // CartoonXxx.bmp
@group(0) @binding(3) var texExtra : texture_2d<f32>;   // 第三層（可為 1x1 白）

@fragment
fn fs_cartoon(in: VOut) -> @location(0) vec4<f32> {
  let c0 = textureSample(texMain, samp, in.uv0) * u.color;
  // 用 1D 座標取 ramp：v 取 0.5（置中），u 用 clamp 的 ndotl
  let ramp = textureSample(texRamp, samp, vec2(clamp(in.ndotl, 0.0, 1.0), 0.5));
  let c1 = c0 * ramp;
  let c2 = textureSample(texExtra, samp, in.uv2);
  return vec4<f32>(c1.rgb * c2.rgb, c1.a);      // 第三層只乘 rgb（AlphaOp[2]=SelectArg1）
}
```

> ⚠️ **`AddressU[1] = Clamp` 只在 U 方向**，V 方向用預設（`Wrap`）——因為 V 恆為 0 所以無影響，
> 但 sampler 仍建議建兩個：`rampSampler`（`addressModeU:'clamp-to-edge'`, `addressModeV:'repeat'`）。

> **`g_LightPos` 語意**：它是**已經 normalize 過的世界空間方向向量**（不是位置），
> 因為 `VertCartoon` 直接 `dot(vNor, g_LightPos)` 而沒有做 `lightPos - pos`。
> ⇒ 這是**平行光**（單一方向），沒有點光源。若要支援多光源必須在 C++ 端合成。

### 3.5 黑邊（`BLACK_EDGE` technique）

DX9 的做法（`XRenderer.fx` / `XSkinRenderer.fx` 的 `pass p1`）：
```hlsl
pass p1 {                       // CARTOON_BLACK_EDGE 的第二個 pass
  AlphaBlendEnable = True;
  SrcBlend = Zero; DestBlend = Zero;   // ★ 結果 = 0*src + 0*dst = 0（純黑）
  CullMode = CW;                       // 反向剔除（只畫背面）
  VertexShader = vsArrayBlackEdge11[CurNumBones];
}
```

頂點著色器（`VertBlackEdge`，`XRenderer.fx:113-124`）——**在世界空間沿法線外推**：

```hlsl
o.Pos  = mul( i.Pos,  g_mWorld );
float4 vNor = mul( i.Normal, g_mWorld );
o.Pos  = o.Pos + vNor * g_fOutLineWide;     // ★ 世界空間、未 normalize
o.Pos  = mul( o.Pos, g_mViewProj );
```

⚠️ 注意三個與「常見寫法」不同之處：
1. **`vNor` 沒有 `normalize()`** ⇒ 法線長度會直接影響外推量（`.x` 資產若法線未歸一，粗細就會不一致）。
2. **在世界空間外推**，所以粗細隨透視自然變化，**不要**改成螢幕空間均勻擴張（會與原版不一致）。
3. **沒有 Pixel Shader** ⇒ 顏色來自「頂點色 × 貼圖階段」的預設值，實務上是黑。

WebGPU 對應（**照抄世界空間外推，不要改螢幕空間**）：

```wgsl
@vertex
fn vs_black_edge(in: VSIn) -> @builtin(position) vec4<f32> {
  let skinned = skin_position(in);          // 與 vs_main 共用
  let wnormal = skin_normal(in);            // 不 normalize（保留原長度）
  let world   = skinned + vec4<f32>(wnormal * u.outlineWide, 0.0);
  return u.viewProj * world;
}
```

管線設定：

```ts
const edgePipeline = device.createRenderPipeline({
  ...,
  primitive: { topology: 'triangle-list', cullMode: 'front' },   // ← 反向剔除
  depthStencil: {
    format: 'depth24plus',
    depthWriteEnabled: false,     // 黑邊不寫深度
    depthCompare: 'less-equal',
  },
  fragment: {
    targets: [{
      format: 'bgra8unorm',
      blend: {                     // 等價於 DX9 的 SrcBlend=Zero, DestBlend=Zero
        color: { srcFactor: 'zero', dstFactor: 'zero', operation: 'add' },
        alpha: { srcFactor: 'zero', dstFactor: 'zero', operation: 'add' },
      },
    }],
  },
});
```

⚠️ `SrcBlend=Zero, DestBlend=Zero` 在 DX9 的語意是 `result = src*0 + dst*0 = 0`
⇒ **把像素寫成黑色**（不是「保留 dest」）。

**釐清三個容易誤讀的寫法**：

| 寫法 | WebGPU blend | 結果 | 是否正確 |
|---|---|---|---|
| `{zero, zero}` | 直接對應 DX9 | **寫入 0（黑）** | ✅ 正確、且最忠實 |
| `{zero, one}` | 結果 = dest | 保留原色，等於什麼都沒畫 | ❌ 錯 |
| `{one, zero}` + `fs` 回黑 | 覆寫成黑 | 視覺上相同，但 **alpha 也一併覆寫** | ⚠️ 可用但不精確 |

⇒ **用 `{zero, zero}`，並讓 `fs` 回任意值**（`{0,0,0,1}` 最直覺）。
`{zero, zero}` 的缺點是「若目標是浮點 framebuffer 且 dst 為 NaN/Inf，`0*NaN` 仍是 NaN」，
但 bgra8unorm 不會有此問題。

⚠️ **`writeMask` 不要限制成 RGB**：DX9 的 `AlphaBlendEnable=True` 且 `AlphaArg` 未特別指定，
alpha 預設會跟著 `AlphaBlend` 走；原版沒有 `AlphaTest` 也沒有特別遮罩，
所以要保留 alpha 通道的寫入行為（我們用 `{zero,zero}` 時 alpha 也被寫成 0 —— 這與原版一致）。

### 3.6 貼圖變換（`.xet` / `.tet`）

`.xet` 提供「同一個 mesh 在不同動畫時間用不同貼圖」+「UV 偏移」。
DX9 版在 `SetVertexShaderConstantF` 時傳 `g_TexOffSet01`。

```ts
// 每個 XETAniData 有 transitionTime / aniMaxTime
// 每幀算出當前 frame index，取出對應的貼圖與 UV 偏移
function updateXetUniforms(xet: XetData, animTime: number, anim: AnimState) {
  const idx = Math.floor(animTime / xet.aniData[0].transitionTime);
  const change = xet.aniData[anim.aniIndex];   // 由 AniData 的 indexEvent 選
  const tex = xet.changeTextures[change.indexTexture];
  const uvOffset = [change.texOffsetU, change.texOffsetV];

  // 寫入 uniform
  queue.writeBuffer(texUniformBuffer, 0, new Float32Array([...uvOffset, 0, 0]));
  bindTexture(0, tex);
}
```

### 3.7 粒子特效

資產庫的粒子定義在 Lua（`Effect_*`）。格式：每個 effect 有 N 個 emitter，
每個 emitter 有：
- 貼圖（多為 `.tga`）
- 生命週期曲線（大小 / 顏色 / alpha / 速度隨時間變化）
- 發射形狀（點 / 球 / 盒 / 圓柱 / 沿骨骼）

**實作**：GPU instanced billboard + CPU 端更新 emitter 狀態（每個 emitter 最多幾千粒子）。

```ts
// CPU 端：更新每個粒子的位置/生命
class ParticleSystem {
  private particles: Float32Array;   // [x,y,z, vx,vy,vz, age, life, size, rot]
  private capacity: number;

  update(dt: number) {
    for (let i = 0; i < this.particles.length; i += 10) {
      const age = this.particles[i + 6] + dt;
      if (age > this.particles[i + 7]) { this.respawn(i); continue; }
      this.particles[i + 6] = age;
      this.particles[i + 0] += this.particles[i + 3] * dt;
      // …重力、拖曳
    }
    // 上傳到 GPU 的 instance buffer
    queue.writeBuffer(this.instanceBuffer, 0, this.particles);
  }
}
```

### 3.8 效能目標

| 指標 | 目標 | 策略 |
|---|---|---|
| 幀時間 | < 16.6 ms | — |
| draw call | < 800 | instancing + 材質排序 |
| 頂點 | < 2 M | LOD + 剔除 |
| 骨骼數 | ≤ 20 / 單位 | 與 `MATRIX_PALETTE_SIZE_DEFAULT` 一致 |
| 同時角色 | 8（副本 4 + 怪物 4+） | — |
| 紋理記憶體 | < 512 MB | 串流 + 壓縮格式 |

**批次策略**：

1. **地形**：合併同一材質的多個 mesh（村莊通常 20–40 個 draw call）。
2. **角色**：每個角色 1–3 個 draw call（主體 + 黑邊 + 武器）。
3. **怪物**：同種怪物用 instanced draw（palette 用 storage buffer array）。
4. **特效**：所有 billboard 粒子一次 draw（instanced）。

---

## 4. KOM 執行期讀取（核心）

完整格式見 `04_assets.md` §2。此處只講**瀏覽器端的實作策略**。

### 4.1 三層

```
KomLocator（知道「哪個檔在 173 個 KOM 的哪一個」）
   │  ← 來自一個預先產生的 index JSON（見 §4.4）
   ▼
KomArchive（單一 .kom：header + XML 清單 + Range 取成員）
   │  ← 用 HTTP Range 只抓需要的成員
   ▼
KomMemberReader（解壓：zlib）
```

### 4.2 `KomArchive`

```ts
export class KomArchive {
  private constructor(
    readonly url: string,
    readonly members: ReadonlyMap<string, KomMember>,
    readonly dataStart: number,       // = 72 + headerSize
  ) {}

  static async open(url: string): Promise<KomArchive> {
    // 1) header (72 bytes)
    const hdr = new Uint8Array(await rangeFetch(url, 0, 71));
    if (!isKomMagic(hdr)) throw new Error(`not a KOM: ${url}`);

    const dv = new DataView(hdr.buffer);
    const fileCount  = dv.getUint32(52, true);
    const compress   = dv.getUint32(56, true);
    const fileTime   = dv.getUint32(60, true);
    const adler32    = dv.getUint32(64, true);
    const headerSize = dv.getUint32(68, true);

    // 2) XML 清單
    const xmlBytes = new Uint8Array(await rangeFetch(url, 72, 72 + headerSize - 1));
    if (adler32 !== 1 && adler(0, xmlBytes) !== adler32) {
      // 注意：多數檔案的 adler32 欄位是 1（未計算），要容忍
      console.warn(`adler32 mismatch for ${url}`);
    }
    const doc = new DOMParser().parseFromString(
      new TextDecoder('utf-8').decode(xmlBytes), 'text/xml');

    // 3) 成員表（offset 由 CompressedSize 累加，按文件順序）
    let cursor = 72 + headerSize;
    const members = new Map<string, KomMember>();
    for (const el of doc.getElementsByTagName('File')) {
      const offset = el.getAttribute('Offset');     // 若 XML 有，用它；否則用累加
      const size   = Number(el.getAttribute('Size'));
      const csize  = Number(el.getAttribute('CompressedSize'));
      members.set(el.getAttribute('Name')!, {
        name: el.getAttribute('Name')!,
        size, compressedSize: csize,
        algorithm: Number(el.getAttribute('Algorithm') ?? 0),
        checksum:  Number(el.getAttribute('Checksum') ?? 0),
        offset: offset != null ? Number(offset) : cursor,
      });
      cursor += csize;
    }
    return new KomArchive(url, members, 72 + headerSize);
  }

  async read(name: string): Promise<Uint8Array> {
    const m = this.members.get(name);
    if (!m) throw new Error(`member not found: ${name}`);
    const raw = new Uint8Array(await rangeFetch(this.url, m.offset, m.offset + m.compressedSize - 1));
    // Checksum = 壓縮資料的 Adler-32；但多數檔案填 1（未計算）→ 要容忍
    if (m.checksum > 1 && adler(1, raw) !== m.checksum) throw new Error(`checksum fail: ${name}`);
    if (m.algorithm !== 0) {
      // Algorithm=1（LZMA）在出貨客戶端「不存在」解碼器（04_assets.md §2.3.1）→ 視為壞檔
      throw new Error(`unsupported algorithm ${m.algorithm}: ${name}`);
    }
    return unzlibSync(raw);                              // zlib 容器，不是 raw deflate
  }
}
```

✅ **`Algorithm 0` 已確認是「zlib 容器」（RFC 1950）**，不是 raw deflate：

- 寫入端 `X2Patcher` 與出貨客戶端 `KTDXLIB/KGCMassFileManager.cpp:2052` **都呼叫 zlib 的
  `uncompress()`**，該函式的參數格式就是 zlib 容器（2-byte header + deflate + 4-byte Adler-32 trailer）。
- 客戶端對**所有**成員一律走這條路徑，沒有任何 `Algorithm` 判斷
  ⇒ 市售 `.kom` 100% 是 zlib 容器（`04_assets.md` §2.3.1）。

```ts
import { unzlibSync } from 'fflate';
return unzlibSync(raw);    // ← 不是 inflateRawSync（會少讀 2 byte header 而失敗）
```

### 4.3 在 Worker 中做

```ts
// asset-worker.ts
let archives = new Map<string, KomArchive>();

self.onmessage = async (e) => {
  const { id, type, payload } = e.data;
  try {
    switch (type) {
      case 'open':
        archives.set(payload.url, await KomArchive.open(payload.url));
        self.postMessage({ id, ok: true, result: [...archives.get(payload.url)!.members.keys()] });
        break;
      case 'read': {
        const arch = archives.get(payload.komUrl);
        const data = await arch!.read(payload.name);
        // 用 transferable 回傳，避免複製
        self.postMessage({ id, ok: true, result: data }, [data.buffer]);
        break;
      }
    }
  } catch (err) {
    self.postMessage({ id, ok: false, error: String(err) });
  }
};
```

### 4.4 KOM 索引（建置期產生的 `< 2 MB` JSON）

3 GB 的 KOM 無法一次列舉（每次開一個 KOM 要抓 72 B + XML 幾十 KB）。
⇒ **建置期工具**（`tools/kom-index`）產生：

```json
{
  "version": 3,
  "archives": {
    "data000.kom": { "size": 20971520, "etag": "...", "members": 1832 },
    "...": {}
  },
  "lookup": {
    "effects/basic_slash.ksm": { "kom": "data012.kom", "offset": 41234, "size": 8123, "csize": 2345, "alg": 0 }
  }
}
```

- `lookup` 的 key 是**小寫相對路徑**（與 `KGCMassFileManager` 的查詢一致）。
- 3 GB 的 173 個 KOM 約有 **35 萬個成員** ⇒ JSON 約 **15–25 MB**（gzip 後 2–4 MB）。
- ⚠️ 若嫌大，可拆成「每個 KOM 一個索引檔」，按需載入。

```ts
// 查詢一個資產
async function locateAsset(path: string): Promise<{ kom: string; offset: number }> {
  const idx = await loadIndex();
  const hit = idx.lookup[path.toLowerCase()];
  if (!hit) throw new Error(`asset not found: ${path}`);
  return hit;
}
```

### 4.5 快取策略（四層）

| 層 | 位置 | 生命週期 | 內容 |
|---|---|---|---|
| L1 | `Map`（記憶體） | 執行期 | 已解壓的成員 |
| L2 | GPU 資源 | 執行期 | 已上傳的 texture/buffer（用 LRU 淘汰） |
| L3 | IndexedDB | 跨次啟動 | 已解壓的成員（按 hash 鍵） |
| L4 | HTTP cache | 瀏覽器 | 原始 Range 位元組（KOM 是 immutable ⇒ 可永久快取） |

**L4 是關鍵**：KOM 一旦發布就不變，所以 `Cache-Control: public, max-age=31536000, immutable`。
第二次進同一個村莊時完全不會有網路請求。

---

## 5. 格式解碼器清單

| 格式 | 模組 | 難度 | 備註 |
|---|---|---|---|
| **KOM v0.3** | `kom/archive.ts` | 中 | zlib + XML + Range |
| **`.x` 文字** | `mesh/xtext.ts` | 低 | `xof 0303txt 0032`，自己寫 tokenizer |
| **`.x` 二進位** | `mesh/xbinary.ts` | 中 | `xof 0302bin 0032`，長度前綴的遞迴結構 |
| **KSM** | `mesh/ksm.ts` | 中 | 見 `04_assets.md` §3.2，offset 鏈 |
| **`.xet`** | `mesh/xet.ts` | 低 | 固定 header + 陣列 + 字串池 |
| **`.tet`** | `mesh/tet.ts` | 低 | 同上（有些 `.tet` 其實是 Lua） |
| **`.ess`** | `text/ess.ts` | 低 | BOM 嗅探 + XOR 0x10 |
| **`.tga`** | `texture/tga.ts` | 低 | 但用 `createImageBitmap` 更快 |
| **`.dds`** | `texture/dds.ts` | 中 | DXT1/3/5 → 用手寫解碼或 `createImageBitmap`（Safari 不支援 DDS） |
| **`.bmp`** | 內建 | 低 | `createImageBitmap` |
| **`.ogg`** | `audio/ogg.ts` | 中 | `decodeAudioData` 原生支援；Safari 需預轉 m4a |
| **Lua（資料）** | `lua/`（開發期）→ JSON（生產） | — | 見 §6 |
| **`.fx`（HLSL）** | — | — | **不解析**：手工翻譯成 WGSL（見 §3.3–3.5） |

### 5.1 `.x` 文字的解析

`xof 0303txt 0032` 的格式是「關鍵字 + 大括號」的遞迴結構：

```
Frame Root {
  FrameTransformMatrix {
    1.000000,0.000000,0.000000,0.000000,
    0.000000,1.000000,0.000000,0.000000,
    ...
  }
  Mesh {
    12;                       // 頂點數
    0.0;0.0;0.0;,             // 每個頂點
    ...
    8;                        // 面數
    3;0,1,2;,                 // 每個面
    MeshNormals { ... }
    MeshTextureCoords { ... }
    MeshMaterialList {
      1;                      // 材質數
      8;                      // 每個面對應的材質索引
      0,0,0,0,0,0,0,0;,
      Material {
        1.0;1.0;1.0;1.0;;     // RGBA
        0.0;                  // power
        0.0;0.0;0.0;;         // specular
        0.0;0.0;0.0;;         // emissive
        TextureFilename { "foo.tga"; }
      }
    }
  }
}
```

⇒ 寫一個簡單的遞迴下降解析器（約 400 行）。

⚠️ **`.x` 的座標系也是左手**（D3DX），所以與 KSM 用同一套轉換。

### 5.2 KSM 的 offset 鏈

見 `04_assets.md` §3.2。核心：

```ts
export function parseKsm(buf: Uint8Array): KsmModel {
  const dv = new DataView(buf.buffer, buf.byteOffset);
  const magic = String.fromCharCode(...buf.subarray(0, 4));
  if (magic !== 'KSM ') throw new Error('bad KSM magic');

  const version = dv.getUint32(4, true);
  const offsetAnimController = dv.getUint32(8, true);
  const center = readVec3(dv, 12);
  const maxBoundingRadius = dv.getFloat32(24, true);
  const numFrames = dv.getUint32(28, true);

  // 逐 frame 讀（每 frame 是 4 + 16*4 + 4 + 4 + 4 + 4 = 84 bytes？）
  // 實際是變動的：offset_Name(4) + matrix(64) + radius(4) + offset_MeshContainer(4) + sibling(4) + firstChild(4) = 84
  let off = 32;
  const frames: KsmFrame[] = [];
  for (let i = 0; i < numFrames; i++) {
    const f: KsmFrame = {
      offsetName: dv.getUint32(off, true),
      matrix: readMat4(dv, off + 4),
      radius: dv.getFloat32(off + 68, true),
      offsetMeshContainer: dv.getUint32(off + 72, true),
      sibling: dv.getInt32(off + 76, true),
      firstChild: dv.getInt32(off + 80, true),
    };
    frames.push(f);
    off += 84;
  }
  // 字串池與 mesh container 都靠 offset 定位（相對於檔案開始）
  const strings = new StringPool(buf);
  // …
  return { frames, strings, /* … */ };
}
```

⚠️ **兩種完全不同的「參照」不要混用**（`KTDXDeviceXSkinMesh.cpp:24-45` 的 `#pragma pack(push,1)` 結構）：

| 欄位 | 型別 | 語意 |
|---|---|---|
| `m_dwOffset_Name`、`m_dwOffset_MeshContainer`、`m_dwOffset_AnimationController`、`m_dwOffset_Materials`、`m_dwOffset_Vertices`、`m_dwOffset_Indices`、`m_dwOffset_Attributes`、`m_dwOffset_Bones`、`m_dwOffset_Influences`、`m_dwOffset_NextMeshContainer`、`m_dwOffset_TextureFilename` | `DWORD` | **相對於檔案起點的絕對位元組位移**；`0` 表示「無」 |
| `m_iIndex_FrameSibling`、`m_iIndex_FrameFirstChild`、`m_iIndex_BoneFrame` | `int` | **`KSMFrame` 陣列的索引**（不是位移）；**`-1`** 表示「無」 |

⇒ 字串/資料用**位移**、骨架樹用**索引**。把 `-1` 當位移用會讀到檔尾，
把 `0` 當索引用會指到根節點 —— 兩者都是常見的實作 bug。

**各結構的固定大小**（`pack(1)`，可直接用 `DataView` 的常數位移讀）：

| 結構 | 大小 | 組成 |
|---|---|---|
| `KSMHeader` | **32 B** | 4+4+4+12+4+4 |
| `KSMFrame` | **84 B** | 4 + 64(`D3DXMATRIX`) + 4 + 4 + 4 + 4 |
| `KSMMeshContainer` | **56 B** | 14 × 4 |
| `KSMMaterial` | **72 B** | 68(`D3DMATERIAL9`) + 4 |
| `KSMBone` | **76 B** | 64 + 4 + 4 + 4 |

⚠️ **`MAX_FRAME_NUM = 255`**（`KTDXDeviceXSkinMesh.h:20`）——
`m_apFrameList` / `m_apDrawFrameList` 都是**固定 255 的陣列**（`ZeroMemory(..., MAX_FRAME_NUM)`）。
⇒ 舊版對「骨架節點數 > 255」的模型會直接溢位（無檢查）。
新架構不要沿用這個上限，但**必須在匯入時檢查**，遇到 >255 的模型要記錄（可能是資料異常或舊版從未載入過）。

---

## 6. Lua → TS 的處理

### 6.1 三類 Lua

| 類別 | 例子 | 處理 |
|---|---|---|
| **資料型**（表／呼叫樣板） | `FieldData.lua`、`Item.lua`、`DLG_*.lua` | **預轉 JSON**（建置期，跑一次沙箱 Lua） |
| **行為型**（定義函式） | `DungeonData.lua` 的部分副本腳本 | 手工翻譯成 TS |
| **設定型** | `Config_*.lua` | 預轉 JSON + 環境覆蓋 |

### 6.2 為什麼不「在瀏覽器跑 Lua」

1. **體積**：Lua VM（wasm）約 300 KB，可接受，但…
2. **安全**：Lua 能做的事太多（檔案 IO、無限迴圈）。
3. **型別**：TS 的好處是完全失去。
4. **可除錯性**：Lua 錯誤的堆疊追蹤在瀏覽器內很差。

⇒ **資料型預轉成 JSON + TS 型別**，行為型手工翻譯。

### 6.3 預轉工具

```ts
// tools/lua-to-json.ts  （Node/Bun 端執行，不進生產包）
import { LuaFactory } from 'wasmoon';   // 或 fengari

async function convert(src: string, calls: Record<string, (...args: any[]) => void>) {
  const factory = new LuaFactory();
  const lua = await factory.createEngine();
  // 注入「假物件」收集呼叫
  for (const [name, fn] of Object.entries(calls)) lua.global.set(name, fn);
  await lua.doString(src);
  return lua.global.get('__result__');
}
```

**例：`FieldData.lua` → JSON**

```ts
const fields: any[] = [];
await convert(fieldDataLua, {
  FieldManager: {
    AddFieldInfo: (info: any) => { fields.push(info); },
  },
  VILLAGE_MAP_ID: { VMI_RUBEN: 20000, VMI_EL_TREE: 20001, /* … */ },
});
writeFile('data/fields.json', JSON.stringify(fields));
```

⇒ 這也**驗證了資料的正確性**：轉換時若 Lua 執行錯誤，就知道格式假設錯了。

---

## 7. 伺服器端（給瀏覽器用的靜態資產服務）

### 7.1 需求

| 需求 | 原因 |
|---|---|
| HTTP Range | KOM 只抓需要的成員 |
| `Cache-Control: immutable` | KOM 不變 |
| CORS | 客戶端與資產不同源時 |
| gzip/brotli for JSON | 索引檔 15 MB → 3 MB |
| 不支援 Range 的 fallback | 極少數 CDN |

### 7.2 `Bun.serve` 實作

```ts
// server/assets.ts
Bun.serve({
  port: 8080,
  hostname: '0.0.0.0',   // ⚠️ 必須，否則預覽環境無法連線
  async fetch(req) {
    const url = new URL(req.url);

    // CORS preflight
    if (req.method === 'OPTIONS') {
      return new Response(null, {
        headers: {
          'Access-Control-Allow-Origin': '*',
          'Access-Control-Allow-Headers': 'Range',
          'Access-Control-Expose-Headers': 'Content-Range, Accept-Ranges',
        },
      });
    }

    if (url.pathname.startsWith('/assets/')) {
      const file = Bun.file(`./assets${url.pathname.slice(7)}`);
      if (!(await file.exists())) return new Response('not found', { status: 404 });

      const size = file.size;
      const range = req.headers.get('range');

      if (range) {
        const m = /^bytes=(\d+)-(\d*)$/.exec(range);
        if (!m) return new Response('bad range', { status: 416 });
        const start = Number(m[1]);
        const end = m[2] ? Number(m[2]) : size - 1;
        if (start > end || end >= size) return new Response('bad range', { status: 416 });

        return new Response(file.slice(start, end + 1), {
          status: 206,
          headers: {
            'Content-Type': 'application/octet-stream',
            'Content-Range': `bytes ${start}-${end}/${size}`,
            'Accept-Ranges': 'bytes',
            'Content-Length': String(end - start + 1),
            'Cache-Control': 'public, max-age=31536000, immutable',
            'Access-Control-Allow-Origin': '*',
          },
        });
      }

      return new Response(file, {
        headers: {
          'Content-Type': 'application/octet-stream',
          'Accept-Ranges': 'bytes',
          'Cache-Control': 'public, max-age=31536000, immutable',
          'Access-Control-Allow-Origin': '*',
        },
      });
    }

    if (url.pathname === '/index.json') {
      const file = Bun.file('./data/index.json');
      return new Response(file, {
        headers: { 'Content-Type': 'application/json', 'Cache-Control': 'public, max-age=3600' },
      });
    }

    return new Response('not found', { status: 404 });
  },
});
```

⚠️ **預覽環境要求**：
- `hostname: '0.0.0.0'`（不是 `127.0.0.1`）
- 不能有 host/origin 白名單
- 不能 `X-Frame-Options: DENY`（會被 iframe 擋）

### 7.3 生產環境（CDN）

```
/assets/*.kom   → 物件儲存（S3/R2）+ CDN，Range 原生支援，immutable
/index.json     → CDN，1 小時快取
/               → 靜態網站（Vite build 的 dist/）
```

### 7.4 Range 的陷阱

有些 CDN 對「非 200 的檔案」不支援 Range。所以：
1. 確認 `< 200` 狀態正確（不能回 200 帶完整 body）。
2. 確認 `Content-Range` 格式（`bytes 0-71/20971520`）。
3. 確認 `ETag` 與 `If-Range` 的互動（資產 immutable ⇒ 不用 `If-Range`）。

**fallback**（若 Range 不可用）：抓整個 KOM（最大 3 GB 中的一個檔，通常 20–100 MB）。
用 `ReadableStream` + `Content-Length` 判斷是否需要 abort。

---

## 8. 主迴圈與狀態機移植

### 8.1 `X2_STATE` → Scene

```ts
export enum X2State {
  INVALID = 0, START_UP, LOGIN, JOIN, LOADING, BEGINNING, CREATE_UNIT,
  PVP_LOBBY, PVP_ROOM, PVP_GAME, PVP_RESULT,
  DUNGEON_ROOM, DUNGEON_GAME, DUNGEON_RESULT,
  VILLAGE_MAP, SQUARE_GAME,
  TRAINING_SCHOOL, TRAINING_GAME, TRAINING_RESULT,
  CLASS_CHANGE,
  ARCADE_RESULT, ARCADE_GAME, ARCADE_LOBBY, ARCADE_ROOM,
  BATTLE_FIELD, WEDDING_GAME,
  END,
}

export interface Scene {
  readonly id: X2State;
  enter(params: unknown): Promise<void>;
  update(dt: number): void;
  render(pass: GPURenderPassEncoder, dt: number): void;
  exit(): void;
  handleEvent(ev: InputEvent): boolean;
  /** 世界內 UI（可選） */
  renderUI?(pass: GPURenderPassEncoder): void;
}

export class SceneManager {
  private current: Scene | null = null;
  private factory = new Map<X2State, () => Scene>();

  register(id: X2State, make: () => Scene) { this.factory.set(id, make); }

  async change(id: X2State, params?: unknown) {
    this.current?.exit();
    const make = this.factory.get(id);
    if (!make) throw new Error(`no scene registered for ${X2State[id]}`);
    this.current = make();
    await this.current.enter(params);
  }

  update(dt: number) { this.current?.update(dt); }
  render(pass: GPURenderPassEncoder, dt: number) { this.current?.render(pass, dt); }
}
```

**對應關係**：

| 舊 | 新 |
|---|---|
| `CX2Main::StateChange` `new CX2StateXxx()` | `sceneManager.change(X2State.XXX)` |
| `CX2State::OnFrameMove` | `Scene.update` |
| `CX2State::OnFrameRender` | `Scene.render` |
| `CX2State::MsgProc` | `Scene.handleEvent` |
| `CX2State::UI*Proc`（5 個） | `EventBus`（見 §8.3） |
| `CX2State::SetLuaFrameMoveFunc_LUA` | 不需要（TS 直接寫邏輯） |

### 8.2 主迴圈

```ts
export class GameLoop {
  private running = false;
  private last = 0;
  private acc = 0;
  private readonly FIXED_DT = 1 / 60;      // 邏輯步長
  private readonly MAX_ACC = 0.25;          // 最多補 4 步

  constructor(
    private scenes: SceneManager,
    private input: InputSystem,
    private net: NetworkSystem,
    private renderer: Renderer,
  ) {}

  async start() {
    this.running = true;
    this.last = performance.now();
    requestAnimationFrame(this.frame);
  }

  private frame = (now: number) => {
    if (!this.running) return;

    const raw = (now - this.last) / 1000;
    this.last = now;
    const dt = Math.min(raw, this.MAX_ACC);

    // 1) 輸入
    this.input.beginFrame();

    // 2) 網路（非阻塞，只是把收到的封包放進佇列）
    this.net.poll();

    // 3) 固定步長邏輯
    this.acc += dt;
    let steps = 0;
    while (this.acc >= this.FIXED_DT && steps < 4) {
      this.scenes.update(this.FIXED_DT);
      this.acc -= this.FIXED_DT;
      steps++;
    }
    if (steps === 4) this.acc = 0;    // 放棄追趕（避免死亡螺旋）

    // 4) 事件 flush（在邏輯之後，渲染之前）
    EventBus.flush();

    // 5) 渲染
    this.renderer.render(this.scenes, raw);

    // 6) 輸入結束
    this.input.endFrame();

    requestAnimationFrame(this.frame);
  };

  stop() { this.running = false; }
}
```

### 8.3 事件系統

舊架構的 5 個 `*Proc` 是「**依來源分類**」的：

| `*Proc` | 來源 |
|---|---|
| `UIEventProc` | UI 控制項 |
| `UICustomEventProc` | 自訂 UI 訊息（`SUCM_*`） |
| `UICustomFuncProc` | 自訂 UI 函式 |
| `UIServerEventProc` | 伺服器封包 |
| `UIServerTimeOutProc` | 伺服器逾時 |
| `UIP2PEventProc` | P2P（UDP）封包 |

**新架構**：一個 `EventBus` + 事件通道：

```ts
export enum EventChannel {
  UI = 'ui',
  UI_CUSTOM = 'ui:custom',
  UI_FUNC = 'ui:func',
  SERVER = 'net:server',
  SERVER_TIMEOUT = 'net:server:timeout',
  P2P = 'net:p2p',
}

export class EventBus {
  private static queues = new Map<EventChannel, unknown[]>();
  private static handlers = new Map<EventChannel, ((e: unknown) => void)[]>();

  static emit(channel: EventChannel, payload: unknown) {
    (this.queues.get(channel) ?? this.queues.set(channel, []).get(channel)!).push(payload);
  }

  static on(channel: EventChannel, fn: (e: unknown) => void) {
    const list = this.handlers.get(channel) ?? [];
    list.push(fn);
    this.handlers.set(channel, list);
  }

  /** 在幀邊界呼叫：統一處理，避免重入 */
  static flush() {
    for (const [channel, q] of this.queues) {
      const hs = this.handlers.get(channel) ?? [];
      for (const payload of q) for (const h of hs) h(payload);
      q.length = 0;
    }
  }
}
```

### 8.4 單位狀態機（雙時間軸）

來自 `06_gameplay_client.md` §2.5。

```ts
export interface UnitStateData {
  stateId: number;
  spLevel: number;
  powerRate: number;
  skillId: number;
  isHyper: boolean;
  on: {
    stateInit?: () => void;
    stateStartFuture?: () => void;
    stateStart?: () => void;
    frameMoveFuture?: () => void;
    frameMove?: () => void;
    cameraMove?: () => void;
    eventProcess?: () => void;
    stateEndFuture?: () => void;
    stateEnd?: () => void;
  };
}

export class GameUnit {
  private now: UnitStateData;
  private future: UnitStateData;
  private frameNow: FrameData;
  private frameFuture: FrameData;
  private states = new Map<number, UnitStateData>();

  doStateEndStartFuture() {
    if (this.frameFuture.sync.stateChangeNum !== this.frameFuture.cond.stateChangeNum) {
      this.frameFuture.sync.stateChangeNum = this.frameFuture.cond.stateChangeNum;
      (this.future.on.stateEndFuture ?? this.commonStateEndFuture)();
      this.future = this.states.get(this.frameFuture.sync.nowState)!;
      (this.future.on.stateStartFuture ?? this.commonStateStartFuture)();
    }
  }

  doStateEndStart() {
    if (this.frameNow.sync.stateChangeNum !== this.frameNow.cond.stateChangeNum) {
      this.frameNow.cond.stateChangeNum = this.frameNow.sync.stateChangeNum;
      (this.now.on.stateEnd ?? this.commonStateEnd)();
      this.now = this.states.get(this.frameNow.sync.nowState)!;
      (this.now.on.stateStart ?? this.commonStateStart)();
    }
  }

  doFrameMoveFuture() {
    (this.future.on.frameMoveFuture ?? this.commonFrameMoveFuture)();
    this.future.on.eventProcess?.();
  }

  doFrameMove() {
    (this.now.on.frameMove ?? this.commonFrameMove)();
  }
}
```

### 8.5 隨機數（必須逐位一致）

`KTDXLIB/KTDXRandomNumbers.cpp` 有一個 **32,000 個 `USHORT` 的固定表**：

```cpp
static const int RANDOM_NUMBER_COUNT = 32000;
static const float MIN_PROBABILITY_RATE;    // = 2 / 32000 = 0.0000625
static const USHORT s_RandomTable[32000];

float GetRandomFloat(int iIndex) {
  while (iIndex >= 32000) iIndex -= 32000;
  while (iIndex < 0)      iIndex += 32000;
  return (float)s_RandomTable[iIndex] / 32000.f;
}
int GetRandomInt(int iIndex) {
  ... return (int)((float)s_RandomTable[iIndex] / 32000.f * 100.f);
}
```

**設計**：每個單位有一個 `m_usRandomTableIndex`（USHORT），
每次查表用 `index + offset`（`SRO_*` 常數），**不做消耗**（同一個 index 查不同 offset 得到不同值）。

⇒ **這是一個「預先決定序列」的設計**：伺服器與客戶端只需同步 `m_usRandomTableIndex`，
兩邊的「亂數」就完全一致。

```ts
export const RANDOM_NUMBER_COUNT = 32000;
export const SRO = {
  ATTACK_CRITICAL: 1,
  HIT_DODGE: 2,
  ATTACK_EXTRA_DAMAGE_ENCHANT: 3,
  ATTACK_EXTRA_DAMAGE_MULTIPLE: 4,
  IMMUNE_EXTRA_DAMAGE_SCRIPTED: 5,
  RESIST_EXTRA_DAMAGE_ENCHANT: 6,
  SUPER_ARMOR_WHEN_ATTACKED: 7,
  ADD_MANA_ON_ATTACK: 8,
  ADD_MANA_WHEN_ATTACKED: 9,
  STAT_PERCENT_UP: 10,
  CURE_DEBUFF: 11,
  DEBUFF_ATTACKER: 12,
  BONE_SHIELD: 13,
  ATTACK_SPEED_UP: 14,
  ICE_NOVA: 15,
  VITALPOINT_PIERCING: 16,
  POISON_BURST: 17,
  ABSORB_HP: 18,
  ACTIVE_BUFF: 19,
} as const;

export function getRandomFloat(index: number): number {
  let i = index;
  while (i >= RANDOM_NUMBER_COUNT) i -= RANDOM_NUMBER_COUNT;
  while (i < 0) i += RANDOM_NUMBER_COUNT;
  return RANDOM_TABLE[i] / RANDOM_NUMBER_COUNT;
}
```

⚠️ **`RANDOM_TABLE` 必須從 `KTDXRandomNumbers.cpp` 逐值複製**（32,000 個 `USHORT`，約 200 KB 的 TS 檔）。
這是**唯一能保證與舊版完全一致的隨機數做法**。

⚠️ **`SRO_*` 的數值取決於 `#ifdef`**（`KTDXRandomNumbers.h:28-41`）：
`SRO_VITALPOINT_PIERCING`（`SERV_TRAPPING_RANGER_TEST`）、`SRO_POISON_BURST` / `SRO_ABSORB_HP`
（`ADD_SOCKET_FOR_SECRET_SET`）、`SRO_ACTIVE_BUFF`（`HAMEL_SECRET_DUNGEON`）在中間插入。
實測這三個巨集在 `ServerDefine.h:1637` 與 `KTDXLIB/Always.h:1153, 2326` **皆為無條件定義（啟用）**，
所以上面的 19 個值即為 TWHK 服務版的正確編號。若之後要支援其他地區，`SRO` 必須跟著 `frozen.ts` 走。

⚠️ **`MIN_PROBABILITY_RATE = 2/32000 ≈ 0.0000625`** ⇒ 任何 < 0.00625% 的機率都會被視為 0。
這是很多「理論上該掉但實際不掉」的道具的原因。

---

## 9. 輸入系統

### 9.1 鍵位映射

`06_gameplay_client.md` §2.2 的 76 個 bool（19 鍵 × 4 態）。

```ts
const KEY_MAP: Record<string, string> = {
  ArrowLeft: 'Left', ArrowRight: 'Right', ArrowUp: 'Up', ArrowDown: 'Down',
  KeyZ: 'Z', KeyX: 'X', KeyC: 'C',
  KeyA: 'A', KeyS: 'S', KeyD: 'D', KeyF: 'F',
  KeyQ: 'Q', KeyW: 'W', KeyE: 'E', KeyR: 'R',
  ShiftLeft: 'LShift', AltLeft: 'LAlt', Space: 'Space', ControlLeft: 'LCtr',
};

export interface KeyState {
  held: boolean;         // pure<Key>
  pressed: boolean;      // one<Key>
  heldDouble: boolean;   // pureDouble<Key>
  pressedDouble: boolean;// oneDouble<Key>
}

export class InputSystem {
  private keys = new Map<string, KeyState>();
  private lastPressTime = new Map<string, number>();
  private DOUBLE_TAP_MS = 250;

  constructor(canvas: HTMLCanvasElement) {
    window.addEventListener('keydown', (e) => this.onDown(e));
    window.addEventListener('keyup', (e) => this.onUp(e));
    window.addEventListener('blur', () => this.releaseAll());
    // 防止方向鍵捲動頁面
    window.addEventListener('keydown', (e) => {
      if (KEY_MAP[e.code]) e.preventDefault();
    });
  }

  private onDown(e: KeyboardEvent) {
    const name = KEY_MAP[e.code];
    if (!name || e.repeat) return;
    const k = this.keys.get(name) ?? this.blank();
    k.held = true;
    k.pressed = true;

    const now = performance.now();
    const last = this.lastPressTime.get(name) ?? -Infinity;
    if (now - last < this.DOUBLE_TAP_MS) {
      k.heldDouble = true;
      k.pressedDouble = true;
    }
    this.lastPressTime.set(name, now);
    this.keys.set(name, k);
  }

  /** 每幀結束時清除「one*」 */
  endFrame() {
    for (const k of this.keys.values()) {
      k.pressed = false;
      k.pressedDouble = false;
    }
  }

  get(name: string): KeyState { return this.keys.get(name) ?? this.blank(); }

  private blank(): KeyState {
    return { held: false, pressed: false, heldDouble: false, pressedDouble: false };
  }
}
```

### 9.2 與舊版的差異

⚠️ 舊版用 **DirectInput**（`KTDIDeviceWinKey`），有「**連按兩次**」的判定（`pureDouble*`）。
瀏覽器用 DOM `keydown`，**沒有 key repeat 的差異**（`e.repeat` 可過濾）。

**連按判定**：舊版是「**兩次按下之間 < 某個時間**」，值不明（可能在 `Always.h` 的常數）。
新架構用 250 ms（可調整），需**實測校正**（用連段成功率比較）。

### 9.3 遊戲手把

`navigator.getGamepads()` → 映射到同一組 `KeyState`。可選功能。

---

## 10. UI 層

### 10.1 混合架構

```
┌─────────────────────────────────────────┐
│  <canvas>（WebGPU）                      │   3D 世界
├─────────────────────────────────────────┤
│  <div id="ui">（HTML/CSS，pointer-events）│   面板（背包、技能、商店）
├─────────────────────────────────────────┤
│  WebGPU sprite batch                     │   世界內 UI（血條、傷害數字）
└─────────────────────────────────────────┘
```

**為什麼混合**：
- 背包、技能樹、任務列表需要**大量文字 + 捲動 + 輸入框** ⇒ HTML 是最佳解。
- 血條、傷害數字需要**跟隨 3D 物件** ⇒ 必須在 canvas 內。

⛔ **世界內 UI 不可以自己算「這次有沒有命中」** —— 這是重寫時極常見的錯誤。
命中／閃避的結果**只有一個來源**：伺服器或權威端傳來的 `DamageData`。
若在客戶端重算 `CalcHitDodgePercent()`（例如為了搶先顯示傷害數字），會踩到三個坑：

1. **`fHitPercent` 沒有 clamp**，可以 > 1 或 < 0（見 `06_gameplay_client.md` §3.4 第 2 點）。
2. **亂數表最大只有 `0.99996875`**，所以 `fHitPercent = 1.0` 仍有約 `1/32000` 的機率 miss
   （`06` §3.4 第 7 點）—— 客戶端重算時若「順手」夾成 1.0 並用 `>=` 比較，結果會與權威端不一致。
3. **`DUNGEON_ITEM` 的補血攻擊分支不抽亂數**，會影響後續所有判定的游標位置（`06` §3.4 ⚠️ 段）。

⇒ 正確做法：傷害數字／`EvasionHit01` 特效**一律由收到的 `DamageData` 驅動**；
客戶端的預測只作用在「位移與動畫」，不作用在「命中與傷害」。
`EvasionHit01` 是原始碼硬編碼的 miss 序列粒子（`X2DamageManager.cpp:1507`/`:1826`/`:2219`/`:2422` 四處相同），
掛在 `GetHeadBonePos() + 70.0f` 的高度；`"Miss!"` 文字繪製在四處都已被註解掉，
⇒ **原版沒有「Miss」字樣**，只有粒子。另外 miss 會把 `reActResult` 設成 `RT_NO_DAMAGE`，
所以擊退／浮空／鏡頭震動都不會發生（詳見 `06_gameplay_client.md` §3.4）。

### 10.2 座標同步

世界內 UI 需要把 3D 位置投影到螢幕：

```ts
function worldToScreen(pos: vec3, viewProj: mat4, viewport: { w: number; h: number }) {
  const clip = mat4.transformVec4(viewProj, [pos[0], pos[1], pos[2], 1]);
  const ndc = [clip[0] / clip[3], clip[1] / clip[3], clip[2] / clip[3]];
  return {
    x: (ndc[0] * 0.5 + 0.5) * viewport.w,
    y: (-ndc[1] * 0.5 + 0.5) * viewport.h,
    visible: clip[3] > 0 && Math.abs(ndc[0]) <= 1 && Math.abs(ndc[1]) <= 1,
  };
}
```

### 10.3 `DLG_*.lua` 的再利用

`DLG_*.lua` 是「控制項 + 座標 + 貼圖 + 事件」的宣告式資料（約 400 個）。

```ts
// tools/dlg-to-json.ts
// 把 DLG_*.lua 轉成：
interface DlgDef {
  name: string;
  controls: {
    type: 'button' | 'static' | 'editbox' | 'listbox' | 'checkbox' | 'slot';
    id: number;
    rect: [x: number, y: number, w: number, h: number];
    texture?: string;
    text?: number;          // STR_ID
    events: { on: 'click' | 'enter' | 'leave'; msg: number }[];
  }[];
}
```

⇒ 轉成 JSON 後，用一個通用的 `<DlgRenderer>` 元件渲染（CSS absolute positioning）。

⚠️ **不追求像素級一致**：舊 UI 是 1024×768 設計、固定像素；新架構用 CSS 響應式，
但**保持相同的邏輯佈局**（同一個按鈕在同一位置附近）。

---

## 11. 音效

```ts
export class AudioSystem {
  private ctx = new AudioContext({ latencyHint: 'interactive' });
  private master = this.ctx.createGain();
  private bgmBus = this.ctx.createGain();
  private sfxBus = this.ctx.createGain();

  constructor() {
    this.master.connect(this.ctx.destination);
    this.bgmBus.connect(this.master);
    this.sfxBus.connect(this.master);
  }

  async load(url: string): Promise<AudioBuffer> {
    const res = await fetch(url);
    return await this.ctx.decodeAudioData(await res.arrayBuffer());
  }

  play3D(buffer: AudioBuffer, pos: [number, number, number], listener: Listener) {
    const src = this.ctx.createBufferSource();
    src.buffer = buffer;
    const panner = this.ctx.createPanner();
    panner.panningModel = 'HRTF';
    panner.distanceModel = 'inverse';
    panner.refDistance = 100;
    panner.maxDistance = 2000;
    panner.positionX.value = pos[0];
    panner.positionY.value = pos[1];
    panner.positionZ.value = pos[2];
    src.connect(panner).connect(this.sfxBus);
    src.start();
  }
}
```

⚠️ **`AudioContext` 需要使用者手勢才能啟動** ⇒ 在「點擊開始」按鈕時 `ctx.resume()`。

⚠️ **OGG 在 Safari 不支援** ⇒ 見 `04_assets.md` §8。策略：
1. 偵測 `Audio.canPlayType('audio/ogg; codecs="vorbis"')`。
2. 若不支援 → 從 `/assets/audio-m4a/<hash>.m4a` 抓預轉檔（建置期用 ffmpeg 產生）。

---

## 12. 不移植的部分（明確拒絕）

| 項目 | 理由 |
|---|---|
| **把 C++ 編成 WASM** | 它依賴 DX9、Win32、HShield、IOCP；移植成本 > 重寫 |
| **DX9 → WebGPU 自動轉譯** | 沒有可靠工具（`.fx` 的固定功能管線無對應） |
| **保留 Lua VM 在客戶端** | 資料已預轉，行為已翻譯（§6） |
| **HackShield / XTRAP / XignCode** | 瀏覽器沙箱不需要，且無法實作 |
| **Themida / VMProtect** | 無意義（JS 本來就可讀） |
| **Nexon 帳號整合** | 抽象成 `AuthProvider` |
| **`KGCMassFileManager`（v0.1）** | 與出貨資產（v0.3）不符 |
| **`BandiVideo*`（Bink 影片）** | 改用 `<video>` + WebM/MP4（需轉檔） |

---

## 13. 開發里程碑

### M0：骨架（1 週）

- [ ] Vite + TS 專案
- [ ] WebGPU device 初始化 + 清空畫面（純色）
- [ ] 主迴圈 + FPS 顯示
- [ ] `Bun.serve` 資產伺服器（支援 Range）

### M1：KOM 讀取（1 週）

- [ ] `KomArchive.open()` + Range fetch
- [ ] `read()` + zlib 解壓
- [ ] 列出 `data042.kom` 的 11 個成員（已知小檔，適合驗證）
- [ ] 索引 JSON 產生工具

### M2：靜態模型（2 週）

- [ ] `.x` 文字解析
- [ ] `.x` 二進位解析
- [ ] KSM 解析
- [ ] 上傳 GPU + 用固定管線畫出（無光照）
- [ ] 驗證：畫出 `arrow.x`、`sphere0.x`、`StartPos_Elsword.x` 三種格式

### M3：骨骼動畫（2 週）

- [ ] KSM 的 frame 階層 + inverse bind matrix
- [ ] palette 上傳 + 蒙皮 shader
- [ ] 動畫取樣（關鍵影格插值）
- [ ] 播放 Elsword 的 `USI_WAIT`

### M4：卡通著色（1 週）

- [ ] `CARTOON` pipeline
- [ ] `BLACK_EDGE` pipeline（反向剔除）
- [ ] 與舊版截圖比對

### M5：地形與移動（2 週）

- [ ] `FieldData.lua` → JSON
- [ ] `LineMap` 線段碰撞
- [ ] 單位在線上移動（走路、跳躍、落下）
- [ ] 鏡頭跟隨

### M6：UI 骨架（2 週）

- [ ] HTML overlay 基礎元件
- [ ] 登入畫面
- [ ] 村莊 HUD（血條、MP、快捷欄）
- [ ] `DLG_*.lua` 轉換工具

### M7：網路（2 週）

- [ ] WebSocket 連線
- [ ] 封包序列化（與 `03_packets.md` 一致）
- [ ] 登入流程
- [ ] 進入村莊

### M8+：戰鬥（4 週）

- [ ] `DamageData` + `CalcHitDodgePercent`
- [ ] 攻擊判定（`CT_LINE` / `CT_SPHERE`）
- [ ] NPC AI 基礎
- [ ] 傷害數字

**總計：約 17 週（單人）／ 9 週（2 人）**

---

## 14. 測試策略

### 14.1 單元測試（Bun test）

| 模組 | 測試 |
|---|---|
| `kom/archive` | 用 `data042.kom`（1,964 B）驗證 header/XML/offset/解壓 |
| `mesh/ksm` | 解析後驗證 `numFrames`、bounding radius 合理 |
| `mesh/xtext` | 已知檔案的字串/數值比對 |
| `text/ess` | `X2Viewer/General.ess` 的 4,774 條 |
| `lua/rng` | 與 C++ 的 `GetRandomFloat(0..31999)` 逐值比對（需先從 C++ 產生期望值） |

### 14.2 資產快照測試

```ts
test('all shipped KOMs parse', async () => {
  for (const kom of await listKoms()) {
    const a = await KomArchive.open(kom);
    expect(a.members.size).toBeGreaterThan(0);
    // 抽樣 3 個成員解壓
    for (const name of sample([...a.members.keys()], 3)) {
      const data = await a.read(name);
      expect(data.length).toBe(a.members.get(name)!.size);
    }
  }
});
```

⚠️ 這需要 3 GB 的資產在測試環境 ⇒ 標記為 `@slow`，只在 CI 的 nightly 跑。

### 14.3 視覺回歸

用 Playwright + WebGPU（headless Chrome 有支援）：

```ts
test('cartoon shading matches reference', async ({ page }) => {
  await page.goto('/?test=cartoon&model=elsword');
  await page.waitForFunction(() => (window as any).__READY__);
  const shot = await page.screenshot();
  expect(shot).toMatchSnapshot('elsword-cartoon.png', { threshold: 0.02 });
});
```

⇒ **先用人眼校正一次**，之後用快照防止回歸。

### 14.4 效能測試

```ts
test('village frame time < 16.6ms', async () => {
  const stats = await runBenchmark({ scene: 'village_ruben', seconds: 30 });
  expect(stats.p95FrameTime).toBeLessThan(16.6);
  expect(stats.drawCalls).toBeLessThan(800);
});
```

---

## 15. 風險與對策

| 風險 | 影響 | 對策 |
|---|---|---|
| **WebGPU 瀏覽器支援不足** | 無法給所有玩家用 | 明確標示「需 Chrome/Edge 113+」；不做 WebGL2 fallback |
| **KOM 3 GB 太大** | 首次載入慢 | Range + 索引 + Lazy（§2） |
| **`.x` 格式的變體太多** | 解析失敗 | 三種格式都實作（§5.1）+ 失敗時記錄並跳過該模型 |
| **卡通著色的參數不明** | 視覺不一致 | 逐項與舊版截圖比對；必要時反向工程 `.fx` 的 `ps_*` |
| **連段判定手感** | 玩家抱怨 | 用「輸入緩衝」+ 可調參數，實測校正 |
| **骨骼數 > 20** | 部分模型無法畫 | 分批（同一模型拆成兩個 draw call，各用一套 palette） |
| **音效 OGG 在 Safari** | 無聲 | 預轉 m4a + 偵測 |
| **KOM 的 LZMA 成員** | 解壓失敗 | **不存在**：出貨客戶端無 LZMA 解碼器（`04_assets.md` §2.3.1）；遇到 `Algorithm=1` 直接視為壞檔 |
| **`.tet` 有些是 Lua** | 解析失敗 | 嗅探（`AddRect` 開頭 ⇒ 走 Lua 路徑） |
| **記憶體（3 GB 資產 + GPU）** | 瀏覽器 crash | 嚴格 LRU；不在記憶體保留原始位元組 |

---

## 16. 檔案結構（建議）

```
client/
 ├─ index.html
 ├─ src/
 │   ├─ main.ts                   入口
 │   ├─ loop.ts                   GameLoop
 │   ├─ config.ts                 常數（含 SRO、KEY_MAP）
 │   │
 │   ├─ gpu/
 │   │   ├─ device.ts             adapter/device 初始化
 │   │   ├─ renderer.ts           主渲染器
 │   │   ├─ pipeline-cache.ts
 │   │   ├─ resource-cache.ts
 │   │   └─ shaders/
 │   │       ├─ skin.wgsl
 │   │       ├─ cartoon.wgsl
 │   │       ├─ black-edge.wgsl
 │   │       ├─ terrain.wgsl
 │   │       └─ sprite.wgsl
 │   │
 │   ├─ assets/
 │   │   ├─ kom.ts                KomArchive
 │   │   ├─ index.ts              KOM 索引查詢
 │   │   ├─ ksm.ts
 │   │   ├─ xmesh.ts              文字 + 二進位 .x
 │   │   ├─ xet.ts
 │   │   ├─ tet.ts
 │   │   ├─ ess.ts
 │   │   ├─ texture.ts            createImageBitmap 封裝
 │   │   └─ audio.ts
 │   │
 │   ├─ scene/
 │   │   ├─ manager.ts
 │   │   ├─ start-up.ts
 │   │   ├─ login.ts
 │   │   ├─ create-unit.ts
 │   │   ├─ village.ts
 │   │   ├─ dungeon-game.ts
 │   │   ├─ pvp-game.ts
 │   │   └─ result.ts
 │   │
 │   ├─ unit/
 │   │   ├─ game-unit.ts
 │   │   ├─ user.ts
 │   │   ├─ npc.ts
 │   │   ├─ state-machine.ts
 │   │   └─ anim.ts
 │   │
 │   ├─ world/
 │   │   ├─ line-map.ts
 │   │   ├─ camera.ts
 │   │   ├─ collision.ts
 │   │   └─ sector.ts
 │   │
 │   ├─ combat/
 │   │   ├─ damage.ts             DamageData
 │   │   ├─ hit-dodge.ts          CalcHitDodgePercent
 │   │   ├─ extra-damage.ts       EDT_* 的基礎值
 │   │   └─ buff.ts
 │   │
 │   ├─ ui/
 │   │   ├─ overlay.ts            HTML 層管理
 │   │   ├─ dlg-renderer.ts       DLG_*.json → DOM
 │   │   └─ panels/
 │   │
 │   ├─ net/
 │   │   ├─ websocket.ts
 │   │   ├─ serialize.ts          與 03_packets.md 一致
 │   │   └─ dispatch.ts
 │   │
 │   ├─ data/                    預轉的 JSON + 型別
 │   │   ├─ fields.ts
 │   │   ├─ items.ts
 │   │   ├─ skills.ts
 │   │   └─ strings.ts
 │   │
 │   ├─ input.ts
 │   ├─ event-bus.ts
 │   └─ rng.ts                    32,000 表
 │
 ├─ workers/
 │   ├─ asset-worker.ts
 │   └─ decode-worker.ts
 │
 ├─ tools/                       建置期工具
 │   ├─ kom-index.ts
 │   ├─ lua-to-json.ts
 │   ├─ dlg-to-json.ts
 │   └─ gen-string-ids.ts
 │
 └─ public/
     └─ assets/                   .kom 檔（或連到 CDN）
```

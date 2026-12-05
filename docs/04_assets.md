# 04 — 資產格式與 Runtime 串流

本卷定義「客戶端要用的每一個檔案格式」，以及「Bun 端如何即時讀取 KOM 並串流給 WebGPU 客戶端」。

**核心決策（已確認）**：**執行期直接讀 KOM，不做離線轉檔**。
Bun 端實作 `KomArchive`（v0.3 讀取器）與各格式解析器，按需解壓、快取、串流。

---

## 1. 資產總覽（來自 `kaze170/Els_HK_2014-03-13`）

> 🔴 **輪次 15 稽核：本節所有資產「數量／總量」都無法在本 repo 內驗證。**
>
> 本 repo（`forfun5134/source_2014-03`）是**純原始碼**：實測 `find -iname "*.kom"` = **0 個**，
> 無任何 `.ogg` / `.avi` / `.tga` / `.ttf`。最大的檔案是 `X2Tool/X2Tool.pdb`（100 MB）、
> `X2Patcher/directx-apr2007_redist.exe`（51 MB）、`KNCSDK/lib*/KncSecurity*.lib`（32–48 MB）、
> `DB_Backup/*/Statistics`（46–48 MB）。
>
> 因此下表的 **173 個 `.kom` / 3.01 GB / 135 個 `.ogg` … 全部來自另一個 repo**
> （`kaze170/Els_HK_2014-03-13`，即含 `data/` 的遊戲安裝映像）。
> ⇒ **重寫時必須把「原始碼 repo」與「資產 repo」當成兩個獨立交付物。**
> 本卷標「實測」者僅指**格式結構**（可由 `data042.kom` 的 1,964 bytes 樣本驗證），
> **不指數量與總量**。
>
> 🔴 **輪次 25 追加：本卷共 18 處寫「實測」，但樣本 `data042.kom` 在本 repo 不存在**
> （`find . -name "data042.kom"` = 空）。這些「實測」全部是**在另一個 repo 執行過、結果抄回本卷**，
> 無法在本 repo 重現。⇒ 讀者應把它們當 **B 級（單次觀測、不可重現）**，
> 而非 A 級（可用工具重跑）。凡是「格式結構」仍可由 §2 的程式碼與本節的常數獨立佐證，
> 但「11 個成員全部可 inflate」「Adler-32 全部吻合」「全部為 `Algorithm 0`」這類**統計性斷言不可重跑**。
> （本卷未附取樣腳本；若要恢復 A 級，需把 `data042.kom` 入庫或提供可重現的取樣工具。）
>
> 本 repo 內可驗證的只有：`X2Lib/X2Main.cpp:783` 的 `KOM_FILE_COUNT = 150`（原始碼常數；輪次 25 更正行號 776→783 並補路徑）、
> `KGCMassFileManager` / `FileCrypt` / `kom.cpp` 的版本判斷與 header 佈局（§2）。

| 類型 | 數量 | 說明 |
|---|---|---|
| `.kom` | **173** | 總量 ≈ 3.01 GB；`data001.kom` … `data150.kom` + `dataINT.kom` + 其他 |
| `.ogg` | 135 | BGM/音效（FMOD 解碼） |
| `.avi` | 30 | 角色創建動畫、開場 |
| `.tga` | 28 | 登入/UI 背景 |
| `.dll` | 21 | D3DX9_43、D3DCompiler_43、msvcp100/msvcr100、BugTrap、FMOD、Knc\*、防外掛、`usp10`、`bdcap32`、`bdvid32`、`dbghelp` |
| `.ttf` ×5 + `.ttc` ×1 | 6 | 字型，含 21 MB `msjh.ttf`（微軟正黑體，繁中） |
| `.ess` | 1 | 字串表（`General.ess`） |
| `.dds` | 1 | `ui/dxutcontrols.dds`（DXUT GUI 貼圖） |
| `.fx` | 2 | HLSL effect（`GCSkin.fx`、`XRenderer.fx` 系） |
| `.tet` | 2 | 貼圖 UV 圖集 |
| `.x` | 2 | 網格（**text 格式**：`xof 0303txt`） |
| `.lua` | 1 | `data/TutorSystem.lua`（3 bytes，加密 stub） |
| `x2.exe` | 1 | 14.8 MB 主程式 |
| `x2.exe.c` / `x2.exe.h` | 2 | 99.9 MB / 37.9 MB（主程式的 C 陣列傾印，供嵌入載入器） |

**分卷策略實測**：`data042.kom` 僅 1,964 bytes，內含 11 個 `Cartoon*.bmp` + `UIEdge.tga`。
⇒ `dataNNN.kom` 是**內容分桶**（同一類資產放同一個 KOM），不是大小均分。

**客戶端載入清單**（`X2Lib/X2Main.cpp:783`）：

```cpp
const int KOM_FILE_COUNT = 150;
for (int i = 1; i <= KOM_FILE_COUNT; i++) {
    // data001.kom .. data150.kom （i<10 補兩位，i<100 補一位）
    m_KOMList.push_back(wszKomFileName);
}
```

另有 `dataINT.kom` 在 `ONLY_INT_KOM` 時載入。實測 173 個 `.kom` 表示後期有額外分卷。

**新架構**：Bun 端 `KomRegistry` 掃描 `data/*.kom`，為每個檔建立索引（檔名 → `{komFile, offset, size, compressedSize, algorithm, checksum}`），
合併成一個全域 `Map<string, MemberRef>`；客戶端只需索引（約數 MB），不載入資料。

---

## 2. KOM v0.3 格式（權威規格）

> **兩個獨立實作互相印證**：
> - **寫入端**：`X2Patcher/kom.cpp`（592 行）＋ `X2Patcher/kom.h`
> - **讀取端**：`KTDXLIB/KGCMassFileManager.cpp` 的 `case 3:` 分支（`LoadMassFile()` L1830-1920、
>   `_GetMemberFile()` L1930-2090，即**出貨客戶端實際在跑的程式**）
>
> 兩者對「標頭大小 72 / 資料區起點 / 成員偏移 = 依 XML 順序累加 `CompressedSize`」
> **推導出完全相同的結果**（見 §2.3.1 的獨立驗算），這是最強的一致性證據。
> 但**只有讀取端能定義「什麼是合法檔案」** —— 例如它**不讀 `Algorithm`**（§2.3.1 末）。
>
> **實測驗證**：`data042.kom` 的前 72 bytes 與 adler32 皆吻合本規格，11 個成員全部可 inflate。

### 2.1 檔案佈局

```
┌──────────────────────────────────────────────────────┐
│ Header (72 bytes)                                    │
│  [0..52)   magic   : "KOG GC TEAM MASSFILE V.0.3.\0" │  ← 52 bytes 固定，含結尾 NUL 與填充
│  [52..56)  fileCount    : u32 LE                     │
│  [56..60)  compress     : u32 LE (1 = 整檔有壓縮)    │
│  [60..64)  fileTime     : u32 LE (DOS 時間戳)        │
│  [64..68)  adler32      : u32 LE（XML 索引的 Adler-32）│
│  [68..72)  headerSize   : u32 LE（XML 位元組長度）   │
├──────────────────────────────────────────────────────┤
│ XML 索引 (headerSize bytes, UTF-8)                   │
│  <?xml version="1.0"?><Files>                        │
│    <File Name="..." Size="..." CompressedSize="..."  │
│          Checksum="xxxxxxxx" FileTime="xxxxxxxx"     │
│          Algorithm="0" />                            │
│    ...                                               │
│  </Files>                                            │
├──────────────────────────────────────────────────────┤
│ 資料區（從 72 + headerSize 開始，連續排列，無對齊）  │
│  成員 0 的壓縮資料                                   │
│  成員 1 的壓縮資料                                   │
│  ...                                                 │
└──────────────────────────────────────────────────────┘
```

`HEADEROFFSET = 72`（`kom.h`）。

### 2.2 XML 屬性

| 屬性 | 型別 | 說明 |
|---|---|---|
| `Name` | string | 成員路徑（典型為 `dat/Part_Elsword.../xxx.x`） |
| `Size` | u32 decimal | 解壓後大小 |
| `CompressedSize` | u32 decimal | 壓縮後大小（= 磁碟上的位元組數） |
| `Checksum` | **hex**（`%08x`） | **壓縮資料**的 Adler-32（見 §2.4） |
| `FileTime` | hex（`%08x`） | DOS 時間戳 |
| `Algorithm` | 0 / 1 | 0 = zlib（`inflate`），1 = LZMA |

**偏移計算**（關鍵）：

```cpp
int offset = HEADEROFFSET + headersize;   // 起始
// 依 XML 中的出現順序：
KSubfile.offset = offset;
offset += CompressedSize;
```

⇒ 成員的資料偏移 = `72 + headerSize + Σ(前面所有成員的 CompressedSize)`。
**XML 中的順序即資料區的順序**，不可重排。

 > ⚠️ **XML 解析器必須保留文件順序**。很多 JSON/XML 函式庫會把屬性收到 map 裡，這沒問題
> （因為偏移只依賴「元素的兄弟順序」），但不能對 `<File>` 元素做排序。
>
> ✅ **輪次 52 逐字驗證 `X2Patcher/kom.cpp:376-455`（真正的 v0.3 寫入器）**：
> 上表的每一個欄位都對，而且**多出一個文件沒說的關鍵事實**：
>
> ```cpp
> char magicword [52] = "KOG GC TEAM MASSFILE V.0.3.";   // :381 ★ 長度 52，不是 28
> ...
> std::map<std::string,KSubfile>::iterator i = subfiles.begin();   // :385 寫 XML
> while(i!=subfiles.end()) { /* <File Name="..." .../> */ i++; }
> ...
> file.write(magicword,52);          // :419
> file.write((char*)&size,4);        // :420  fileCount
> file.write((char*)&compress,4);    // :421  恆為 1
> file.write((char*)&filetime,4);    // :422
> file.write((char*)&adler32,4);     // :423
> file.write((char*)&len,4);         // :424  headerSize
> file << stream.str();              // :426
> ...
> i = subfiles.begin();              // :437 ★ 資料區「重新」從 begin() 開始寫
> while(i!=subfiles.end()) { i->second.WriteCompressed(file); i++; }
> ```
>
> 🔑 **成員順序不是「插入順序」，而是「`std::map` 的 key 排序」＝ 檔名遞增排序。**
> XML 段與資料段都用 `subfiles.begin()` 走訪，所以**兩者必然一致** ——
> 但這也意味著：**重建 KOM 時若用「插入順序」寫資料區，產生的檔仍然自洽
> （因為 XML 也按同一順序寫），可是與原版 KOM 的位元組佈局不同。**
>
> ⇒ 對「**讀取**」而言只要保留 XML 順序即可；對「**必須與原版比對**」而言
> 還要重現 `std::map` 的字典序。**兩者不是同一件事。**
>
> ⚠️ **另一個容易誤讀的地方**：`KTDXLIB/KGCMassFileManager.h:243-249` 也有一個
> `MASSFILE_HEADER`，但它是 **`char strVersionInfo[50]` + `UINT` + `bool`**、
> **沒有 `#pragma pack`**（自然對齊 = 60 bytes），而且配的是**二進位成員表**
> —— 那是 **v0.1／v0.2 的格式**，不是本節的 v0.3。
> **看到 `MASSFILE_HEADER` 就當成 v0.3 會算錯 12 bytes。**

### 2.3 解壓

- `Algorithm 0`：zlib `uncompress`（RFC 1950，含 2-byte zlib header + adler32 trailer）。
  原始碼用 `uncompress(dst, &dstLen, src, srcLen)`。
- `Algorithm 1`：LZMA（原始碼在 `X2Patcher` 中未實作解壓，只做搬移；`KGCMassFileManager` 有 LZMA 支援）。
  **實測 `data042.kom` 全部為 `Algorithm 0`**。

### 2.3.1 客戶端讀取器的獨立驗證（`KTDXLIB/KGCMassFileManager.cpp:1830-1920`）

`X2Patcher` 是**寫入端**，真正的**客戶端讀取端**在 `KGCMassFileManager::CMassFile::LoadMassFile()`。
它的 v3 分支與 §2.2 的公式**完全獨立地推導出同樣的結果**，是本規格最強的一致性證據：

```cpp
struct MASSFILE_HEADER        { char strVersionInfo[50]; UINT iTotalFileNo; bool bCompressed; };
//                              → sizeof = 60（50 + pad2 + 4 + 1 + pad3，MSVC 預設對齊）
struct MASSFILE_MEMBERFILEHEADER { char strFileName[60]; long RealSize, CompressSize, offSet; };
//                              → sizeof = 72

m_iFileVersion = (strVersionInfo[23]-'0')*10 + strVersionInfo[25]-'0';   // "V.0.3." → 3
case 3:
    ReadFile(filetime); ReadFile(adler32); ReadFile(headersize);          // 52+4+4+4 → 到 72
    ReadFile(header, headersize);                                         // XML 索引
    long offset = 72 + headersize - (sizeof(MASSFILE_HEADER)
                                     + sizeof(MASSFILE_MEMBERFILEHEADER) * iTotalFileNo);
    // 每個 <File>：offSet = offset; offset += CompressSize;
```

- `strVersionInfo` = `"KOG GC TEAM MASSFILE V.0.3."`，逐字元索引為
  `... V`(21) `.`(22) **`0`(23)** `.`(24) **`3`(25)** `.`(26)，
  所以 `(strVersionInfo[23]-'0')*10 + (strVersionInfo[25]-'0')` = **3**。
  ⇒ 版本號是從**固定偏移的字串**解析出來的，不是二進位欄位；改版時字串格式必須維持等長。
- 讀取位置 = `posRealDataStart + offSet`
  = `(60 + 72·count) + (72 + headersize − 60 − 72·count)` = **`72 + headersize`**。
  ⇒ 與 §2.2 的「資料區起點 = `72 + headerSize`」**完全一致**。
- **成員順序 = XML 中 `<File>` 的出現順序**（同一段程式碼逐節點 `offset += CompressSize`）。

⚠️ **最重要的發現：客戶端不讀 `Algorithm` 屬性**。
`_GetMemberFile()` 對所有成員一律呼叫 zlib 的 `uncompress()`（`KGCMassFileManager.cpp:2052`），
完全沒有 LZMA 分支，`KTDXLIB`/`X2Lib` 也**沒有任何 LZMA 解碼器**（`grep -i lzma` = 0 筆）。

⇒ 結論修正：
- `Algorithm=1`（LZMA）是 **`X2Patcher` 工具端的概念**，出貨客戶端**無法讀取**。
- 因此 **所有市售 `.kom` 必須全部是 `Algorithm=0`**，否則客戶端會直接壞掉。
- 新客戶端實作 `unzlibSync` 即可；LZMA 分支**不需要實作**（若真遇到 `Algorithm=1`，應視為壞檔）。

### 2.4 Checksum 的真相（重要）

原始碼 `KSubfile::Verify()`：

```cpp
WriteCompressed(stream);                                    // 取出「壓縮資料」
if (AdlerCheckSum::adler32(stream, 0, compressedsize) != adler32) return false;
```

⇒ **`Checksum` 是「壓縮後位元組」的 Adler-32**，不是解壓後資料的。

而其 `GetAdler32()` 在 `iscalcadler == false` 時才計算並快取。
`data042.kom` 的實測結果：對 11 個成員的壓縮資料算 Adler-32，與 XML 的 `Checksum` **全部吻合**。

**用途**：Bun 端 `KomRegistry` 可用 `Checksum` 作為 **ETag**，直接支援 HTTP 快取與增量更新。

> ✅ **輪次 52 逐字驗證 `X2Patcher/kom.cpp`**：
>
> ```cpp
> bool KSubfile::Verify()
> {
>     std::stringstream stream;
>     if(WriteCompressed(stream)==false) return false;
>     if(AdlerCheckSum::adler32(stream,0,compressedsize)!=adler32) return false;
>     return true;
> }
> unsigned int KSubfile::GetAdler32()
> {
>     if(iscalcadler == false) { std::stringstream stream; WriteCompressed(stream);
>         adler32 = AdlerCheckSum::adler32(stream,0,compressedsize); iscalcadler = true; }
>     return adler32;
> }
> ```
>
> ⇒ **與本節一字不差**，且 `iscalcadler` 快取邏輯也對。
> 這是本規格**唯一能完全在 repo 內重跑**的部分（不需要 `data042.kom`）。

### 2.5 前綴檔頭的 Adler-32

`[64..68)` 的 `adler32` 是 **XML 索引本身**的 Adler-32（`Komfile` 建檔時計算）。
實測 `data042.kom` 吻合。用途：快速驗證索引完整性（不需要解析 XML）。

### 2.6 舊版 v0.1 / v0.2（僅供辨識）

```
magic(52) + fileCount(u32)
for each file:
    name[60]        // 固定 60 bytes，NUL 填充
    size       u32
    compressedSize u32
    offset     u32  // 相對於 (60 + count*72) 的偏移
資料區從 60 + count*72 開始
```

無 XML、無 Checksum、無 Algorithm（一律 zlib）。
**市售資產不是這個格式**，此節僅供遇到舊檔時辨識。

### 2.7 TypeScript 讀取器骨架

```ts
// packages/kom/src/archive.ts
const MAGIC_V03 = 'KOG GC TEAM MASSFILE V.0.3.';
const HEADER_OFFSET = 72;

export interface KomMember {
  name: string;
  size: number;            // 解壓後
  compressedSize: number;
  checksum: number;        // Adler-32 of compressed bytes
  fileTime: number;
  algorithm: 0 | 1;
  offset: number;          // 絕對偏移
}

export class KomArchive {
  private constructor(
    private readonly buf: Uint8Array,
    readonly fileTime: number,
    readonly members: ReadonlyMap<string, KomMember>,
  ) {}

  static async open(path: string): Promise<KomArchive> {
    const file = Bun.file(path);
    const head = new Uint8Array(await file.slice(0, HEADER_OFFSET).arrayBuffer());
    const dv = new DataView(head.buffer);
    const magic = new TextDecoder('latin1').decode(head.subarray(0, 52)).replace(/\0.*$/, '');
    if (magic !== MAGIC_V03) throw new Error(`unsupported KOM magic: ${magic}`);

    const fileCount = dv.getUint32(52, true);
    const fileTime  = dv.getUint32(60, true);
    const xmlAdler  = dv.getUint32(64, true);
    const headerSize= dv.getUint32(68, true);

    const xmlBytes = new Uint8Array(await file.slice(HEADER_OFFSET, HEADER_OFFSET + headerSize).arrayBuffer());
    if (adler32(xmlBytes) !== xmlAdler) throw new Error('KOM index checksum mismatch');

    const xml = new TextDecoder('utf-8').decode(xmlBytes);
    const members = new Map<string, KomMember>();
    let offset = HEADER_OFFSET + headerSize;

    // 依文件順序迭代，不可排序
    for (const el of parseFilesInOrder(xml)) {
      const m: KomMember = { ...el, offset };
      members.set(m.name, m);
      offset += m.compressedSize;
    }
    if (members.size !== fileCount) throw new Error('KOM member count mismatch');
    return new KomArchive(new Uint8Array(), fileTime, members);
  }

  /** 取用某成員的「壓縮資料」區段（零拷貝，Bun.file 可直接串流 Range） */
  sliceOf(m: KomMember): { start: number; end: number } {
    return { start: m.offset, end: m.offset + m.compressedSize };
  }
}
```

```ts
// packages/kom/src/decompress.ts
export async function readMember(path: string, m: KomMember): Promise<Uint8Array> {
  const raw = new Uint8Array(
    await Bun.file(path).slice(m.offset, m.offset + m.compressedSize).arrayBuffer()
  );
  if (adler32(raw) !== m.checksum) throw new Error(`member ${m.name} checksum mismatch`);
  switch (m.algorithm) {
    case 0: return Bun.inflateSync(raw);              // zlib
    case 1: return lzmaDecompress(raw);               // 需自帶（lzma-native 或純 TS）
    default: throw new Error(`unknown algorithm ${m.algorithm}`);
  }
}
```

### 2.8 效能考量

| 項目 | 數值 |
|---|---|
| 單一 KOM 索引大小 | 數十 KB ～ 數 MB（XML） |
| 173 個 KOM 的總索引 | 估計 10–80 MB（可用 gzip 傳輸降到 ~10%） |
| 索引解析時間 | Bun 上 < 100 ms／檔（可用 worker 並行） |
| 建議快取 | 索引解析結果存於 `Bun.file` 旁的 `.idx.json` 或記憶體 LRU |
| 資料讀取 | `Bun.file(path).slice(start, end)` → 零拷貝 Range 讀取 |
| 解壓 | `Bun.inflateSync`（zlib native，數 GB/s） |

---

## 3. 網格格式

### 3.1 三種並存的格式

客戶端 `CKTDXDeviceXSkinMesh::XSkinMeshProxy::Load...` 的分派（`KTDXDeviceXSkinMesh.cpp:254`）：

```cpp
if (dwSize >= sizeof(DWORD) && *(const DWORD*)pData == KOGSKINNEDMESH_FORMAT_MAGIC)
    hr = proxy.LoadKSkinnedMesh(pData, dwSize);   // 自訂 KSM
else
    hr = proxy.LoadD3DXSkinnedMesh(pData, dwSize); // DirectX .x
```

| 格式 | 魔數 | 讀取器 |
|---|---|---|
| **`.x`（binary）** | `xof 0302bin 0032` | `D3DXLoadMeshFromXInMemory` / `D3DXLoadMeshHierarchyFromXInMemory` |
| **`.x`（text）** | `xof 0303txt 0032` | 同上（D3DX 支援文字格式） |
| **`.x` 偽裝的 KSM** | `KSM `（0x204D534B） | 自訂 `LoadKSkinnedMesh` |
| `.ksm` | `KSM ` + version `0x0200` | 同上 |

**實測**：
- `X2/Media/UI/arrow.x` 開頭為 `xof 0303txt 0032`（**text**）。
- `X2DungeonTool/dat/DungeonToolMesh/sphere0.x` 為 `xof 0302bin 0032`（**binary**）。
- `X2LineMapTool/dat/StartPos_Elsword.x` 為 `KSM \0\2\0\0...`（KSM v0x0200，但副檔名是 `.x`）。

⇒ **必須同時支援 text `.x`、binary `.x`、KSM 三種**。
（先前假設「`.x` 一律是 text」是錯的，實測兩者都有。）

### 3.2 KSM 格式（`KOGSKINNEDMESH`，自訂）

`KTDXLIB/KTDXDeviceXSkinMesh.h:24`：

```c
#define KOGSKINNEDMESH_FORMAT_MAGIC    MAKEFOURCC('K','S','M',' ')
#define KOGSKINNEDMESH_FORMAT_VERSION  0x0200
#define MATRIX_PALETTE_SIZE_DEFAULT    20
```

> ✅ **輪次 52 驗證**：上面三個常數完全吻合 ——
> `:24` 是 `KOGSKINNEDMESH_FORMAT_MAGIC`、`:25` 是 `..._VERSION 0x0200`、
> `:22` 是 `MATRIX_PALETTE_SIZE_DEFAULT 20`（`KTDXLIB/KTDXDeviceXSkinMesh.h`）。
> `#pragma pack( push, 1 )` 在 `.cpp` 的 `:23`、`pop` 在 `:83` ✅。

`KTDXDeviceXSkinMesh.cpp`（`#pragma pack(push,1)`）：

```c
struct KSMHeader {
    DWORD        m_dwMagic;                    // 'KSM '
    DWORD        m_dwVersion;                  // 0x0200
    DWORD        m_dwOffset_AnimationController;
    D3DXVECTOR3  m_vCenter;                    // 12 bytes
    float        m_fMaxBoundingRadius;
    DWORD        m_dwNumFrames;
    KSMFrame     m_aksmFrames[];               // 變長陣列
};

struct KSMFrame {
    DWORD       m_dwOffset_Name;               // 相對檔頭的字串偏移
    D3DXMATRIX  m_d3dmTransformationMatrix;    // 64 bytes
    float       m_fBoundingRadius;
    DWORD       m_dwOffset_MeshContainer;
    int         m_iIndex_FrameSibling;
    int         m_iIndex_FrameFirstChild;
};

struct KSMMeshContainer {
    DWORD m_dwOffset_Name;
    DWORD m_dwFVF;                             // D3D FVF
    DWORD m_dwOptions;
    DWORD m_dwNumMaterials;
    DWORD m_dwOffset_Materials;
    DWORD m_dwNumVertices;
    DWORD m_dwOffset_Vertices;
    DWORD m_dwNumFaces;
    DWORD m_dwOffset_Indices;
    DWORD m_dwOffset_Attributes;
    DWORD m_dwNumBones;
    DWORD m_dwOffset_Bones;
    DWORD m_dwNumPaletteEntries;
    DWORD m_dwOffset_NextMeshContainer;        // 單向鏈結
};

struct KSMMaterial {
    D3DMATERIAL9 m_d3dMat;                     // 68 bytes
    DWORD        m_dwOffset_TextureFilename;
};

struct KSMBone {
    D3DXMATRIX m_d3dmBoneOffset;               // 64 bytes
    int        m_iIndex_BoneFrame;             // 對應 KSMFrame 的索引
    DWORD      m_dwNumInfluences;
    DWORD      m_dwOffset_Influences;
};
```

**固定大小**（`#pragma pack(push,1)`，可直接用常數位移讀）：

| 結構 | 大小 |
|---|---|
| `KSMHeader` | 32 B（4+4+4+12+4+4，其中 `m_aksmFrames[]` 是彈性陣列不計入） |
| `KSMFrame` | **84 B** |
| `KSMMeshContainer` | 56 B（14 × 4） |
| `KSMMaterial` | 72 B（`D3DMATERIAL9` 68 + 4） |
| `KSMBone` | 76 B（64 + 4 + 4 + 4） |

**字串**：`m_dwOffset_Name` 指向 `WORD length`（UTF-16 字元數）緊接 UTF-16LE 內容再 1 個 NUL `wchar_t`
（同 `.tet` 的 `GetString` 慣例）。

**兩種參照不要混用**：

| 欄位 | 型別 | 語意 |
|---|---|---|
| 所有 `m_dwOffset_*` | `DWORD` | **相對於檔案起點的絕對位元組位移**；`0` = 無 |
| `m_iIndex_FrameSibling` / `m_iIndex_FrameFirstChild` / `m_iIndex_BoneFrame` | `int` | **`KSMFrame` 陣列索引**；`-1` = 無 |

**Frame 樹**：`m_iIndex_FrameSibling` / `m_iIndex_FrameFirstChild` 是**索引**（不是指標），
-1 表示無。讀取時用索引建樹，並驗證無環、無越界。

⚠️ **`MAX_FRAME_NUM = 255`**（`KTDXDeviceXSkinMesh.h:20`）：舊版的 frame 指標陣列是固定 255，
超過會溢位且**沒有檢查**。新架構不要沿用上限，但要在匯入時記錄異常模型。

**AnimationController**：`m_dwOffset_AnimationController` 指向 `KTDXAnimationController` 序列化區塊
（`KAC ` magic + version `0x0100`，由 `D3DXAnimationController` 的狀態序列化而來）。
若為 0 表示無動畫。

> **重寫策略**：KSM 是 DX9 特有結構（含 `D3DXMATRIX`、`D3DFVF`）。
> 新客戶端必須把它**轉成中性描述**：`{ skeletons: Frame[], meshes: MeshContainer[], materials, animation }`，
> 再上傳 WebGPU。轉換在 Bun 端做（快取結果），或直接在瀏覽器做（資料量小）。

### 3.3 `.x`（DirectX）格式

需要支援：
- **text**：`xof 0303txt 0032`（`template`/`Frame`/`Mesh`/`MeshMaterialList`/`SkinWeights`/`AnimationSet`/`Animation` 等）。
- **binary**：`xof 0302bin 0032`（tokenized）。

**實務建議**：使用成熟的 `three.js` 生態系 `XLoader`（`three/examples/jsm/loaders/XLoader.js`）
作為 `.x` 解析器，再轉成 WebGPU 可用的 `BufferGeometry` + `Skeleton`。
但它**不支援** KSM，且對 text `.x` 的支援不完整（不處理所有 template）。

**驗證清單**（實作時必須通過）：
1. `X2/Media/UI/arrow.x`（text，靜態網格）→ 能正確顯示箭頭。
2. `X2LineMapTool/dat/StartPos_Elsword.x`（KSM，含骨骼）→ 能正確顯示角色起始姿勢。
3. 任一角色的 `.x`／KSM（含 `AnimationSet`）→ 能播放待機動畫。

### 3.4 `.xet`（貼圖動畫表，binary）

`KTDXLIB/KTDXDeviceXET_Preprocessing.h`：

```c
#define KXET_FORMAT_MAGIC    MAKEFOURCC('X','E','T',' ')
#define KXET_FORMAT_VERSION  0x0100

struct KXETFormatHeader {
    DWORD m_dwMagic;                    // 'XET '
    DWORD m_dwVersion;                  // 0x0100
    DWORD m_dwNumChangeTexture;
    DWORD m_dwNumAniData;
    DWORD m_dwNumAniEventTexChange;
    KXETFormatMultiStage m_kMultiStage1;
    KXETFormatMultiStage m_kMultiStage2;
};

struct KXETFormatChangeTexture {
    DWORD m_dwOffset_OrgTexName;        // 相對檔頭的字串偏移
    DWORD m_dwOffset_ChangeTexName;
};

struct KXETFormatMultiStage {
    DWORD m_dwOffset_BlendTexName;
    DWORD m_dwColorOP;                  // D3DTEXTUREOP
};

struct KXETFormatAniData {
    DWORD m_dwOffset_AniName;
    float m_fTransitionTime;
    float m_fAniMaxTime;
    WORD  m_wNumAniEventTexChange;
    WORD  m_wIndexAniEventTexChange;
};

struct KXETFormatAniTexChangeEvent {
    DWORD m_dwOffset_OrgTexName;
    DWORD m_dwOffset_ChangeTexName;
    float m_fEventStart;
    float m_fEventEnd;
};
```

**區段順序**（由 `Get*Offset()` 計算，全部相對檔頭）：

```
[0]                                KXETFormatHeader
+ sizeof(header)                   ChangeTexture[m_dwNumChangeTexture]
+ numChangeTexture * 8             AniData[m_dwNumAniData]
+ numAniData * 20                  AniEventTexChange[m_dwNumAniEventTexChange]
+ numAniEventTexChange * 20        字串區（offset 指向此處）
```

**語意**：`.xet` 描述「某個網格在特定動畫時間區間，把原始貼圖換成另一張」——
用於角色變身、武器發光、受擊閃白等效果。
`m_kMultiStage1/2` 是雙層混合（`D3DTOP_MODULATE` 等）。

**`.tet`（貼圖 UV 圖集）**：

```c
#define KTET_FORMAT_MAGIC    MAKEFOURCC('T','E','T',' ')
#define KTET_FORMAT_VERSION  0x0100

struct KTETFormatHeader { DWORD m_dwMagic, m_dwVersion, m_dwNumTextureUV; };

struct KTETFormatTextureUV {
    D3DXVECTOR2 leftTop;        // 8 bytes
    D3DXVECTOR2 rightBottom;
    D3DXVECTOR2 leftBottom;
    D3DXVECTOR2 rightTop;
    D3DXVECTOR2 rectSize;
};  // 40 bytes

// 佈局：
// header (12)
// m_dwNumTextureUV × DWORD     → 每個 key 字串的偏移
// m_dwNumTextureUV × KTETFormatTextureUV (40 bytes)
// 字串區
```

**字串格式**（`GetString`）：

```
WORD wLength           // UTF-16 字元數
wchar_t[wLength]       // UTF-16LE
wchar_t NUL
```

`.tet` 把一張大圖切成多個具名小圖（`DLG_SKILL_Passive_01` 等），
透過 `m_pTEX:AddRect("KEY", leftTop, rightTop, leftBottom, rightBottom)` 建立。
**資產中部分 `.tet` 是文字 Lua**（`X2Viewer` 的 `General.tet`/`Script.tet`），
部分為此 binary 格式；讀取器先試 magic，失敗則當 Lua 執行。

---

## 4. 貼圖

### 4.1 支援格式

| 副檔名 | 解碼器 | 說明 |
|---|---|---|
| `.tga` | 自訂或 CxImage | 多為 32-bit BGRA 未壓縮 |
| `.dds` | D3DX | DXT1/DXT3/DXT5、`A8R8G8B8` |
| `.bmp` | D3DX / CxImage | |
| `.png` | CxImage | 少數 |
| `.jpg` | CxImage | 截圖用 |

客戶端用 `D3DXCreateTextureFromFileInMemoryEx`（`KTDXDeviceTexture.cpp:141`），
並在載入時依尺寸自動降級為 DXT1/DXT3（`uWidth>=256` 時縮到 1/4 等）。

**格式統計（`grep D3DFMT_`）**：`A8R8G8B8` 最多，其次是一堆降級格式（`A4R4G4B4`、`A1R5G5B5`…），
以及 `DXT1`/`DXT3`。

**WebGPU 對映**：

| D3D9 | WebGPU |
|---|---|
| `D3DFMT_A8R8G8B8` | `bgra8unorm`（sRGB 用 `bgra8unorm-srgb`） |
| `D3DFMT_DXT1` | `bc1-rgba-unorm` |
| `D3DFMT_DXT3` | `bc2-rgba-unorm` |
| `D3DFMT_DXT5` | `bc3-rgba-unorm` |
| `D3DFMT_A8` | `r8unorm`（alpha 遮罩） |

> **注意**：BC 壓縮格式在 WebGPU 中**需要 `texture-compression-bc` feature**，
> 多數桌面瀏覽器支援，Safari/部分行動裝置不支援。
> 策略：伺服器提供「BC 原檔」與「已解壓 RGBA8」兩種變體，客戶端依 `adapter.features` 選擇。

### 4.2 `.tet` 與貼圖的關聯

貼圖檔名慣例：`xxx.tga` 對應 `xxx.TET`（同路徑、副檔名改 `TET`）。
`KTDXDeviceTexture` 載入時自動嘗試載入同名 `.tet`（見 §3.4 的 `deviceTexUVRectName` 計算：
把 device ID 最後 3 個字元換成 `TET`）。

---

## 5. 音訊

| 格式 | 解碼 | 說明 |
|---|---|---|
| `.ogg` | FMOD Ex | BGM、語音（135 個） |
| `.wav` | FMOD Ex | 少量音效（5 處引用） |

`CKTDXDeviceSound` 用 `FMOD::System_Create` + `createSound(..., FMOD_CREATESOUNDEXINFO)`（`KTDXDeviceSound.cpp:54`）。
3D 音效透過 `FMOD_3D`。

**Web 對映**：`AudioContext` + `decodeAudioData`（Ogg Vorbis 在 Chrome/Firefox/Edge 支援；
**Safari 不支援 Ogg** ⇒ 需要 Bun 端即時轉 AAC/Opus，或預先轉檔）。
建議：Bun 端以 `Bun.spawn` 呼叫 `ffmpeg` 或使用 WASM 解碼器，快取為 Opus/AAC。

3D 定位：`PannerNode`（HRTF）+ `AudioListener` 綁定攝影機。

---

## 6. 字型與字串表

### 6.1 `.ess` 字串表

**檔案有兩種磁碟編碼（實測，必須依 BOM 判別）**：

| 檔案 | BOM | 編碼 | 條目數 | 實測內容 |
|---|---|---|---|---|
| `X2Viewer/General.ess`（原始碼附帶，韓文） | `FF FE` | **UTF-16LE** | 4,774 | `0\t엘소드`、`1\tElsword`、`2\tBookTable 열기 실패`、`100\t기타` |
| `data/general.ess`（HK 出貨，繁中，1,780,416 B） | `EF BB BF` | **UTF-8** | 30,585 行 | `0\t艾爾之光`、`2\t開啟BookTable失敗` |

⇒ 兩者**字元編碼不同，但之後的處理完全相同**：先解碼成字串，再**逐字元 XOR `0x10`**。
`XOR 0x10` 作用於「**Unicode 碼位**」（即解碼後的字元），不是原始位元組 ——
所以必須**先完成編碼解碼，再做 XOR**，順序反了會把 UTF-16 的低位元組破壞。

**格式**（`KTDXStringTable.cpp:192` 的 `LoadStringTable`）：

```
[編碼嗅探]
  bytes[0..1] == FF FE  → UTF-16LE，跳過 2 bytes           （KR / X2Viewer）
  bytes[0..2] == EF BB BF → UTF-8，跳過 3 bytes             （HK / TW / 出貨版）
  否則                    → 以 UTF-8 嘗試                   （無 BOM 的舊檔）
       ↓ 解碼成 JS string
每行：以 \r\n 結尾（最後一筆後面還有一個空行，必須跳過）
內容：[index]\t[text]
處理：
  1. 對整行（含 index 的數字）**逐字元 XOR 0x10**
  2. 找第一個 \t（XOR 還原後才是真正的 tab）
  3. 左邊為 index（十進位），右邊為 text
  4. text 中的 "\n"（反斜線 + n 兩個字元）替換為 CRLF
  5. 依序 push_back，index 必須等於 0,1,2,...（實測 4,774 筆 0 個不連續）
```

> **為什麼必須「先 XOR 再分割」**：`'0'`(0x30) ^ 0x10 = 0x20，`'\t'`(0x09) ^ 0x10 = 0x19。
> 檔案裡存的是**已 XOR 的內容**：未加密的 `"0\tHello"` 在檔案中是 `" \x19uy}}~"`。
> 讀取端**先整行 XOR 0x10 還原**，才會得到 `"0\tHello"`，此時 `\t` 才是 tab。寫入時順序相反。

```ts
function decodeEss(bytes: Uint8Array): string[] {
  let text: string;
  if (bytes[0] === 0xff && bytes[1] === 0xfe) {
    text = new TextDecoder('utf-16le').decode(bytes.subarray(2));       // KR
  } else if (bytes[0] === 0xef && bytes[1] === 0xbb && bytes[2] === 0xbf) {
    text = new TextDecoder('utf-8').decode(bytes.subarray(3));          // HK/TW
  } else {
    text = new TextDecoder('utf-8').decode(bytes);                      // 無 BOM
  }
  const out: string[] = [];
  for (const line of text.split(/\r?\n/)) {
    if (line.length === 0) continue;                                    // 末尾空行
    const plain = [...line].map(c => String.fromCharCode(c.charCodeAt(0) ^ 0x10)).join('');
    const tab = plain.indexOf('\t');
    if (tab < 0) throw new Error(`bad .ess line: ${JSON.stringify(plain)}`);
    const idx = Number(plain.slice(0, tab));
    if (idx !== out.length) throw new Error(`index mismatch at ${out.length}: got ${idx}`);
    out.push(plain.slice(tab + 1).replace(/\\n/g, '\r\n'));
  }
  return out;
}
```

**索引定義**：`KTDXLIB/StringID_def1.h` ～ `StringID_def13.h`，
共 **30,536 個不同的 `STR_ID_*` 名稱**（13 個檔案的 `_ENUM(...)` 定義行去重後的數量）。
以 `STR_ID_0` 起連續編號到 `STR_ID_30534`（**中間 0 個缺號**），外加 **`STR_ID_EMPTY = -1`**（哨兵值）。
13 個檔案是「分段的同一張表」（為了編譯速度拆檔），每檔開頭有 `#ifdef __NEVER_DEFINED_MACRO__` 包住
的 `enum {`、結尾再 `};`，所以**單獨看任一檔都不成語法**，必須合併展開。

> 每段開頭會用**別名續接**語法接上一個檔案的最後一個編號：
> 上一檔結尾 `_ENUM( STR_ID_2499 )`、下一檔開頭 `_ENUM( STR_ID_2500 = STR_ID_2499 + 1 )`。
> ⇒ `STR_ID_2499` 因此在整份程式庫中**出現兩次**（def1 宣告一次、def2 當右運算元引用一次），
> 但它**只被宣告一次**，語意不受影響。

> 🚨 **更正（輪次 45）：30,548 的來源被說反了**
>
> 舊文寫「造成**同一名稱計數 30,548 次** …… 重複的 12 個只是別名引用」。
> 實測（`grep -o "STR_ID_[A-Za-z0-9_]*" | wc -l`）：
>
> | 口徑 | 數量 | 說明 |
> |---|---|---|
> | **所有 `STR_ID_` 字串出現次數** | **30,548** | 含 12 個別名行**右側的被引用名** |
> | **別名定義行**（`= STR_ID_… + 1`） | **12** | `STR_ID_2500/5000/…` 這 12 個 |
> | **`_ENUM(` 後的宣告名去重** | **30,536** | ✅ **權威數字** |
>
> ⇒ 算式：**30,548 − 12 = 30,536**。
>
> ⚠️ **關鍵**：30,548 **不是「名稱計數」也不是「重複的名稱數」** ——
> 它是「**字串出現次數**」。這 12 個重複**不是 12 個不同名稱各重複一次**，
> 而是**12 個別名行各把一個舊名稱多提了一次**。
> 若照舊文理解成「有 12 個重複名稱」，會誤以為要去做名稱去重，但**實際上是語法引用**。
>
> ⇒ 匯出腳本的**正確**做法：只抓 `_ENUM(` 之後、`=` 或 `)` 之前的**宣告名**，
> 並略過 `#ifdef __NEVER_DEFINED_MACRO__` 區塊。這樣**不需要任何去重**，
> 直接得到 30,536（實測：宣告名出現 30,536 次，**相異也是 30,536**，`uniq -d` 為空）。

~~HK 出貨版 `data/general.ess` 的 30,585 行與此對齊（多 49 條尚未進 header，屬新增字串）。~~
⇒ ⚠️ **已作廢（輪次 45）**：`data/general.ess` **不在本 repo**
（`find . -iname "*.ess"` 只有 `./X2Viewer/General.ess` 一個檔，且無 `data/` 目錄），
30,585 這個數字**在本 repo 內無法複驗** ⇒ 標 **C 級**。
「多 49 條屬新增字串」是**建立在無法驗證的數字上**的推論，不可當結論。
`StringTableGeneral.xlsm` 的 `StringTable` sheet（2,614 列）是它的企劃來源，
欄位 `ID / ENUM / TYPE / STRING`，其中 `ENUM` 就是 `STR_ID_n`。

**格式字串**（`CKTDXStringTable::GetReplacedString(ID, szParamTypeList, ...)`）：
佔位符是 **`@1`、`@2`…**，不是 printf 的 `%s`。

> ⚠️ **類別名更正（輪次 45）**：舊文寫 `KTDXStringLoader::GetReplacedString`
> 並標型別串 `"iI sSlL"`（6 個）—— 那是 **`KTDXLIB/KTDXStringLoader.cpp:42` 的死類別**
> （全 repo **0 個使用處**）。**實際生效的是 `KTDXLIB/KTDXStringTable.cpp:26`**
> 的 `CKTDXStringTable`，它支援 **15 個** `case` 標籤（9 個實作 + 6 個空實作；`KTDXStringTable.h:126` 的
> `GET_REPLACED_STRING` 巨集走這裡）。下表已補齊。

| 符號 | `va_arg` 型別 | 意義 |
|---|---|---|
| `h` | `int` | 十進位，**正數加 `+`** |
| `i` | `int` | 十進位 |
| `e` | `double` | `%.2f` 後 `_wtof`，**正數加 `+`** |
| `f` | `double` | `%.2f` 後 `_wtof`（尾端 0 去掉） |
| `I` | `int` | string-id（巢狀引用另一個字串） |
| `s` | `char*` | ANSI，經 `KncUtil::toWideString` |
| `S` | `wchar_t*` | UTF-16，直接串接 |
| `l` | `std::string` | 經 `KncUtil::toWideString` |
| `L` | `std::wstring` | 直接串接 |
| `m` / `M` | **不取參數** | ⚠️ **空實作**（英語圈日曆格式，未完成 ⇒ 輸出空字串） |
| `o` / `O` | **不取參數** | ⚠️ **空實作**（序數，未完成 ⇒ 輸出空字串） |
| `n` / `N` | **不取參數** | ⚠️ **空實作**（序數，未完成 ⇒ 輸出空字串） |

⇒ **重寫時 `m/M/o/O/n/N` 必須輸出空字串**，不可「照語意」實作成日期／序數 ——
否則輸出與原版不同。詳見 `05_gamedata.md` §8.4。

> ✅ **輪次 52 在 repo 內完整重跑（本節全部數字都是 A 級）**：
> 對 `X2Viewer/General.ess`（300,904 B）實測：
>
> | 項目 | 文件值 | 實測 |
> |---|---|---|
> | BOM | `FF FE`（UTF-16LE） | `fffe` ✅ |
> | 條數 | 4,774 | 4,774（`split('\n')` 得 4,775 段，尾端空段不計）✅ |
> | index 連續 `0..4773` | 是 | `ids == range(4774)` → `True` ✅ |
> | `@1` 出現 | 362 | 362 ✅ |
> | `@2` 出現 | 111 | 111 ✅ |
> | 含 `\n`（跳脫）的行 | 875 | 875 ✅ |
> | `ID 27` 是**唯一**合法空字串 | 是 | `repr(txt[27]) == '27\t\x1d'` ✅ |
>
> 解碼驗證：XOR `0x10` 後前兩行是 `0\t엘소드`、`1\tElsword`，
> `ID 26` 是 `26\t동일한 이름의 아이템이 있습니다.\\n정말 받아오시겠습니까?`
> —— **與本節範例完全吻合**。
>
> ✅ **`CKTDXStringTable` 的 15 個 `case`**：`grep -c "case '"` = **15** ✅，
> 且 `KTDXLIB/KTDXStringTable.cpp:26` 正是 `GetReplacedString` 的定義行 ✅。
> ✅ **`StringTable` sheet 2,614 列**（`openpyxl` `max_row`）✅。

**`General.ess` / `Script.ess`**：在 `CKTDXApp` 建構時載入。
`General.ess` 在資產庫中（`data/` 下）；`Script.ess` 與其同格式，從 KOM 載入。

**新架構**：Bun 端把 `.ess` 解析成 `Map<number, string>`，
以 JSON 傳給客戶端（或直接轉成 `.json` 快取）；`STR_ID_*` 常數由 `StringID_def*.h` 自動產生 TS 列舉。

### 6.2 字型

| 檔案 | 大小 | 用途 |
|---|---|---|
| `msjh.ttf` | 21 MB | 微軟正黑體（繁中主字型） |
| 其他 5 個 TTF + 1 TTC | — | 自訂英數/裝飾字型 |

客戶端用 GDI 或 FreeType（`USE_FREE_TYPE` 巨集，`KTDGFreeTypeFont.cpp`）產生字型 atlas。
`CKTDGDeviceFont` 支援外框（`iOutLineSize`）、粗體（`iWeight`）、放大倍率（`enlargeNum`）。

**Web 對映**：
- 靜態字型：`FontFace` API 載入 TTF，用 Canvas2D 產生 atlas（`OffscreenCanvas` + `measureText`）。
- 動態文字：DOM overlay（`<div>` + CSS）在 WebGPU canvas 之上，或 Canvas2D layer。
- **CJK 難點**：30,536 個字串、數千個漢字 ⇒ 不能用「一頁 atlas」。
  必須用 **SDF atlas（多頁）+ LRU 淘汰**，或用 WebGPU 的 `texture-array` 分頁。

---

## 7. Lua 腳本與加密

### 7.1 兩種加密

**（A）`XORDecrypt`（預設）** — `KTDXCommonFunc.h:806`

```cpp
int aDecryptionKey[5] = { XOR_KEY30, XOR_KEY42, XOR_KEY14, XOR_KEY22, XOR_KEY40 };
// = { 0xcc3d4ffb, 0x593cdeaf, 0xcf4235de, 0xde34bd78, 0x52b34a75 }

for (i = 0; iKeyIndex < 5; iKeyIndex++ each 4 bytes) {
    int iBufTemp;  memcpy(&iBufTemp, src + iCryptedSize, min(4, remain));
    int iEncryptData = iBufTemp ^ (aDecryptionKey[iKeyIndex] ^ XOR_KEY49);  // XOR_KEY49 = 0x38d2dfa4
    memcpy(out, &iEncryptData, 4);   // 小端
}
```

即：**每 4 bytes 一組，依序使用 5 個 key 輪替，每個 key 先與 `XOR_KEY49` XOR 再用**。
不足 4 bytes 的尾端以零填充（`memset(pBuf,0,5)` 後只 copy `iRemainSize`）。
加密與解密**是同一個函式**（XOR 對稱）。

`X2Patcher/FileCrypt.cpp` 與 `X2Lib/X2SimpleEncryption.cpp` 是不同用途：
- `X2SimpleEncryption`：`+7/+15/+21` 位移（第 5、10 byte 特別處理），用於「外部資料交換」的簡單混淆。
- `FileCrypt`：KOM 內 Lua 的 XOR（即上述）。

**（B）`XORCRCDecrypt`（`X2OPTIMIZE_ENFORCE_IMPORTANT_DATA_ENCRYPTION`）** — `KTDXCommonFunc.h:747`

同樣的 5 個 key，但：
1. key 陣列先與 `XOR_KEY49` XOR。
2. 以「**小寫檔名（UTF-16 → 低位元組串）+ 檔案大小（小端 u32，最多 4 bytes）**」計算 CRC，
   用 CRC 的結果**旋轉 key**（`iByteIndex % iKeySize`）。
3. 再逐位元組 XOR（`CRC.CalculateAndDecrypt`）。

⇒ 金鑰與**檔名、檔案大小**綁定，複製到別的檔名就解不開。

> ✅ **輪次 52 逐字驗證（`KTDXLIB/KTDXCommonFunc.h`）**：
>
> | 常數 | 文件值 | 實測行號／值 |
> |---|---|---|
> | `XOR_KEY14` | `0xcf4235de` | `:21` ✅ |
> | `XOR_KEY22` | `0xde34bd78` | `:29` ✅ |
> | `XOR_KEY30` | `0xcc3d4ffb` | `:37` ✅ |
> | `XOR_KEY40` | `0x52b34a75` | `:47` ✅ |
> | `XOR_KEY42` | `0x593cdeaf` | `:49` ✅ |
> | `XOR_KEY49` | `0x38d2dfa4` | `:56` ✅ |
> | `aDecryptionKey[5]` 順序 | `{30,42,14,22,40}` | `:808` ✅ |
> | XOR 運算 | `iBufTemp ^ (aDecryptionKey[i] ^ XOR_KEY49)` | `:835` ✅ |
>
> ⚠️ **同一組 key 出現兩次，順序相同但宣告不同**：
> `s_aiXorKeys[5]`（`:751`，CRC 版用）與 `aDecryptionKey[5]`（`:808`，XOR 版用）
> —— 兩者都是 `{30,42,14,22,40}`，**不是不同的 key 集**。
> 重寫時**只需一組常數**。
>
> 📌 另記：`:756` 的 `((int*)&abyXORKey1[0])[i] ^= XOR_KEY49;` 證實文件所說
> 「CRC 版會先把 key 陣列與 `XOR_KEY49` XOR」。

**判定順序**（`CKTDXApp::LoadAndDoMemory_ErrorCode`）：
1. 從 KOM 取出成員資料。
2. 若成員標記 `MFI_COMPRESSEDDATA`，先解壓（zlib）。
3. 若 `bEncryption` 為真，套用 XOR/XORCRC 解密。
4. 交給 Lua VM 執行。

> 注意順序：`X2OPTIMIZE_ENCRYPT_AFTER_COMPRESS` 時為「先壓縮再加密」，
> 因此解密必須在解壓**之前**（原始碼即如此：先 `XORCRCDecrypt` 到緩衝，再 `uncompress`）。

### 7.2 客戶端 Lua 腳本清單

`X2Lib/*.cpp` 中以 **寬字串字面值 `L"....lua"`** 出現的 `.lua` 共 **913 個不同檔名**
（`grep -rhoE 'L"[A-Za-z0-9_.\\-]+\.lua"' X2Lib --include=*.cpp | sort -u`）。
這是**客戶端會實際嘗試載入的腳本全集**；它們**不在 repo 內**，而是打包在 `dataXXX.kom` 中。

**口徑說明（很容易對不上數字，先講清楚）**：

| 量測方式 | 數量 | 說明 |
|---|---|---|
| `L"...lua"` 寬字串字面值（`X2Lib/**/*.cpp` 遞迴） | **913** | ★ 本規格採用這個數字（出現 1,308 次，去重 913） |
| 同上，不分大小寫去重 | 913 | 沒有僅大小寫不同的重複檔名 |
| 若把 `X2Lib/**/*.h` 一併納入 | *914* | 只多 1 個（`DLG_DungeonMap_UI.lua`）—— 口徑必須寫明「僅 `.cpp`」才有 913 |
| 一般 `"..."`（窄字串）字面值（含 `.h`） | 919 | 多出的 6 個是 `Config_*` 分支／測試檔，以 `char*` 傳入 |
| **repo 內實際存在的** `.lua`（排除 `luajitLib/`） | **701** | 只有伺服器腳本與工具腳本，**不含** 913 個客戶端腳本。⚠️ 輪次 25 更正：原寫 **308** 是錯的（`tools/audit_asset_counts.py` 實測），且 308 與本段下方的分項相加（465+35+90=590）自相矛盾 |

⇒ **`719`（repo 內 `.lua` 總數，含 `luajitLib/` 的 18 個）** 與 **`913`（客戶端會載入的腳本）**
是兩個完全不同的集合，**前者不是後者的子集**：
* repo 內的 **701** 個絕大多數是 `KncWX2Server/ServerResource/` 的**伺服器**腳本
  （頂層 **75** + `CN` 74 / `EU` 79 / `JP` 86 / `TW` 77 / `US` 74 = **465** 個，語系目錄是同一組檔案的翻譯副本）
  與 `GameServer/RobotPattern/` 的機器人行為腳本（**35** 個）、`config/` 目錄下共 **137** 個設定
  （GameServer 28 / LoginServer 27 / GlobalServer 27 / ChannelServer 27 / CenterServer 28；
  輪次 25 更正：原寫 **90**）。

  ⇒ **四個分項互斥且完整**（`tools/audit_asset_counts.py` 的 partition 斷言）：

  | 分類 | 數量 |
  |---|---|
  | `ServerResource/`（含語系副本） | 465 |
  | `*/config/` 目錄 | 137 |
  | `config_*.lua` 扁平檔（`KncWX2Server/*/` 直下） | 40 |
  | `GameServer/RobotPattern/` | 35 |
  | 工具／其他 | 24 |
  | `luajitLib/` | 18 |
  | **合計** | **719** |

  ⚠️ 輪次 25 補記：原分項只列 465+35+90，**漏掉**「`config_*.lua` 扁平檔 40 個」與
  「工具／其他 24 個」兩類 —— 這兩類正是 590 與 701 的差額來源。
* 913 個客戶端腳本**一個都沒進 repo** —— 它們只存在於 `.kom`。
* 兩者僅 **5 個檔名重疊**：`Config.lua`、`DLG_Login_Back.lua`、`DLG_Login_Front.lua`、
  `DLG_Map_Village.lua`、`UI_Control_Sound.lua`（同名的不同內容，客戶端版本才是遊戲用的）。

**913 的組成（依檔名前綴）**：

| 前綴／類別 | 數量 | 備註 |
|---|---|---|
| `DLG_*` | **681** | UI 對話框定義，佔 74.6% |
| `Config*` | **37** | `Config_TW_SERVICE.lua`、`Config_HK_SERVICE.lua`、各語系 `_Internal` / `_Test` 變體 |
| 角色技能表 | **5** | `ELSWORD_SWORDMAN`、`RAVEN_FIGHTER`、`EVE_NASOD`、`CHUNG_IRON_CANNON`、`ARA_MARTIAL_ARTIST` —— ⚠️ **AISHA 與 RENA 沒有專屬檔案**，她們的技能表併在 `SkillData.lua` / `NewSkillTemplet.lua` 內 |
| 其他資料／系統腳本 | **195** | 道具、技能、任務、世界、商店、字串等（**已含**下一列的 5 個技能表）。⚠️ 輪次 25 更正：原寫 **190**，但 `681 + 37 + 190 = 908 ≠ 913`；實測為 195（`681 + 37 + 195 = 913`）|

> ⚠️ **加總注意**：上表 `681 + 37 + 195 = 913` 已封閉；「角色技能表 5」是 195 的**子集**，
> 不可再加一次（否則得 918）。輪次 25 已以 `X2Lib/**/*.cpp` 實測：
> 913 個去重檔名、`DLG_*` 681、`Config*` 37、其餘 195，五個 `*_SWORDMAN/*_FIGHTER/*_NASOD/*_CANNON/*_ARTIST`.lua 全數落在 195 內。

**主要分類**：

> 🚨 **這整張表的檔名都在「客戶端 `ClientScript`」目錄內，本 repo 沒有。**
> 伺服器透過 `SimLayer:AddPath("...\ClientScript")` 取得它們
> （`config_gs_TW_SERVICE.lua:97`；機制見 `05_gamedata.md` §14.0(b)）。
> **不要在 repo 裡找這些檔。**

| 類別 | 範例 |
|---|---|
| 設定 | `Config.lua`、`Config_TW_SERVICE.lua`、`Config_HK_SERVICE.lua` |
| 列舉 | `Enum.lua` |
| 技能 | `SkillData.lua`、`NewSkillTemplet.lua` |
| 道具 | `Item.lua`、`ItemTrans.lua`、`SetItem.lua`、`SetItemTrans.lua` |
| 特效 | `EffectSet.lua`、`DamageEffect.lua` |
| 任務 | `FieldQuest.lua`、`FieldSubQuest.lua`、`AccountQuest.lua` |
| 世界 | `WorldData.lua`、`Area.lua` |
| 商店 | `CashShopCategory.lua`、`CashShopItemList.lua` |
| UI | `DLG_*`（**681 個**，如 `DLG_Cash_Shop_Mainpage.lua`）；這是最大宗，佔全部 74.6% |
| 系統 | `GameOptions.lua`、`StringFilter.lua`、`PlayerID.lua`、`Book_Table.lua` |
| 角色 | 僅 5 支：`ELSWORD_SWORDMAN`、`RAVEN_FIGHTER`、`EVE_NASOD`、`CHUNG_IRON_CANNON`、`ARA_MARTIAL_ARTIST`；AISHA / RENA 無專屬檔 |

### 7.3 Lua ↔ C++ 綁定介面（規模）

| 綁定方式 | 數量 |
|---|---|
| `lua_tinker::decl(state, "name", ptr)` | 85 個不同全域名稱 |
| `lua_tinker::class_def<T>(state, "method", fn)` | **1309 個**不同方法名 |
| `lua_tinker::def("name", fn)` | 43 個 |

`class_def` 的前 10 名（依綁定數）：

| 類別 | 綁定方法數 |
|---|---|
| `CX2GUNPC` | 231 |
| `CX2Game` | 112 |
| `CX2GameUnit` | 67 |
| `CX2Main` | 63 |
| `CKTDGUIDialog` | 56 |
| `CX2TrainingGameUI` | 44 |
| `CX2GameEdit` | 42 |
| `CX2GUUser` | 37 |
| `CX2PET` | 36 |
| `CKTDGUIComboBox` | 35 |

⇒ **要在瀏覽器裡完整執行既有 Lua 腳本是不現實的**（1309 個綁定方法、231 個 NPC 方法）。
**策略**：把 Lua 當「**資料表格式**」而非「執行環境」：

1. **資料型 Lua**（`Item.lua`、`SkillData.lua`、`Enum.lua`）→ 在 Bun 端用嵌入式 Lua VM 執行一次，
   把結果轉成 JSON/TS 型別，快取。這類腳本只呼叫 `Table:AddRow{...}` 形式的建構子，容易沙箱化。
2. **行為型 Lua**（NPC AI、副本腳本、UI 邏輯）→ **改寫成 TypeScript**，以 Lua 的結構為對照。
   這是必要的人工工作，但只針對實際用到的腳本（非全部 913 個；其中 681 個是純 UI 版面定義，可自動轉換）。

沙箱規則：
- 停用 `os`、`io`、`loadfile`、`dofile`、`require`。
- 只注入白名單全域（`Table`、`ENUM` 等資料收集器）。
- 執行時間上限 50 ms／腳本，記憶體上限 64 MB。

---

## 8. Runtime KOM 串流架構（核心設計）

### 8.1 目標

1. **不離線轉檔**：3 GB 資產保持原始 `.kom`。
2. **首包快**：進入村莊 < 3 秒（含角色、場景、UI）。
3. **可快取**：瀏覽器端 Cache API + HTTP ETag（= KOM 的 Adler-32）。
4. **可漸進**：低階遠端場景先載低解析度。

### 8.2 元件

```
┌─────────────────────────────────────────────────────────┐
│ Browser                                                  │
│  AssetClient                                             │
│   ├ manifest: 取得 {path → {kom, offset, size, etag}}    │
│   ├ fetch(path) → GET /asset/<urlencoded-path>           │
│   └ cache: CacheStorage（key = path + etag）             │
└───────────────┬─────────────────────────────────────────┘
                │ HTTP/2
┌───────────────┴─────────────────────────────────────────┐
│ Bun: komd                                                │
│  ├ KomRegistry: 啟動時掃 173 個 KOM，建全域索引（~10-80MB）│
│  ├ GET /manifest?since=<etag> → 差量索引（JSON/gzip）     │
│  ├ GET /asset/:path → 讀 slice → 解壓 → 回傳              │
│  │    - ETag: <adler32>                                 │
│  │    - Cache-Control: immutable, max-age=31536000       │
│  │    - 支援 Range（已解壓後的位元組範圍）                 │
│  ├ GET /asset-batch?paths=a,b,c → multipart 批次          │
│  └ 解壓快取: LRU（記憶體）+ 磁碟（`/var/cache/elsword`）  │
└─────────────────────────────────────────────────────────┘
```

### 8.3 Manifest 設計

```ts
export interface AssetManifest {
  version: string;              // KOM 集合的整體雜湊
  files: Record<string, AssetEntry>;
}
export interface AssetEntry {
  kom: string;                  // 'data042.kom'
  off: number;                  // 壓縮資料起始偏移
  csize: number;                // 壓縮大小
  size: number;                 // 解壓大小
  algo: 0 | 1;
  etag: string;                 // Adler-32 hex
  mtime: number;                // DOS time
}
```

- 全量 manifest 約 173 個 KOM × 平均 5k 成員 = **~86 萬筆**；
  JSON 約 80–120 MB，gzip 後 ~12 MB。
- **改良**：manifest 分片（`manifest-000.json` … `manifest-172.json`），
  客戶端只抓「當前場景/角色」需要的分片。
- 或用 **二進位 manifest**（每筆固定 32 bytes + 字串池），可壓到 30 MB、gzip 後 ~5 MB。

### 8.4 串流與解壓

```ts
// packages/kom/src/serve.ts
Bun.serve({
  async fetch(req) {
    const url = new URL(req.url);
    if (url.pathname.startsWith('/asset/')) {
      const path = decodeURIComponent(url.pathname.slice(7));
      const entry = registry.lookup(path);
      if (!entry) return new Response('not found', { status: 404 });

      if (req.headers.get('if-none-match') === `"${entry.etag}"`) {
        return new Response(null, { status: 304 });
      }

      const cached = await cache.get(entry.etag);
      if (cached) {
        return new Response(cached, {
          headers: { 'ETag': `"${entry.etag}"`, 'Cache-Control': 'public, max-age=31536000, immutable',
                     'Content-Type': guessType(path) },
        });
      }

      const raw = await registry.readCompressed(entry);
      const data = entry.algo === 0 ? Bun.inflateSync(raw) : lzmaDecode(raw);
      await cache.put(entry.etag, data);

      return new Response(data, {
        headers: { 'ETag': `"${entry.etag}"`, 'Cache-Control': 'public, max-age=31536000, immutable',
                   'Content-Type': guessType(path), 'Content-Length': String(data.length) },
      });
    }
    // ... /manifest, /asset-batch
  },
  port: 8080, hostname: '0.0.0.0',
});
```

### 8.5 客戶端載入流程

```ts
// 1. 啟動：抓 manifest 分片（依上次遊玩紀錄預測）
const manifests = await Promise.all([
  asset.getManifest('core'),        // UI、字型、常用特效
  asset.getManifest('char-elsword'),
  asset.getManifest('map-ruben'),
]);

// 2. 進村莊：並行抓「場景必需的資產」
await asset.prefetch([
  'dat/World/Ruben/Field.x',
  'dat/World/Ruben/Field.TET',
  // ...
]);

// 3. 漸進：背景預取相鄰地圖
asset.prefetchInBackground(['dat/World/Ruben_North/...']);
```

### 8.6 快取策略

| 層級 | 位置 | 內容 | 失效 |
|---|---|---|---|
| L1 | 瀏覽器記憶體 | 已解壓的 `ArrayBuffer`（LRU，上限 256 MB） | 分頁關閉 |
| L2 | CacheStorage | 原始 bytes（key = path+etag） | etag 變更 |
| L3 | Bun 記憶體 | 已解壓 bytes（LRU，上限 2 GB） | 重啟 |
| L4 | Bun 磁碟 | 已解壓檔案（`/var/cache`） | mtime 變更 |

### 8.7 首屏預算（實測推算）

| 項目 | 大小 | 時間（10 Mbps） |
|---|---|---|
| HTML+JS bundle（gzip） | 1.5 MB | 1.2 s |
| core manifest | 1 MB | 0.8 s |
| 字型（msjh 子集化 4k 字） | 800 KB | 0.6 s |
| 村莊場景（KOM 解壓後） | 8 MB | 6.4 s |
| 角色模型 + 貼圖 | 3 MB | 2.4 s |
| UI 貼圖 | 2 MB | 1.6 s |
| **合計** | ≈16 MB | ≈13 s |

超標 ⇒ 必須做：
1. **貼圖降解析度**（第一階段載 1/4 尺寸，背景補高清）。
2. **字型子集化**（只載常用 3000 字，其餘按需）。
3. **場景串流**（先載可見 sector，其餘背景）。
4. **HTTP/2 多工 + Brotli**（`.kom` 內已是壓縮資料，但解壓後的網格/JSON 可再壓）。

---

## 9. 資產工具（`x2tool`）

舊系統的 8 支工具合併為一支 CLI：

```
x2tool kom list <file.kom>                 # 列出成員
x2tool kom extract <file.kom> <name> <out> # 解出單一成員
x2tool kom extract-all <file.kom> <dir>    # 全部解出
x2tool kom verify <file.kom>               # 驗證 Adler-32
x2tool kom index <dir>                     # 建立全域索引
x2tool ess dump <file.ess>                 # 解出字串表為 JSON
x2tool xet info <file.xet>                 # 顯示貼圖動畫表
x2tool tet info <file.tet>                 # 顯示 UV 圖集
x2tool x info <file.x>                     # 顯示網格/骨骼結構
x2tool lua run <file.lua>                  # 在沙箱執行資料型 Lua
x2tool scriptdata import <xls> <out>       # Excel → TS 型別 + JSON
```

**實作語言**：TypeScript（Bun），與伺服器共用 `packages/kom`、`packages/assets`。

---

## 10. 格式速查表

| 副檔名 | 魔數 | 讀取器 | Web 對映 |
|---|---|---|---|
| `.kom` | `KOG GC TEAM MASSFILE V.0.3.` | `KomArchive` | HTTP 串流 |
| `.x` (text) | `xof 0303txt 0032` | `XLoader` / 自訂 | `BufferGeometry` + `Skeleton` |
| `.x` (binary) | `xof 0302bin 0032` | 同上 | 同上 |
| `.ksm` | `KSM ` + `0x0200` | 自訂 | 同上 |
| `.xet` | `XET ` + `0x0100` | 自訂 | 材質切換時間軸 |
| `.tet` | `TET ` + `0x0100` | 自訂 | UV 圖集 |
| `.ess` | 無（UTF-16LE 或 UTF-8 BOM） | `ScriptStringTable` | JSON |
| `.lua` | 無（XOR 0x10 的加密） | Lua VM / 沙箱 | TS 改寫或 JSON |
| `.tga` / `.dds` / `.bmp` | 標準 | `TextureLoader` | `GPUTexture` |
| `.ogg` / `.wav` | 標準 | FMOD → `AudioContext` | `AudioBuffer` |
| `.fx` | HLSL text | `D3DXCreateEffect` | WGSL 改寫（見 `09_webgpu_client.md`） |
| `.avi` | RIFF | BandiVideo | `<video>` / WebCodecs |

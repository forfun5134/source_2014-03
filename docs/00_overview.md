# 00 — 總覽：Elsword（KR / Els_HK 2014-03 版）完整重寫規格

> 目標技術棧：**TypeScript 7.1 + Bun 1.4.5 + WebGPU**
> 目標產出：Client / Server 全端可重寫之完整規格
> 依據來源：`/home/user/source_2014-03`（原始 C++ 原始碼，commit `86749ef`）＋ 資產庫 `kaze170/Els_HK_2014-03-13`

---

## 1. 文件目的

本規格書要把一份 **2014 年 3 月的 Elsword（韓國 KOG 開發、台灣/香港營運 `TWHK` 分支）C++ 伺服器與 DirectX 9 客戶端原始碼**，
完整、無歧義地描述成一份可以「重寫」的工程規格：不是把程式碼翻成 TypeScript，而是把**行為、資料格式、通訊協定、資產格式、遊戲規則**
以實作中立的方式寫清楚，讓新的 TypeScript/Bun/WebGPU 實作能與舊系統在語意上等價。

- 讀者假設：熟悉網路程式設計與遊戲伺服器，但不熟悉這份 2003–2014 年間累積的韓國程式碼。
- 所有**識別字、型別名、封包名、資料表名、旗標名一律保留原始英文**（例如 `EGS_GET_SERVER_SET_LIST_REQ`、`KUnitInfo`、`SERV_PVP_NEW_SYSTEM`），
  僅敘述與說明使用繁體中文。
- 每一項敘述都必須能追溯到原始碼檔案；章節末的「證據」段落列出對應的檔案與行號範圍。

---

## 2. 原始碼資產清冊（實測）

| 目錄 | 規模 | 角色 |
|---|---|---|
| `X2/` | 客戶端 exe 專案、`Media/`、資源 | 客戶端進入點、視窗、INI |
| `X2Lib/` | **312 `.h` / 292 `.cpp`**，約 **93 萬行**（實測 930,461 行） | 客戶端遊戲邏輯、UI、狀態機、封包、單位、AI。⚠️ 輪次 26 更正：原寫 305/288 |
| `KTDXLIB/` | 約 **21 萬行** | DX9 引擎層：裝置、材質、字型、特效、GUI、UDP、KOM 管理器 |
| `KncWX2Server/Common/` | 約 **47.5 萬行** | 伺服器共用層：Event/Serializer/NetLayer/SimLayer/FSM/Room/Enum/DB/X2Data |
| `KncWX2Server/{GameServer,CenterServer,LoginServer,ChannelServer,GlobalServer}` | GameServer 約 **25 萬行** | 五支伺服器進程 |
| `X2ServerProtocol/` | 5,502 行 | 較舊的 socket / event 層（第二代，已被 `Common/` 取代，僅作歷史參考） |
| `KNCSDK/Include/` | 約 **7.9 萬行**（實測 79,429） | 傳輸序列化、加密、Lua 5.0.2/5.1.4、cryptopp、luabind、Thread |
| `DataBase/` | **Database1**：216 tables / 395 SP / 21 func / 5 views；**Database2**：68 tables / 132 SP / 0 func / 1 view ⇒ 合計 284 tables / **527 SP** / 21 func / **6 views** | MS SQL Server 資料庫專案（`DataBase/Database2/{Database1,Database2}/`，輪次 26 補上分庫口徑與合計） |
| `ScriptData/` | 81 MB xls/mdb/accdb | 遊戲企劃資料表（Excel 為權威版） |
| `KncWX2Server/ServerResource/` | 75 個 `.lua` + **五個**語系覆蓋目錄（`CN/EU/JP/TW/US`） | 伺服器執行期 Lua 資料表。⚠️ 輪次 26 更正：原寫「六個」，實測只有 5 個 |
| `LuaCommon/`、`luaLib/`、`luajitLib/` | — | `KLuaManager`、`lua_tinker`、LuaJIT 2.0.2 |
| `HShield/`、`XTRAP/`、`IGA/`、`Steamworks/`、`NexonModule/` | — | 反作弊 / 平台 SDK（重寫時全數移除或替換） |
| 29 個專案 | `X2Project_2010.sln` | 見 §6 |

> ⚠️ **輪次 29 提醒：repo 內有 687 個 `.svn/` 目錄、1,780 個中繼檔**（`entries`／`all-wcprops`／
> `dir-prop-base`），全部被 git 追蹤。這些目錄內**沒有任何 `.cpp` / `.h` / `.lua`**，
> 因此上表的行數與檔案數**不受影響**；但任何「掃描全 repo 檔案」的工具都必須先排除它們
> （`entries` 是舊檔名清單，177 個檔提到 `.cpp`）。
> 統一入口：`tools/_repo_walk.py`（實測與 `find` 排除 `.svn` 後完全一致，12,855 檔）。

原始碼規模結論：**X2Lib + KTDXLIB + KncWX2Server/Common + GameServer 合計約 180 萬行**，
其中絕大部分是 2003–2014 年的樣板（template）、`#ifdef` 變體與複製貼上的 UI 程式碼。
真正的「規格密度」集中在少數檔案：`Serializer/*`、`Event.*`、`CommonPacket.h`、`EventID_*.h`、`KTDXApp`、`kom.cpp`、`XSL*`。

---

## 3. 版本與分支事實

- 伺服器設定檔版本字串：`V4.0313.3`（`config_gs.ini` 的 `Internal/OpenTest/Service Version`）。
- 客戶端地區巨集：`CLIENT_COUNTRY_TWHK` → 補丁來源 `http://patch.elsword.com.tw/`，補丁清單 `PatchPath.dat`（`X2Lib/define.h`）。
- 伺服器地區巨集：`SERV_COUNTRY_TWHK`，連帶選擇 `NetError/NetError_def_TW.h`、`OnlyGlobal/ServerDefine/ServerDefine_TWHK.h`。
  ⚠️ **輪次 28 補上一個全篇的基礎前提**：`SERV_COUNTRY_TWHK` **在 repo 內沒有任何生效的 `#define`**。
  它是被**派生**出來的：

  ```cpp
  // KncWX2Server/Common/ServerDefine.h:4601-4604
  #if defined(SERV_COUNTRY_TW) && !defined(SERV_COUNTRY_TWHK)
      #define SERV_COUNTRY_TWHK
  #elif defined(SERV_COUNTRY_HK) && !defined(SERV_COUNTRY_TWHK)
      #define SERV_COUNTRY_TWHK
  #endif
  ```

  而 `SERV_COUNTRY_TW` / `SERV_COUNTRY_HK` 在 `ServerDefine.h:4571-4580` 也只以**註解**存在
  （唯一生效的是 `SERV_COUNTRY_JP`，且它位於 `#ifdef SERV_INT_INTERNAL` 區塊內）。
  伺服器專案的 `.vcxproj` `PreprocessorDefinitions` 實測只有
  `_WIN32;_DEBUG;_WINDOWS;_USE_32BIT_TIME_T`，**完全沒有國別巨集（0 處）**。

  ⇒ **TWHK profile 無法從 repo 唯一決定，只能由建置參數（`/D SERV_COUNTRY_TW` 或 `_HK`）傳入。**
  這是本規格書「以 TWHK 服務版為基準」的**隱含外部假設**：
  全篇每一句「TWHK 下生效／不生效」都建立在「建置時確實傳了國別巨集」這條前提上。
  重建時**必須在 build 設定裡明確補上**，否則所有 `#ifdef SERV_COUNTRY_*` 都會走 `#else`，
  行為與本規格書描述的不同。
  （工具實作見 `tools/audit_sp_exec_profile.py` 的 `load_profile()`。）
- 全部組態旗標共有 **892 個 `SERV_*`** 巨集散落在 `ServerDefine_*.h` 與各 `Always_*.h`
  （`tools/audit_serv_flags.py`：本體 `ServerDefine.h` 542 相異 + 海外新增 350 + `Always_*.h` 3 = 892 聯集；
  其中 56 個在聯集內被 `#undef`，扣除後 836）。⚠️ **輪次 26 更正：原寫 742，差 150 個，
  且沒有任何統計口徑能得出 742**——本體 542、聯集 892、扣 `#undef` 後 836、本體+Global 700，皆非 742。
  本規格採「**以 TWHK 服務版為基準**，
  其他地區的 `_JP/_US/_CN/_EU/_TH/_ID/_BR/_PH/_IN` 差異視為資料與字串差異」。
- 資料庫名稱：`Game01`、ODBC 以 `Network=DBMSSOCN` 直連 SQL Server（`game01_SOLES_INTERNAL.dsn`）。

---

## 4. 名詞對照（舊 → 新）

| 舊詞 | 說明 | 新架構對應 |
|---|---|---|
| `KEvent` | 伺服器內部事件（路由單位），非 TCP 封包 | `GameMessage`（內部 envelope 型別） |
| `KSerializer` / `KSerBuffer` | 舊線路序列化器 | `LegacyCodec`（相容層） / `Codec`（新協定） |
| `KSecureBuffer` | DES-CBC + HMAC-MD5 加密記錄 | `LegacySecureRecord`（僅相容層） |
| `EventID`（`EGS_*` / `DBE_*` / `SC_*`） | 訊息 ID 與路由前綴 | `MessageId` 常數表（保留原數值） |
| `CX2GUUser` / `CX2GUNPC` | 客戶端遊戲單位 | `ClientUnit` 子型別 |
| `KUnitInfo` / `KItemInfo` | 跨進程傳遞的單位/道具結構 | 同名 `interface`（TypeScript） |
| `KOM` (`.kom`) | 資產打包檔（v0.3，XML 索引） | `KomArchive`（Bun 端串流解壓） |
| `CXSL*` | 伺服器端由 Lua 解析的資料單例 | `Xsl*` 資料表載入器 |
| `KSimLayer` | 伺服器主迴圈 | `SimLoop`（Bun event loop + 固定 tick） |
| `KField` / `SectorID` | 空間分割與領域管理 | `Field` / `SectorGrid` |
| `.ess` | XOR-0x10 的 UTF-16 字串表 | `ScriptStringTable` |
| `.x` / `.ksm` / `.xet` / `.tet` | 模型 / 骨骼 / 貼圖動畫 / 貼圖圖集 | 同格式解析器 → WebGPU 資源 |

---

## 5. 分卷索引

| 檔案 | 內容 |
|---|---|
| `00_overview.md` | 本檔：範圍、清冊、名詞、索引、方法論 |
| `01_architecture.md` | 進程拓撲、模組分層、Tick 模型、狀態機、新架構對映 |
| `02_protocol.md` | Legacy wire（序列化、加密、framing）、雙棧設計、新協定 |
| `03_packets.md` | 訊息目錄、路由、核心資料結構、錯誤碼、版本相容 |
| `04_assets.md` | KOM、`.x`/`.ksm`/`.xet`/`.tet`、`.ess`、Lua 加密、Runtime 串流、WebGPU 資源 |
| `05_gamedata.md` | ScriptData、ServerResource、`CXSL*`、技能/掉落/任務/字串 |
| `06_gameplay_client.md` | 客戶端狀態機、戰鬥與傷害、同步、PvP/副本/廣場/戰場 |
| `07_server.md` | 五伺服器職責、FSM/Room/Actor、DB 層、防作弊、營運 |
| `08_database.md` | SQL Server schema、SP 對映、遷移策略 |
| `09_webgpu_client.md` | D3D9 → WebGPU 管線對映、UI、音訊、輸入、效能 |
| `10_roadmap.md` | 里程碑、Bun workspace 結構、測試策略、風險清單 |
| `11_audit.md` | **稽核記錄**：每個數字的證據等級（A 可重跑 / B 已抽樣 / C 不可驗證 / D 已推翻）、已推翻的斷言、仍存在的缺口 |

---

## 6. 方案（Solution）29 專案

`X2Project_2010.sln` 內含：

**執行檔（產品）**
`X2`（客戶端）、`GameServer`、`GameClient`（無畫面測試客戶端）、`CenterServer`、`LoginServer`、`ChannelServer`、`GlobalServer`

**函式庫**
`X2Lib`、`KTDXLIB`、`X2ServerProtocol`、`luaLib`、`luajitLib`、`libxml`、`Profiler`、`NexonModule`

**工具**
`X2Patcher`、`X2Viewer`、`X2KomFileViewer`、`X2LineMapTool`、`X2WorldTool`、`X2DungeonTool`、`X2EventSceneTool`、
`X2MassFileTool`、`X2FileCompare`、`X2ChinaLauncher`、`LuaCompileTool`、`X2ScriptPreprocessingTool`、
`X2TETXETPreprocessingTool`、`TestEmpty`

> 重寫時：7 支執行檔收斂為「1 個 Bun 伺服器組（可多進程）＋ 1 個 Web 前端」；
> 8 支工具合併為 1 個 CLI（`x2tool`），提供 kom 檢視/解包、`.x` 轉換檢查、Lua 預處理、資料表匯入。

---

## 7. 研究方法與可信度規則

1. **以程式碼為唯一事實來源**。企劃 Excel（`ScriptData/`）與執行期 Lua（`ServerResource/`）互相對照，衝突時以「伺服器實際載入的 Lua」為準。
2. **格式必須以「載入器」而非「產生器」為準**。例：`KGCMassFileManager.cpp` 實作的是 KOM v0.1/v0.2 的**舊**格式，
   而市售資產是 v0.3；因此 KOM reader 一律以 `X2Patcher/kom.cpp` 為權威（見 `04_assets.md`）。
3. **編碼**：`KncWX2Server/Common/*`、`KTDXLIB/*` 的註解多為 **EUC-KR/CP949**，以 UTF-8 讀取會出現亂碼；
   文件中的中文說明由語意還原，不引用亂碼原文。`ScriptData/*.xls` 內文為韓文或繁中（依表而定）。
4. **條件編譯**：所有 `#ifdef SERV_*` 分支在文件中都標明「TWHK 服務版是否啟用」，未啟用的分支僅在必要時描述。
5. **不可用資料**：`DB_Backup/DB_080326|080424/` 為 SQL Server `BACKUP` TAPE 映像（非 SQL 文字），本規格不採用；
   schema 一律引用 `DataBase/Database1|2/Schema Objects/`。

---

## 8. 已確認的關鍵結論（速查）

以下是全篇最重要的、經交叉驗證的結論。細節見各分卷。

1. **線路格式**：`KSerializer` 在關閉 tagging 模式下為**大端序純二進位**；`bool` 佔 1 byte；`wstring` 前導 `DWORD` 為**位元組長度**；
   容器先寫 `DWORD` 元素數。
2. **封包外框**：TCP 上為 `USHORT totalLen`（**小端序**）＋ `KSecureBuffer` 記錄；記錄內含 `SPI(2 LE) + Seq(4 LE) + IV(8) +
DES-CBC(payload+pad+padlen) + ICV(10 bytes, HMAC-MD5 截斷)`。
3. **上限**：`MAX_PACKET_SIZE = 32768`；心跳 15 秒；zombie 判定 60 秒。
4. **訊息規模**（`tools/audit_event_scale.py`，輪次 26 全面更正）—— 必須區分**兩個不同的集合**，
   原本的錯誤正是把兩者混為一談：

   | 集合 | 計數 | 量測 |
   |---|---|---|
   | **EventID 槽**（`EventID_*.h` 的 `_ENUM(...)` 生效行，含 include 展開） | **3,386** | `tools/expand_eventid.py`（權威，輪次 40 修正） |
   | ↑ 真實訊息 ID（扣 3 個哨兵） | **3,383** | 同上 |
   | `_ENUM` 相異名（含被 `//` 註解掉的） | *3,447* | ⚠️ **不是槽位數**，見下 |
   | 其中 `EGS_*` | **1,308** | |
   | 其中 `DBE_*` | **751** | |
   | **封包實作**（`DECL_PACKET(...)`，有可序列化類別） | **2,109** | 全 repo 相異 |
   | 其中 `EGS_*` | **928**（`ClientPacket.h` 內 **744**） | |
   | 其中 `DBE_*` | **499** | |

   ⚠️ **原值 728 / 3,383 / 744 全錯，且 744 是「錯位」**：744 實際是
   `EGS_` 在 `ClientPacket.h` 的 `DECL_PACKET` 相異數，卻被寫成 `DBE_*` 的數量。
   `DBE_*` 的 EventID 槽是 751、封包實作是 499，都不是 744。

   ⚠️ **輪次 31 再更正：本節的「3,448」是錯的。輪次 40 又發現 3,384 也少 2，正確是 3,386。**
   3,447 是我在輪次 26 用 `re.findall(r'_ENUM\s*\(\s*([A-Z0-9_]+)\s*\)')` 得到的
   **「六檔去重後的相異名」**，它同時包含：
   - 被 `//` 註解掉的行（**172 行 / 170 個相異名**，輪次 40 精算）
   - `#define _ENUM(VAL) VAL,` 這類巨集定義行（`VAL`、`ENUM_MY_EVENT_ID`）

   而「EventID 槽」的正確定義是**生效行數**（排除註解），且必須用
   `#include` 展開（`EventID_Client.h:2269` 會 include `Client_Global.h`），
   權威值是 **3,386**（`tools/expand_eventid.py`，輪次 40 修 bug 後），真實訊息 ID **3,383**。
   > 🔴 輪次 40：工具原本用 `_ENUM\(` 比對，漏掉 `_ENUM ( X )`（括號前有空格）的形式，
   > 少算 2 個（`EGS_XTRAP_REQ` / `EGS_XTRAP_ACK`）。已修正。

   ⇒ 兩個數字的關係：相異名 3,447 ⊃ 槽位 3,386；差額 61 = **只出現在關閉狀態的相異名**
   （輪次 40 精算，見 `03` §8.3.1）。**引用時務必用槽位 3,386。**
5. **訊息派送**：EventID 之 `u_short` 值域連續；同層級就地處理，往低層級入 `KActorManager` 佇列，往高層級交 `ProxyManager::SendPacket`。
6. **KOM v0.3**：72 bytes 前綴（magic 52 bytes + `fileCount` + `compress` + `fileTime` + `adler32(XML)` + `headerSize`）＋ UTF-8 XML 索引；
   資料區塊偏移 = 先前所有 `CompressedSize` 之和；`Algorithm 0 = zlib`、`1 = LZMA`；`Checksum` 為 Adler-32。
7. **`.ess`**：**磁碟上兩種編碼** —— KR 版（`X2Viewer/General.ess`）為 UTF-16LE + BOM `FF FE`；HK/TW 出貨版（`data/general.ess`）為 UTF-8 + BOM `EF BB BF`。解碼後每行 `index\ttext`，**每個字元（Unicode 碼位）XOR 0x10**，`\n` 轉 CRLF，index 必須等於 0,1,2,…。
8. **Lua 加密**：KOM 內的 `.lua`/`.tet` 以 `XORDecrypt` 解（5 個 32-bit key 輪替，每 4 bytes 一組，key 皆再 XOR `XOR_KEY49`），
   另有 `X2OPTIMIZE_ENFORCE_IMPORTANT_DATA_ENCRYPTION` 版的 CRC 加鹽變體（`XORCRCDecrypt`，鍵入檔名＋檔案大小）。
9. **網格**：客戶端用 `D3DXLoadMeshFromXInMemory` / `D3DXLoadMeshHierarchyFromXInMemory`；
   資產中同時存在 **text `.x`（`xof 0303txt`）與 binary `.x`（`xof 0302bin`）**，以及自訂 `KSM `（`KOGSKINNEDMESH`）、`XET `、`.tet`（Lua）。
10. **資料驅動**：伺服器所有遊戲數值都來自 Lua 資料表，經 `CXSL*` 單例解析；**沒有任何數值硬編碼在 C++**。
    共 **151 個相異 `RegScriptName("X.lua")`**（輪次 51 重測；舊文寫 100），其中
    **81 個在 `KncWX2Server/ServerResource/`**（六個 region 聯集），
    另 **70 個靠 `SimLayer:AddPath("...\ClientScript")` 這條搜尋路徑取得** ——
    包括最關鍵的 `Item.lua`、`SkillData.lua`、`NPCTemplet.lua`、`ExpTable.lua`。
    伺服器與客戶端**共用同一批資料檔**（`05_gamedata.md` §14.0）。
    ⚠️ 舊文寫「64／36」且說「從 KOM 內載入」—— **`KAutoPath` 不做 KOM 解包**，
    它只是把目錄加進檔案搜尋清單（`KAutoPath.cpp:5-8`、`SimLayer.cpp:163-165`）。
11. **協定雙棧**：本規格要求 legacy 相容層（供舊客戶端／工具互通）與新協定（WebSocket/HTTP2 + TLS + TypedArray 二進位）並存，
    核心遊戲邏輯與訊息語意共用同一份定義。
12. **資產策略**：不做離線轉檔；Bun 端 `KomArchive` 直接讀 173 個 `dataXXX.kom`（約 3 GB），
    按需解壓、以 HTTP/WebSocket 串流給 WebGPU 客戶端。

---

## 9. 不在範圍內

- 反作弊 SDK 的等效實作：`HShield`（AhnLab）、`XTRAP`、`IGA`、`nProtect` 類 DLL 一律不重寫；
  以伺服器端權威驗證（見 `07_server.md` §9）取代。
- 平台金流/OTP/實名認證等外部整合：`NexonModule`、`NexonBilling*`、`NexonSOAP*`、`KOG_BILLING`、`AS_OTP`
  僅在 `07_server.md` 以「介面樁（stub）」形式描述，不實作。
- 補丁器（`X2Patcher`）與 KOM 打包工具（`X2MassFileTool`）的**使用者介面**；
  但 KOM 讀取邏輯必須實作（`04_assets.md`）。
- 2014 年之後的 Elsword 版本內容（角色、技能平衡、副本）。

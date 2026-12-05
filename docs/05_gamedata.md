# 05 — 遊戲資料：ScriptData、ServerResource、`CXSL*`

本卷說明「遊戲的所有數值從哪裡來、以什麼結構存在、如何載入」。

## 0. 最重要的一件事

**伺服器的所有遊戲數值都不在 C++ 裡。**

實測：`KncWX2Server` 只以 `RegScriptName("X.lua")` 註冊 **100 個不同的 Lua 資料表**，
全部由 `ServerResource/` 載入；C++ 只有「解析器 + 索引 + 查詢」。
新增一把武器、改一個技能係數、調整掉落率，全部是改 Lua（或改 Excel 再匯出 Lua）。

⇒ **重寫時，資料層的忠實度比程式碼結構更重要**。只要能正確讀這 100 個 Lua，數值行為就自動正確。

---

## 1. 兩套並行的資料來源

| 來源 | 位置 | 角色 |
|---|---|---|
| **企劃 Excel / Access** | `ScriptData/`（81 MB，30 個檔） | 人工編輯的**權威來源**（source of truth） |
| **執行期 Lua** | `KncWX2Server/ServerResource/`（75 個 `.lua` + 6 個語系目錄） | 伺服器實際載入的**產物** |
| **客戶端 Lua** | 打包在 `dataXXX.kom` 內（`Item.lua`、`SkillData.lua`、`DLG_*.lua` 等 **913** 個；其中 681 個是 `DLG_*`） | 客戶端顯示用 |

**匯出器就在 `.xlsm` 裡面**（見 §1.1）——不是「推得」，是實測抽出來的 VBA 原始碼：

```
ScriptData/*.xlsm（6 個，內含 vbaProject.bin）
      │  按鈕 → *_Click() → BeginFile() 開檔 → Save*(ScriptFile) → EndFile()
      │  BeginFile 用的是 Application.FileDialog(3)（人工選檔，不是固定路徑）
      ▼
ServerResource/*.lua ──► 伺服器（CXSL* 解析）
      └──────────────► 打包進 dataXXX.kom ──► 客戶端（lua_tinker 解析）

ScriptData/*.xls（10 個，無巨集）── 只能人工比對，沒有匯出路徑
```

### 1.1 ⚠️ 修正：`ScriptData` **有** VBA 匯出器（6 個 `.xlsm`）

先前本卷寫「`ScriptData/*.xls` 內沒有 VBA 專案、匯出器不在原始碼中」。
**這只對 `.xls` 成立，對 `.xlsm` 是錯的。**

用 `oletools/olevba` 抽 `xl/vbaProject.bin` 實測：

| 檔案 | VBA 模組數 | 匯出函式 |
|---|---|---|
| `ItemTemplet.xlsm` | 34（20 個空 Sheet） | **17 個 `g_p*:Add*` 呼叫** |
| `DropTable3.xlsm` | 12 | `DropTable:AddToGroup` / `AddMonsterDropInfo` / `AddHenirDropInfo` / `AddExtraStageDropInfo` / `AddStaticDropInfo` / `AddBattleFieldNpcDropInfo` |
| `NewSkillTreeTable.xlsm` | 19 | `g_pSkillTree:AddSkillTemplet_LUA`、`AddSkillTreeTemplet_LUA` |
| `HenirResult.xlsm` | 6 | `AddHenirResultItemInfo` / `AddHenirResultItemGroup`（`SaveToFile`） |
| `ComboTree.xlsm` | 48 | 以 `ExtractScript` 逐 sheet 輸出（手動選檔） |
| `StringTableGeneral.xlsm` | 4 | **三個**輸出：`WriteStringTable`（TSV）、`WriteEnumHeader`（`STR_ID_*` 列舉）、`WriteLua`（`STR_ID → ID` 對照） |

**`ItemTemplet.xlsm` 的 17 個 Lua API 全部能在客戶端原始碼裡找到對應的
`lua_tinker::decl`**（這就是「Excel 是權威來源」的實證）：

| VBA 呼叫 | 客戶端註冊位置 |
|---|---|
| `g_pItemManager:AddItemTemplet` | `X2Lib/X2ItemManager.cpp:169` |
| `g_pManufactureItemManager:AddManufactureTemplet` | `X2Lib/X2ItemManager.cpp:170` |
| `g_pCX2SetItemManager:AddSetItemData_LUA` | `X2Lib/X2ItemManager.cpp:172` |
| `g_pCX2SocketItem:AddSocketData_LUA` / `AddSocketGroup` / `AddSocketRandomData` | `X2Lib/X2SocketItem.cpp:56` |
| `g_pCX2EnchantItem:AddEnchantData_LUA` / `AddEnchantRequire_LUA` | `X2Lib/X2EnchantItem.cpp:37` |
| `g_pCX2NpcExtraAbility:AddNPCExtraAbility_LUA` | `X2Lib/X2UnitManager.cpp:362` |
| `g_pSkillTree:AddSkillTemplet_LUA` / `AddSkillTreeTemplet_LUA` | `NewSkillTreeTable.xlsm` |

⇒ **重寫時這 17 個 Lua 入口就是「企劃 Excel → 執行期資料」的完整介面**，
不需要猜測格式：VBA 產生的 Lua 片段用的就是這些函式名。

### 1.2 匯出器的三個行為細節（重寫時必須複製）

**（a）`StringTableGeneral.xlsm` 產生的是 C++ 列舉，不是 JSON**

`MakeStringTable.bas` 的 `WriteEnumHeader` 逐字寫出：

```vb
ScriptFile.Write "#ifdef __NEVER_DEFINED_MACRO__" & vbNewLine & _
                 "#define _ENUM(VAL) VAL," & vbNewLine & "enum" & vbNewLine & _
                 "{" & vbNewLine & "#endif" & vbNewLine & vbNewLine
ScriptFile.Write "_ENUM( STR_ID_EMPTY = -1 )" & vbNewLine
'   ... 逐列 ...
ScriptFile.Write "_ENUM( " & <ENUM 欄> & " )" & vbTab & vbTab & "// " & <STRING 欄> & vbNewLine
```

⇒ 這正是 `StringID_def*.h` 的產生器。
**⇒ 30,536 個 `STR_ID_*` 的權威來源是 `StringTableGeneral.xlsm` 的 `StringTable` sheet（2,614 列）。**
⚠️ 2,614 ≠ 30,536：`StringTable` sheet 只涵蓋 `StringTableGeneral` 這一份，
另外還有 `StringID_def*.h` 的其他來源（見 §9）。重寫時要逐一比對，不能假設單一來源。

`WriteStringTable` 產出的是 **TSV**（`ID<TAB>STRING<NL>`），
`WriteLua` 產出的是 **`ENUM<TAB><TAB> = ID`** 的 Lua 賦值。

**（b）所有 `BeginFile` 都用 `Application.FileDialog(3)` 讓人工選路徑**

```vb
Private Function GetNewFile(strTitle) As String
    Set dlgOpen = Application.FileDialog(3)   ' msoFileDialogOpen
    ...
End Function
Public Function BeginFile(ScriptFile, UnicodeFlag)
    Set ScriptFile = FileSystemObj.OpenTextFile(FileName, 2, True, UnicodeFlag)
End Function
```

⇒ **匯出路徑沒有寫死在程式裡**（所以無法從 VBA 反推 `.lua` 的檔名）。
⇒ 重寫時**不要試圖還原「哪個 sheet 匯出成哪個 `.lua`」**，
而應該用「VBA 產生的 Lua API 名」反查（§1.1 的表）。

**（c）編碼不一致：`UnicodeFlag` 0 與 −1 混用**

| 呼叫 | `UnicodeFlag` | 實際編碼 | 函式數 |
|---|---|---|---|
| 幾乎全部匯出器（見下方完整清單） | **0** | ANSI（CP949） | **21** |
| 僅 `StringTableGeneral.xlsm` 的 `GenerateCodeString_Click` | **−1** | **UTF-16LE** | **1** |

⚠️ **輪次 30 重大更正**。原文把這 12 個函式分成「6 個 0 / 6 個 −1」，但用
`tools/audit_vba_unicodeflag.py`（解 `xl/vbaProject.bin` 的 VBA 原始碼）實測：

- **21 個呼叫用 `0`，只有 1 個用 `−1`**；
- 原文列為 **`−1` 的 6 個**（`AttribEnchantItem_Click`、`OptionItemData_Click`、
  `SocketItemTable_Click`、`RandomItem_Client_Click`、`RandomItem_Server_Click`、
  `ManufactureItem_Click`）**實測全部是 `0`**。
- 唯一真正用 `−1` 的是 `StringTableGeneral.xlsm::GenerateCodeString_Click`，
  而它原表根本沒提到。

⇒ **「0 與 −1 混用」這個現象本身成立**（確實有兩種），
但**成員歸類幾乎完全相反**，原文那 6 個 `−1` 的例子全錯。

> ⚠️ **驗證陷阱**：VBA 的呼叫語法**沒有括號** —— `BeginFile ScriptFile, 0`。
> 用 `BeginFile\s*\(` 的正則會**全部漏抓**（本輪初版就因此誤判為「無明確數值呼叫」）。
> 且 VBA 原始碼在 `vbaProject.bin` 內是**壓縮**的，直接 `grep` 二進位也找不到。

**完整清單（22 個呼叫點）**：

| 檔案 | 函式 | flag |
|---|---|---|
| `ComboTree.xlsm` | `button_click` | 0 |
| `DropTable3.xlsm` | `DropTable_Click`、`StatisDropTable_Click`、`BattleFieldNpcDropTable_Click`、`BattleFieldStatisDropTable_Click` | 0 |
| `HenirResult.xlsm` | `ArcadeResultTable_Click` | 0 |
| `ItemTemplet.xlsm` | `Item_Click`、`SetItem_Click`、`ItemExchangeTable_Click`、`AttribEnchantRequire_Click`、`AttribEnchantItem_Click`、`OptionItemData_Click`、`SocketItemTable_Click`、`RandomItem_Client_Click`、`RandomItem_Server_Click`、`ManufactureItem_Click`、`ManufactureResultTable_Click`、`NPCExtraAbility_Click` | 0 |
| `NewSkillTreeTable.xlsm` | `button_click` | 0 |
| `StringTableGeneral.xlsm` | `GenerateEnum_Click`、`GenerateLua_Click` | 0 |
| `StringTableGeneral.xlsm` | `GenerateCodeString_Click` | **−1** |

但客戶端讀 Lua 時**明確要求 UTF-8**：

```cpp
// KTDXLIB/KTDXCommonFunc.h:1122  ConvertFileAnsiToUTF8()
fputc( 0xEF, destFile ); fputc( 0xBB, destFile ); fputc( 0xBF, destFile );  // UTF-8 BOM
```
（而且它會先檢查前 3 bytes 是否已是 `EF BB BF`，是就**直接跳過不轉換**。）

⇒ 這解釋了為什麼 `DropTable3.xlsm` 的 VBA 第一行是
`"-- lua header. UTF-8 인코딩 인식을 위해 이 줄은 지우지 마세요"`（「為了讓 UTF-8 編碼被辨識，請勿刪除本行」）。
⇒ **重寫時必須明確定義一種編碼（建議 UTF-8 with BOM），不能沿用這種 ANSI/UTF-16 混雜。**
⇒ 也解釋了為什麼 server Lua 是 UTF-8-BOM、而 Excel 內的註解是 CP949。

---

## 2. `ServerResource/` 完整清單（100 個註冊的 Lua）

以下為 `RegScriptName("...")` 的實測去重清單（100 個）。按功能分組：

> ### ⚠️ 關鍵事實：100 個裡只有 **64 個**在 `ServerResource/`，另 **36 個從客戶端 `dat/Script` 載入**
>
> 實測比對：`RegScriptName("X.lua")` 的 100 個名字中，
> **64 個**存在於 `KncWX2Server/ServerResource/`，**36 個不存在**。
>
> 原因在 `KncWX2Server/Common/KAutoPath.cpp`：Lua 的搜尋路徑是**一組目錄**，
> 由 `config_gs_<TAG>.lua` 的 `SimLayer:AddPath(...)` 建立，`GetPullPath()` 回傳**第一個存在的**：
>
> ```lua
> -- config_gs_TW_SERVICE.lua:96-97
> SimLayer:AddPath( "C:\\ELS_Server\\ServerResource" )   -- server script   ← 優先
> SimLayer:AddPath( "C:\\ELS_Server\\ClientScript" )     -- client script   ← fallback
> ```
>
> `GetPullPath()`（`KAutoPath.cpp:57`）依序 `fopen` 每個目錄，第一個成功的就回傳。
> ⇒ **伺服器與客戶端共用同一批資料檔**；`ServerResource/` 只放「伺服器專屬或已客製化」的檔案，
> 其餘（`Item.lua`、`SkillData.lua`、`NPCTemplet.lua`、`NPCStat.lua`、`DungeonData.lua`、
> `ExpTable.lua`、`SetItem.lua`、`ShopItem.lua`、`TitleTable.lua`、`UnitTemplet.lua`、
> `BuffTemplet.lua`、`StringFilter.lua`、`PetTemplet.lua`、`RewardTable.lua` …）
> **放在客戶端的 `dat/Script`，打包進 `dataXXX.kom`**。
>
> 這 36 個檔案也確實出現在 `X2Lib/*.cpp` 的字串常數中（客戶端自己也會讀）——
> 例：`Item.lua`、`SkillData.lua`、`NPCTemplet.lua`、`NPCStat.lua`、`DungeonData.lua`、
> `ExpTable.lua`、`SetItem.lua`、`ShopItem.lua`、`TitleTable.lua`、`UnitTemplet.lua`。
>
> **對重寫的影響**：
> 1. 「100 個資料表」的**權威來源分成兩半**：64 個在 `ServerResource/`，
>    36 個必須**從 KOM 內取出**（`dat/Script/*.lua`），用 `XORCRCDecrypt` 解（`04_assets.md` §7）。
> 2. 若只讀 `ServerResource/`，會缺最關鍵的 `Item.lua`（道具主表）與 `SkillData.lua`（技能主表）。
> 3. **本次規格無法列出這 36 個檔案的內容**（資產庫需另取得），只列出檔名與職責。

**36 個「從客戶端載入」的精確清單**（輪次 42 全量重算）：

```
AccountQuest.lua            AccountQuestDate.lua        AttribEnchantRequire.lua
BattleFieldData.lua         BattleFieldNpcDropTable.lua BattleFieldStaticDropTable.lua
BuffTemplet.lua             CoboEventData.lua           CoolTimeGroupItem.lua
DungeonData.lua             EventData.lua               EventMonsterData.lua
ExpTable.lua                FieldQuest.lua              FieldSubQuest.lua
GuildData.lua               Item.lua                    ItemConvertTable.lua
ItemExchangeTable.lua       ItemTrans.lua               ManufactureItem.lua
NewSkillTempletVer2.lua     OptionItemData.lua          PetTemplet.lua
RewardTable.lua             RidingPetTemplet.lua        SetItem.lua
ShopItem.lua                SkillData.lua               SocketGroupDataForCashAvatar.lua
StringFilter.lua            SubTitleMission.lua         TitleMission.lua
TitleTable.lua              WeddingItemData.lua         WishListNoItem.lua
```

> 🔧 **輪次 42 勘誤：這份清單原本列了 49 個，多了 13 個。**
> 多出來的 13 個是
> `CharacterStatTable.lua`、`DLG_Map_Enum.lua`、`DungeonEnum.lua`、`Enum.lua`、
> `MapVillage.lua`、`NPCStat.lua`、`NPCTemplet.lua`、`NewSkillTemplet.lua`、
> `PVPResultTable.lua`、`PackageItemData.lua`、`SpiritTable.lua`、
> `TrainingCenterTemplet.lua`、`UnitTemplet.lua`。
>
> 它們**確實也不在** `ServerResource/` 頂層，但**不在 `RegScriptName` 清單裡**
> —— 它們走的是另一條路徑：`LoadingTimer` + `strFile = "X.lua"` + `GetPullPath()`。
> 例：`UnitTemplet.lua` 在 `GameServer/GSSimLayer.cpp:538-540`、
> `NPCStat.lua` / `NPCTemplet.lua` 在 `CenterServer/CnSimLayer.cpp:380-403`。
>
> ⇒ **「36 個」嚴格定義 = 「`RegScriptName` 有註冊、但 `ServerResource/` 頂層沒有」。**
> 用 `wc -l` 數清單會得到 49，但正確是 36 —— 因為舊清單把兩類混在一起了。

**精確的三個集合**（`tools/` 可重現的口徑）：

| 集合 | 數量 | 定義 |
|---|---|---|
| A. `RegScriptName` 去重 | **100** | 伺服器程式碼裡註冊的 Lua 名 |
| B. `ServerResource/*.lua`（頂層） | **75** | 實體檔案 |
| A ∩ B | **64** | 兩邊都有 |
| A − B（**從客戶端取**） | **36** | 本節上表 |
| B − A（**非 `RegScriptName` 路徑**） | **11** | 見下節 |
| 所有字串引用的 `.lua` | **151** | 含語系變體 `Item_DE.lua` 等 |
| 字串引用但 A、B 都沒有 | **41** | 純語系變體／客戶端專屬 |

⇒ 交叉驗算：`64 + 36 = 100` ✅、`64 + 11 = 75` ✅。

（另有 `Item_DE/EN/ES/FR/IT/PL/TR.lua`、`ItemTrans_*.lua`、`StringFilter_*.lua`、
`PvpNpcData_*.lua` 等**語系變體**，由 `SERV_UNITED_SERVER_EU` 的 `GetStrItemLuaName()` 動態選擇。）

**11 個「在 `ServerResource/` 但不在 `RegScriptName` 清單**（用其他方式載入）**：

| 檔案 | 載入方式 |
|---|---|
| `StatTable.lua` | `GSSimLayer.cpp:782` 的 `LoadingTimer` + 直接 `strFile = "StatTable.lua"` + `kAutoPath.GetPullPath()` |
| `FieldData.lua` | `GSSimLayer.cpp:988`，同上 |
| `CashItemData.lua` / `CashItemPrice.lua` | 由 `CXSLCashItemManager` 直接開檔 |
| `RankingData.lua` / `RoomListData.lua` / `BillingConfig.lua` / `UdpRelayCheckerConfig.lua` / `channels.lua` / `PvpNpcData_EN.lua` / `KFLOAT_FUNC.lua` | 同上（各 Manager 直接開檔） |

⇒ **「這 75 個 `.lua` 會載入」比「100 個註冊名」更接近真相**：
`ServerResource/` 的 75 個 + 從客戶端取 36 個 = **111 個載入的資料檔**（含 11 個非 `RegScriptName` 路徑的）。

> ✅ **輪次 42 覆核：11 個的清單完全正確**（`B − A` 實測就是這 11 個，
> 一個不多一個不少）。`75 + 36 = 111` 的算式也成立，
> 但要注意 **75 與 36 沒有交集**（交集是 64，那是「已註冊且實體在」的部分），
> 所以 111 = 75（實體）+ 36（缺的）= 111 個「會嘗試載入」的檔名。
> 進一步：`A ∪ B = 100 + 75 − 64 = 111` ✅ 兩條路徑得到同一個答案。

---


### 2.1 系統與數值

| 檔案 | 行數 | 內容 |
|---|---|---|
| `GameSysValTable.lua` | ~ | 全域系統參數：等級上限、PC Bang 加成、VIP 經驗加成、訪客限制 |
| `StatTable.lua` | **4,406** | 每一職業每一等級的基礎五圍（`AtkPhysic/AtkMagic/DefPhysic/DefMagic/HP`）；**4,198 筆 `SetUnitStat`** |
| `ExpTable.lua` | — | 等級 → 所需經驗 / 累計經驗（`KExpTable::AddExpTable_LUA`） |
| `NpcExpTable.lua` | — | NPC 擊殺經驗 |
| `StringFilter.lua` | — | 暱稱/聊天禁用詞 |
| `LogConfig.lua` | — | 日誌開關 |
| `ServerMornitoringConfig.lua` | — | tick 監控門檻 |

### 2.2 道具

| 檔案 | 內容 |
|---|---|
| `Item.lua` | 主道具表（對應 `ItemTemplet.xls` 的 `Item` sheet，3984 列） |
| `ItemTrans.lua` | 道具名稱翻譯 |
| `SetItem.lua` | 套裝效果（`SetItem` sheet，57 列） |
| `SocketItemTable.lua` | 鑲嵌石（`SocketItem` sheet，443 列） |
| `AttribEnchantTable.lua` / `AttribEnchantRequire.lua` / `AttribAttachTable.lua` | 屬性附魔 |
| `EnchantTable.lua` | 強化表 |
| `ItemRandomSocket.lua` | 隨機鑲嵌 |
| `ItemConvertTable.lua` / `ItemExchangeTable.lua` | 兌換 |
| `MiracleCubeTable.lua` | 奇蹟方塊 |
| `ManufactureItem.lua` / `ManufactureResultTable.lua` | 製造 |
| `SynthesisTable.lua` | 合成 |
| `ResolveTable.lua` | 拆解 |
| `RandomItemData.lua` / `RandomItemMapping.lua` / `RandomItemTable.lua` | 隨機箱 |
| `OptionItemData.lua` | 選項道具 |
| `CashItemData.lua` / `CashItemPrice.lua` | 現金商店 |
| `ShopItem.lua` | NPC 商店 |
| `CoboEventData.lua` | 柯波活動 |
| `EDInventoryExpand.lua` | 背包擴充價格 |
| `ExpandPeriodItemData.lua` | 期限道具擴充 |
| `KeepItem.lua` | 保留道具（死亡不掉落） |
| `CoolTimeGroupItem.lua` | 共用冷卻群組 |
| `SocketGroupDataForCashAvatar.lua` | 現金時裝鑲嵌群組 |

### 2.3 技能與角色

| 檔案 | 內容 |
|---|---|
| `SkillData.lua` | 技能主表 |
| `NewSkillTempletVer2.lua` | 2013 技能升級系統（`SkillTemplet`，見 §5） |
| `ClassChangeTable.lua` / `ClassChangeItem.lua` / `ClassChangeQuest.lua` / `ClassChangeSkill.lua` / `ClassChangeMemo.lua` | 轉職 |
| `BuffTemplet.lua` | Buff 樣板 |
| `PetData.lua` / `PetTemplet.lua` | 寵物 |
| `RidingPetData.lua` / `RidingPetTemplet.lua` | 騎乘寵物 |
| `WishListNoItem.lua` | 願望清單 |

### 2.4 副本與地圖

| 檔案 | 內容 |
|---|---|
| `DungeonData.lua` | 副本定義（`CXSLDungeonManager`） |
| `SecretDungeonData.lua` | 秘密副本 |
| `DefenceDungeonData.lua` | 守護副本 |
| `HenirData.lua` / `HenirResultTable.lua` / `HenirChallangeReward.lua` / `HenirSpecialNpcDrop.lua` | 赫尼爾時空 |
| `MapData.lua` | 地圖連通（哪張圖可去哪張） |
| `FieldData.lua` | 村莊/領域的 tile 與邊界（見 `01_architecture.md` §5.2） |
| `FieldBossData.lua` | 領域 Boss |
| `FieldBonusDrop.lua` | 戰場中場 Boss 掉落 |
| `DropTable.lua` | **34,123 行**：掉落群組（2,523 筆 `AddToGroup`，508 個群組，最大群組 ID 10040） |
| `DropData.lua` | 掉落內容 |
| `PvPDropTable.lua` / `StaticDropTable.lua` | PvP / 固定掉落 |
| `EventMonsterData.lua` | 活動怪物 |
| `RewardTable.lua` | 副本結算獎勵 |
| `ResultData.lua` / `ResultData_new.lua` | 結算畫面資料 |
| `SubTitleMission.lua` / `SubTitleOpenMission.lua` / `TitleMission.lua` / `TitleTable.lua` | 稱號 |
| `WorldMissionConfig.lua` | 世界任務 |
| `AccountQuest.lua` / `AccountQuestDate.lua` | 帳號任務 |
| `FieldQuest.lua` / `FieldSubQuest.lua` | 村莊任務 |

### 2.5 PvP / 戰場 / 社交

| 檔案 | 內容 |
|---|---|
| `PvpMatchData.lua` / `PvpMatchResultTable.lua` / `PvpNpcData.lua` | PvP 配對 |
| `BattleFieldData.lua` / `BattleFieldServerData.lua` | 戰場 |
| `BattleFieldNpcDropTable.lua` / `BattleFieldStaticDropTable.lua` | 戰場掉落（`SERV_BATTLE_FIELD_SYSTEM`） |
| `AutoPartyData.lua` / `PartyServerData.lua` | 自動組隊 |
| `GuildData.lua` | 公會 |
| `WeddingItemData.lua` | 結婚系統 |
| `RecommendUserTable.lua` | 推薦玩家 |
| `SMSPhoneNumberList.lua` | 簡訊門號 |
| `WaitQueueData.lua` | 排隊 |
| `AbuserList.lua` | 違規名單 |
| `CompanyIPTable.lua` | 網咖 IP |
| `BadAttitudeTable.lua` | 不良行為判定 |
| `CnHackingCheckData.lua` | 外掛檢查（中國專用） |
| `CorruptionMonitorConfig.lua` | 資料破壞監控 |
| `BingoEventInfo.lua` / `ValenTineData.lua` / `EventData.lua` | 活動 |
| `DailyGiftBoxPackage.lua` | 每日禮盒 |
| `ContentData.lua` | 內容開關 |

### 2.6 語系覆蓋目錄

`ServerResource/{CN,EU,JP,TW,US}/` 各含 74–86 個 `.lua`，是對應檔案的地區覆蓋版。
載入順序：**先全域版，再地區版覆蓋**（`KAutoPath` 決定實際路徑）。

| 目錄 | 檔案數 |
|---|---|
| `JP/` | 86 |
| `EU/` | 79 |
| `TW/` | 77 |
| `US/` | 74 |
| `CN/` | 74 |

---

## 3. 資料表格式（Lua 的「資料型」子集）

伺服器的 Lua 表只用極窄的語法子集，可安全地用「**範圍很窄的 Lua VM + 白名單 API**」執行。

### 3.1 型態 A：索引式建構（`Table:AddRow{...}`）

```lua
-- StatTable.lua
StatTable:ReserveMemory( 1, 80 )          -- classID 1, 80 個等級
StatTable:SetUnitStat( 1, 32, { AtkPhysic = 673, AtkMagic = 554,
                                DefPhysic = 149, DefMagic = 124, HP = 63562.5 } )
StatTable:SetUnitStat( 1, 33, { AtkPhysic = 684, ... } )
```

```lua
-- DropTable.lua（實測，最簡形式）
DropTable:AddToGroup( 1, 10040100, 12.5 )

-- FieldData.lua（實測，嵌套 table）
FieldManager:AddFieldInfo { ID = VILLAGE_MAP_ID["VMI_RUBEN"], TILE_INFO = { NUM_X = 4, ... } }
```

`Item.lua` 的具體呼叫名**未在本倉庫中確認**（`Item.lua` 未隨 `ServerResource/` 出貨，
需自 `dataXXX.kom` 取出）；樣式與上列相同 —— **只呼叫已註冊全域物件的方法**。

特徵：**只呼叫已註冊的全域物件方法**，參數是 table 字面值或列舉查表（`ITEM_TYPE["IT_WEAPON"]`）。

### 3.2 型態 B：嵌套結構（`FieldData.lua`）

```lua
FieldManager:AddFieldInfo {
    ID = VILLAGE_MAP_ID["VMI_RUBEN"],
    TILE_INFO = { NUM_X = 4, NUM_Y = 1, NUM_Z = 1,
                  SIZE_X = 1500, SIZE_Y = 800, SIZE_Z = 1500 },
    MAP_INFO  = { MIN_X = 655, MIN_Y = 58, MIN_Z = -682,
                  MAX_X = 4988, MAX_Y = 593, MAX_Z = 682 },
}
```

特徵：table 可多層嵌套；列舉值來自 `ENUM` 表（`VILLAGE_MAP_ID`、`DUNGEON_ID` 等）。

### 3.3 型態 C：全域函式式（`GameSysValTable.lua`）

```lua
GameSysVal:AddLimitsMaxLevel( 65 )
GameSysVal:AddPremiumEXP( 0.3 )
GameSysVal:AddVIPEXP( 0.05 )
GameSysVal:SetGuestUserLimitLevel( 19 )
GameSysVal:SetIsHackUserRegRejected( False )
```

### 3.4 型態 D：關卡腳本（`DungeonData.lua`，最複雜）

副本腳本會**定義函式**（`OnFrameMove`、`OnEvent` 等），由伺服器回呼：

```lua
-- 概念結構（依 CXSLDungeonManager::OpenScriptFile_AllDungeonScriptLoad）
Dungeon:AddDungeon{
    ID = DUNGEON_ID["DI_RUBEN_EL_TREE_NORMAL"],
    ...
}
```

這類是「**行為型**」而非「資料型」，不能只做 table 收集，需要真正的 Lua 執行環境 + 回呼。

---

## 4. `CXSL*` 伺服器資料層（86 個檔案）

`KncWX2Server/Common/X2Data/` 下有 86 個 `XSL*` 檔案。命名慣例：

- `XSLMain.h/.cpp`：總聚合器（`CXSLMain`）
- `XSL<Entity>.h/.cpp`：單一實體（`CXSLItem`、`CXSLUnit`、`CXSLDungeon`…）
- `XSL<Entity>Manager.h/.cpp`：實體管理器（`CXSLItemManager`、`CXSLUnitManager`…）

每個類別都用三個巨集（`Common/RefreshSingleton.h`）：

```cpp
class CXSLFoo {
    DeclareRefreshSingleton( CXSLFoo );   // 雙實例（Real + Temp）+ SwapInstance
    DeclareLuaScriptParser;               // RegScriptName / OpenScriptFile / RegToLua
    // ...
};
ImplementRefreshSingleton( CXSLFoo );
ImplementLuaScriptParser( CXSLFoo );
```

### 4.1 雙實例（Real / Temp）與熱重載

```cpp
static CXSLFoo* GetRealInstance();    // 線上查詢用的
static CXSLFoo* GetTempInstance();    // 重新載入時填充用的
static bool SwapInstance( lua_State* ); // 原子交換（持鎖）
```

流程：收到「重新載入資料表」指令 → 清空 Temp → 重新執行 Lua（寫入 Temp）→ `SwapInstance` 原子替換。
**這是線上熱更新機制**，GM 改 Lua 後不需重啟。

**新架構**：`TableRegistry.reload(name)` 以「建新 immutable 物件 → 原子交換 reference」實作，
用 `Atomics` 或單執行緒 event loop 保證一致性（Bun 單執行緒天然安全）。

### 4.2 主要 `CXSL*` 清單（節錄）

| 類別 | 職責 |
|---|---|
| `CXSLMain` | 聚合：Stat/User/Unit/Room/Item/Game/Inventory/DungeonManager/MapData/CheckSum |
| `CXSLItem` | 道具定義；`ITEM_TYPE`、`ITEM_GRADE`、`PERIOD_TYPE`、`ITEM_STATE`、`SHOP_PRICE_TYPE`、`USE_CONDITION`、`USE_TYPE`；`MAX_SPECIAL_ABILITY_NUM=3`、`MAX_ENCHANT_CARD_NUM=10`、`MAX_MODEL_COUNT_A_ITEM=6` |
| `CXSLItemManager` | 道具索引 + 兌換（`IET_ALL/RANDOM/SELECT`）+ 戰場道具等級標準（`SERV_BATTLE_FIELD_ITEM_LEVEL`：物攻 120、魔攻 120、物防 30、魔防 30、基礎 HP 每級 3000） |
| `CXSLUnit` | 單位（角色/NPC）定義；`UT_*` 職業列舉（`UT_END` 為上限） |
| `CXSLUnitManager` | 單位索引（`OpenNPCScriptFile`、`OpenNPCStatScriptFile`） |
| `CXSLStat` | 能力值表 |
| `CXSLRoom` | 房間 |
| `CXSLGame` | 遊戲規則 |
| `CXSLInventory` | 背包規則 |
| `CXSLDungeonManager` | 副本（`OpenScriptFile_AllDungeonScriptLoad`） |
| `CXSLMapData` | 地圖 |
| `CXSLBattleFieldManager` | 戰場（`OpenScriptFile_AllBattleFieldScriptLoad`） |
| `CXSLCheckSum` | 客戶端檔案校驗清單（`CheckSumFileList.lua`） |

---

## 5. 技能資料：`SkillTemplet`（2013 升級系統）

`X2Lib/X2SkillTree.h`（客戶端）與 `NewSkillTempletVer2.lua`（伺服器資料）共同定義。

### 5.1 列舉

```cpp
enum SKILL_TYPE {
    ST_PASSIVE_PHYSIC_ATK, ST_PASSIVE_MAGIC_ATK, ...,
    ST_BUFF, ST_ACTIVE, ST_SPECIAL_ACTIVE, ST_PASSIVE,
    /* 公會/關係技能 */ ...,
    ST_HYPER_ACTIVE_SKILL,
};

enum ACTIVE_SKILL_USE_CONDITION { ASUT_GROUND, ASUT_AIR, ... };

enum SKILL_ABILITY_TYPE { /* 1,546 行 */ };   // SA_* 常數
enum SKILL_MEMO_ID      { /* 1,742 行 */ };   // 技能說明用的參數 ID

enum SKILL_POWER_RATE_TYPE {
    SPRT_BASIC, SPRT_FIRST, SPRT_SECOND, SPRT_SECOND2, SPRT_HYPER
};
```

### 5.2 `SkillTemplet` 結構（`UPGRADE_SKILL_SYSTEM_2013`）

```cpp
struct SkillTemplet {
    std::vector<KStat>          m_vecStat;                 // 每級的 +五圍
    std::vector<float>          m_vecSkillCoolTime;        // 每級冷卻
    std::vector<int>            m_vecMPConsumption;        // 每級 MP 消耗
    std::vector<float>          m_vecPowerRate;            // 每級傷害倍率
    std::vector<int>            m_vecRequireCharacterLevel;// 每級需求等級
    std::map<int,float>         m_mapSkillAbility;         // 每級的 SA_* 能力值

    int      m_iRequireLearnSkillUpgradePoint;
    SKILL_POWER_RATE_TYPE m_eSkillPowerRateType;

    // 圖示
    std::wstring m_wstrIconTextureName;
    std::wstring m_wstrIconTexturePieceName;

    // 1-based 存取（含邊界檢查）
    float GetSkillStatValue(int level);
    float GetSkillRequireLevelValue(int level);
    float GetSkillPowerRateValue(int level);
};
```

**關鍵語意**：所有 `Get*Value(level)` 都是 **1-based**，且範圍外回 0（不拋錯）。
`NewSkillTreeTable.xlsm` 的 `SkillTable` sheet 每列是「技能的某一級」，多列同 `ID` 表示多級。

### 5.3 技能樹（`NewSkillTreeTable.xlsm`）

| Sheet | 內容 |
|---|---|
| `Menu` | 目錄 |
| `SkillEnum` | `SkillEnum` 對照（315 列：`ID Num/ID Name/Description/Skill Type Num/Skill Type Name/UNIT_CLASS_NUM/UNIT_CLASS_ENUM/SKILL_ABILITY_ID`） |
| `SkillTable` | 技能各級數值（1412 列 × 31 欄） |
| `Elsword` / `Elsword_SK` / `Elsword_MK` | 各轉職的技能樹佈局（43 列 × 20 欄：`COLUMN_1..5` 各含 `NAME / M_LV / CONDITION`） |
| `Aisha` / `Aisha_HM` / `Aisha_DM` | 同上 |
| `Rena` / `Rena_CR` / `Rena_SR` | 同上 |
| `Raven` / `Raven_ST` / `Raven_OT` | 同上 |
| `Eve` / `Eve_CE` / `Eve_CA` | 同上 |

技能樹 sheet 的佈局是「**5 欄 × N 列 的格狀圖**」，每格 `LINE_n` 對應 `COLUMN_k_NAME`（技能 ID）+ `COLUMN_k_M_LV`（最高等級）+ `COLUMN_k_CONDITION`（前置條件）。

#### 5.3.1 `SkillTable` 的真實結構（實測）

| 項目 | 實測值 |
|---|---|
| 有 `ID` 的資料列 | **1,410** |
| 唯一技能數 | **141** |
| 每技能列數 | **141 × 10 級**（+1 列雜訊） |
| `ID` 範圍 | **1 … 3,403**（跳號，不是連續） |
| 有效欄位 | **27 欄**（A–AA）；AB–AE 標頭為 `None` |

**27 個欄位**：`ID`、`ID_ENUM`、`TYPE`、`TYPE_ENUM`、`NAME`、`DESC`、`SKILL_LEVEL`、
`POWER_RATE`、`COOL_TIME`、`MP_CONSUMPTION`、`STAT_BASE_HP`、`STAT_ATK_PHYSIC`、
`STAT_ATK_MAGIC`、`STAT_DEF_PHYSIC`、`STAT_DEF_MAGIC`、`ICON_TEXTURE_NAME`、
`ICON_TEXTURE_PIECE_NAME`、`BORN_SEALED`、`SHOW_LEVEL`、`ACTIVE_SKILL_USE_CONDITION`、
`IN_HOUSE_TEST_ONLY`、`MISC_0` … `MISC_5`。

**`TYPE_ENUM` × `ACTIVE_SKILL_USE_CONDITION` 交叉表（全 1,410 列）**：

| `TYPE_ENUM` | 條件 0 | 1 | 2 | 3 | 4 |
|---|---|---|---|---|---|
| `ST_SPECIAL_ACTIVE` | — | 600 | 90 | — | 10 |
| `ST_PASSIVE` | 300 | — | — | — | — |
| `ST_ACTIVE` | — | 180 | 50 | 10 | — |
| `ST_BUFF` | — | 90 | — | — | — |
| `ST_PASSIVE_PHYSIC_ATTACK` | 20 | — | — | — | — |
| `ST_PASSIVE_MAGIC_ATTACK` | 20 | — | — | — | — |
| `ST_PASSIVE_PHYSIC_DEFENCE` | 20 | — | — | — | — |
| `ST_PASSIVE_MAGIC_DEFENCE` | 20 | — | — | — | — |

⇒ **規律：所有 `ST_PASSIVE*` 的條件都是 `0`（`ASUT_NONE`）**，
所有 `ST_ACTIVE` / `ST_SPECIAL_ACTIVE` / `ST_BUFF` 的條件都是 `1`（`ASUT_GROUND`）以上。
⇒ 條件 `3`（`ASUT_AIR_ONLY`）只有 10 列 = **1 個技能**；條件 `4`（`ASUT_ANYTIME_EXCEPT_AIR`）
也只有 10 列 = **1 個技能**。

#### 5.3.2 ⚠️ `SkillTable.ID` 與 `SKILL_ID` 列舉不一致（必看）

用 `ID_ENUM` 對 `X2Lib/X2SkillTree.h` 的 `SKILL_ID` 實測：

| 對照 | 相符（**比的是 ID 值**） | 名稱存在 |
|---|---|---|
| 對 **生效的 NEW 列舉**（`= 100` 起） | **0 / 141** | 75 / 141 |
| 對 **未生效的 OLD 列舉**（`= 1` 起） | **131 / 141** | 131 / 141 |

> 📐 **口徑（輪次 43 補）**：這張表比的是「Excel 的 `ID` 欄 == 列舉的值」，
> **不是**「名稱是否存在於列舉」。
>
> * **ID 值相符 0/141**：`SkillTable.ID` 從 1 開始跳號，NEW 列舉從 100 起
>   ⇒ 沒有任何一列的值對得上（這是文件原本想說的）。
> * **名稱存在 75/141**：NEW 列舉裡**保留了 75 個舊技能名**（只是值被重新編號），
>   例如 `SI_SA_ES_FATAL_FURY` 在 OLD 是 1、在 NEW 是 1000。
>
> ⇒ **兩種說法都對，但意思完全不同。** 重寫時：
> * 要 join Excel 與程式碼，**必須用「名稱」對應再查 NEW 的值**（75 個可自動對）
> * 剩下 **66 個名稱不在 NEW 列舉**，必須人工決定新編號。這 66 個再細分如下
>   （輪次 43 實測）：

| 子類 | 數量 | 說明 |
|---|---|---|
| 名稱在 **OLD 列舉、不在 NEW** | **56** | 舊技能被整批移除，例 `SI_P_AV_FIREBALL` 一類 |
| 名稱 **OLD / NEW 皆無** | **10** | Excel 打錯字或前綴過時（見下表） |
| 合計 | **66** | = 141 − 75 |

> 這 10 個「皆無」全是**前綴／拼字不符**，Excel 的 `ID_ENUM` 才是錯的一方：

| Excel `ID_ENUM` | Excel `ID` | NEW 列舉應為 |
|---|---|---|
| `SI_A_EAT_OBERON_GUARD` | 3204 | 無（`OBERON_GUARD` 系列已不存在） |
| `SI_A_ESK_ARMOR_BRAKE` | 1203 | 無 |
| `SI_A_ROT_WEAPON_BRAKE ` | 2703 | 無（且名稱帶尾端空格） |
| `SI_SA_AHM_CHAIN_BURST` | 1506 | 無 |
| `SI_SA_EAT_SPACE_WRENCH ` | 3013 | 無（且名稱帶尾端空格） |
| `SI_SA_EMK_STORM_BLADE` | 1011 | `SI_SA_ERS_STORM_BLADE`（前綴 `EMK`→`ERS`） |
| `SI_SA_EMK_WIND_BLADE` | 1009 | `SI_A_EMK_WIND_BLADE`（`SA`→`A`） |
| `SI_SA_ESK_AIR_SLASH` | 1006 | `SI_A_ESK_AIR_SLASH`（`SA`→`A`） |
| `SI_SA_ESK_WINDMILL` | 1012 | `SI_SA_ELK_WINDMILL`（`ESK`→`ELK`） |
| `SI_SA_LSR_ WINDWARD` | 2013 | `SI_A_LSR_WINDWARD`（`_` 後多一個**中間**空格） |

> ⇒ **注意 `SI_SA_LSR_ WINDWARD`**：空格在**中間**（`LSR_` 與 `WINDWARD` 之間），
> 不是尾端。所以「3 個尾端空格」與此項無關，兩者要分開算。
>
> 驗證指令（`openpyxl` + 上述 `SKILL_ID` 兩分支求值）：
> `ID 值與 OLD 相符 131/141`、`名稱在 OLD 列舉 131/141`、
> `名稱在 NEW 列舉 75/141`。

⇒ **Excel 是用舊編號在填，程式碼跑的是新編號。**
另有 **66 個技能名不在 NEW 列舉中**、**3 個名稱帶尾端空格**。
完整分析與重寫對策見 **`06_gameplay_client.md` §3.8.2**。

⇒ **`05` 卷的立場**：`SkillTable` 的 `ID` 欄**不可信**，`ID_ENUM` 才是 join key，
且必須先做「OLD → NEW」的重新編號。

---

## 6. 道具資料（`ItemTemplet.xls`）

> 🚨 **本節的版本警告（輪次 44 新增，閱讀前必看）**
>
> 本節以下所有欄位名與維度，都是從 **`ItemTemplet.xls`（8.5 MB、15 sheets、
> `Item` 3,984×103）** 讀出來的 —— 它是**三個版本中最舊的一份**。
>
> 依 §10.2 的判定，**權威版本是 `ItemTemplet.xlsm`（15.1 MB、19 sheets、
> `Item` 14,928×118）**。兩份的**欄位集合差異極大**，不是「舊版少幾欄」那麼簡單：
>
> | 面向 | `ItemTemplet.xls`（103 欄） | `ItemTemplet.xlsm`（118 欄，權威） |
> |---|---|---|
> | 兩者共有欄位 | **79** | **79** |
> | 只在本檔有 | **24** | **39**（含 1 個 `None` 空欄名） |
> | 裝備分類欄 | `Eqip Type` / `Eqip Type_` / `EQIPTYPE_C` / `Eqip Condition` / `EQIPCONDITION_C` / `Eqip Level` | **`Use Type` / `Use Type_` / `USETYPE_C` / `Use Condition` / `USECONDITION_C` / `Use Level`**（改名，語意從「裝備」泛化為「使用」） |
> | 屬性抗性 | **有** `ATK_FIRE/ICE/LIGHTNING/EARTH/LIGHT/DARK/UNIVERSAL` + `DEF_*` 共 14 欄 | **沒有**這 14 欄 |
> | 各角色模型 | 無 | **有** `ELSWORD_MODEL_NAME`、`AISHA_…`、`RENA_…`、`RAVEN_…`、`EVE_…` 與對應 `_XET_NAME` |
> | `FO_` 手持偏移 | **4 角色 12 欄**（缺 Eve） | **5 角色 15 欄**（含 `FO_Eve_X/Y/Z`） |
> | 附加部件 | 無 | `ATTACHED_MESH_NAME`、`ATTACHED_PARTICLE_NAME1/2`、`SO_01..SO_09`、`Model Name1`、`Attach FrameName1` |
>
> ⇒ **重寫時必須以 `.xlsm` 的 118 欄為準。** 本節保留 `.xls` 的內容是因為它
> 結構簡單、適合說明概念；**但不要把這裡的欄位名直接當契約**。
> 兩版的完整差異以 §10.1／§10.2 為準。

15 個 sheet，實測（`ItemTemplet.xls`）：

| Sheet | 列數 | 欄數 | 內容 |
|---|---|---|---|
| `Sheet1` | — | — | — |
| `Ver.` | — | — | 版本 |
| `ItemConfig` | 92 | 15 | 列舉定義（`ITEM_TYPE`、`EQIP_TYPE`、`PERIOD_TYPE`、`SHOP_PRICE_TYPE`、`EQIP_POSITION`），格式為 `ID / Des / CODE` |
| `Item` | **3,984** | **103** | 道具主表 |
| `SpecialAbility` | 1,564 | 16 | 特殊能力（`ID / TYPE / TYPE_ / TYPE_C / VALUE1..3`）。⚠️ **實際只有 53 列有完整資料**（1,331 列完全空白），見 §10.5 |
| `ManufactureTable` | — | — | 製造 |
| `ManufactureVillage` | — | — | 各村莊製造 |
| `RandomBoxTable` | — | — | 隨機箱 |
| `RandomItemGroup` | — | — | 隨機群組 |
| `SetItem` | 57 | 13 | 套裝（`SetID / SetName / Description / NeedPartsNum / Option1..9`） |
| `RewardTable` | — | — | 獎勵 |
| `SocketItem` | 443 | 55 | 鑲嵌石 |
| `AttribEnchantItem` | 25 | 15 | 屬性附魔 |
| `AttribEnchantRequire` | — | — | 附魔需求 |
| `NpcExtraAbility` | — | — | NPC 額外能力 |

`Item` sheet 前 26 欄（實測）：

```
ID, Name, Description, Description In Shop, Model Name, Texture Change XET Name,
Anim XET Name, Anim Name, Shop Image, Drop Viewer, Item Type, Item Type_,
ITEMTYPE_C, Fashion, Vested, Can Enchant, Eqip Type, Eqip Type_, EQIPTYPE_C,
Attach FrameName, FO_Elsword_X, FO_Elsword_Y, FO_Elsword_Z,
FO_Lena_X, FO_Lena_Y, FO_Lena_Z
```

- `ITEMTYPE_C` 是產生 Lua 用的字面值（如 `ITEM_TYPE["IT_DEFENCE"]`）。
  > ⚠️ **欄名更正（輪次 44）**：舊文寫 `ITEMTYPE_CODE` / `EQIPTYPE_CODE`，
  > 實測欄名是 **`ITEMTYPE_C` / `EQIPTYPE_C`**（`_C`，不是 `_CODE`）。
  > §6 開頭引用的 `AttribEnchantItem` 欄位同理：實為 **`ExtraDamageType_C`**。
  > 本檔全部 9 個「產生 Lua 字面值」的欄位一律以 `_C` 結尾：
  > `ITEMTYPE_C`、`EQIPTYPE_C`、`PERIODTYPE_C`、`PRICETYPE_C`、`EQIPCONDITION_C`、
  > `UNITTYPE_C`、`UNITCLASS_C`、`EQIPPOSITION_C`、`ITEMGRADE_C`。
  > **（`Item` sheet 的 103 欄中，沒有任何欄位名含 `CODE` 字串。）**
  >
  > ⚠️ **不要和 `ItemConfig` 的 `CODE` 混淆**：`ItemConfig` 是「橫向堆疊 5 個小表」
  > （`ITEM_TYPE` / `EQIP_TYPE` / `PERIOD_TYPE` / `SHOP_PRICE_TYPE` / `EQIP_POSITION`，
  > 每表 3 欄），它的**第 2 列**是**子表頭** `ID, Des, CODE`（重複 5 次）。
  > 那裡的 `CODE` **是正確的**、而且它是**儲存格內容不是欄名**
  > （`ItemConfig` 只有 15 個 A–O 欄，沒有真正的欄名列）。
  > 值形如 `ITEM_TYPE["IT_WEAPON"]`、`EQUIP_TYPE["ET_SKIN"]`、`PERIOD_TYPE["PT_INFINITY"]`、
  > `SHOP_PRICE_TYPE["SPT_CASH"]`、`EQIP_POSITION["EP_QUICK_SLOT"]`。
  > ⇒ **`ItemConfig` 用 `CODE`、`Item` 用 `_C`，兩者是不同的東西。**
- `FO_<角色>_X/Y/Z` 是「手持位置偏移」。**實測只有 4 個角色、共 12 欄**
  （`Elsword`、`Lena`、`Aisha`、`Raven`，每個都有完整 X/Y/Z）——
  舊文的「…」容易讓人以為 8 個主角都有；**Ara / Chung / Eve / Add 沒有 `FO_` 欄位**。

`SetItem` 的設計值得注意：**同一個 `SetID` 有多列**，每列的 `NeedPartsNum` 不同（2/4/5 件套），
即「穿滿 2 件給效果 A、4 件再加效果 B、5 件再加效果 C」。`Option1..9` 是指向 `SpecialAbility` 的 ID。

> 📐 **實測（輪次 44）**：`SetItem` **57 列 = 1 列表頭 + 56 資料列**；
> **相異 `SetID` 24 個**，其中 **16 個 `SetID` 有多列**、8 個只有單列。
> 欄位印章（13 欄）：`SetID, SetName, Description, NeedPartsNum, Option1..Option9`。

`AttribEnchantItem`（25 列，實測 **24 資料列 + 1 表頭**）：

```
ExtraDamageType, ExtraDamageType_, ExtraDamageType_C, IsForNPC, Rate, Time,
FirstDamagePercent, SecondDamagePercent, ThirdDamagePercent,
FirstSlowPercent, SecondSlowPercent, ThirdSlowPercent,
StunTime, HPDrainPercent, MPDrain
```

⇒ 附魔類型（Blaze/Frozen/Poison…）的「三段傷害 + 三段減速 + 麻痺 + 吸血 + 吸魔」全部是資料。

> ⚠️ **更正（輪次 44）**：舊文寫「`Rate = 0.05`（5% 觸發率）、`Time = 10`（10 秒）」，
> 讀起來像全表統一值 —— **不是**。實測 25 列的 `Rate` 是**每列不同**：
>
> | `Rate` | 列數 |
> |---|---|
> | 0.05 | **5** |
> | 0.08 | 4 |
> | 0.30 | 4 |
> | 0.60 | 4 |
> | 0.25 | 2 |
> | 0.50 | 2 |
> | 0.06 / 0.10 / 0.12 | 各 1 |
>
> `Time`：**10.0 → 10 列**、**0.0 → 12 列**、**13.0 → 2 列**。
> ⇒ **「5% / 10 秒」只是 5 列的巧合值，不能當成附魔系統的預設常數。**
> 而且 **12 列 `Time = 0`**（不是 10 秒）—— 若重寫時把 `Time` 預設成 10 會直接改變遊戲行為。

---

## 7. 任務資料（`QuestTable.xls` / `QuestTable2.xlsx`）

| Sheet | 列數（xls / xlsx） | 欄數（xls / xlsx） |
|---|---|---|
| `메뉴` | 0 / 1 | 0 / 1 |
| `Quest` | **546 / 694** | **80 / 105** |
| `SubQuest` | **730 / 815** | **22 / 22** |
| `링크 데이터 테이블` | 14,743 / 15,141 | 8 / 13 |
| `Sheet2` | — / 814 | — / 4 |

> 📐 `QuestTable.xls` **4 個 sheet**；`QuestTable2.xlsx` **5 個 sheet**（多 `Sheet2`）。

`Quest` 前 22 欄（**逐字實測**）：

```
ID, Enable Quest, Quest Type, Start NPC Name, End NPC Name, Title, Fair Level,
Fair Dungeon ID, Quest Repeat, Condition Lv, Condition Unit Type, Condition Unit Class,
Reward Unit Class, Change Job Type, Condition Item ID, Condition Item Quantity,
SubQuest 1, SubQuest 2, SubQuest 3, SubQuest 4, SubQuest 5, Reward Enable
```

> ⚠️ **欄名更正（輪次 44）**：舊文寫 `Condition Item Quant`，實測是
> **`Condition Item Quantity`**（完整拼出）。第 23 欄起是 `Reward EXP`、`Reward ED`…

`SubQuest`（22 欄，**逐字實測**）：

```
ID, Clear Type, Kill NPC ID Number, Clear Condition Kill NPC Quantity,
Clear Condition Collection Item ID, Name, Clear Condition Collection Item Quantity,
Quest Item Drop Rate, Clear Condition Dungeon Difficulty,
Clear Condition Upper Difficulty, Clear Condition Dungeon ID,
Clear Condition Dungeon Damage, Clear Condition Dungeon Rank,
Clear Condition Dungeon Clear Time, Clear Condition Dungeon clear count,
Clear Condition Talk NPC ID, Clear Condition PVP_TYPE, Clear Condition PVP_PLAY,
Clear Condition PVP_WIN, Clear Condition PVP_KILL, AutomaticDescription, Description
```

> 📐 舊文用 `Clear Condition Kill` / `Clear Condition Collect` / `Clear Condition Dungeon...`
> / `Clear Condition PVP_...` 的縮寫，容易誤以為欄名真的長那樣 —— **上面是全文**。
> 注意 `Clear Condition Dungeon Clear Time`（大寫 C）與
> `Clear Condition Dungeon clear count`（小寫 c）**大小寫不一致，是原始檔的樣子**，重寫時不要「順手統一」。

### 7.1 `Clear Type` 的真實值域（實測 11 種，不是「等」）

權威列舉在 `KncWX2Server/Common/X2Data/XSLQuestManager.h:78` 的 `enum SUB_QUEST_TYPE`
（`SQT_` 前綴，**0–36 連續共 37 個 + `SQT_END` 哨兵 = 38 個名稱**）。

**Excel 實際用到的 11 種**（`QuestTable2.xlsx` `SubQuest` 全 815 列統計）：

| `Clear Type` | 列數 | 對應列舉 |
|---|---|---|
| `QUEST_ITEM_COLLECTION` | **210** | `SQT_QUEST_ITEM_COLLECTION = 4` |
| `ITEM_COLLECTION` | **208** | `SQT_ITEM_COLLECTION = 3` |
| `NPC_HUNT` | **188** | `SQT_NPC_HUNT = 2` |
| `DUNGEON_RANK` | **54** | `SQT_DUNGEON_RANK = 6` |
| `NPC_TALK` | **51** | `SQT_NPC_TALK = 1` |
| `DUNGEON_CLEAR_COUNT` | **44** | `SQT_DUNGEON_CLEAR_COUNT = 8` |
| `DUNGEON_TIME` | **24** | `SQT_DUNGEON_TIME = 5` |
| `DUNGEON_DAMAGE` | **13** | `SQT_DUNGEON_DAMAGE = 7` |
| `PVP_PLAY` | **12** | `SQT_PVP_PLAY = 9` |
| `PVP_WIN` | **2** | `SQT_PVP_WIN = 10` |
| `PVP_KILL` | **1** | `SQT_PVP_KILL = 11` |
| **合計** | **807** | （815 含表頭 ⇒ 814 資料列；其中 **7 列全空**，807 列有內容且 `Clear Type` 全非空） |

所有 11 個值都能在列舉裡找到同名的 `SQT_` 成員 ⇒ **Excel 與程式碼一致，無拼字錯誤。**

> ⚠️ **更正（輪次 44）**：舊文列了 `DUNGEON_CLEAR`（**不存在**，列舉裡沒有這個名字，
> 最接近的是 `SQT_DUNGEON_CLEAR_COUNT = 8`），且舊文寫 `ITEM_COLLECT`
> （實測是 **`ITEM_COLLECTION`**）。

### 7.2 **25 個條件類型從未被任何任務使用**（資料缺口）

`SUB_QUEST_TYPE` 定義 37 個可用的條件（0–36），但 Excel 只用了 **11 個**。
**其餘 26 個（含 `SQT_NONE`）在整個 `SubQuest` 表裡 0 列**：

`SQT_NONE(0)`、`SQT_WITH_DIF_SERV_USER(12)`、`SQT_ITEM_ENCHANT(13)`、`SQT_ITEM_SOCKET(14)`、
`SQT_ITEM_ATTRIB(15)`、`SQT_ITEM_RESOLVE(16)`、`SQT_ITEM_EQUIP_DUNGEON_CLEAR(17)`、
`SQT_USE_SKILL_POINT(18)`、`SQT_FEED_PET(19)`、`SQT_USER_DIE(20)`、`SQT_PVP_NPC_HUNT(21)`、
`SQT_ITEM_USE(22)`、`SQT_SKILL_USE(23)`、`SQT_VISIT_VILLAGE(24)`、`SQT_VISIT_FIELD(25)`、
`SQT_VISIT_DUNGEON(26)`、`SQT_FIND_NPC(27)`、`SQT_PVP_PLAY_ARRANGE(28)`、
`SQT_PVP_TAG_COUNT(29)`、`SQT_HYPER_MODE_USE(30)`、`SQT_CHAR_LEVEL_UP(31)`、
`SQT_SUITABLE_LEVEL_DUNGEON_CLEAR(32)`、`SQT_PVP_HERO_NPC_KILL(33)`、
`SQT_PVP_HERO_NPC_PLAY(34)`、`SQT_POINT_COUNT(35)`、`SQT_LEARN_NEW_SKILL(36)`

⇒ **重寫時的含意**：這 26 個條件**有程式碼實作但沒有資料**。
它們不是「不需要」，而是**台版資料集沒有用到**（可能是其他國別／已下架的活動任務）。
**不可以因為「沒有資料」就刪掉 enum 值** —— 刪了會讓舊資料集或他國資料無法載入。

⇒ 任務的「完成條件」是**資料驅動的條件機**，每個子任務一個條件。

`QuestTable.xls` 與 `QuestTable2.xlsx` 的差異：後者多 148 列、25 欄（含 `Sheet2`），是較新版本。
**新架構以 `QuestTable2.xlsx` 為準**。

---

## 8. 字串表（`StringTableGeneral.xlsm` / `General.ess`）

### 8.1 Excel 端

`StringTable` sheet：**2,614 列 × 16,384 欄**（後面全是空欄，是 Excel 的稀疏矩陣特性）。

```
ID, ENUM, TYPE, STRING
0,  STR_ID_0, CODE, 엘소드
1,  STR_ID_1, CODE, Elsword
2,  STR_ID_2, CODE, BookTable 열기 실패
```

> 📐 **實測（輪次 45）**：**2,613 資料列 + 1 表頭**；
> `ID` **0…2612 連續、無缺號**（缺號集合為空）；`ENUM` 欄全部形如 `STR_ID_<ID>`。

### 8.1.1 ⚠️ `TYPE` 有 4 種取值，不是只有 `CODE`

舊文只示範了 `CODE`，容易讓人以為這一欄是常數。**實測全 2,613 列的 `TYPE` 分布**：

| `TYPE` | 列數 |
|---|---|
| `CODE` | **1,027** |
| `DIALOG` | **910** |
| `NPC` | **619** |
| `UI_NPC` | **57** |
| **合計** | **2,613** |

⇒ **`TYPE` 是分類標籤，佔比最大的是 `CODE` 但也只有 39%。**
`DIALOG`（910）與 `NPC`（619）合計已超過一半。

> ✅ **已追查完畢（輪次 45）：`TYPE` 對執行期完全沒有影響。**
>
> `CKTDXStringTable::LoadStringTable`（`KTDXStringTable.cpp:192-297`）
> 讀的是 **`.ess` 二進位檔**，而 `.ess` 每行只有 `[index]\t[string]` **兩個欄位**
> —— `TYPE` 只存在於 **Excel 編輯端**，**從來沒有進到 `.ess`**。
>
> 載入器的完整行為（逐字）：
> 1. `fseek(fp, 2, SEEK_CUR)` —— **無條件跳 2 bytes**（假設 UTF-16LE BOM，**不檢查內容**）
> 2. `fgetws` 讀一行（上限 **2,048** wchar）
> 3. 切掉 `\r\n`
> 4. **XOR `short iKey = 16`**（逐字元）
> 5. 找 `\t`：前面是 index，後面是內容
> 6. **`ASSERT(iIndexRead == iIndex)`** —— 硬性要求索引從 0 連續遞增
> 7. `REPLACE_PART_OF_STRING(wstrContent, L"\\n", L"\r\n")`
> 8. `push_back` + `iIndex++`
>
> ⇒ 四點重寫時必須照做：
> * **跳 2 bytes 不驗 BOM** —— 遇到無 BOM 或 UTF-8 檔會直接讀錯（**不會報錯，只會靜默亂碼**）
> * **XOR 金鑰是 16，且是 `short`**（不是 byte）
> * **只支援 UTF-16LE** —— 舊文說「HK 用 UTF-8」那是**資產層的推測**，
>   **本 repo 的載入器根本沒有 UTF-8 分支**（見 §8.2 的 C 級標記）
> * **索引必須從 0 連續** —— 否則 `ASSERT` 失敗且**該行內容被丟棄**（`iIndex` 仍會 `++`）

### 8.2 執行期 `.ess`

**兩份檔案的格式不同（重要）**：

| 檔案 | 在 repo？ | 編碼 | 條目 | 實測 |
|---|---|---|---|---|
| `X2Viewer/General.ess`（韓文） | ✅ **在**（300,904 B） | **UTF-16LE + BOM `FF FE`** | **4,774** | ✅ 逐條驗證：索引 `0`…`4773`，`0\t엘소드`、`1\tElsword`、`2\tBookTable 열기 실패` |
| `data/general.ess`（HK 資產，繁中） | ❌ **不在**（`find -iname '*.ess'` 全 repo 只有 1 個檔） | UTF-8 + BOM `EF BB BF` | 30,585 | ⚠️ **本 repo 無法複驗**（見下） |

> 🚨 **證據等級分離（輪次 45 更正）**
>
> `find . -iname "*.ess"` 的實測結果是**只有一個**：
> `./X2Viewer/General.ess`。專案根目錄下**沒有 `data/` 目錄**。
>
> ⇒ `data/general.ess`（1,780,416 B、30,585 條）是**外部 HK 資產**，
> 這個數字**在本 repo 內無法重跑驗證** ⇒ 依 `11_audit.md` 的等級定義應標 **C 級**。
> 舊文把它與 repo 內的檔案並列在同一張表，**看起來像兩份都能驗**，這是誤導。
>
> 下方「30,585 與 `STR_ID_*` 的 30,536 幾乎對齊（差 49）」的推論
> **建立在無法複驗的數字上** ⇒ 僅供參考，不可當作「新字串尚未進 header」的結論。

**可複驗的部分（`X2Viewer/General.ess`）**：

* 檔案大小 **300,904 B**，前 2 bytes `FF FE` ⇒ UTF-16LE + BOM ✅
* 解碼後 **4,774 行**，**每個索引都等於行號**（`0..4773`，**不連續點 0 個**）✅
* **875 行**含字面 `\n`（反斜線 + n，共 2 字元），**0 行**含真實換行 ✅
  ⇒ 「`\n` 轉 CRLF」的規則有實際資料支撐（不是推測）

⇒ **`.ess` 的編碼「據稱」隨地區而異**：KR 用 UTF-16LE，HK/TW 用 UTF-8。

> ⚠️ **重要區分（輪次 45）**：這是**資產事實**（不同地區的檔案編碼不同），
> **不是載入器事實**。原始碼的 `LoadStringTable` **只有 UTF-16LE 一條路徑**
> （無條件 `fseek(fp, 2, SEEK_CUR)` 跳 BOM，沒有編碼偵測）。
> ⇒ 「HK 版是 UTF-8」這件事**無法用本 repo 的程式碼佐證**（該檔也不在 repo），
> 只能是 B 級推測。**新的讀取器若要支援它，是「新增能力」而非「還原行為」。**

**忠實對照原始碼的實作**（照 `KTDXStringTable.cpp:192-297` 的實際步驟）：

```ts
// 忠實還原 CKTDXStringTable::LoadStringTable 的行為
function loadEss(bytes: Uint8Array): string[] {
  // 1) 無條件跳 2 bytes（原始碼不驗 BOM 內容）
  const body = bytes.subarray(2);
  // 2) UTF-16LE 解碼（原始碼只有這一條路徑）
  let text = new TextDecoder('utf-16le').decode(body);

  const out: string[] = [];
  let expect = 0;
  for (const raw of text.split(/\r?\n/)) {
    if (raw.length === 0) continue;
    // 3) 逐字元 XOR 0x10（含 index 數字與 tab 分隔符）
    const line = [...raw].map(c => String.fromCharCode(c.charCodeAt(0) ^ 0x10)).join('');
    // 4) 切 index / 內容
    const tab = line.indexOf('\t');
    const idx = parseInt(tab === -1 ? line : line.slice(0, tab), 10);
    // 5) 索引必須等於預期值，否則該行內容被丟棄（iIndex 仍 ++）
    const content = idx === expect && tab !== -1 ? line.slice(tab + 1) : '';
    // 6) 把字面的反斜線加 n（兩個字元）換成 CRLF
    out.push(content.replace(/\\n/g, '\r\n'));
    expect++;
  }
  return out;
}
```

> 🚨 **舊版 TS 片段的三個問題（輪次 45 修正）**
> 1. 它有 **UTF-8 分支** —— 原始碼**沒有**。這會讓「照文件實作」與「照原始碼實作」
>    在遇到非 UTF-16LE 檔時行為不同。
> 2. `.filter((_, i) => true)` 是 **no-op**，等同沒寫（大概是除錯殘留）。
> 3. **沒有實作 `ASSERT(iIndexRead == iIndex)`** 的後果 ——
>    原始碼在索引不符時**丟棄該行內容但仍把 `iIndex` 加一**，
>    所以「索引錯位」不會移位，只會**留下空字串**。這個行為必須還原。

- **每個字元 XOR `0x10`**（含 index 數字與 `\t`），所以必須**先整行 XOR 再解析**。
- 實測 `X2Viewer/General.ess` 的 4,774 條索引 **0 個不連續**（`index == 行號`），
  所以上面第 5 步的「丟棄」分支**在現有資料上從未觸發**。
- ⚠️ **`ID 27` 的內容是合法空字串**（原始行是 `27` + tab，後面沒東西）。
  用上面片段跑完 4,774 條，**空字串只有這 1 個** —— 它是**真資料**，
  不是索引錯位造成的丟棄。**重寫時的驗收條件應該是「空字串恰好 1 個且位於 ID 27」**，
  不是「0 個空字串」。
- ~~HK 版 30,585 條與 `StringID_def1..13.h` 的 30,536 個 `STR_ID_*` 幾乎對齊
  （差異 49 條應為新版新增字串，尚未進 header）~~
  ⇒ **此推論已作廢**（HK 檔不在 repo，數字無法複驗；見上方 C 級標記）。
- `\n`（反斜線 + n 兩個字元）轉成 CRLF —— 實測 **875 行**含此序列。

### 8.3 `STR_ID_*` 常數

`KTDXLIB/StringID_def{1..13}.h`，共 **30,536 個不同的** `STR_ID_*` 名稱，分布：

| 檔案 | `_ENUM` 定義行（實測） |
|---|---|
| `StringID_def1.h` | **2,501** |
| `StringID_def2.h` ～ `def12.h` （共 11 檔） | **各 2,500** |
| `StringID_def13.h` | **535** |
| **出現次數合計** | **30,536** |
| **相異名稱** | **30,536**（**跨檔重複 0 個**） |

> ⚠️ **更正（輪次 45）**：舊表寫「def1–def12 各 2,501、def13 536、出現次數合計 30,548
> （含跨檔重複的 12 個接續錨點）」—— **三個數字都錯**。
> 實測：`2,501 + 11×2,500 + 535 = 30,536`，且 **`grep | sort | uniq -d` 結果為空**
> ⇒ **沒有任何跨檔重複的「接續錨點」**。舊文的 30,548 是多了 12 的推定值，不可用。

**30,536 的精確組成**（兩種獨立工具：Python regex 與 `grep -c`，結果一致）：

| 類別 | 數量 |
|---|---|
| `STR_ID_0` … `STR_ID_30534`（**連續、無缺號**） | **30,535** |
| `STR_ID_EMPTY` | **1** |
| **合計** | **30,536** |

> 📐 驗算：`30,535 + 1 = 30,536` ✅；`30534 + 1 = 30,535` 個連續編號 ✅（缺號集合為空）。

⇒ 新架構應產生一份 `stringIds.ts`：

```ts
export const STR_ID = {
  STR_ID_EMPTY: -1,       // 哨兵值（X2BattleFieldManager.cpp:136 用它當「未設定」）
  STR_ID_0: 0,
  STR_ID_1: 1,
  // ... 共 30,536 筆，由 StringID_def*.h 的定義行自動產生（勿以出現次數計）
} as const;
```

### 8.4 `GetReplacedString` 的格式符（`KTDXStringTable.cpp`）

字串中的佔位符是 **`@1`、`@2`、`@3`…**（不是 printf 的 `%s`）：

```cpp
GetReplacedString( 5,   "s", L"劍" );      // 5   = "@1를 찾지 못했습니다."（找不到 @1）
GetReplacedString( 54,  "ii", 3, 10 );     // 54  = "도배 방지 시스템 작동 : @1회 (@2초)"
```

> 🚨 **舊文的兩條範例是過期資料（輪次 45 實測推翻）**
>
> 舊文寫 `GetReplacedString(1672,"s","劍")` → `1672 = "角色獲得 @1"`，
> 以及 `GetReplacedString(1641,"ii",1,1)` → `1641 = "@1個 @2個物品"`。
> 這兩個**取自 `KTDXStringLoader.cpp:32-39` 的註解**，而該註解是**舊版字串表的殘留**：
>
> | ID | 註解聲稱 | **現行 `X2Viewer/General.ess` 實測** |
> |---|---|---|
> | `1672` | `캐릭터 @1 획득에 실패하였습니다` | **`크르르륵!!`**（音效台詞，無 `@1`） |
> | `1641` | `@1차직업 @2단필살기` | **`크하하하핫핫핫!!`**（音效台詞，無 `@n`） |
> | `1700` | `라스` | **`받아라 애송이!!`** |
>
> ⇒ **註解的 ID 對不上現在的資料。** 拿它當測試案例會得到「沒有 `@1` 可替換」的空結果。
>
> **可用的真實樣本**（`General.ess` 全 4,774 條中，`@1` 出現於 **362** 條、`@2` 於 **111** 條）：
>
> | ID | 字串 |
> |---|---|
> | 5 | `@1를 찾지 못했습니다.` |
> | 20 | `이미 동일한 아이템(@1)을 보유하고 있습니다. 구매 하시겠습니까?` |
> | 54 | `도배 방지 시스템 작동 : @1회 (@2초)` |
> | 70 | `@1님으로 부터 친구 추가 요청이 들어왔습니다.\n메시지 : @2` |

> 🚨 **有兩份同名實作，只有一份是活的（輪次 45 新發現）**
>
> | 檔案 | 類別 | 格式字元 | 使用處 |
> |---|---|---|---|
> | `KTDXLIB/KTDXStringTable.cpp:26` | `CKTDXStringTable` | **15 個**（9 實作 + 6 空） | ✅ **活**（`KTDXStringTable.h:126` 的 `GET_REPLACED_STRING` 巨集走這裡） |
> | `KTDXLIB/KTDXStringLoader.cpp:42` | `CKTDXStringLoader` | **只有 6 個**（`i/I/s/S/l/L`） | ❌ **全 repo 0 個使用處** |
>
> ⇒ 舊文本節標題寫 `KTDXStringLoader.cpp`、表格只列 6 個 —— **抄的是死類別**。
> 目前生效的是 `CKTDXStringTable`（15 個 `case`，其中 6 個是空實作）。
>
> **這正是 §8.4 最容易誤導的地方**：兩份實作的註解範例幾乎一樣
> （都用 `1672`/`1641` 當例子），差別只在 `switch` 的分支數。
> 若照死類別實作，`h`/`f`/`e` 會變成不認識而落入 `default`（原檔沒有 `default`，
> 等於**不替換、`@n` 原樣留下**）⇒ 輸出會多出字面的 `@1`。

**完整格式字元表（實測 `CKTDXStringTable::GetReplacedString`：15 個 `case` 標籤 = 9 個實作 + 6 個空實作）**：

| 字元 | `va_arg` 型別 | 行為 |
|---|---|---|
| `i` | `int` | 十進位 |
| `h` | `int` | 十進位，**正數加 `+`** |
| `f` | `double` | `%.2f` 後 `_wtof` 回讀 ⇒ **尾端 0 自動去掉**（`1.50` → `1.5`） |
| `e` | `double` | 同 `f`，且**正數加 `+`** |
| `I` | `int` | **巢狀查表**：`GetGeneralString(iParam)` |
| `s` | `char*` | `KncUtil::toWideString` |
| `S` | `wchar_t*` | 直接串接 |
| `l` | `std::string` | `KncUtil::toWideString` |
| `L` | `std::wstring` | 直接串接 |
| `m` / `M` | **不取參數** | ⚠️ **空實作，什麼都不輸出** |
| `o` / `O` | **不取參數** | ⚠️ **空實作，什麼都不輸出** |
| `n` / `N` | **不取參數** | ⚠️ **空實作，什麼都不輸出** |

> ⚠️ **更正（輪次 45）**：舊表只列了 `i`/`I`/`s`/`S`/`l`/`L` 六個，**漏了 `h`、`f`、`e`
> 三個真正會轉數值的字元**，也沒提 `m/M`、`o/O`、`n/N` 這 **6 個空實作**。
>
> **空實作的後果**：`m/M`（「영어권 국가의 달력 표현」＝英語圈的日曆格式）、
> `o/O`、`n/N`（序數）在程式碼裡是 `case ...: { } break;` ——
> **`@n` 會被替換成空字串，直接消失**。這是給英語圈在地化留的**未完成接口**。
> 重寫時若「照語意」把它們實作成日期／序數，**輸出會與原版不同**。

**替換語法（逐字）**：不是 `printf` 的 `%s`，而是 `@1`、`@2`… 由迴圈索引產生：

```cpp
std::wstringstream wstmReplaceSymbol;
wstmReplaceSymbol << L"@" << ( i + 1 );   // 第 i 個型別字元 → @(i+1)
```

⇒ `szParamTypeList` 是**型別字串**，長度決定有幾個 `@n`，第 n 個字元對應第 n 個 `@n`。
**替換是全域字串取代**（`while find(...) != npos`），所以**同一個 `@1` 出現多次會全部被換掉**。

**新架構**：`formatString(id, args)` 支援同樣的 `@n` 語法，並保留 `I` 的巢狀展開。
**必須同時支援 `h`/`f`/`e` 的符號與小數截斷規則，且 `m/M/o/O/n/N` 必須輸出空字串。**

---

## 9. 掉落系統（`DropTable.lua` 34,123 行 + 5 個衛星檔）

### 9.1 檔案群與載入者

> 🚨 **`DropTable.lua` 有 6 份，本節用的是「頂層」那份（輪次 46 新發現）**
>
> `find . -name "DropTable.lua"` 實測 **6 份**：
>
> | 檔案 | 行數 | `AddToGroup` | 群組數 |
> |---|---|---|---|
> | `ServerResource/DropTable.lua`（**頂層，本節用的**） | **34,123** | **2,523** | **508** |
> | `ServerResource/CN/DropTable.lua` | 31,445 | 1,625 | 496 |
> | `ServerResource/US/DropTable.lua` | 31,377 | 1,623 | 495 |
> | `ServerResource/EU/DropTable.lua` | 31,336 | 1,582 | 487 |
> | `ServerResource/JP/DropTable.lua` | 30,004 | 1,592 | 488 |
> | **`ServerResource/TW/DropTable.lua`（目標國別）** | **30,061** | **1,594** | **489** |
>
> ⇒ **本節 §9.2 的「2,523 筆 / 508 群組」是頂層版，不是 TW。**
> TW 版只有 **1,594 筆 / 489 群組**（少 929 筆、19 個群組）。
>
> **重寫時必須確認載入哪一份。** 舊文完全沒提有國別子目錄，
> 讀者會以為「掉落表就那一份」。**這是本節最可能導致資料錯置的地方。**

掉落**不是一個檔**，而是 `KDropTable`（`CenterServer/KDropTable.cpp`）在
`CnSimLayer.cpp:272-296` 註冊的一組 Lua。**逐字實測：`RegScriptName` 共 7 個生效**：

| # | 檔 | `RegScriptName` 行 | 生效條件（實測皆已定義） | 註冊函式 |
|---|---|---|---|---|
| 1 | `DropTable.lua` | :272 | 無條件 | `AddToGroup` |
| 2 | `PvPDropTable.lua` | :274 | `#ifdef DUNGEON_ITEM` ✅ | `AddPVPDropItem` |
| 3 | `StaticDropTable.lua` | :276 | 無條件 | `AddStaticDropInfo` |
| 4 | `DropData.lua` | :277 | 無條件 | `AddMonsterDropInfo` |
| 5 | `NpcExpTable.lua` | :280 | `#ifdef DUNGEON_EXP_NEW` ✅ | （經驗表，非掉落） |
| 6 | `PaymentItemTable.lua` | :285 | `#ifdef SERV_DUNGEON_CLEAR_PAYMENT_ITEM` ✅ | （通關獎勵道具） |
| 7 | `HenirSpecialNpcDrop.lua` | :290 | `#ifdef SERV_NEW_HENIR_TEST` ✅ | `AddHenirSpecialNpcDropInfo` |

> ⚠️ **更正（輪次 46）：舊表寫「6 個」且清單有兩個錯**
>
> 1. **`FieldBonusDrop.lua` 不在 `CnSimLayer.cpp` 的註冊清單裡** ——
>    它是 `CXSLBattleFieldManager::RegScriptName`（`CnSimLayer.cpp:481`）的，不經 `KDropTable`。
>    舊文把它與 `KDropTable` 的 6 個並列，是**混淆了兩個不同的載入者**。
> 2. **漏了 `NpcExpTable.lua` 與 `PaymentItemTable.lua`**（兩者確實經 `KDropTable::RegScriptName`）。
> 3. `CnSimLayer.cpp:295-296` 的 **`BattleFieldNpcDropTable.lua` /
>    `BattleFieldStaticDropTable.lua` 兩行是被 `//` 註解掉的** ——
>    **即使 `SERV_BATTLE_FIELD_SYSTEM` 已定義（✅）它們也不會被載入**。
>    這是「旗標開著但功能關閉」的典型陷阱：**看 `#ifdef` 會誤判為生效**。

**旗標生效狀態（實測 `ServerDefine.h`，皆為 `#define`）**：
`DUNGEON_ITEM` ✅、`DUNGEON_EXP_NEW` ✅、`SERV_DUNGEON_CLEAR_PAYMENT_ITEM` ✅、
`SERV_NEW_HENIR_TEST` ✅、`SERV_BATTLE_FIELD_SYSTEM` ✅（但兩行註解掉）。

**各檔的 lua 呼叫形式**（原始碼內的實際用法）：

| 檔 | 主要 lua 呼叫 |
|---|---|
| `DropTable.lua` | `DropTable:AddToGroup(groupID, itemID, prob)` |
| `DropData.lua` | `DropTable:SetNotifyDropItem` / `AddNotifyDropItemInfo` |
| `StaticDropTable.lua` | `DropTable:AddStaticDropInfo{ DungeonID=…, DropItemList={{item,prop},…} }` |
| `PvPDropTable.lua` | `PVP_FAILRATE = { PF_WINTEAM=0, … }` + 群組 |
| `HenirSpecialNpcDrop.lua` | `(NPC_UNIT_ID["NUI_…"], itemID, count)` |
| `FieldBonusDrop.lua` | `g_pBattleFieldManager:BattleFieldMiddleBossDropInfo{…}`（**非 `KDropTable`**） |

> ⚠️ **`KDropTable` 只存在於 `CenterServer/`**，`GameServer` 不含掉落表。
> 掉落判定發生在 **Center 的 `KDungeonRoom` / `KBattleFieldRoom`**（`DungeonRoom.h:46`、
> `CnRoomManager.cpp:1024` `case CXSLRoom::RT_DUNGEON: new KDungeonRoom`）。
> ⇒ 重寫時掉落模組屬於「房間伺服器」，不是「領域伺服器」。

### 9.2 `AddToGroup` 的真實語意：**機率，不是權重**

名稱是「weight」很容易誤解。實測（`ServerResource/DropTable.lua` 頂層那份）：
**2,523 筆 `AddToGroup` 呼叫、508 個群組**：

- **每一個群組的機率總和都在 100.0 附近**，但**不是「恰好 100.0」**——
  以 `double` 累加，誤差範圍是 **`99.99999999999986` … `100.00000000000024`**。
  > ⚠️ **更正（輪次 46）**：舊文寫「`min 100.0 / max 100.0`，無一例外」。
  > 實測**浮點誤差確實存在**（±2.4×10⁻¹³）。
  > 這不是吹毛求疵 —— 它正好解釋了為什麼 `AddCase`（非 IntegerCast 版）
  > 的門檻寫成 `> 100.000001` 而不是 `> 100`（見 §9.2.1）。
- 群組大小分佈（實測 24 種大小，非只有 5 種）：

  | 大小 | 群組數 | | 大小 | 群組數 | | 大小 | 群組數 |
  |---|---|---|---|---|---|---|
  | 1 | **308** | | 9 | 3 | | 46 | 1 |
  | 2 | **74** | | 11 | 1 | | 50 | 1 |
  | 3 | 2 | | 16 | **21** | | 74 | 1 |
  | 4 | **13** | | 18 | 1 | | 95 | 1 |
  | 5 | 8 | | 19 | 1 | | 115 | 1 |
  | 7 | 5 | | 28 | 1 | | 137 | 1 |
  | 8 | **59** | | 29 | 1 | | 141 | 1 |
  | | | | 43 | 1 | | 145 | 1 |
  | | | | | | | 148 | 1 |

  ⇒ 合計 **508 組 / 2,523 項** ✅
- 因此 `12.5` 不是「權重 12.5」，而是 **12.5%**。

C++ 實作（`KDropTable.cpp:456`）：

```cpp
void KDropTable::AddToGroup_LUA( int nGroupID, int nItemID, float fProbability ) {
    m_mapDropGroup[nGroupID].AddCaseIntegerCast( nItemID, fProbability );
}
```

而 `KLottery::AddCaseIntegerCast`（`Common/Lottery.cpp:83`）**會拒絕讓總和超過 100**：

```cpp
if ( static_cast<int>( m_dTotalProb + dProbability ) > 100 ) return false;  // 記錄錯誤並丟棄該筆
```

⇒ 群組總和必須 ≤ 100；總和 < 100 的部分是「**什麼都沒抽到**」（`Decision()` 回 `CASE_BLANK = -1`）。
本版資料全部接近 100，所以掉落率幾近 100% 命中，但**程式碼允許缺口**，移植時必須保留這個行為。

### 9.2.1 ⚠️ `AddCase` 與 `AddCaseIntegerCast` 的門檻**不一樣**（必須分清楚）

`KLottery` 有兩個幾乎一樣的加項函式，只有**溢位檢查**不同：

| 函式 | 門檻（逐字） | 語意 |
|---|---|---|
| `AddCase`（`Lottery.cpp:47`） | `if( m_dTotalProb + dProbability > 100.000001 )` | **浮點容差**：允許到 100.000001 |
| `AddCaseIntegerCast`（`Lottery.cpp:83`） | `if( static_cast<int>(m_dTotalProb + dProbability) > 100 )` | **整數截斷**：`int` 會把小數砍掉 |

**`AddToGroup_LUA` 用的是 `AddCaseIntegerCast`**（`KDropTable.cpp:468`），
所以掉落群組走的是**整數截斷**那條。

> 📐 **這個差異有實際後果**：`static_cast<int>` 會**先截斷再比**，
> 所以總和 100.5 會變成 `int(100.5) == 100`，**不會被拒絕**；
> 只有總和 `>= 101` 才會被拒。
> 反之 `AddCase` 在總和 100.000002 時就會拒絕。
>
> **實測驗證**：把 2,523 筆依 `float` 精度餵進 `AddCaseIntegerCast` 的邏輯
> （`static_cast<int>(total + prob) > 100`），**被拒絕 0 筆**
> ⇒ 現有資料沒有一組會觸發拒絕，但**這不代表門檻不存在**。

**另一個容易漏的細節**：`AddToGroup_LUA` 的機率參數型別是 **`float`**，不是 `double`：

```cpp
void KDropTable::AddToGroup_LUA( int nGroupID, int nItemID, float fProbability )
                                                          ^^^^^
```

⇒ Lua 的 `number`（double）傳進來時**先降成 float32**，再隱式升回 `double` 存進 `m_dProb`。
**重寫時若直接用 double 讀 Lua 值，累加結果會與原版有微小差異。**

### 9.3 `KLottery::Decision()` 的精確定義（必須逐位元移植）

`KLottery`（`Common/Lottery.h:8`、`Lottery.cpp:121`）是**全伺服器共用的樂透抽取器**，
掉落、強化、附魔、隨機屬性、現金箱全部用它。行為：

```cpp
static boost::minstd_rand generator(42u);         // Lottery.cpp:119 — 全域單一實例
static boost::uniform_real<> uni_dist(0, 100);
static boost::variate_generator<...> uni(generator, uni_dist);

double dRoulette = uni();                          // [0, 100) 均勻
double dAccumulate = 0.0;
for ( auto& [caseID, unit] : m_mapCase ) {         // ★ std::map = 依 caseID 升序
    dAccumulate += unit.m_dProb;
    if ( dRoulette <= dAccumulate ) return caseID; // ★ 用 <=，不是 <
}
return CASE_BLANK;                                 // -1
```

四個**必須複製**的細節：

1. **順序 = `caseID` 升序**（`std::map` 迭代序），不是 Lua 檔的書寫順序。
   ⇒ `AddToGroup( 1, 10040100, 12.5 )` 的先後不影響結果，但 **itemID 的大小會**。
2. **比較用 `<=`**：當 `dRoulette` 恰好等於累積值時，**前面的 case 勝出**。
3. **`CASE_BLANK = -1`** 是合法回傳值，呼叫端必須處理（`KDropTable.cpp:1316` 即 `continue`）。
4. **種子**：`KLottery::Seed( time(0) )` 在 `BaseServer.cpp:301` 被呼叫一次，
   **整個伺服器進程共用同一個 `minstd_rand` 流**。所有系統（掉落、強化、附魔、箱子）
   都在**同一條 PRNG 流**上抽取 ⇒ 抽取次數會互相影響。

**Boost `minstd_rand`**：就是 `std::minstd_rand`（線性同餘 `x ← 16807·x mod 2^31−1`）。
`boost::uniform_real<>(0,100)` 的實作是 `(x - min) / (max - min) * (100 - 0) + 0`。

> ⚠️ **關鍵：`min` / `max` 是 `引擎的值域`，不是 `1` 和 `2^31−1`。**
> `boost::minstd_rand` 的 `min() = 1`、`max() = 2147483646`
> ⇒ **`max − min = 2147483645`**（不是 2147483646）。
>
> 舊版的移植寫 `(this.s - 1) / 2147483646` —— **分母錯了 1**。
> 誤差量級約 `4.7×10⁻¹⁰`（相對值），單次抽取看不出來，
> 但在 `dRoulette <= dAccumulate` **恰好相等**的邊界會改變判定結果。
> **逐位元移植就必須用 2147483645。**

```ts
// 逐位元等價的移植（輪次 46 修正分母）
const M = 2147483647;   // 2^31 − 1
class MinstdRand {                       // 對應 boost::minstd_rand
  private s = 42;
  seed(n: number) {
    // boost linear_congruential_engine::seed(x): x % m == 0 ? 1 : x % m
    const r = ((n % M) + M) % M;         // 先取正餘數（原版 C++ 走 int，負數極少見）
    this.s = r === 0 ? 1 : r;
  }
  nextRaw(): number {                    // 回傳 [1, 2147483646]
    this.s = (this.s * 16807) % M;       // 乘積上界 3.6e13 < 2^53 ⇒ 安全
    return this.s;
  }
  next(): number {                       // 回傳 [0,1)
    return (this.nextRaw() - 1) / (2147483646 - 1);   // ★ 分母 2147483645
  }
}
const rng = new MinstdRand();
function decision(cases: Map<number, number>): number {   // caseID -> prob
  const r = rng.next() * 100;            // uniform_real<>(0,100)
  let acc = 0;
  for (const id of [...cases.keys()].sort((a, b) => a - b)) {
    acc += cases.get(id)!;
    if (r <= acc) return id;             // ★ <=，不是 <
  }
  return -1;                             // CASE_BLANK
}
```

**驗證 LCG 常數正確**（可獨立複驗，不需要 boost）：`seed(1)` 前 3 個 raw 值應為
**`16807`、`282475249`、`1622650073`** —— 這是 `minstd_rand` 的標準序列，
實測吻合 ✅。`seed(42)` 前 3 個應為 **`705894`、`1126542223`、`1579310009`**。

### 9.3.1 ⚠️ 有**兩條**抽取路徑共用同一個 PRNG 流

`Lottery.cpp` 裡有**兩個**獨立的 `static uni`（各自一個 `uniform_real`），
但**共用同一個 `static generator`**（`Lottery.cpp:119`）：

| 行 | 函式 | 容器 | 回傳 |
|---|---|---|---|
| `:124` | `Decision()` | `std::map`（**升序**，key 唯一） | 單一 `caseID` |
| `:371` | `DuplicateDecision()` | `std::multimap`（**升序**，key 可重複） | `KDuplicateCaseResult{itemID, param1, param2}` |

⇒ **兩者都消耗同一條 `generator` 流** ⇒ 一次 `DuplicateDecision()` 會推進
`Decision()` 的序列。重寫時若把它們拆成兩個獨立 PRNG，**掉落序列會整體偏移**。

`DuplicateDecision` 用 `multimap` 是為了「同一個 itemID 可以有多筆不同
`(iPeriod, iQuantity)` 條件的記錄」—— 它的 `<=` 累加邏輯與 `Decision` 相同。

### 9.3.2 隨機源必須區分清楚（三個不同的 PRNG 在本 repo 併存）

| 隨機源 | 位置 | 用途 | 演算法 |
|---|---|---|---|
| `boost::minstd_rand` | `Common/Lottery.cpp:119` | **掉落 / 強化 / 附魔 / 箱子**（`KLottery`） | LCG `16807·x mod 2^31−1` |
| `boost::mt19937` | `Common/KncUidType.cpp:22-23`、`ChannelServer/ChannelAccountDBThread.cpp:237/446` | **UID 產生 / 帳號相關** | Mersenne Twister |
| `CKTDXRandomNumbers`（32,000 表） | 客戶端 | 命中/爆擊 | 預先填充的表 |

⇒ **三者互不相干。** 舊文提「不要用 `CKTDXRandomNumbers` 的 32,000 表」是對的，
但**沒提 `mt19937` 這條** —— 若誤用 `mt19937` 取代 `minstd_rand`，
掉落分佈的**序列**會完全不同（雖然統計分佈看起來都均勻）。

⚠️ **不要用 `Math.random()`**，也不要換成 `CKTDXRandomNumbers` 的 32,000 表
（那是**客戶端**的命中/爆擊表，見 `09_webgpu_client.md` §8；伺服器端的樂透走 boost 這條）。
兩者是**不同的隨機源**，混用會讓掉落機率分佈改變。

### 9.4 掉落的三層結構（`DropData.lua` → 群組 → 道具）

```
怪物死亡
  └─ KDropTable::m_mapMonsterDrop[ (dungeonID, monsterID) ]   ← DropData.lua
       └─ KLottery m_kLottery : { caseID → prob, param1 }
            ├─ param1 = DCP_UNARY_ITEM (0)  → caseID 就是 itemID，直接給
            └─ param1 = DCP_ITEM_GROUP (1)  → caseID 是 groupID
                 └─ m_mapDropGroup[groupID].Decision()  ← DropTable.lua
                      └─ 真正的 itemID
```

`DropData.lua` 的寫法（`KDropTable.cpp:491` 的 `AddMonsterDropInfo_LUA`）：

```lua
DropTable:AddMonsterDropInfo
{
    DungeonID = 30000, MonsterID = 1001, Exp = 120, ED = 35, EDProperty = 1.0,
    DropItemList   = { { 10040100, 12.5 }, ... },   -- 直接給道具（param1=0）
    DropGroupList  = { { 1024, 25.0 }, ... },       -- 給群組（param1=1）
}
```

### 9.5 `SERV_DROP_EVENT_RENEWAL`（**TWHK 服務版啟用**）

`ServerDefine.h:4126` 無條件 `#define SERV_DROP_EVENT_RENEWAL`，因此實際走的是
`KDropTable.cpp:1300` 的**新版**分支：

```cpp
double fDropRateCopy = fDropRate;                 // 例：250% → 抽 3 次
while ( 0.0f < fDropRateCopy ) {
    if ( fDropRateCopy < 1.0f ) { kDropInfoCopy.AddMultiProbRate( fDropRateCopy ); fDropRateCopy = 0; }
    else                          fDropRateCopy -= 1.0f;
    const int nCaseID = kDropInfoCopy.Decision();  // 每輪各自抽
    ...
}
```

`AddMultiProbRate(rate)`（`Lottery.cpp:281`）把所有機率**同比例放大**，
若放大後總和 > 100 則自動夾回 100（等於「必定命中」）。
⇒ **掉落加成 250% 的真實效果 = 抽 2 次 + 第三次以 50% 的機率表抽一次**，
而不是「一次抽取、機率 ×2.5」。移植時務必保留這個迴圈。

**`_JIF` 的語意**（`KNCSDK/Include/dbg/dbg.hpp:46-50`）是「**若條件為假就執行 action**」，
即 `_JIF( c, action )` == `if ( !(c) ) { log; action; }`（JIF = *jump if false*）：

```cpp
#define _JIF( x, action )  do { if( !(x) ) { dbg::cerr << ...; action; } } while(0)
#define JIF(x)             _JIF( x, return (void)0 )
```

所以 `AddMultiProbRate` 開頭的 `_JIF( dRate > 0.0f, return false )` 只是
「`dRate` 必須 > 0，否則記錯誤並回 `false`」的**防禦性檢查**，不是反向判斷。
移植時寫成 `if (!(dRate > 0)) return false;` 即可 —— 但**不要寫成 `if (dRate > 0) return false`**
（這是 `_JIF` 最常見的誤讀，整份 `KncWX2Server` 有 1,603 處使用）。

### 9.6 其他掉落表

| 表 | 語意 |
|---|---|
| `StaticDropTable.lua` | `DungeonID` 固定的掉落（`Enable=True`），`DropItemList` 同樣是 `{item, prob}` 配對 |
| `PvPDropTable.lua` | PvP 勝敗額外道具；`PVP_FAILRATE = { PF_WINTEAM=0, ... }` 是「失敗方不給」的開關 |
| `HenirSpecialNpcDrop.lua` | 赫尼爾時空特定 NPC → 固定道具 |
| `NpcExpTable.lua` | 怪物等級 → 經驗值（`GetNpcExp(int cNpcLv)`，`KDropTable.cpp:440`） |

### 9.7 移植注意事項（`KLottery` 是共用元件）

`KLottery` 被 **20+ 個系統**使用（`XSLEnchantItemManager`、`XSLCashItemManager`、
`XSLAttribEnchantItem`、`XSLDefenceDungeonManager`、`KHenirResultTable`、
`KBattleFieldManager`、`KAttribNpcTable` …，見 `grep "KLottery " KncWX2Server/**/*.h`）。

⇒ 在 TS 中應實作為**單一 `Lottery` 類別 + 單一全域 RNG 實例**，
並提供 `AddCase / AddCaseIntegerCast / AddMultiProbRate / Decision / GetParam1 / GetParam2`，
讓所有子系統共用，才能保持「抽取次數互相影響」的原始行為。

⚠️ 若改成「每個系統各自一個 RNG」，機率分佈不變但**回放與稽核會失效**，
且與舊伺服器**無法逐次對照**。

---

## 10. ScriptData 逐一核對（`openpyxl` / `xlrd` 實測）

### 10.1 檔案清單與真實維度

**`.xlsm`（6 個，含 VBA 匯出器，見 §1.1）**

| 檔案 | 大小 | sheets | 主要 sheet 的真實維度 |
|---|---|---|---|
| `ComboTree.xlsm` | 0.7 MB | **47** | `Menu` 1×1 + 45 個角色/轉職 sheet，**每個 200×30**（`Eve_NS` 202×30、`Eve_EP` 204×30）+ `Sheet1` 1×1 |
| `DropTable3.xlsm` | 4.1 MB | **11** | `DropGroup` **27,704×14**、`ItemDataSeet` **52,543×17**、`NpcDropTable` 1,860×80、`HenirNpcDropTable` 755×80、`ExtraStageNpcDropTable` 711×78、`BattleFieldNpcDropTable` 164×80、`StaticDropTable` 133×49、`BattleFieldStaticDropTable` 123×49 |
| `HenirResult.xlsm` | 0.4 MB | **6** | `ItemID` **14,961×2**、`HenirItemGroup` 72×8、`HenirItemResult` **13×5**、`Config` 11×3 |
| `ItemTemplet.xlsm` | 15.1 MB | **19** | `Item` **14,928×118**、`RandomItemGroup` 8,331×11、`ExchangeTable` 7,879×11、`ManufactureResultGroup` 4,712×4、`ManufactureTable` 2,182×16384、`SocketItem` 1,758×16383、`SpecialAbility` 1,569×16、`SetItem` 578×16、`SocketGroup` 968×6、`Ver.` 1,802×16、`Lua생성` 277×10（**全空**） |
| `NewSkillTreeTable.xlsm` | 0.4 MB | **18** | `SkillTable` **1,412×31**、`SkillEnum` 315×13、**15 個**角色 sheet **各 43×20**、`Menu` 1×1 |
| `StringTableGeneral.xlsm` | 0.2 MB | **3** | `StringTable` **2,614×16384**、`Tool` 1×1、`Sheet3` 1×1 |

**`.xls`（10 個，無 VBA）**

| 檔案 | 大小 | sheets | 主要 sheet |
|---|---|---|---|
| `ArcadeResult.xls` | 2.4 MB | 10 | `ArcadeExpResult` / `ArcadeEDResult` / `ArcadeItemResult` **各 561×43**、`ArcadeItemGroup` 3,326×4、`아이템 리스트` 13,915×3 |
| `AttribNpcTable.xls` | 1.2 MB | 10 | `AttribNpcTable` **35×37**、`NoDropNpc` 715×2、`NPCID` 1,378×2、`AttribDropGroup` 358×4、`AttribDropTable` 81×4、`참고` 458×2 |
| `CashItemInfo.xls` | 0.2 MB | 3 | `상품정보` **17×37**、`CashItemResolveTable` 468×5 |
| `DropTable2.xls` | 7.1 MB | 5 | `DropGroup` **5,306 列×5**（⚠️ 列數≠組數）、`DropTable` 959×80、`ItemDataSeet` 13,895×11、`StaticDropTable` 105×19 |
| `ExpTable.xls` | 0.1 MB | 3 | `Sheet1` **81×3**（L1..L80） |
| `ItemTemplet.xls` | 8.5 MB | 15 | `Item` **3,984×103**、`RandomItemGroup` 1,854×5、`ManufactureTable` 1,653×10、`SpecialAbility` 1,564×16、`SocketItem` 443×55、`Ver.` 57×11 |
| `NPCStat.xls` | 2.9 MB | 6 | `NPCStat` **1,395×25**、`NPC Enum` 1,393×3、`NPC능력치 설정 공식 개편안` 1,421×38、`평균 스탯 시트` 84×17 |
| `PVPResultTable.xls` | 0.3 MB | 5 | 4 個角色 sheet **各 81×19**、`LEVEL_DIFFERENCE` 6×2 |
| `QuestTable.xls` | 4.3 MB | 4 | `Quest` **546×80**、`SubQuest` 730×22、`링크 데이터 테이블` 14,743×8 |
| `StatTable.xls` | 0.4 MB | **26** | `Lua생성`（空）+ **25 個角色/轉職 sheet，每個 81×6** |
| `TitleTable.xls` | 1.2 MB | 7 | `TitleTable` **90×29**、`TitleMission` 90×18、`SubTitleMission` 106×26、`아이템 옵션` 1,659×3、`몬스터,던전ID` 449×8、`Config` 53×7 |
| `StringFilter.xls` | 0.1 MB | 3 | `NickName` **267×2**、`Word` **1,391×2** |

**`.xlsx`（2 個，無 VBA，但比 `.xlsm` 新）**

| 檔案 | 大小 | sheets | 主要 sheet |
|---|---|---|---|
| `ItemTemplet.xlsx` | 13.9 MB | **18** | `Item` **13,930×118**、`RandomItemGroup` 7,818、`ExchangeTable` 7,879、`ManufactureResultGroup` 4,640、`SetItem` 363 |
| `NPC_Group.xlsx` | 0.7 MB | 6 | `INFO` 458×14、`Ruben` 654×30、`Elder` 741×36、`Besma` 917×40、`Aleta` 587×28、`경험치 개편 기획` 208×41 |
| `QuestTable2.xlsx` | 1.0 MB | 5 | `Quest` **694×105**、`SubQuest` **815×22**、`링크 데이터 테이블` 15,141×13、`Sheet2` 814×4 |

**`.mdb` / `.accdb`（8 個）**：`ExpTable.mdb`、`ItemTemplet.mdb`（8.0 MB）、`ItemTemplet.accdb`（1.9 MB）、
`NpcStat.mdb`、`PVPResultTable.mdb`、`StatTable.mdb`、`StringFilter.mdb`、`UnitTemplet.mdb`。

> ⚠️ 輪次 30 更正：表頭原寫「6 個」，但同句已列出 **8 個檔名**，且實測（`find ScriptData` 篩 `*.mdb` 與 `*.accdb`）= **8**。表頭與清單自相矛盾。
全部是 `Standard Jet DB`（`ItemTemplet.accdb` 例外，是 ACE）。

### 10.2 版本判定（哪一份才是權威）

同一份資料最多有 **5 種格式**並存。用列數比對可以定出「新 → 舊」的順序：

| 資料 | 候選 | 列數 | 判定 |
|---|---|---|---|
| **道具** | `ItemTemplet.xlsm` | `Item` 14,928 / 118 欄 | ✅ **最新**（比 `.xlsx` 多 998 列） |
| | `ItemTemplet.xlsx` | `Item` 13,930 / 118 欄 | 次新（無 VBA，不能匯出） |
| | `ItemTemplet.xls` | `Item` 3,984 / 103 欄 | 舊（少 15 欄） |
| **任務** | `QuestTable2.xlsx` | `Quest` 694 / `SubQuest` 815 | ✅ **最新** |
| | `QuestTable.xls` | `Quest` 546 / `SubQuest` 730 | 舊（少 148 列 / 85 列） |
| **掉落** | `DropTable3.xlsm` | `DropGroup` **27,703 列**（相異 **450** 組 ⚠️） | ✅ **最新**（列數是 `DropTable2` 的 5.2 倍） |
| | `DropTable2.xls` | `DropGroup` **5,306 列**（相異組數未量） | 舊 |
| **技能樹** | `NewSkillTreeTable.xlsm` | `SkillTable` 1,412 | 唯一有 SkillTable 的檔 |
| **NPC 能力** | `NPCStat.xls` | `NPCStat` 1,395 | ✅（`NpcStat.mdb` 為舊） |

⇒ **判定規則：同資料多格式時，一律取「列數最多 + 有 VBA」的那一份。**
`ItemTemplet` 三份的欄位數差異（118 / 118 / 103）證明 `Item` sheet **是追加欄位演化**，
不是重新設計 ⇒ **舊格式可以直接丟棄，不需要 merge。**

### 10.3 「`Lua생성`」與「`Gen Script`」sheet 的真相

幾乎每個工作表都有名為 `Lua생성`（韓文「Lua 產生」）或 `Gen Script` 的 sheet。
**實測全部是空的或只剩按鈕殘骸**：

| 檔案 | sheet | 實測 |
|---|---|---|
| `ItemTemplet.xlsm` | `Lua생성` | `dimensions = I1:J277`，**277 列全部 `None`**（純格式，無資料） |
| `HenirResult.xlsm` | `Gen Script` | 1×1，無內容 |
| `ArcadeResult.xls` | `Gen Script` | 0×0 |
| `AttribNpcTable.xls` | `Gen Script` | 0×0 |
| `StatTable.xls` | `Lua생성` | 0×0 |
| `ExpTable.xls` | `Lua생성` | 0×0 |
| `TitleTable.xls` | `Gen Script` | 0×0 |

⇒ **這些 sheet 是「巨集按鈕的擺放位置」，不含資料。**
真正的匯出邏輯在 `vbaProject.bin` 的模組裡（§1.1），不是在這些 sheet 的公式裡。

### 10.4 `Item` sheet 的欄位契約（118 欄是怎麼用的）

`ItemTemplet.xlsm` 的 `Item.bas` 用 **`Range("<代號>1").Offset(i,0)`** 取值，
也就是「**第一列的欄位名就是欄位代號**」——和 ODBC 的 `m_usColumNum` 一樣是**位置契約**。

> 🚨 **本節數字全部重算（輪次 47，`oletools` 解出 `vbaProject.bin` 的 `Item.bas`）**
>
> 舊文寫「從 `A1` 到 **`DH1`**（= 第 112 欄）」且把
> `E1`/`F1`/`O1`/`P1`/`Q1`/`AJ1`/`AK1`/`AL1`/`AM1`/`BU1`/`BY1`/`DH1` 列為**跳號**。
> **這 12 個全部都是「有出現」的欄位，不是跳號** —— 舊文把清單寫反了。
> 實測 `grep 'Range("E1")'` = **4 次命中**、`Range("DH1")` = **2 次命中**。

**實測結果**（三種取欄方式合計）：

| 取欄方式 | 數量 | 來源 |
|---|---|---|
| 靜態 `Range("XX1")` 字面值 | **86** | `Item.bas` 全文 |
| 動態拼接 `"C" & str(j)` | **9** | `str(1..9)` = `E1`…`M1` ⇒ **`CE1`…`CM1`** |
| 動態拼接 `"C" & str2(j)` | **9** | `str2(1..9)` = `O1`…`W1` ⇒ **`CO1`…`CW1`** |
| **合計不同欄位** | **104** | |

* **最大欄位是 `DK1`（第 115 欄）**，不是 `DH1`（第 112 欄）。
  第 113–115 欄的實測出現次數：`DI` **2** 次、`DJ` **0** 次、`DK` **1** 次
  ⇒ **`DJ` 是真的跳號**，`DI` 與 `DK` 有使用（所以最大欄位是 `DK` 而非 `DI`）。
* **真正跳號只有 11 個**：`U`、`AA`、`AU`、`BD`、`BI`、`BL`、`BO`、`BS`、`BV`、`CN`、`DJ`。

> ⚠️ **`CN` 值得注意**：它夾在 `CM1`（`SA_0_9`）與 `CO1`（`SO_0_1`）之間，
> **兩側的動態拼接都用到，只有 `CN` 這欄被跳過**。
> ⇒ 第一列的 `CN1` 是**空白欄位名**，重寫時不要假設「欄位名連續」。

> 📐 **為什麼舊文會數錯**：`Item.bas` 用 `"C" & str(j)` 這種**執行期字串拼接**，
> **純文字 `grep 'Range("'` 看不到 `CE1`…`CM1`、`CO1`…`CW1` 這 18 欄**。
> 必須讀懂 `str` / `str2` 陣列才知道完整欄位集合。
> **這是「純文字計數」與「實際行為」分歧的典型案例** ——
> 也提醒：`Item.bas` **不在 repo 的檔案系統裡**，它藏在
> `xl/vbaProject.bin`（OLE 複合檔）內，必須用 `oletools`/`olefile` 才解得出來。

產出的 Lua 片段範例（`SaveDrop`）：

```lua
g_pItemManager:AddItemTemplet
{
    m_ItemID = 12345,
    m_Name = "…",
    m_Description = "…",
    m_ModelName = "…",
    m_TextureChangeXETName = "…",
    m_AniXETName = "…",
    m_ModelName1 = "…",       -- dmlee 2008.12.12 이브 무기 두번째 메시
    m_FrameOffsetLenaZ = 0,
    m_FrameOffsetAishaX = 0,
    m_EqipPosition = EQIP_POSITION["EP_DEFENCE_BODY"],  -- EP_QUICK_SLOT 時整行不輸出（第 3 點）
    m_Stat = { m_fBaseHP = 0, … },
    m_SpecialAbilityList = { … },
    SOCKET_OPTION = { … },
    ATTACHED_MESH = { … },
    ATTACHED_PARTICLE = { … },
}
```

三個必須注意的點：

1. **`If … <> 0 Then` / `If … <> "" Then` 的省略語意**
   VBA **只在值非空/非零時才寫那一行**。⇒ **Lua 端「欄位不存在」等於「預設值」**，
   而預設值是由 C++ 端 `CX2Item` 的建構子決定的，不是 `0`。
   ⚠️ **重寫時如果一律輸出所有欄位（哪怕是 0），行為會改變**（覆蓋掉 C++ 預設值）。

   **實測 `Item.bas` 的省略檢查分佈**：

   | 條件 | 次數 |
   |---|---|
   | `<> 0 Then` | **33** |
   | `<> "" Then` | **22** |
   | `<> "NULL" Then` | **6** |
   | `<> False Then` | **5** |
   | `<> -1 Then` | **1** |
   | `<> "<列舉字面值>" Then`（見第 3 點） | **6** |

2. **`` 與 `""` 的差異**：`Range(...).Value` 對空格回傳 `Empty`，
   VBA 比較 `<> 0` 為真、`<> ""` 為假 ⇒ 數值欄位空 = `0`，字串欄位空 = 不寫。

3. 🚨 **有 6 個硬寫死的「排除預設值」條件，不只 `m_EqipPosition` 一個**

   舊文只列了 `EQIP_POSITION["EP_QUICK_SLOT"]`。**實測共有 6 組**
   （`grep '<> "<列舉>\["'`）—— 每組都是「**值等於預設值時整行不寫**」：

   | 欄位代號 | Lua 欄位名 | 被排除的值（= 預設值） |
   |---|---|---|
   | `AC1` | `m_UseType` | `USE_TYPE["UT_NONE"]` |
   | `BK1` | `m_UseCondition` | `USE_CONDITION["UC_ANYONE"]` |
   | `BN1` | `m_UnitType` | `UNIT_TYPE["UT_NONE"]` |
   | `BQ1` | `m_UnitClass` | `UNIT_CLASS["UC_NONE"]` |
   | `BF1` | `m_PriceType` | `SHOP_PRICE_TYPE["SPT_GP"]` |
   | `BU1` | `m_EqipPosition` | `EQIP_POSITION["EP_QUICK_SLOT"]` |

   ⇒ **每一組的「預設值」都不是 `0` 也不是空字串，而是一個特定的列舉字面值。**
   這才是本節最容易被漏掉的語意：**光看 `<> 0` / `<> ""` 會以為預設值只有兩種，
   實際上這 6 個欄位的預設值是「特定的非零列舉」。**
   重寫時這 6 個欄位必須各自記住自己的預設值，不能用統一的 `undefined` 處理。

⇒ **重寫的資料管線必須「保留省略語意」**，不能「全部展開為 0」。
建議：`struct()` 用 `optional` 欄位 + C++ 端預設值表，而不是用 `0` 填滿。

### 10.5 交叉驗證：Excel ↔ 執行期 Lua ↔ 伺服器

| 驗證 | 結果 |
|---|---|
| `ItemTemplet.xlsm` 的 17 個 `g_p*` API | 逐一驗證：`g_pCX2EnchantItem` / `g_pCX2SetItemManager` / `g_pCX2SocketItem` / `g_pItemManager` / `g_pManufactureItemManager` / `g_pSkillTree` = **client + server 都有**；`g_pCX2NpcExtraAbility` = **只有 client**；`g_pRandomItemManager` = **只有 server**（§1.1 表） |
| `g_pRandomItemManager` | ⚠️ **客戶端 0 命中、伺服器 1 命中**：`KncWX2Server/Common/X2Data/XSLRandomItemManager.cpp:66`。⇒ **這個 Excel 匯出的是伺服器專用 Lua** |

**伺服器側 `g_p*` 註冊（`KncWX2Server/Common/X2Data/*.cpp`，共 17 個）**：

`g_pBattleFieldManager`、`g_pCX2EnchantItem`、`g_pCX2SetItemManager`、`g_pCX2SocketItem`、
`g_pDungeonManager`、`g_pEDInventoryExpand`、`g_pGuildManager`、`g_pItemManager`、
`g_pManufactureItemManager`、`g_pPartyManager`、`g_pPetManager`、`g_pQuestManager`、
`g_pRandomItemManager`、`g_pResolveItemManager`、`g_pRidingPetManager`、`g_pSkillTree`、
`g_pSynthesisManager`

**客戶端側 `g_p*` 註冊（`X2Lib/*.cpp`）共 52 個。兩邊交集 12 個**：
⇒ **同一個 Excel 匯出的 Lua 片段可以同時被客戶端與伺服器吃**，
但 `g_pRandomItemManager` / `g_pEDInventoryExpand` / `g_pPartyManager` /
`g_pResolveItemManager` / `g_pSynthesisManager` **只有伺服器有**。
⇒ **重寫時把「Lua API 名」當成資料契約是可行的，但必須逐 API 標明「client / server / both」。**
| `StringTableGeneral.xlsm` 的 `STR_ID_*` | `STR_ID_EMPTY = -1` 硬寫在第一行，與 `StringID_def*.h` 一致 |
| `ScriptData` 檔數 | **30** = 12 `.xls` + 3 `.xlsx` + 6 `.xlsm` + 7 `.mdb` + 1 `.accdb` + 1 `.txt` |

**多格式並存的意義**（以列數實測修正）：

| 資料 | 最舊 | → | 最新 |
|---|---|---|---|
| 道具 | `ItemTemplet.mdb` | `ItemTemplet.xls`（3,984 列） | **`ItemTemplet.xlsm`（14,928 列）** |
| 任務 | `QuestTable.xls`（546） | | **`QuestTable2.xlsx`（694）** |
| 掉落 | `DropTable2.xls`（5,306 列） | | **`DropTable3.xlsm`（27,703 列／450 組）** |

⇒ **「`.xlsx` 比 `.xlsm` 新」這個假設是錯的**（本卷先前的寫法）。
實測 `ItemTemplet.xlsx` 只有 13,930 列，**比 `.xlsm` 少 998 列**。
正確規則是「**列數最多 + 有 VBA**」那一份才是權威（§10.2）。
重寫時必須**明確指定採用哪一個檔案 + 記錄 SHA-256**。

---

## 11. 匯入管線（新架構）

```ts
// tools/scriptdata-import
interface ImportJob {
  source: string;          // 'ScriptData/ItemTemplet.xlsm'
  sheet: string;           // 'Item'
  out: string;             // 'packages/data/src/item.ts'
  schema: ZodSchema;       // 欄位型別與驗證
  key: string;             // 'ID'
}
```

流程：

```
xls/xlsx ──(xlsx 套件 / Bun)──► rows ──(schema 驗證)──► typed records
                                                          │
                          ┌───────────────────────────────┤
                          ▼                               ▼
                 packages/data/src/*.ts          prisma/seed.ts
                 （靜態型別 + 常數）             （寫入資料庫）
```

**驗證點**：
1. 每一列的 `ID` 唯一。
2. 列舉字面值（`ITEM_TYPE["IT_WEAPON"]`）必須存在於 `ItemConfig` sheet。
3. 交叉引用（`SetItem.Option1` → `SpecialAbility.ID`）必須可解析。
4. 與執行期 Lua 對照：**同一 ID 的關鍵欄位必須一致**（不一致則以 Lua 為準並記錄差異）。

> 🚨 **驗證點 1 與 3 在現有資料上都會失敗（輪次 47 實測）**
>
> **驗證點 1（`ID` 唯一）—— `SpecialAbility` 不成立**
>
> `SpecialAbility` **不是「一個 ID 一列」**，而是**兩層結構**：
>
> | 層 | 內容 |
> |---|---|
> | 前 39 個 ID | `1`…`20`、`100`/`110`/`120`/`130`–`137`、`200`–`205`、`500`、`1000` —— **各 1 列** |
> | `500` | **90 列**（其中只有 1 列有 ≥4 個非空值，其餘是佔位／延伸） |
> | `1000` | **90 列**（同上） |
>
> 另外 **1,563 資料列中有 1,331 列是完全空白**（Excel 稀疏矩陣殘留）。
> ⇒ **有效資料只有 53 列 / 39 個相異 ID。**
>
> **驗證點 3（`Option` → `SpecialAbility.ID` 可解析）—— 有 28 個孤兒**
>
> `SetItem.Option1..9` 共 **148 筆非空引用**，其中 **28 個相異 ID 解析不到**：
>
> ```
> 30005, 30015, 30020, 30030, 30040, 30045, 30050, 30055, 30060, 30065,
> 30070, 30075, 30080, 30085, 30090, 30095, 30100, 30105, 30110, 30115,
> 30120, 30125, 30130, 30135, 30140, 30145, 30150, 30155
> ```
>
> * 全部落在 **`30005`–`30155`、間隔正好 5** ⇒ 是**另一套編號空間**（很可能是
>   舊版 `SpecialAbility` 的 ID，或從未被填入的預留區）。
> * **權威版 `ItemTemplet.xlsm` 也沒有這些 ID**（有效 ID 56 個，範圍 `1`…`1050`）。
>   ⇒ **這不是「`.xls` 太舊」的問題，是兩個版本都缺。**
>
> ⇒ **驗證管線必須設計成「孤兒引用 → 警告而非錯誤」**，
> 否則現有資料**根本無法通過匯入**。這是本節最重要的實作約束。

---

## 12. 伺服器 `config/` 的 Lua 設定

`KncWX2Server/{GameServer,CenterServer,LoginServer,ChannelServer,GlobalServer}/config/<REGION>/` 下有：

```
config_gs.ini                  # INI：版本字串、韓文訊息字串
config_gs_TW_SERVICE.lua       # 服務版設定
config_gs_TW_OPEN_TEST.lua     # 公開測試
config_gs_TW_INTERNAL.lua      # 內部測試
config_gs_HK_SERVICE.lua       # 香港服務版
config_gs_INT_SERVICE.lua      # 整合服務版
*.dsn                          # ODBC 連線字串
```

> 🚨 **三個導航陷阱（輪次 48 實測）**
>
> **1. `<REGION>` 是 6 個，不是 3 個；而且 `HK` 不是目錄**
>
> 五個 server 的 `config/` 下實測各有 **6 個**子目錄：
> **`CN`、`EU`、`INT`、`JP`、`TW`、`US`**。
> `find KncWX2Server -type d -name HK` = **0**。
>
> ⇒ **`HK` 只是 `TW/` 目錄內的「檔名後綴」**（`config_gs_HK_SERVICE.lua`），
> 不是國別目錄。舊文把它排在 `config_gs_TW_*.lua` 旁邊，容易誤讀成「同層的另一個地區」。
> 此外每個 server 的前綴也不同：`config_gs_*`（Game）、`config_cn_*`（Center）、
> `config_lg_*`（Login）、`config_ch_*`（Channel）、`config_gb_*`（Global）。
>
> **2. INI 檔名各 server 不同，只有 GameServer 叫 `config_gs.ini`**
>
> | Server | INI 檔名 | `Internal Version` |
> |---|---|---|
> | `GameServer` | **`config_gs.ini`** | **`V4.0313.3`**（真實） |
> | `CenterServer` | `config_cn.ini` | `가나다` ⚠️ |
> | `LoginServer` | `config_lg.ini` | `가나다` ⚠️ |
> | `ChannelServer` | `config_ch.ini` | `가나다` ⚠️ |
> | `GlobalServer` | `config_gb.ini` | `가나다` ⚠️ |
>
> ⚠️ **`가나다` 是韓文的「abc」佔位值**（g/n/d 三鍵），**不是版本號**。
> ⇒ **只有 GameServer 的版本號是真的**；其他 4 個 server 的版本欄位
> 從未填過。若重寫時拿 `config_cn.ini` 當版本來源，會拿到垃圾值。
> 五個 server 的 `str_` 都是 **9 條**，且內容相同。
>
> **3. `.dsn` 數量依 server 而異（不是「每個 server 都一樣」）**
>
> | Server | `.dsn` 數 | 檔案 |
> |---|---|---|
> | `GameServer` | **6** | `Account_INTERNAL`、`Billing_INTERNAL`、`Log_SOLES_INTERNAL`、`NXWeb`、`SMS`、`game01_SOLES_INTERNAL` |
> | `LoginServer` | **5** | `Account_INTERNAL`、**`Game01_SOLES_INTERNAL`（大寫 G）**、`Log_SOLES_INTERNAL`、`NXWeb`、`SMS` |
> | `CenterServer` | **4** | `Account_INTERNAL`、`Log_SOLES_INTERNAL`、`SMS`、`game01_SOLES_INTERNAL` |
> | `ChannelServer` | **4** | `Account_INTERNAL`、`Log_SOLES_INTERNAL`、**`ManagerDB`**、`SMS` |
> | `GlobalServer` | **3** | `Account_INTERNAL`、`Log_SOLES_INTERNAL`、`SMS` |
>
> ⚠️ **大小寫不一致**：全 repo 有 `Game01_SOLES_INTERNAL.dsn`（**1 份**，LoginServer）
> 與 `game01_SOLES_INTERNAL.dsn`（**2 份**，GameServer/CenterServer）。
> 三者內容**逐字相同**（同 `DATABASE=Game01`、同 `UID`、同 `PWD`、同 `SERVER`）
> ⇒ 是**純命名不一致**，不是三個不同的資料庫。
> 底線：**在 Linux 上搬移時大小寫敏感**，這會變成三個不同檔或找不到檔。

### 12.1 `config_gs.ini`

```ini
[Version]
Internal Version = V4.0313.3
OpenTest Version = V4.0313.3
Service Version  = V4.0313.3

[String]
str_00 = ...   # 韓文營運訊息（UTF-8 讀取會亂碼，實為 EUC-KR）
str_01 = ...
```

> ✅ **版本字串與編碼都經實測驗證（輪次 48）**
>
> * `[Version]` 三個值都是 **`V4.0313.3`** —— 逐字吻合。
> * 檔案 **582 B**、無 BOM（前 4 bytes 是 `5b 56 65 72` = `[Ver`）。
> * **編碼確認是 EUC-KR 系**：`utf-8` 解碼在**位置 117 失敗**；
>   `cp949` 與 `euc-kr` 都成功 ⇒ 舊文「實為 EUC-KR」**正確**。
> * `str_NN` 共 **9 條**（`str_00`…`str_08`），不是只有 2 條。
> * 實際內容是 HackShield / GameGuard 認證失敗、重複登入、PC 房獎勵等**踢人理由**。
>
> ⚠️ **但這組版本號只存在於 `GameServer`**：其餘 4 個 server 的 INI
> 版本欄位是 `가나다` 佔位值（見上方陷阱 2）。

> 這些 `str_NN` 是**伺服器端的韓文營運訊息**（踢人理由、系統公告），
> 與客戶端的 `.ess` 字串表是兩套獨立系統。

### 12.2 `config_gs_<TAG>.lua` 結構

```lua
-- lua header. UTF-8 인코딩 인식을 위해 이 줄은 지우지 마세요.

Server:SetUseVersion( VE_SERVICE )
Server:SetMailingList( "honnak@kog.co.kr" )
Server:SetShutDownWait( 60 * 1000 )
Server:SetHackShieldHSBFilePath( "C:\\ELS_Server\\GameServer\\HackShield\\X2.hsb" )

TRServer:TRWorkerThreadCount( 6 )

NetLayer:SetCheckSequenceNum( true )
NetLayer:SetPacketAuthFailLimit( 100 )

SimLayer:SetUseKogOTP ( true )
SimLayer:SetPublisherBillingConnectType( PBCT_UNUSUAL )   -- ← 見下方更正
SimLayer:SetCheckCouponByPublisher( true )               -- ← 見下方更正
```

> 🚨 **更正（輪次 48）：`PBCT_*` 與 `SetCheckCouponByPublisher` 的值
> **每個 config 檔都不同**，舊文把兩個檔的值混成了一個
>
> 舊文寫 `SetPublisherBillingConnectType( PBCT_DB )` + `SetCheckCouponByPublisher( false )`。
> 實測 **5 個 config 檔各自不同**：
>
> | 檔案 | `SetUseVersion` | `SetPublisherBillingConnectType` | `SetCheckCouponByPublisher` | `SetVersionFlag` |
> |---|---|---|---|---|
> | `config_gs_TW_SERVICE.lua` | `VE_SERVICE` | **`PBCT_UNUSUAL`** | **`true`** | `VF_SERVICE` |
> | `config_gs_TW_OPEN_TEST.lua` | `VE_OPEN_TEST` | `PBCT_UNUSUAL` | `false` | `VF_OPEN_TEST` |
> | `config_gs_TW_INTERNAL.lua` | `VE_INTERNAL` | `PBCT_NORMAL` | `false` | `VF_INTERNAL` |
> | `config_gs_HK_SERVICE.lua` | `VE_SERVICE` | **`PBCT_DB`** | **`false`** | `VF_SERVICE` |
> | `config_gs_INT_SERVICE.lua` | `VE_SERVICE` | `PBCT_NORMAL` | `false` | `VF_SERVICE` |
>
> ⇒ 舊文的 `PBCT_DB` / `false` 是 **`HK_SERVICE`** 那組的值，
> 但同一個範例區塊的 `SetMailingList` / `TRWorkerThreadCount(6)` /
> `SetPacketAuthFailLimit(100)` 是從 **`TW_SERVICE`** 抄的 ⇒ **兩個檔混用**。
>
> **`TW_SERVICE`（目標組態）真正的值是 `PBCT_UNUSUAL` + `true`。**
> 這兩個值直接影響計費與優惠券驗證路徑，**不能猜**。
>
> 📐 **`PBCT_*` 的四個值**（同檔註解，實測）：
> `PBCT_NONE = 0`、`PBCT_NORMAL = 1`（TCP/SOAP）、`PBCT_DB = 2`（走 DB Manager）、
> `PBCT_UNUSUAL = 3`（混合／特例）。
> `VF_*`：`VF_INTERNAL`（內部）、`VF_OPEN_TEST`（公開測試）、`VF_SERVICE`（服務）。

⇒ 伺服器啟動流程（**實測 `BaseServer.cpp:389-405`，逐字**）：

```
SiKDBLayer()->Init()
KSimLayer::GetKObj()->Init()
KSimLayer::GetKObj()->Begin()                 ← 舊文漏了這一步
Authenticate( 10000 )                         ← _JIF 巨集，失敗即 return false
KNetLayer::GetKObj()->Init()
SetTagVersion()                               ← 「실행 파일 생성 시각 얻기」
```

> ⚠️ **更正（輪次 48）**：舊文寫「`DBLayer.Init` → `KSimLayer` → `Authenticate(10000)`
> → `NetLayer::Init` → `SetTagVersion()`」—— 骨架正確，但**漏了 `Begin()`**。
>
> `KSimLayer` 是 **`Init()` 與 `Begin()` 兩段式**：
> `Init()` 建構、`Begin()` 才真正啟動（中間還夾了
> `TickDumpReset()`，僅在 `SERV_SIMLAYER_TICK_PERFORMANCE_DB_LOG` 時）。
> ⇒ 重寫時若只移植 `Init()` 而漏 `Begin()`，模擬層不會開始跑。
>
> `Authenticate( 10000 )` 的 `10000` 是**等價於 10 秒的單位值**（毫秒），
> 且用 `_JIF(...)` 包住 ⇒ **認證失敗直接 `return false`，不會繼續啟動**。

`TRWorkerThreadCount(6)` 是 IOCP 工作執行緒數（舊架構）；新架構無此概念。

### 12.3 ODBC 連線（`game01_SOLES_INTERNAL.dsn`）

```ini
[ODBC]
DRIVER=SQL Server
UID=elsword
Network=DBMSSOCN
DATABASE=Game01
WSID=ELSSERVER
APP=Microsoft Data Access Components
SERVER=192.168.199.137,7752
PWD=x2akstp!@#$
```

⇒ 直連 SQL Server，`DBMSSOCN`（TCP/IP）+ 非預設埠 7752。
**新架構改為連線池 + 環境變數注入**，且**不儲存明文密碼**（改用 secrets manager）。

---

## 13. 資料驅動的具體證據（3 個例子）

### 13.1 基礎五圍完全由資料決定

`StatTable.lua` 的 `SetUnitStat( classID, level, {AtkPhysic, ...} )`：
Elsword 職業（classID = 1）Lv.32 的五圍是 `{673, 554, 149, 124, HP 63562.5}`。
C++ 中**沒有任何公式**產生這些值；它是企劃填的（或用 Excel 公式算好再匯出）。

> ✅ **逐字驗證（輪次 48）**：`StatTable.lua:100` 的原文一字不差：
>
> ```lua
> StatTable:SetUnitStat( 1, 32, { AtkPhysic = 673, AtkMagic = 554, DefPhysic = 149, DefMagic = 124, HP = 63562.5 } )
> ```
>
> 欄位名是 **`AtkPhysic` / `AtkMagic` / `DefPhysic` / `DefMagic` / `HP`**（`Physic` 不是 `Physical`）。
> 檔案 **491,096 B**、UTF-8 有 BOM。
>
> **`ReserveMemory` 的真實語意（`KStatTable.cpp:105-121` 逐字）**：每個職業先宣告
>
> ```lua
> StatTable:ReserveMemory( 1, 80 )   -- 엘소드 노전직 (소드맨)
> ```
>
> 簽章是 **`ReserveMemory( int nUnitClass, u_char ucMaxLevel )`**，實作是：
>
> ```cpp
> mit->second.resize( ucMaxLevel + 1 );   // 0번 인덱스를 쓰지 않으므로, 한칸 더 많이 잡아줘야 한다.
> ```
>
> ⇒ **第二個參數是「該職業的最高等級」，不是單純的容量提示。**
> 它決定 `std::vector<KUnitStatInfo>` 的**大小**（`ucMaxLevel + 1`，0 號索引刻意不用）。
>
> ⚠️ **重寫時的關鍵約束**：
> * **`ucMaxLevel` 是 `u_char`** ⇒ 上限 **255**。若某職業的等級上限超過 255 會靜默截斷。
> * 只有**第一次** `ReserveMemory` 會 `resize`；之後同職業的呼叫**不會重新調整大小**
>   （`if (mit == m_mapStat.end())` 才進去做）。⇒ **呼叫順序會影響最終容量**。
> * 若 `SetUnitStat` 寫入超過 `ucMaxLevel` 的等級，會**超出 vector 範圍**。
>   ⇒ 這也是為什麼 8 個基礎職業都填 `80`（當時等級上限就是 80）。

### 13.2 技能傷害倍率是「每級一個值」

`SkillTemplet::m_vecPowerRate` 是 `vector<float>`，每個等級一個倍率。
`CX2DamageManager::SetDamageDataFromLUA(..., fPowerRate)` 把技能 Lua 的基礎傷害乘上這個倍率。
⇒ 平衡性調整 = 改 Lua，不改程式。

> ✅ **驗證（輪次 48）**：`X2Lib/X2SkillTree.h:2044` 確為 `vector<float> m_vecPowerRate;`，
> 且 `X2DamageEffect.cpp:1445` 的呼叫確實帶 `m_fPowerRate`。
>
> ⚠️ **兩個必須還原的細節（舊文沒提）**：
>
> ```cpp
> const float GetSkillPowerRateValue( int iLevel ) const
> {
>     const int iIndex = iLevel - 1;            // ★ 等級從 1 起，索引從 0 起
>     if ( 0 <= iIndex && static_cast<int>( m_vecPowerRate.size() ) > iIndex )
>         return m_vecPowerRate[iIndex];
>     return 0.f;                               // ★ 越界回傳 0，不是 1.0
> }
> ```
>
> 1. **索引是 `iLevel - 1`**，不是 `iLevel` ⇒ 向量第 0 格對應 **Lv.1**。
>    （這與 `ReserveMemory` 的「0 號索引不用」是**不同的表**，不要混淆。）
> 2. **越界回傳 `0.f`** ⇒ **技能傷害倍率變成 0，等於打不出傷害**。
>    若重寫時把越界行為改成「回傳 1.0（無倍率）」或「拋錯」，
>    遇到資料缺級時的行為會完全不同（原版是**靜默打出 0 傷**）。

### 13.3 附魔的「三段」是硬編碼在 Excel 的欄位名裡

`AttribEnchantItem` 有 `First/Second/ThirdDamagePercent` 三欄固定的欄位，
而不是「陣列長度可變」。⇒ 系統設計上**最多三段**，不可擴充（除非改 schema）。

> ✅ **驗證（輪次 48）**：`X2Lib/X2EnchantItem.cpp:117-122` 確實是三個獨立成員
> （`m_FirstDamagePercent` / `m_SecondDamagePercent` / `m_ThirdDamagePercent`），
> 不是 `m_vecDamagePercent[3]` ⇒ **「不可擴充」的判斷正確**。
>
> ⚠️ **但要澄清一件事**：`X2EnchantItem.cpp:1054-1066` 那三行
> `fFinalDamage = fOrgDamage * ... / 100.0f` 是**工具提示文字生成**，
> **不是傷害計算**。而且它們被 `#ifdef FIX_TOOLTIP` 切成**兩個版本**：
>
> | `FIX_TOOLTIP` | `STR_ID_157` 的型別串 | 參數順序 | 生效？ |
> |---|---|---|---|
> | **已定義** | `"if"` | `(m_Time, fFinalDamage)` | ✅ **生效**（`Always.h:2621`） |
> | 未定義 | `"fi"` | `(fFinalDamage, m_Time)` | ❌ 死分支 |
>
> ⇒ **同一句提示文字，兩個版本把「時間」與「傷害」的順序對調了。**
> 重寫時若只挑一版移植，會出現「顯示成 `10 秒造成 350%`」vs
> 「顯示成 `350 秒造成 10%`」的差異。
>
> 📐 這裡也**交叉驗證了 §8.4 的 `@n` 格式系統**：`GET_REPLACED_STRING((STR_ID_157, "if", …))`
> 正是「型別串 + 可變參數」的用法，`"if"` = 第 1 個 `@1` 是 int、第 2 個 `@2` 是 float。
> ⇒ **§8.4 的格式字元表在真實程式碼裡確實這樣用**，不是文件推測。

---

## 14. 資料層重寫建議

> 🚨 **本節的前提有一半不成立。讀 §14 前必須先讀 §14.0。**
>
> §14 原本設想「把 repo 內的 Lua 全部轉成 JSON」。但實測發現
> **70 個被程式引用的 Lua 檔在 repo 內完全不存在**（含 `Item.lua`、`SetItem.lua`、
> `SkillData.lua`、`UnitTemplet.lua`）。⇒ **「轉檔」不是主要工作，
> 「先想辦法取得缺的資料」才是。** 詳見 §14.0。

### 14.0 🚨 前置：repo 內的 Lua 只是「執行期產物」，**不是完整資料集**

#### (a) 三種口徑的檔案數，全部不同

| 口徑 | 計數 | 度量方式 |
|---|---|---|
| repo 內**全部** `.lua`（含 config / RobotPattern） | **719** | `find . -name '*.lua'` |
| `ServerResource/` 下**全部** region 的聯集（相異檔名） | **91** | `basename` 去重 |
| `ServerResource/TW/`（**TW 服務真正的資料目錄**） | **77** | `ls TW/*.lua` |
| 程式碼 `RegScriptName` **引用**的相異檔名 | **151** | regex 抓 `"X.lua"` |

⇒ 舊文寫「**100 個 Lua 檔案全部保留**」，**不等於以上任何一個數字**
（不是 77、不是 91、不是 151、也不是 719）。**這個 100 沒有可追溯的來源。**

#### (b) ⚠️ 70 個被引用但不在 `ServerResource/` 的檔案 —— **它們在另一台機器的 `ClientScript`**

> 🚨 **輪次 51 重大修正：本小節初稿（輪次 49）把這 70 個檔寫成「失蹤」，
> 那是錯的。正確理解是「本來就不該在 repo 內」。**
>
> **證據**：`config_gs_TW_SERVICE.lua:96-97`（TW 服務的實際設定）：
>
> ```lua
> SimLayer:AddPath( "C:\\ELS_Server\\ServerResource" ) -- server script
> SimLayer:AddPath( "C:\\ELS_Server\\ClientScript" )   -- client script
> ```
>
> `KSimLayer::AddPath`（`SimLayer.cpp:163-165`）→ `KAutoPath::AddPath`
> （`KAutoPath.cpp:5-8`）只是把路徑推進 `g_vecAddPath`，
> **然後 `KAutoPath` 建構時把這些目錄全部加入搜尋清單** ——
> 也就是說**「client script」是一個與 `ServerResource` 平行的搜尋根目錄**。
>
> 全 repo 的 config 裡共有 **216 條 `AddPath(...) -- client script`** 與
> **435 條 `AddPath`** ⇒ **這是設計上的常態，不是缺漏。**
>
> ⇒ **伺服器與客戶端共用同一批資料檔**：`Item.lua`／`SkillData.lua`／
> `NPCTemplet.lua` 等「只在客戶端」的表，是靠 `ClientScript` 這條搜尋路徑取得的。
> **repo 內只有伺服器端的那 81 個，客戶端的 70 個從未進這個 repo。**
>
> | 口徑 | 數字 |
> |---|---|
> | 程式引用相異 `.lua` | **151** |
> | 其中在 `ServerResource/`（六 region 聯集） | **81** |
> | 其中須由 `ClientScript` 提供 | **70** |
>
> ✅ **這與 `00_overview.md:212` 的敘述同一方向**（該處寫「64 在 `ServerResource/`、
> 36 由客戶端載入」）——**方向對，但數字已過時**（實際 81／70）。
> 舊文的「64／36」應更正為 **81／70**。

以下清單的意義因此改為：**「這 70 個要從客戶端 repo 或 KOM 取得」**，
而不是「repo 有缺漏」。

以 TW 服務為例，`CnSimLayer.cpp` 等處的 `RegScriptName("...")` 逐一比對
`ServerResource/TW/` 後，**缺 75 個**；即使把 6 個 region 全部聯集起來
**仍缺 70 個**：

```
AccountQuest.lua          AccountQuestDate.lua      AttribEnchantRequire.lua
BattleFieldData.lua       BattleFieldNpcDropTable.lua
BattleFieldStaticDropTable.lua                      BuffTemplet.lua
CharacterStatTable.lua    CoboEventData.lua         CoolTimeGroupItem.lua
DLG_Map_Enum.lua          DungeonData.lua           DungeonEnum.lua
Enum.lua                  ExpTable.lua              FieldQuest.lua
FieldSubQuest.lua         GuildData.lua             Item.lua
ItemConvertTable.lua      ItemExchangeTable.lua     ItemTrans.lua
ItemTrans_{DE,EN,ES,FR,IT,PL,TR}.lua
Item_{DE,EN,ES,FR,IT,PL,TR}.lua
ManufactureItem.lua       MapVillage.lua            NPCStat.lua
NPCTemplet.lua            NewSkillTemplet.lua       NewSkillTempletVer2.lua
OptionItemData.lua        PVPResultTable.lua        PackageItemData.lua
PetTemplet.lua            PvpNpcData_TR.lua         RewardTable.lua
RidingPetTemplet.lua      SetItem.lua               ShopItem.lua
SkillData.lua             SocketGroupDataForCashAvatar.lua
SpiritTable.lua           StringFilter.lua
StringFilter_{DE,EN,ES,FR,IT,PL,TR}.lua
SubTitleMission.lua       TitleMission.lua          TitleTable.lua
TrainingCenterTemplet.lua  UnitTemplet.lua           WeddingItemData.lua
WishListNoItem.lua        config_rb.lua
```

**四重確認這不是漏看**：

1. `find . -iname 'item.lua'` → **0**（不分大小寫、全 repo）。
2. `git log --all --diff-filter=D --name-only -- '*/Item.lua'` → **空**
   ⇒ **不是「被刪掉」，是從來沒進過版本庫**。
3. `.gitignore` 只有 `/.svn`、`__pycache__/`、`*.pyc` ⇒ **不是被忽略**。
4. `ScriptData/*.xls*`（Excel 母表）**存在** ⇒ 資料的「來源」在 repo 內，
   但「執行期產物」不在。

⇒ **正確理解：`ServerResource/` 只放「伺服器專屬」的表；
「伺服器與客戶端共用」的表放在另一棵 `ClientScript` 目錄樹，那是另一個 repo／另一台機器。**
`Item.lua` 這種檔案是 `ItemTemplet.xlsm` 經 **`Lua생성` / `Gen Script`** sheet
匯出後，**同時佈署到 `ServerResource`（若有）與 `ClientScript`**。

⚠️ **重新檢視「四重確認」的意義**：那四項（`find`=0、git 無刪除、非 gitignore、母表在）
**依然都成立**，但它們證明的是「這些檔不在 este repo」，
**不是**「這些檔不存在」或「匯出管線壞了」。

#### (c) 🚨 缺檔不會讓伺服器啟動失敗（很容易誤判）

`SimLayer.h:22` 的 `OPEN_SCRIPT_FILE` 巨集：

```cpp
#define OPEN_SCRIPT_FILE( classname ) \
    { \
        if( Si##classname()->OpenScriptFile( g_pLua ) == false ) \
            START_LOG( cerr, L#classname L" 정보 로드 실패.!" );   // ★ 只印 log
        else \
            START_LOG( cout, L#classname L" 정보 로드 성공.!" ); \
        if( Si##classname()->IsLuaPasingSuccess() == false ) \
            KBaseServer::GetKObj()->AddFailScriptFileName( ... );  // ★ 只記清單
    }
```

`BaseServer.cpp:521-560` 的 `OnServerReadyComplete()`：

```cpp
if( m_bScriptParsingErrReport == false ) return;   // 沒開就直接跳過
if( IsScriptParsingSuccess() == true )   return;
// …把 m_vecFailScriptFileList 串成信寄給 m_vecScriptParsingErrMailList
QueueingEventToMailManager( EMAIL_SEND_EMAIL_NOT, kPacket );
```

⇒ **缺 70 個資料檔的結果是「寄一封警告信」，伺服器照常啟動、玩家照常登入。**
`m_vecFailScriptFileList` **唯一的消費端**就是這封信
（`grep -rn m_vecFailScriptFileList` 只有 `push_back`／`IsScriptParsingSuccess`／這個迴圈）。

⚠️ **移植時若「照原樣」還原，遇到缺檔會靜默跑出空資料表**，
而這正是最難除錯的狀態。**建議在重寫時把「缺檔」升級為 hard fail。**

#### (d) 對「重寫」的實際衝擊

| 原本設想（§14.1） | 現實 |
|---|---|
| 「100 個 Lua 全部保留，轉成 JSON」 | 伺服器端 **81** 個在本 repo；另有 **70** 個在**另一棵 `ClientScript` 目錄樹**（`ClientScript` 的內容**也不在本 repo**） |
| 「所有 ID 數值凍結」 | `Item.lua` 在 `ClientScript`，本 repo 沒有 ⇒ **要嘛取得該目錄，要嘛從 `ItemTemplet.xlsm` 重新匯出** |
| 「用 `Item.lua` vs Excel 對帳」（§14.4） | 本 repo 內沒有 `Item.lua` ⇒ **這個 CI 測試在這裡寫不出來**（見 §14.4 註記） |

> 🔑 **重寫的第一步不是寫程式，是「把兩棵目錄樹湊齊」**：
> `ServerResource/`（本 repo，81 個）＋ `ClientScript/`（**不在本 repo**，70 個）。
> 只拿到其中一棵，伺服器起來時會有 **70 個表是空的**，而且**只會寄一封警告信**（§14.0(c)）。

### 14.1 不變的部分

1. **可用的 Lua 檔案全部保留**，作為輸入。用沙箱化 Lua VM 執行並轉成 JSON。
   （⚠️ 數量見 §14.0：TW 只有 **77** 個，不是「100 個」。）
2. **所有 ID 數值凍結**（道具 ID、技能 ID、地圖 ID、副本 ID）。
3. **數值語意不變**（同樣的 `PowerRate` 乘法、同樣的五圍加法）。

### 14.2 改變的部分

| 舊 | 新 |
|---|---|
| 雙實例 + `SwapInstance` 熱重載 | `TableRegistry` + immutable snapshot + 原子替換 |
| Lua 直接執行於伺服器進程 | 建置期預先轉成 JSON（bundle 內），執行期零 Lua |
| `std::map` 線性查找 | `Map<K, V>` / `Int32Array` 扁平化 |
| 每筆 `AddItem{...}` 一次函式呼叫 | 一次載入整個 JSON 陣列 |
| 熱重載靠 GM 指令 | 檔案監看（`fs.watch`）+ 自動重載 + 版本號遞增 |

### 14.3 效能目標

| 項目 | 舊（C++/Lua） | 新（Bun/JSON） |
|---|---|---|
| 啟動載入 **77** 個 Lua（TW） | 數秒～數十秒 | < 500 ms（JSON.parse） |
| 道具查詢（**3,984** 筆，`ItemTemplet.xls` `Item` sheet） | `std::map` O(log n) | `Map` O(1) 或陣列索引 O(1) |
| 掉落查詢（**489** 組 / **1,594** 筆，`TW/DropTable.lua`） | `std::map` | 扁平 `Int32Array` + 二分搜尋 |
| 記憶體 | Lua VM + 字串複本 | 約 1/3（無 VM 開銷） |

> 🚨 **三個數字已更正（輪次 49）**：
>
> | 舊值 | 實際 | 為什麼錯 |
> |---|---|---|
> | 「100 個 Lua」 | **77**（TW 目錄） | 沒有口徑能得出 100（見 §14.0(a)） |
> | 「3,984 筆道具」 | **3,984** ✅ 正確 | 但這是 **Excel 的筆數**，不是執行期 `Item.lua` 的（該檔不存在） |
> | 「**5,306** 群組」 | **489**（TW）／**508**（頂層） | **5,306 是 `DropTable2.xls` 的舊版列數**；本文 §10.2 自己已裁定權威版是 `DropTable3.xlsm`（**27,704**）⇒ §14.3 用了自相矛盾的舊值 |
>
> **實測（`xlrd` / `openpyxl`）**：`DropTable2.xls` `DropGroup` = **5,306 列**、
> `DropTable3.xlsm` `DropGroup` = **27,704 列** —— 兩個 Excel 數字都對，
> 但**都不是執行期 Lua 的群組數**。
>
> **執行期 Lua 實測**（`DropTable:AddToGroup(group, item, rate)` 計數）：
>
> | 檔案 | 行數 | 筆數 | 群組 |
> |---|---|---|---|
> | `ServerResource/DropTable.lua`（頂層） | 34,123 | 2,523 | **508** |
> | `TW/` | 30,061 | **1,594** | **489** |
> | `CN/` | 31,445 | 1,625 | 496 |
> | `EU/` | 31,336 | 1,582 | 487 |
> | `JP/` | 30,004 | 1,592 | 488 |
> | `US/` | 31,377 | 1,623 | 495 |
>
 > 🚨 **再往下查一層，發現「27,704 群組」這個說法本身也是錯的（輪次 49 修正）**：
>
> `DropTable3.xlsm` 的 `DropGroup` sheet 是 **27,703 個有值的列**，
> 但**相異 `GroupID` 只有 450 個**（範圍 1…30,066）。
> ⇒ **一列不是一組**：同一組會佔多列（每列的 `ItemID` 不同），
> 這與 R47 發現的「`SpecialAbility` 不是一 ID 一列」是**同一類錯誤**。
>
> | 口徑 | 數字 | 度量 |
> |---|---|---|
> | `DropTable3.xlsm` `DropGroup` **列數** | **27,703** | `openpyxl` 非空 `GroupID` |
> | `DropTable3.xlsm` **相異 GroupID** | **450** | `len(set(GroupID))` |
> | `DropTable2.xls` `DropGroup` **列數** | **5,306**（含表頭；`nrows`）→ 資料 **5,305** 列 | `xlrd` |
> | `DropTable2.xls` **相異 GroupID** | **251** | `len(set(GroupID))` |
> | `TW/DropTable.lua` **相異群組** | **489** | `AddToGroup` 第一參數去重 |
> | `ServerResource/DropTable.lua`（頂層） | **508** | 同上 |
>
> ⇒ **「5,306 群組」跟「27,704 群組」兩個都是「列數被誤標成群組數」。**
> §10.2 與 `10_roadmap.md:827` 的「27,704（筆數）」措辭也要一起改成**「列數；相異 450 組」**。
>
> ⚠️ **而且 Excel 與 Lua 的 GroupID 對不上**：
>
> * Excel 的 450 個 GroupID 中，只有 **194** 個出現在 TW 的 Lua（**43%**）。
> * TW Lua 的 489 組中，有 **295 組在 Excel 裡完全沒有**。
> * 兩邊的 ID 範圍也不同：Excel **1…30,066**、TW Lua **1…503,020**。
>
> ⇒ **`DropTable*.xls*` 不是 `DropTable.lua` 的母表**（至少不是同一版）。
> 這是 §10.3「匯出管線」章節**未揭露的重大缺口**：
> 掉落表的 Excel 與 Lua 之間**沒有可驗證的對應關係**。

### 14.4 資料驗證（CI）

```ts
// 每次改資料都跑
test('item table integrity', () => {
  const items = loadItems();
  expect(new Set(items.map(i => i.ID)).size).toBe(items.length);   // ID 唯一
  for (const it of items) {
    expect(ITEM_TYPE).toHaveProperty(it.itemType);                  // 列舉合法
    if (it.setId) expect(SetItem).toHaveProperty(it.setId);         // 交叉引用
  }
});

test('lua vs excel consistency', () => {
  const lua = loadFromLua('Item.lua');
  const xls = loadFromExcel('ItemTemplet.xlsm', 'Item');
  expect(diff(lua, xls).length).toBe(0);   // 或記錄已知差異
});
```

> 🚨 **上面第二個測試在本 repo 直接跑不起來**（輪次 49 實測）：
>
> * `loadFromLua('Item.lua')` 會失敗 —— **`Item.lua` 不存在**（§14.0(b) 四重確認）。
> * 而且 `ItemTemplet.xlsm` 的 `Item` sheet 是 **14,928 列 × 118 欄**，
>   而 `.xls` 版是 **3,984 × 103** —— **兩份母表自己就不一致**（§10.2）。
>   ⇒ 這個測試的「預期值」取決於你選哪一份 Excel，**測試本身沒有唯一答案**。
>
> **可行的替代做法**：
>
> 1. **先確認資料來源**：以 `ItemTemplet.xlsm`（118 欄）為權威（§10.2 的判定）。
> 2. **不要比對 Lua**（因為產物不在 repo），而是**直接從 Excel 生成 JSON**
>    —— 也就是**跳過 §14.2 的「Lua → JSON」階段，改成「Excel → JSON」**。
> 3. 若一定要驗匯出管線，唯一可行的檢查是**拿 Excel 的匯出巨集邏輯
>    （`Item.bas`，§10.4 的 104 個欄位契約）在 CI 裡重跑一次**，
>    再與「想像中的 Lua」比 —— 但這仍然是**重寫匯出器**，不是「驗證現有產物」。

```ts
// 修正版：以 Excel 為單一來源
test('item table integrity (from Excel)', () => {
  const items = loadFromExcel('ItemTemplet.xlsm', 'Item');   // 14,928 列
  expect(new Set(items.map(i => i.ID)).size).toBe(items.length);
  for (const it of items) {
    expect(ITEM_TYPE).toHaveProperty(it.itemType);
    if (it.setId) expect(SetItem).toHaveProperty(it.setId);
  }
});
```

# 03 — 訊息目錄、路由與核心資料結構

## 1. 訊息 ID 空間（精確計算）

### 1.1 定義方式

`KncWX2Server/Common/Event.h` 用三次 `#include` 把三個檔案展開成**一個連續的列舉**：

```cpp
#   undef  _ENUM
#   define _ENUM( id ) id,
enum ENUM_SYSTEM_EVENT_ID {
#   include "EventID_System.h"
};
enum ENUM_CLIENT_EVENT_ID {
    E_CLIENT_EVENT_ID_BEGIN = E_SYSTEM_EVENT_ID_END,
#   include "EventID_Client.h"
};
enum ENUM_SERVER_EVENT_ID {
    E_SERVER_EVENT_ID_BEGIN = EGS_CLIENT_EVENT_ID_END,
#   include "EventID_Server.h"
};
```

每個檔案本身又是 `#ifdef __NEVER_DEFINED_MACRO__` 包起來的「片段」（只有 `_ENUM(...)` 行，沒有 `enum {`），
並在中段 `#include "OnlyGlobal/EventID_*_Global.h"`。

> ⚠️ 檔名大小寫：磁碟上是 `EventID_Client_Global.h`（大寫 G），原始碼 include 寫的是 `EventID_Client_global.h`。
> Windows 不區分大小寫所以能編譯；Linux/CI 必須做大小寫不敏感對映。

### 1.2 數值（依宣告順序模擬展開，TWHK/Global 全開）

| 邊界 | 值 | 說明 |
|---|---|---|
| `E_HEART_BEAT` | 0 | 心跳 |
| `E_SYSTEM_EVENT_ID_END` | **20** | 系統事件結束（不含） |
| `E_CLIENT_EVENT_ID_BEGIN` | 20 | 別名，實際下一個 id 為 21 |
| `EGS_GOOD_JOB_1_REQ` | 21 | 客戶端第一個真實訊息 |
| `EGS_CONNECT_REQ` | 26 | |
| `EGS_GET_SERVER_SET_DATA_REQ` | 52 | |
| `EGS_END_GAME_REQ` | 199 | |
| `EGS_CLIENT_EVENT_ID_END` | **1322** | 客戶端事件結束（不含） |
| `E_SERVER_EVENT_ID_BEGIN` | 1322 | 別名 |
| `ERM_JOIN_ROOM_REQ` | 1381 | |
| `DBE_GAME_SELECT_UNIT_REQ` | 1717 | |
| `EVENT_EVENTID_SENTINEL` | **3383** | 總槽數 3383（有效 id 0..3382） |

**總量**：系統 21 + 客戶端 1302 + 伺服器 2061 = **3384 個列舉子**，
其中 3 個是 `_BEGIN/_END` 邊界別名 + 1 個 sentinel，**實際訊息 ID 為 3383 個槽位**。

### 1.3 依前綴分組（實測）

**客戶端（`EventID_Client.h` + `_Global.h`，1302 個）**

| 前綴 | 數量 | 意義 |
|---|---|---|
| `EGS_` | 1276 | Elm → GameServer（客戶端 ↔ 伺服器主通道） |
| `ECH_` | 20 | Elm → CHannel（頻道/登入相關） |
| `ELG_` | 2 | Elm → LoGin |
| `ETR_` | 2 | Elm → TRade（交易） |
| `ENX_` | 1 | Elm → NeXon（平台） |
| `ESG_` | 1 | Elm → Global |

**伺服器（`EventID_Server.h` + `_Global.h`，2061 個）**

| 前綴 | 數量 | 意義 |
|---|---|---|
| `DBE_` | 744 | 伺服器 → DB（Database Event） |
| `ERM_` | 509 | 伺服器 → Room（CenterServer 的房間 FSM） |
| `ELG_` | 240 | 伺服器 → LoGin |
| `EGB_` | 108 | 伺服器 → GameBang / 大廳（公會、好友、排名） |
| `EPM_` | 98 | 伺服器 → Party Manager |
| `ENX_` | 76 | 伺服器 → NeXon 平台 |
| `ELOG_` | 62 | 伺服器 → LOG DB |
| `EBILL_` | 49 | 伺服器 → Billing |
| `EGIANT_` | 33 | 中國 GIANT 平台 |
| `ECN_` | 23 | 伺服器 → CenterServer 直通 |
| `SOAP_` | 15 | Nexon SOAP |
| `ETR_` | 14 | 交易 |
| `EPUBLISHER_` / `EPL_` | 各 14 | 發行商金流 |
| `EGASH_` | 11 | GASH 認證 |
| `ESR_` | 7 | 統計回報 |
| `EAS_` / `EJSON_` | 6 / 6 | AsiaSoft OTP / JSON 中介 |
| `ENAUN_` | 5 | Naver 頻道 |
| 其他 | 少數 | `DMP_`、`NAVER_`、`DLG_`、`EMAIL_`、`EVENT_`、`DCHATLOG_` |
| `E*`（單字母，15 個） | 15 | 系統層（`E_HEART_BEAT` 等，含 `_System` 混入） |

### 1.4 命名慣例

| 後綴 | 方向 | 說明 |
|---|---|---|
| `_REQ` | 請求 | 期待 `_ACK` |
| `_ACK` | 回應 | 對應 `_REQ` |
| `_NOT` | 通知 | 單向，無回應 |
| `_REQ`/`_ACK` 成對但有 `_NOT` | — | 例如 `EGS_END_GAME_REQ/ACK` 與 `EGS_END_GAME_NOT`（後者是「別人結束了」） |

`DECL_PACKET(id)` 展開為 `DECL_DATA(K##id)`，對應產生的結構名為 `K` + 訊息名，
例如 `EGS_CONNECT_REQ` → `KEGS_CONNECT_REQ`。

---

## 2. 路由：`PerformerID` 與伺服器層級

### 2.1 `PerformerID` 位元佈局（`Common/KncSend.h`）

```
 31        16 15        8 7         0
┌───────────┬───────────┬──────────┐
│   ST_MASK │  SC_MASK  │  PC_MASK │
│  0x0000F000│ 0x00000F00│ 0x000000FF│
└───────────┴───────────┴──────────┘
```

- `PC_*`（低 8 bit）：**單元類別**（`PC_USER`、`PC_ROOM`、`PC_GAME_DB`…）
- `SC_*`（中 8 bit，遮罩 `0xF00`）：**伺服器層級**
- `ST_*`（高 8 bit，遮罩 `0xF000`）：**投遞類型**（`ST_SAME_SERV_GROUP`）

### 2.2 `PC_*` 單元類別（完整）

| 值 | 名稱 | 值 | 名稱 |
|---|---|---|---|
| 0x01 | `PC_PROXY` | 0x0C | `PC_PARTY` |
| 0x02 | `PC_USER` | 0x0D | `PC_NX_BILLING` |
| 0x03 | `PC_CHARACTER` | 0x0E | `PC_NX_BILLING_TCP` |
| 0x04 | `PC_SERVER` | 0x0F | `PC_MATCH_MAKING` |
| 0x05 | `PC_ROOM` | 0x10 | `PC_NX_SOAP` |
| 0x06 | `PC_ACCOUNT_DB` | 0x11 | `PC_AUTO_PARTY` |
| 0x07 | `PC_GAME_DB` | 0x12 | `PC_GAME_DB_2ND` |
| 0x08 | `PC_LOG_DB` | 0x13 | `PC_LOG_DB_2ND` |
| 0x09 | `PC_SMS_DB` | 0x14 | `PC_NX_GMTOOL_TCP` |
| 0x0A | `PC_NX_WEB_DB` | 0x15 | `PC_CHAT_LOG_DB` |
| 0x0B | `PC_NX_AUTH` | 0x51–0x56 | `PC_KOG_BILLING_*` / `PC_PUBLISHER_*` |
| 0x71 | `PC_AS_OTP_THREAD` | 0x83–0x87 | `PC_GIANT_*` |
| 0x90 | `PC_ID_PCBANG_AUTH_DB` | 0x91 | `PC_EVENT_DB` |
| 0x92 | `PC_SCRIPT_DB` | 0xA0 | `PC_JP_RELAY_DB` |

### 2.3 `SC_*` 伺服器層級（完整）

| 值 | 名稱 |
|---|---|
| 0x100 | `SC_CLIENT` |
| 0x200 | `SC_GAME` |
| 0x300 | `SC_CENTER` |
| 0x400 | `SC_CHANNEL` |
| 0x500 | `SC_LOGIN` |
| 0x600 | `SC_SIMULATION` |
| 0x700 | `SC_GLOBAL` |
| 0xF00 | `SC_MASK_BIT` |

### 2.4 投遞規則（`KncSend.cpp:37`）

```cpp
int iEval = CompareServerLevel( destPI, currentPI );   // (dest & 0xF00) - (cur & 0xF00)
if (iEval == 0 || GetServerClass(destPI) == 0) {
    switch (GetPerformerClass(destPI)) {
    case PC_SERVER:      // 目標是伺服器本體
        if (destPI 的 UID 集合含本伺服器 UID) KBaseServer::QueueingEvent(...)
        else                                  KProxyManager::SendPacket(...)
        break;
    case PC_ROOM:        // 房間
        if (dest 層級 == SC_GAME) KRoomManager::QueueingEventToRoom(...)
        break;
    case PC_USER: case PC_CHARACTER: case PC_PARTY: ... // 交給對應管理器
    }
}
```

**三個層級的語意**：

| 比較結果 | 語意 | 處理方式 |
|---|---|---|
| `iEval == 0` | 同層 | 本地處理（`_CASE` 或管理器佇列） |
| `iEval > 0` | 目標層級**更高**（如 Game → Center） | 交給 `ProxyManager` 送出，走 socket |
| `iEval < 0` | 目標層級**更低**（如 Center → Game） | 交給 `KActorManager` 佇列，下一 tick |

`destPI & 0xF00 == 0`（純 DB 目標，如 `PI_ACCOUNT_DB = PC_ACCOUNT_DB`）視為同層直送。

### 2.5 具名 Performer ID（節錄）

| 名稱 | 值 | 意義 |
|---|---|---|
| `PI_GS_PROXY` | `SC_CLIENT \| PC_PROXY` = 0x101 | 客戶端 proxy |
| `PI_GS_USER` | `SC_GAME \| PC_USER` = 0x202 | GameServer 使用者 |
| `PI_GS_CHARACTER` | 0x203 | 角色 |
| `PI_GS_SERVER` | 0x204 | 任一 GameServer |
| `PI_GS_SERVER_SAME` | 0x1204 | 同伺服器群的 GameServer |
| `PI_GS_FIELD` | `SC_GAME \| PC_ROOM` = 0x205 | Field（注意借用 `PC_ROOM`） |
| `PI_CN_USER` | `SC_CENTER \| PC_USER` = 0x302 | Center 使用者 |
| `PI_CN_ROOM` | 0x305 | 房間 |
| `PI_CHANNEL_USER` | `SC_CHANNEL \| PC_USER` = 0x402 | 頻道使用者 |
| `PI_LOGIN_USER` | `SC_LOGIN \| PC_USER` = 0x502 | 登入使用者 |
| `PI_GLOBAL_SERVER` | `SC_GLOBAL \| PC_SERVER` = 0x704 | 全域伺服器 |

**新架構對映**：`RealmAddress = { kind: 'client'|'game'|'center'|'channel'|'login'|'global'|'db', class: number, id: bigint }`。
`CompareServerLevel` 的比較邏輯保留為 `compareRealmLevel()`，回傳 -1/0/+1。

---

## 3. 核心資料結構（完整欄位，TWHK 服務版）

### 3.1 `KPacketOK` / `KPacketReason`

```cpp
DECL_DATA( KPacketOK )     { int m_iOK; };          // 通用應答：0 = OK
DECL_DATA( KPacketReason ) { int m_iReason; };
```

幾乎所有 `_ACK` 都以 `KPacketOK` 開頭或本身就是 `KPacketOK` 的 typedef
（例如 `typedef KPacketOK KEGS_CHECK_CHANNEL_CHANGE_ACK;`）。

### 3.2 `KStat`

```cpp
DECL_DATA( KStat ) {
    int m_iBaseHP;
    int m_iAtkPhysic;
    int m_iAtkMagic;
    int m_iDefPhysic;
    int m_iDefMagic;
};
```

**5 個 int，順序固定**。客戶端另有 `CX2Stat::Stat`（同 5 個 float + `ExtraStat` 的 6 個百分比），
但**跨進程傳遞只用 `KStat` 的 int 版本**。

> 注意 `GUnit` 資料表的欄位型別是 `smallint/tinyint`（BaseHP smallint、Atk* tinyint），
> 而協定是 int。這意味著 DB 的 `tinyint`（0..255）上限就是舊版的攻擊力天花板之一。

### 3.3 `KItemAttributeEnchantInfo`

```cpp
DECL_DATA( KItemAttributeEnchantInfo ) {
    char m_cAttribEnchant0;
    char m_cAttribEnchant1;
    char m_cAttribEnchant2;
};
```

原始碼註解明述：**刻意不用陣列**，避免索引越界造成記憶體錯誤。3 個槽位是硬上限。

### 3.4 `KItemInfo`（TWHK 完整佈局）

| # | 欄位 | 型別 | 條件 |
|---|---|---|---|
| 1 | `m_iItemID` | int | |
| 2 | `m_cUsageType` | char | |
| 3 | `m_iQuantity` | int | |
| 4 | `m_sEndurance` | short | |
| 5 | `m_ucSealData` | unsigned char | |
| 6 | `m_cEnchantLevel` | char | |
| 7 | `m_kAttribEnchantInfo` | `KItemAttributeEnchantInfo` | |
| 8 | `m_vecItemSocket` | `vector<int>` | `SERV_ITEM_OPTION_DATA_SIZE`（TWHK 開）／否則 `vector<short>` |
| 9 | `m_vecRandomSocket` | `vector<int>` | `SERV_NEW_ITEM_SYSTEM_2013_05`（開） |
| 10 | `m_cItemState` | char | 同上；`IS_INIT=0 / IS_NORMAL=1 / IS_NOT_EVALUATED=2` |
| 11 | `m_sPeriod` | short | |
| 12 | `m_wstrExpirationDate` | wstring | |
| 13 | `m_iGoldTicketKeyUID` | `UidType`(int64) | `SERV_GOLD_TICKET`（開） |
| 14 | `m_byteExpandedSocketNum` | byte | `SERV_BATTLE_FIELD_BOSS`（開） |

**線路大小範例**（單一道具，無 socket、無到期日）：
`4 + 1 + 4 + 2 + 1 + 1 + 3 + 4 + 4 + 1 + 2 + 4 + 8 + 1 = 40 bytes`

`KInventoryItemInfo`：

```cpp
DECL_DATA( KInventoryItemInfo ) {
    UidType   m_iItemUID;         // int64
    char      m_cSlotCategory;
    int       m_iSlotID;
    KItemInfo m_kItemInfo;
};
```

### 3.5 `KSkillData` / `KUnitSkillData`

```cpp
DECL_DATA( KSkillData ) { short m_iSkillID; UCHAR m_cSkillLevel; };   // 3 bytes
```

`KUnitSkillData`（TWHK）：

| 欄位 | 型別 | 說明 |
|---|---|---|
| `m_aEquippedSkill[4]` | `KSkillData[4]` | 主要技能欄（A 頁） |
| `m_aEquippedSkillSlotB[4]` | `KSkillData[4]` | 技能欄 B 頁（付費解鎖） |
| `m_wstrSkillSlotBEndDate` | wstring | B 頁到期時間 |
| `m_cSkillSlotBExpirationState` | char | 對應 `KUserSkillTree::SKILL_SLOT_B_EXPIRATION_STATE` |
| `m_vecPassiveSkill` | `vector<KSkillData>` | 被動技能 |
| `m_vecGuildPassiveSkill` | `vector<KSkillData>` | `GUILD_SKILL_TEST` |
| `m_vecSkillNote` | `vector<int>` | `SERV_SKILL_NOTE`（開） |
| `m_nActiveSkillPagesNumber` | unsigned char | `SERV_SKILL_PAGE_SYSTEM` |

固定部分是 `4×3 + 4×3 = 24 bytes`，其餘為變長。

### 3.6 `KBuffFactor` / `KBuffInfo` / `KUnitBuffInfo`

```cpp
DECL_DATA( KBuffBehaviorFactor )  { /* 見 X2BuffBehaviorTemplet */ };
DECL_DATA( KBuffFinalizerFactor ) { /* 見 X2BuffFinalizerTemplet */ };

DECL_DATA( KBuffFactor ) {
    std::vector< KBuffBehaviorFactor >  m_vecBuffBehaviorFactors;
    std::vector< KBuffFinalizerFactor > m_vecBuffFinalizerFactors;
    KBuffIdentity      m_BuffIdentity;
    UidType            m_uidMesGameUnit;          // 施放者 UID
    float              m_fAccumulationMultiplier;  // 疊加係數
    UCHAR              m_ucAccumulationCountNow;   // 當前疊層（0..255）
    bool               m_bIsMesGameUnitNpc;        // 施放者是否為 NPC
    int                m_iFactorID;
};

DECL_DATA( KBuffInfo ) {
    KBuffFactor m_kFactorInfo;
    __int64     m_iBuffStartTime;   // 毫秒 epoch
    __int64     m_iBuffEndTime;
};

DECL_DATA( KUnitBuffInfo ) {
    __int64                       m_iInsertTime;
    std::map< int, KBuffInfo >    m_mapBuffInfo;   // key = buff slot/index
};

DECL_DATA( KNpcUnitBuffInfo ) {
    int                            m_iNpcUID;
    std::vector< KBuffFactor >     m_vecBuffFactor;
};
```

`m_ucAccumulationCountNow` 是 `UCHAR`，代表**單一 buff 最多 255 層**。
`m_fAccumulationMultiplier` 用於「疊加型 buff」（如連擊增傷）。

### 3.7 `KUnitInfo`（TWHK 完整，這是整個協定最大的結構）

| # | 欄位 | 型別 | 說明 |
|---|---|---|---|
| 1 | `m_iOwnerUserUID` | `UidType` | 帳號 UID |
| 2 | `m_cAuthLevel` | char | GM 等級 |
| 3 | `m_nUnitUID` | `UidType` | 角色 UID |
| 4 | `m_uiKNMSerialNum` | u_int | 平台序號 |
| 5 | `m_cUnitClass` | char | 職業（`UC_*`） |
| 6 | `m_wstrNickName` | wstring | 暱稱 |
| 7 | `m_wstrIP` | wstring | 客戶端 IP |
| 8 | `m_usPort` | USHORT | 客戶端 UDP 埠 |
| 9 | `m_iED` | int | ED（遊戲幣） |
| 10 | `m_ucLevel` | UCHAR | 等級 |
| 11 | `m_iEXP` | int | 經驗值 |
| 12 | `m_iOfficialMatchCnt` | int | 官方對戰場次（`SERV_PVP_NEW_SYSTEM`） |
| 13 | `m_iRating` | int | |
| 14 | `m_iMaxRating` | int | |
| 15 | `m_iRPoint` | int | |
| 16 | `m_iAPoint` | int | |
| 17 | `m_bIsWinBeforeMatch` | bool | |
| 18 | `m_cRank` | char | `SERV_2012_PVP_SEASON2` |
| 19 | `m_fKFactor` | float | 同上 |
| 20 | `m_bIsRedistributionUser` | bool | 同上 |
| 21 | `m_iPastSeasonWin` | int | 同上 |
| 22 | `m_iSPoint` | int | 技能點（免費） |
| 23 | `m_iCSPoint` | int | 現金技能點 |
| 24 | `m_iMaxCSPoint` | int | |
| 25 | `m_wstrCSPointEndDate` | wstring | |
| 26 | `m_nNowBaseLevelEXP` | int | 當前等級起始 EXP |
| 27 | `m_nNextBaseLevelEXP` | int | 下一等級所需 EXP |
| 28 | `m_nStraightVictories` | int | 連勝（註解說是短整數，實際為 int） |
| 29 | `m_kStat` | `KStat` | 基礎五圍 |
| 30 | `m_kGameStat` | `KStat` | 戰鬥內五圍 |
| 31 | `m_kLastPos` | `KLastPositionInfo` | `SERV_BATTLE_FIELD_SYSTEM`（開） |
| 31' | `m_nMapID` + `m_ucLastTouchLineIndex` + `m_usLastPosValue` | int/uchar/ushort | 否則 |
| 32 | `m_vecBuffInfo` | `vector<KBuffInfo>` | `SERV_REFORM_THE_GATE_OF_DARKNESS`（開） |
| 33 | `m_iWin` / `m_iLose` | int / int | |
| 34 | `m_mapDungeonClear` | `map<int, KDungeonClearInfo>` | |
| 35 | `m_mapTCClear` | `map<int, KTCClearInfo>` | 訓練中心 |
| 36 | `m_mapDungeonPlay` | `map<int, KDungeonPlayInfo>` | `SERV_LIMITED_DUNGEON_PLAY_TIMES` |
| 37 | `m_mapEquippedItem` | `map<int, KInventoryItemInfo>` | key = 裝備部位 |
| 38 | `m_UnitSkillData` | `KUnitSkillData` | |
| 39 | `m_bIsParty` | bool | |
| 40 | `m_iSpiritMax` / `m_iSpirit` | int / int | 精靈（覺醒）值 |
| 41 | `m_bIsGameBang` | bool | 網咖加成 |
| 42 | `m_iPcBangType` | int | `SERV_PC_BANG_TYPE` |
| 43 | `m_iTitleID` | int | `SERV_TITLE_DATA_SIZE`（開）／否則 `short m_sTitleID` |
| 44 | `m_kUserGuildInfo` | `KUserGuildInfo` | `GUILD_TEST` |
| 45 | `m_wstrLastLoginTime` | wstring | |
| 46 | `m_wstrLastDate` | wstring | `SERV_UNIT_WAIT_DELETE` |
| 47 | `m_bDeleted` | bool | 同上 |
| 48 | `m_trDelAbleDate` | `__int64` | 同上 |
| 49 | `m_trRestoreAbleDate` | `__int64` | 同上 |

**這是「使用者登入時最重的一包」**。實測 DB 的 `KStoredProcedure::GetUnitInfo()` 直接以
`exec dbo.P_GUnit_Userinfo_GET_20131212` 一次讀完，欄位順序與上表前段一一對應。

### 3.8 `KUserGuildInfo`

```cpp
DECL_DATA( KUserGuildInfo ) {
    int        m_iGuildUID;
    std::wstring m_wstrGuildName;
    u_char     m_ucMemberShipGrade;   // 0=會員, 1=副會長, 2=會長（見 §7）
    int        m_iHonorPoint;
};
```

### 3.9 `KLastPositionInfo`

```cpp
DECL_DATA( KLastPositionInfo ) {
    int            m_iMapID;
    unsigned char  m_ucLastTouchLineIndex;   // LineMap 的線段索引
    unsigned short m_usLastPosValue;         // 線段上的位置（0..65535 參數化）
    bool           m_bIgnoreLastTouch;       // SERV_BATTLE_FIELD_BOSS：改用預設出生點
};
```

「`LastPosition` 只用 3 個欄位描述」是舊系統的關鍵設計：
玩家的位置不是自由座標，而是 **(地圖, 線段, 線段上的參數)**。
這與 `SectorID` + LineMap 的運動模型完全吻合（見 `06_gameplay_client.md` §3）。

### 3.10 `KDungeonClearInfo` / `KDungeonPlayInfo` / `KTCClearInfo`

```cpp
DECL_DATA( KDungeonClearInfo ) {
    int        m_iDungeonID;
    int        m_iMaxScore;
    char       m_cMaxTotalRank;     // S/A/B/C/D
    std::wstring m_wstrClearTime;   // 以字串儲存（非數值）
    bool       m_bNew;              // 「新紀錄」旗標
};

DECL_DATA( KDungeonPlayInfo ) {
    int  m_iDungeonID;
    int  m_iPlayTimes;
    int  m_iClearTimes;
    bool m_bNew;
};

DECL_DATA( KTCClearInfo ) {
    int        m_iTCID;            // Training Center ID
    std::wstring m_wstrClearTime;
    bool       m_bNew;
};
```

> `m_wstrClearTime` 用字串（`"00:03:45"` 形式）而非數值，是舊系統的一個技術債：
> 排序與比較必須先解析。新架構建議改用 `int32 milliseconds`，但在 legacy 適配時保留字串。

### 3.11 `KServerInfo` / `KChannelInfo` / `KServerSetData`

```cpp
DECL_DATA( KServerInfo ) {
    int        m_iUID;
    std::wstring m_wstrName;
    int        m_iServerGroupID;
    int        m_iServerClass;
    // SERV_PRIVATE_IP_SERVER_NETWORKING（開）：
    std::wstring m_wstrPublicIP;
    std::wstring m_wstrPrivateIP;
    // 否則：std::wstring m_wstrIP;
    u_short    m_usMasterPort;
    u_short    m_usNCUDPPort;
    int        m_nMaxUser;
    int        m_nCurrentUser;
    bool       m_bOn;
    // SERV_SERVER_ROLL_TYPE（開）：
    char       m_cServerRollType;   // SRT_NONE=0 / SRT_UPDATE_CASH_PRODUCT_LIST=1 / SRT_LOGIN_SERVER_SCRIPT_REFRESH=2
};

DECL_DATA( KChannelInfo ) {
    int        m_iServerUID;
    int        m_iChannelID;
    std::wstring m_wstrChannelName;
    int        m_iServerGroupID;
    std::wstring m_wstrIP;
    u_short    m_usMasterPort;
    u_short    m_usNCUDPPort;
    int        m_iMaxUser;
    int        m_iCurrentUser;
    int        m_iCurPartyCount;       // 2009.04.01
    int        m_iPlayGamePartyCount;  // 同上
    // SERV_INTEGRATE_THE_CHANNEL_INFO（開）：
    KChannelBonusInfo m_kBonusInfo;    // 2012.05.16 頻道加成
};

DECL_DATA( KChannelSimpleInfo ) { int m_iChannelID; int m_iMaxUser; int m_iCurrentUser; };

DECL_DATA( KServerSetData ) {
    enum USER_COUNT_LEVEL { UCL_INVALID=0, UCL_FREE, UCL_NORMAL, UCL_BUSY, UCL_FULL };
    int        serverSetID;
    std::wstring serverSetName;
    char       userCountLevel;    // 30% / 70% / 100% / 滿
};
```

`UCL_*` 的門檻（原始碼註解）：`UCL_FREE` = 低於 30%、`UCL_NORMAL` = 低於 70%、
`UCL_BUSY` = 低於 100%、`UCL_FULL` = 已滿。

### 3.12 `KRoomInfo`（PvP / 副本共用）

| # | 欄位 | 型別 | 分類 |
|---|---|---|---|
| 1 | `m_RoomType` | char | 房間類型 |
| 2 | `m_RoomUID` | `UidType` | |
| 3 | `m_uiRoomListID` | `UINT` | |
| 4 | `m_RoomName` | wstring | |
| 5 | `m_RoomState` | char | |
| 6 | `m_bPublic` | bool | |
| 7 | `m_bTeamBalance` | bool | |
| 8 | `m_wstrPassword` | wstring | |
| 9 | `m_MaxSlot` | char | |
| 10 | `m_JoinSlot` | char | |
| 11 | `m_wstrUDPRelayIP` | wstring | |
| 12 | `m_usUDPRelayPort` | USHORT | |
| 13 | `m_bStartedByAutoParty` | bool | `SERV_BATTLE_FIELD_SYSTEM` |
| 14 | `m_PVPGameType` | char | **PvP 段** |
| 15 | `m_bIsItemMode` | bool | `DUNGEON_ITEM` |
| 16 | `m_iPVPChannelClass` | int | |
| 17 | `m_WinKillNum` | char | |
| 18 | `m_bCanIntrude` | bool | |
| 19 | `m_fPlayTime` | float | |
| 20 | `m_WorldID` | short | |
| 21 | `m_ShowPvpMapWorldID` | short | |
| 22 | `m_DifficultyLevel` | char | **副本段**（0/1/2 = 普通/困難/Expert） |
| 23 | `m_iDungeonID` | int | |
| 24 | `m_cGetItemType` | char | |
| 25 | `m_cDungeonMode` | char | |
| 26 | `m_iPartyUID` | `UidType` | |
| 27 | `m_iBattleFieldID` | int | `SERV_BATTLE_FIELD_SYSTEM` |
| 28 | `m_mapAllPlayersSelectedMap` | `map<short,int>` | `SERV_PVP_REMATCH` |
| 29 | `m_bDefenceDungeonOpen` | bool | `SERV_NEW_DEFENCE_DUNGEON` |

**這個結構是「一個房間同時可以是 PvP 房或副本房」的具體證據**：
兩組欄位並存，由 `m_RoomType` 決定哪一組有效。

### 3.13 其他常用結構

```cpp
DECL_DATA( KPVPUserSimpleInfo ) {
    UidType m_iUnitUID; char m_cState; int m_iStateCode; UidType m_iRoomUID;
};
```

---

## 4. 訊息分類目錄（依功能）

以下為 3383 個訊息中「最常用於重寫」的分類骨架。完整清單以 `EventID_*.h` 為準。

### 4.1 連線與驗證（`EGS_*`，id 21–60）

| ID | 訊息 | 說明 |
|---|---|---|
| 21–25 | `EGS_GOOD_JOB_1_REQ` … `_5_REQ` | 佔位（dummy），保留給舊版本相容 |
| 26/27 | `EGS_CONNECT_REQ/ACK` | 建立連線 |
| 28/29 | `EGS_NEW_USER_JOIN_REQ/ACK` | 新使用者加入 |
| 30/31 | `EGS_VERIFY_ACCOUNT_REQ/ACK` | 帳號驗證 |
| 32/33 | `EGS_SEND_STATISTICS_LOCLOG_REQ` / `_DBLOG_REQ` | 統計回報（單向） |
| 34/35 | `EGS_MY_UNIT_AND_INVENTORY_INFO_LIST_REQ/ACK` | **登入時最大的一包** |
| 36/37 | `EGS_CREATE_UNIT_REQ/ACK` | 建立角色 |
| 38/39 | `EGS_DELETE_UNIT_REQ/ACK` | 刪除角色 |
| 52 | `EGS_GET_SERVER_SET_DATA_REQ` | 伺服器群組清單 |
| 53 | `EGS_GET_SERVER_SET_DATA_ACK` | |
| 54 | `EGS_SELECT_SERVER_SET_REQ` | 選擇伺服器群組 |
| 55 | `EGS_SELECT_SERVER_SET_ACK` | 含 `m_wstrIP`、`m_usPort`、`KAccountBlockInfo` |

### 4.2 頻道與伺服器選擇（`ECH_*`，20 個）

`ECH_*` 走 `PI_CHANNEL_*`，處理頻道清單、頻道人數、頻道切換。

### 4.3 遊戲主流程（`EGS_*`，id 60–1321）

| 區段（約） | 內容 |
|---|---|
| 60–200 | 角色選擇、載入完成、進入村莊 |
| 200–500 | 背包、道具、裝備、強化、socket、拆解 |
| 500–700 | 技能、技能樹、技能頁、技能筆記 |
| 700–900 | 任務、帳號任務、每日任務、成就 |
| 900–1050 | 商店、現金商店、製造、兌換券 |
| 1050–1150 | 公會、好友、信件、個人商店、交易 |
| 1150–1250 | 副本、房間、PvP、戰場、廣場 |
| 1250–1321 | 寵物、騎乘、結婚、排名、活動、平台整合 |

### 4.4 DB 事件（`DBE_*`，744 個）

依動作分類：

| 前綴 | 數量 |
|---|---|
| `DBE_GET_*` | 67 |
| `DBE_INSERT_*` | 36 |
| `DBE_UPDATE_*` | 27 |
| `DBE_UPDATE_*`（其他） | 27 |
| `DBE_ADMIN_*` | 27 |
| `DBE_ACCOUNT_*` | 23 |
| `DBE_CHECK_*` | 21 |
| `DBE_CHANGE_*` | 20 |
| `DBE_DELETE_*` | 16 |
| 其餘 | 其餘 |

**重要觀察**：`DBE_*` 是**訊息層**的訊息，不是 SQL。實際 SQL 呼叫在 `KStoredProcedure`（`Common/ODBC/StoredProcedure.cpp`），
以 `DO_QUERY(L"exec dbo.XXX", ...)` 巨集執行，共 **1194 個不同的 stored procedure 名稱**被呼叫
（`grep -rho "exec dbo\.[A-Za-z0-9_]*" KncWX2Server/` 去重）。

### 4.5 房間事件（`ERM_*`，509 個）

`ERM_` = Event Room。這些是 CenterServer 房間 FSM 的輸入/輸出：

| 動作 | 數量 |
|---|---|
| `ERM_CHANGE_*` | 56 |
| `ERM_LEAVE_*` | 38 |
| `ERM_DUNGEON_*` | 30 |
| `ERM_UPDATE_*` | 27 |
| `ERM_JOIN_*` | 23 |
| `ERM_CHECK_*` | 23 |
| `ERM_OPEN_*` | 20 |
| `ERM_BATTLE_*` | 17 |
| `ERM_END_GAME_*` | 含 6 個 |

---

## 5. 錯誤碼：`NetError`

### 5.1 結構

```cpp
typedef int NetErrorID;

// NetError.h
namespace NetError {
#   undef NET_ERROR
#   define NET_ERROR( id, comment ) id,
#   include "NetError/NetError_def_TW.h"
    wchar_t* GetErrStrF( NetErrorID );
    wchar_t* GetErrStr( NetErrorID );
    void     SetLastError( NetErrorID );
    wchar_t* GetLastErrMsg();
    NetErrorID GetLastError();
}
#define SET_ERROR( id ) NetError::SetLastError( NetError::##id )
```

### 5.2 實測條數（修正先前誤判）

先前以為 `NetError_def_{DE,EN,ES,FR,IT,PL}.h`「解析為 0 條」是編碼問題，**實際是結構不同**：

| 檔案 | `enum NetErrorEnum` 條目 | 說明 |
|---|---|---|
| `NetError_def.h`（EU） | 1406 | 完整列舉 + `szErrorStr[]` |
| `NetError_def_TW.h` | 1406 | TWHK |
| `NetError_def_BR.h` | 1407 | + `szErrorStrF[]` |
| `NetError_def_CN.h` | 1423 | |
| `NetError_def_ID.h` | 1407 | |
| `NetError_def_IN.h` | 1402 | |
| `NetError_def_JP.h` | 1411 | |
| `NetError_def_PH.h` | 1407 | |
| `NetError_def_TH.h` | 1407 | |
| `NetError_def_US.h` | 1426 | |
| `NetError_def_DE.h` | **0（僅字串）** | 只有 `static wchar_t* szErrorStrDE[] = {...}` |
| `NetError_def_EN.h` | 0（僅字串） | `szErrorStrEN[]` |
| `NetError_def_ES.h` | 0（僅字串） | `szErrorStrES[]` |
| `NetError_def_FR.h` | 0（僅字串） | `szErrorStrFR[]` |
| `NetError_def_IT.h` | 0（僅字串） | `szErrorStrIT[]` |
| `NetError_def_PL.h` | 0（僅字串） | `szErrorStrPL[]` |

**結論**：歐盟統合伺服器（`SERV_UNITED_SERVER_EU`）的模式是「**一份列舉 + 六份在地化字串表**」，
`DE/EN/ES/FR/IT/PL` 六個檔案各提供 1407 條字串，索引對齊 `NetError_def.h` 的列舉順序。
這是一個乾淨的 i18n 設計，新架構應直接採用（列舉穩定、字串可插拔）。

### 5.3 錯誤碼分段（依 `NetError_def.h` 順序）

| 區段 | 代表性 ID |
|---|---|
| 0–2 | `NET_OK`、`ERR_UNKNOWN`、`ERR_CLIENT_STATE` |
| 3–… | `ERR_CONNECT_00..ERR_CONNECT_05`、`ERR_VERIFY_00..ERR_VERIFY_16` |
| — | `ERR_NEW_ACCOUNT_*`、`ERR_CREATE_UNIT_*`、`ERR_SELECT_UNIT_*` |
| — | `ERR_CLASS_CHANGE_EVENT_*`、`ERR_ITEM_INT_*`、`ERR_AUTO_PARTY_*` |
| — | `NOT_LEAVE_PARTY_REASON_*`（**注意：不是 ERR_ 前綴**） |
| 尾段 | `ERR_ACCOUNT_BLOCK_01..04`（LE1–LE4 帳號封鎖） |
| 哨兵 | `ERR_SENTINEL` |

**注意**：`NOT_LEAVE_PARTY_REASON_*` 是「離開隊伍的原因」而非錯誤，卻放在同一列舉裡。
`GetErrStr()` 對它的回傳是給客戶端顯示的句子。

> 重要陷阱：`ERR_ACCOUNT_BLOCK_01..04` 的順序在檔案中排列為 `03, 02, 04, 01`（原文如此），
> 因此**不能假設 ID 遞增對應語意**。必須逐條匯出。

### 5.4 新架構對映

```ts
export const NetError = {
  NET_OK: 0,
  ERR_UNKNOWN: 1,
  // ... 自動由 legacy 標頭檔匯出
} as const;
export type NetErrorId = number;
export const NetErrorMessages: Record<Locale, string[]> = { /* 由 6 份字串表匯入 */ };
```

---

## 6. 封包數量與實作規模（重寫工作量估算）

| 項目 | 舊系統 | 新系統（schema 宣告） |
|---|---|---|
| 客戶端 → 伺服器訊息 | 1302 | 1302 個 schema 定義 |
| 伺服器內部訊息 | 2061 | 2061 個 schema 定義 |
| `DECL_DATA` 結構 | 243 + 10 + 33 = **286** | 286 個共用 schema |
| `SERIALIZE_DEFINE_PUT` 實作 | 320 + 785 + 919 = **2024** | 由 schema 自動產生 |
| Stored procedure 呼叫點 | 1194 | 對應 repository 方法 |
| 錯誤碼 | 1406（TW） | 1406 + 6 語系字串 |

**樂觀估計**：schema 化後，2024 個手寫序列化函式變成**零手寫**（由 `struct()` 產生），
是整個重寫最大的效率來源。真正需要人工處理的是 3383 個訊息語意（多數是樣板）。

---

## 7. 公會 / 隊伍 / 房間的成員階級

從 `KUserGuildInfo::m_ucMemberShipGrade` 與 `Common/Room/*` 推得：

| 值 | 意義 | 出處 |
|---|---|---|
| 0 | 會員 | `GUILD_MEMBER_GRADE` 系列 |
| 1 | 副會長 | |
| 2 | 會長 | |

隊伍（Party）另有 `EPM_*` 系列事件管理：`EPM_PARTY_*` 28 個，
包含建立/邀請/接受/拒絕/踢除/改變隊長/離開/自動配對。

---

## 8. 訊息設計的三個「雷區」（重寫必看）

### 8.1 `#ifdef` 造成的「同一 ID 多種佈局」

同一個 `EGS_SELECT_UNIT_ACK`，在 `SERV_SELECT_UNIT_PACKET_DIVISION` 開/關時，
解序列化的目標型別不同（`KDBE_SELECT_UNIT_ACK` vs `KEGS_SELECT_UNIT_ACK`）。
**新實作必須在 `ProtoProfile` 中明確記錄每個旗標，並為每個 profile 產生一份 schema。**

### 8.2 `typedef` 造成的「隱形結構」

```cpp
typedef KPacketOK KEGS_CHECK_CHANNEL_CHANGE_ACK;
typedef UidType  KEGS_PARTY_CHANGE_HOST_REQ;
typedef u_short  KEGS_EXIST_FIRST_SELECT_UNIT_REWARD_NOT;
```

這些 `typedef` 定義在 `ClientPacket.h` 中（共數十個），
若用 regex 找 `DECL_PACKET` 會漏掉它們。**必須額外掃描 `typedef` 行**。

### 8.3 註解掉的訊息仍在 EventID 中佔位

`EventID_*.h` 中大量 `//#ifdef` 包住的 `_ENUM(...)` 行是**註解**，
但同一行被 enable 後就會佔一個 slot。因為 ID 是**位置相關**的，
任何新增/刪除/註解切換都會**位移之後所有 ID**。

> **這是 legacy 相容層最大的風險**：只要有 1 個 `#ifdef` 與原版不同，後面所有訊息 ID 全部錯位。
> 因此 TWHK_2014_03 的 `ProtoProfile` **必須以「編譯當時的實際旗標組合」凍結**，
> 並以「模擬展開後的 ID 表」作為唯一真相（建議產出一份 `eventid.ts` 常數檔並納入版本控制）。

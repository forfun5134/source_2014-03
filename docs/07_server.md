# 07 — 伺服器套件

本卷說明 `KncWX2Server/`（**6 個可執行檔**）的結構、執行緒模型、FSM 框架、
Proxy 路由，以及 TypeScript 重寫的對應設計。
（含客戶端 `X2` 在內，整個 solution 共 7 個執行檔。）

---

## 0. 六個伺服器可執行檔（+ 客戶端）

```
KncWX2Server/
 ├─ LoginServer/     LoginServer.exe     登入、帳號、公會、好友、個人商店代理
 ├─ ChannelServer/   ChannelServer.exe   頻道管理、排隊、DDoS 防護
 ├─ GameServer/      GameServer.exe      遊戲世界（村莊、房間、副本、PvP、戰場）
 ├─ CenterServer/    CenterServer.exe    跨伺服器協調（戰場、排行、配對資料）
 ├─ GlobalServer/    GlobalServer.exe    全服配對（PvP Match、AutoParty）、世界任務
 ├─ GameClient/      GameClient.exe      內部測試用「假客戶端」（機器人）
 └─ Common/                             共用：封包、事件、網路、FSM、DB 層
```

對應的專案檔（實測）：`CenterServer_2010.vcxproj`、`ChannelServer_2010.vcxproj`、
`GameClient_2010.vcxproj`、`GameServer_2010.vcxproj`、`GlobalServer_2010.vcxproj`、
`LoginServer_2010.vcxproj`。輸出皆為 `$(OutDir)$(ProjectName).exe`。

`KncWX2Server_2003.sln` / `X2Project_2010.sln`（後者 **29 個專案**，含 `KncTools` 等工具）。

### 0.1 伺服器種類列舉（`KBaseServer::EServerClass`）

```cpp
enum EServerClass {
    ESC_CENTER      = 1,
    ESC_LOGIN       = 2,
    ESC_GAME        = 3,
    ESC_CHANNEL     = 4,
    ESC_SIMULATION  = 5,
    ESC_GLOBAL      = 6,
};
```

### 0.2 版本列舉（`KBaseServer::VERSION_ENUM`）

```cpp
enum VERSION_ENUM {
    VE_INTERNAL   = 0,
    VE_OPEN_TEST  = 1,
    VE_SERVICE    = 2,
    VE_OPEN_TEST2 = 3,   // SERV_KR_OPEN_TEST2_VERSION
    VE_MAX,
};
```

`config_gs.ini` 內三個版本字串皆為 `V4.0313.3`，`config_gs_<TAG>.lua` 以 `Server:SetUseVersion(VE_SERVICE)` 選擇。

---

## 1. 執行模型：**三層執行緒**

這是全伺服器最重要的架構事實。

```
┌────────────────────────────────────────────────────────────┐
│  主執行緒（main / WinMain）                                  │
│  ├─ 建立 KBaseServer 子類                                   │
│  ├─ 初始化 Lua 環境、載入 100 個資料 Lua（64 在 ServerResource）│
│  ├─ DBLayer.Init()（ODBC 連線池）                            │
│  └─ 進入 KSimLayer 的 Run()                                 │
└────────────────────────────────────────────────────────────┘
             │
             ▼
┌────────────────────────────────────────────────────────────┐
│  SimLayer 執行緒（KSimLayer : KThread）                      │
│  while (true) {                                             │
│      WaitForSingleObject(m_hKillEvent, 1);   // ← 1 ms      │
│      Tick();                                                │
│  }                                                          │
└────────────────────────────────────────────────────────────┘
             │
             ▼
┌────────────────────────────────────────────────────────────┐
│  TR 工作執行緒池（KTRServer，預設 6 個）                      │
│  每個執行緒跑 KTRUser 的 FSM，處理進來的封包                   │
└────────────────────────────────────────────────────────────┘
```

### 1.1 `KSimLayer::Run()`（`Common/SimLayer.cpp:105`）

```cpp
void KSimLayer::Run() {
    START_LOG( clog, L"Enter Run()" );
    DWORD ret;
    while( true ) {
        ret = ::WaitForSingleObject( m_hKillEvent, 1 );   // 1 ms timeout
        if( ret == WAIT_OBJECT_0 ) break;                 // 收到停止訊號
        if( ret == WAIT_TIMEOUT ) Tick();
        else START_LOG( cout, L"*** WaitForSingleObject() - return : " << ret );
    }
}
```

⇒ **`Tick()` 每秒最多被呼叫 1,000 次**，但實際上不會（`WaitForSingleObject` 的精度約 1–15 ms）。
**沒有固定時間步長**，也沒有限制每 tick 的預算。

### 1.2 `KSimLayer::Tick()`（`Common/SimLayer.cpp:123`）

```cpp
void KSimLayer::Tick() {
    KActorManager::GetKObj()->Tick();     // 1) 所有 Actor（房間、使用者）
    KBaseServer::GetKObj()->Tick();       // 2) 伺服器本體（網路、定時器）
}
```

`KGSSimLayer::Tick()`（GameServer，`GameServer/GSSimLayer.cpp:1287-1381`）在其後**依序**追加。
該區間內一共有 **16 個呼叫點**，分成三類：

| 類別 | 數量 | 說明 |
|---|---|---|
| `Xxx()->Tick()` 呼叫 | **14**（含第 1 項 `KSimLayer::Tick()` 本身） | 真正的子系統 tick |
| 非 Tick 的**定時**動作 | **2** | XTRAP 重載（120 s）、異常原因回報（3,600 s） |
| ⇒ 扣除第 1 項後的「追加」 | **15** | 13 個 Tick + 2 個定時 |

⚠️ 其中 **3 項在 TWHK 服務版根本不存在（巨集未定義）** ⇒ **實際生效 12 項**
（11 個追加 Tick + 1 個定時回報）。必須逐項標明，否則重寫時會多做或少做：

| # | 呼叫 | 巨集條件 | TWHK 服務版 | 週期 |
|---|---|---|---|---|
| 1 | `KSimLayer::Tick()` | — | ✅ | 每 tick |
| 2 | `SiKBillManager()->Tick()` | `SERV_GLOBAL_BILLING` | ✅（`ServerDefine.h:4613`） | 每 tick |
| 3 | `SiKGASHBillingTCPManager()->Tick()` | + `SERV_COUNTRY_TW` | ✅（TW 專屬分支） | 每 tick |
| 4 | XTRAP 地圖重載 | `SERV_USE_XTRAP` **且** `SERV_XTRAP_MAP_LOADING_AUTOMATION` | ❌ **只在 `ServerDefine_US.h:13/18`** | 120 秒 |
| 5 | `SiKProxyManager()->Tick()` | — | ✅ | 每 tick |
| 6 | `SiKReleaseTickManager()->Tick()` | `SERV_CHANGE_EVENT_INFO_SCRIPT_TO_DB` | ❌ **全 repo 未定義** | 每 tick |
| 7 | `SiKGameEventManager()->Tick()` | — | ✅ | 每 tick |
| 8 | `SiKAbuserLogManager()->Tick()` | — | ✅ | 每 tick |
| 9 | `SiKStringFilterManager()->Tick()` | `SERV_STRING_FILTER_USING_DB` | ❌ **全 repo 未定義**（JP 檔內是註解） | 每 tick |
| 10 | **`SiKPartyManager()->Tick()`** | **`#ifdef SERV_CHANNEL_PARTY` → `#else`** | ✅ **反向邏輯，見下** | 每 tick |
| 11 | `SiKChannelManager()->Tick()` | — | ✅ | 每 tick |
| 12 | 異常原因回報 `SendToDBAbnormalReason()` | `ABNORMAL_REASON` | ✅（`ServerDefine.h:51`） | 3,600 秒 |
| 13 | `SiKHackingProtectionManager()->Tick()` | `SERV_HACKING_TOOL_LIST` | ✅（`:187`） | 每 tick |
| 14 | `SiKMornitoringManager()->Tick_GSSimLayer()` | `SERV_MORNITORING` + 執行期旗標 `IsConnectionMornitoringEnable()` | ✅（`:530`） | 每 tick |
| 15 | `SiKPacketMornitoring()->Tick()` | `SERV_SIMLAYER_TICK_PERFORMANCE_CHECK` | ✅（`:1565`） | 每 tick |
| 16 | `SiKEventDelaySystemManager()->Tick()` | `SERV_OPEN_RANDOM_CUBE_DELAY_SYSTEM` | ✅（`:2106`） | 每 tick |

（表列 1–16 是**原始碼中的出現順序**。#4/#6/#9 在 TWHK 不存在 ⇒
生效的是 #2/#3/#5/#7/#8/#10/#11/#12/#13/#14/#15/#16，共 **12 項**
＝ 11 個追加 Tick + #12 的 3,600 秒定時回報。）

⚠️ **#10 是本檔案最容易寫錯的一行 —— 巨集是「反向」的**：

```cpp
#ifdef SERV_CHANNEL_PARTY
    // ← 這裡是空的！什麼都不做
#else
    SiKPartyManager()->Tick();
#endif
```

也就是說 **`SERV_CHANNEL_PARTY` 已定義（`ServerDefine.h:201`，服務版啟用）時，
GameServer 反而「不」執行 `SiKPartyManager::Tick()`** —— 因為隊伍管理已搬到 **CenterServer**
（`CenterServer/CnPartyUser.h:15`、`CnRoomManager.cpp:337`、`CnServer.cpp:189/316`、
`CnUser.cpp:190` 都用同一個巨集）。

⇒ **重寫時必須把 `PartyManager` 放在 CenterServer，不是 GameServer。**
判讀方式：讀 `#ifdef` 的 `#else` 分支，不要只看縮排。

⚠️ **#4 / #6 / #9 是「看起來有、其實沒有」的三項**：
它們的巨集在 TWHK 編譯組態下**根本沒有定義**，所以整段程式碼不存在。
若照著 `GSSimLayer.cpp` 的原文抄進新系統，會多出三個空轉子系統
（XTRAP 重載每 120 秒白跑一次、`ReleaseTickManager` 每 tick 白鎖一次、字串過濾每 tick 白檢查一次）。
`SERV_COUNTRY_TW` 也不在 `KncWX2Server` 的任何 `.vcxproj` 裡 ——
伺服器端是在 `ServerDefine.h:4570-4575` 的 `SERV_INT_INTERNAL` 區塊
或外部建置命令列給的；**repo 內的伺服器 `.vcxproj` 沒有任何 `PreprocessorDefinitions` 帶 `SERV_COUNTRY_*`**
（只有客戶端側 `KTDXLIB_2010.vcxproj:842/1372/1435/1609` 有 `SERV_COUNTRY_TW`）。

⇒ **新架構必須保留「1 ms 級別的 tick 頻率」語意**：
遊戲邏輯（房間 FSM、使用者 FSM）是「**每 tick 都可能推進**」，
不是「每 16 ms 推進一次」。若改成 60 Hz，某些計時（如 1 ms 級的攻擊判定視窗）會失真。

**建議**：新架構用 **1,000 Hz 的邏輯 tick**（`setInterval(…, 1)` 不可靠，
改用 `performance.now()` 驅動的固定步長迴圈，一次跑 N 個 1 ms 步），
渲染/網路各自獨立節奏。

**`Tick()` 的內部順序（`Common/ActorManager.cpp:60-100`）—— 有硬性約束**：

```cpp
void KActorManager::Tick() {
    ForEach( boost::bind( &KActor::Tick, _1 ) );   // 1) 送事件給每個 Actor
    { lock(m_csDel); 刪除 m_vecDelReserved; }      // 2) 先刪除
    { lock(m_csAdd); 加入 m_vecAddAct;      }      // 3) 再新增
    // 註解原文：「必須在步驟 1. 之後，這樣 delete / insert 才不會邊走訪邊改」
}
```

⇒ **(a) 新增/刪除一律延後到下一輪**，走訪期間容器不會變動；
**(b) 同一輪內「先刪後增」**，所以「刪掉 A 再新增 A'（同 UID）」是安全的。
重寫時若用 `Map` 直接迭代並就地刪除，會踩到行為差異（新 Actor 當輪就被 tick）。
`ForEach` 本身在整個走訪期間持有 `m_csAct`（`ActorManager.cpp:95-99`），
所以 **Actor 的 `Tick()` 內部不能再 `Add`/`Delete` 自己**（會死鎖）。

**`KActor::Tick()` 實際做的事**：`KActor` 只繼承 `KSession`（`Common/Actor.h:9`），
所以 tick 鏈是 `KSession::Tick()` → `KPerformer::Tick()`（`Performer.cpp:44-64`）：
**把事件佇列整個抽乾**（`while(GetKEvent(spEvent)) ProcessEvent(spEvent);`），
然後才做 destroy-reserved / 心跳檢查。⇒ **一個 Actor 在一輪 tick 內處理完它所有的待辦事件**，
不是「每 tick 只處理一個」。佇列是 `std::queue` + `CRITICAL_SECTION`
（`Performer.h:81-82`），且每輪會記錄歷史最大深度 `m_kMaxQueueSize`。

### 1.3 TR 執行緒池（`GameServer/TRServer.h`）

```cpp
class KTRThreadManager : public KThreadManager {
    virtual KThread* CreateThread();
};

class KTRServer { /* … */ };
```

- `TRServer:TRWorkerThreadCount(6)`（`config_gs_TW_SERVICE.lua`）
- 底層 `TRIOCP`（IOCP）+ `TRWorkerThread` + `TRSubThread`
- 每個進來的連線 → `KTRUser`，綁到某個工作執行緒，跑 `TRUserFSM`
- `KTRUser::ENUM_TICKS { CONNECT_TICK, HB_TICK }`（心跳用 `::GetTickCount()`）

### 1.4 WebGPU/TS 對應

| 舊 | 新 |
|---|---|
| `KSimLayer` 1 ms `WaitForSingleObject` | 固定步長邏輯迴圈（Bun 的 `setImmediate` + 累加器） |
| `KTRServer` IOCP + 6 執行緒 | Bun 的 `socket` / `node:net`（單執行緒事件迴圈）+ `Worker` 分片 |
| `KLocker` / `KncCriticalSection` | 單執行緒即無需鎖；跨 Worker 用 `SharedArrayBuffer` + `Atomics` |
| `KActorManager::Tick()` 線性走訪 | 同上（Actor 數量在單一 GameServer 是數百） |

⚠️ **關鍵效能風險**：舊架構「1 ms tick × 全 Actor 線性走訪」在 TS 下會很慢
（JS 每 tick 有固定開銷）。必須改成「**事件驅動 + 定時器堆**」：
用 `Set<Actor>` + 小型二叉堆管理「下次需要 tick 的時間」，
只有真的需要更新的 Actor 才進迴圈。

---

## 2. `KBaseServer`（所有伺服器的共同基底）

`Common/BaseServer.h`（367 行）/ `.cpp`（937 行）。

```cpp
class KBaseServer : public KPerformer {
public:
    virtual bool Init();
    virtual void RegToLua();
    virtual void Run( bool bRunInterpreter );
    virtual void ShutDown();
    virtual bool DestroyAllSession() = 0;
    virtual void Tick();
    virtual void OnServerReadyComplete();

    // 版本
    void SetUseVersion( int iVersionEnum );

    // 伺服器身份
    int  GetServerGroupID();  void SetServerGroupID( int );
    int  GetServerClass();    void SetServerClass( int );
    void SetServerInfo( const KServerInfo& );

    // 容量
    int  GetMaxUser();  void SetMaxUser( int );      // 或 SERV_REALTIME_MAX_USER

    // 對外 IP（SERV_PRIVATE_IP_SERVER_NETWORKING）
    void SetPublicIP( const std::wstring& );
    void SetPrivateIP( const std::wstring& );

    // 心跳 / 郵件清單
    void SetMailingList( const char* );
    void SetShutDownWait( DWORD dwWait );

    // 送往各 DB 的樣板方法
    template <class T> void SendToAccountDB( unsigned short usEventID, const T& data );
    template <class T> void SendToLogDB( unsigned short usEventID, const T& data );
    template <class T> void SendToEventDB( unsigned short usEventID, const T& data );

    // 啟動完成旗標
    bool GetServerReady();  void SetServerReady( bool );

    UidType GetFirstActorKey();
};
```

### 2.1 啟動順序（由 `config_gs_*.lua` 反推）

```
1. 讀 config_gs.ini（版本、韓文訊息字串）
2. 解析命令列參數（SetCmdArgs）
3. 執行 config_gs_<REGION>_<ENV>.lua
     ├─ Server:SetUseVersion(VE_SERVICE)
     ├─ Server:SetMailingList("…")
     ├─ Server:SetShutDownWait(60*1000)
     ├─ TRServer:TRWorkerThreadCount(6)
     ├─ NetLayer:SetCheckSequenceNum(true)
     ├─ NetLayer:SetPacketAuthFailLimit(100)
     ├─ SimLayer:SetUseKogOTP(true)
     ├─ SimLayer:SetPublisherBillingConnectType(PBCT_DB)
     └─ Server:SetHackShieldHSBFilePath("…\X2.hsb")
4. DBLayer.Init()（ODBC 連線）
5. KSimLayer 啟動（新執行緒）
6. KBaseServer::Authenticate(10000)   ← 對 CenterServer 註冊（10 秒逾時）
7. NetLayer::Init()（開始監聽）
8. SetTagVersion()
9. SetServerReady(true) → OnServerReadyComplete()
```

### 2.2 關閉順序（`KGSSimLayer::ShutDown`，`GSSimLayer.cpp:1382+`）

**先關計費與事件，再逐一 `ReleaseInstance()` 所有單例**：

```cpp
KSimLayer::ShutDown();
SiKBillManager()->ReleaseInstance();
KGameEventManager::ReleaseInstance();
KGameEventScriptManager::ReleaseInstance();
KTrainingCenterTable::ReleaseInstance();
CXSLSkillTree::ReleaseInstance();
CXSLQuestManager::ReleaseInstance();
CXSLCheckSumManager::ReleaseInstance();
KStatTable::ReleaseInstance();
KExpTable::ReleaseInstance();
KRoomListManager::ReleaseInstance();
CXSLDungeonManager::ReleaseInstance();
CXSLUnitManager::ReleaseInstance();
CXSLRandomItemManager::ReleaseInstance();
CXSLManufactureItemManager::ReleaseInstance();
CXSLResolveItemManager::ReleaseInstance();
CXSLEnchantItemManager::ReleaseInstance();
CXSLSocketItem::ReleaseInstance();
CXSLCashItemManager::ReleaseInstance();
CXSLAttribEnchantItem::ReleaseInstance();
KRewardTable::ReleaseInstance();
KRecommendUserTable::ReleaseInstance();
CXSLItemManager::ReleaseInstance();
CXSLMapData::ReleaseInstance();
KSpiritTable::ReleaseInstance();
CXSLTitleManager::ReleaseInstance();
KProxyManager::ReleaseInstance();
CXSLStringFilter::ReleaseInstance();
KAbuserLogManager::ReleaseInstance();
KGameSysVal::ReleaseInstance();
KGSRankingManager::ReleaseInstance();
KPartyManager::ReleaseInstance();
KTutorialManager::ReleaseInstance();
KPVPLobbyManager::ReleaseInstance();
KChannelManager::ReleaseInstance();
CXSLGuildManager::ReleaseInstance();
CXSLPetManager::ReleaseInstance();
KPvpMatchManager::ReleaseInstance();
KHackingProtectionManager::ReleaseInstance();
```

⚠️ **順序隱含依賴**：`CXSLItemManager` 必須在 `CXSLEnchantItemManager` 之後
（附魔依賴道具），`KProxyManager` 必須最後（它還可能收到其他單例的事件）。

⇒ **TS 版**：用「**依賴圖 + 拓撲排序關閉**」，不要手寫順序。
（或更簡單：全部改成 `Symbol.dispose` / `using`，由 scope 結束自動逆序關閉。）

---

## 3. FSM 框架

伺服器的所有「有狀態的實體」都是 FSM：房間、使用者、交易、個人商店、配對、自動組隊。

### 3.1 檔案模式

每個 FSM 有 4 個檔案：

```
<Name>FSM.h              類別宣告（繼承 KBaseFSM_MT）
<Name>FSM.cpp            實作
<Name>FSMInput_def.h     輸入事件列舉（_ENUM 巨集）
<Name>FSMState_def.h     狀態列舉（_ENUM 巨集）
```

### 3.2 `_def.h` 巨集技巧

```cpp
// RoomFSMState_def.h
#ifdef __NEVER_DEFINED_MACRO__
#define _ENUM(VAL) VAL,
enum {
#endif

_ENUM( STATE_ZERO_NO_USE )
_ENUM( S_INIT )
_ENUM( S_CLOSE )
_ENUM( S_WAIT )
_ENUM( S_TIME_COUNT )
_ENUM( S_LOAD )
_ENUM( S_PLAY )
_ENUM( S_RESULT )
_ENUM( S_RETURN_TO_FIELD )
_ENUM( S_WAIT_FOR_DEFENCE )
_ENUM( STATE_SENTINEL )

#ifdef __NEVER_DEFINED_MACRO__
};
#undef _ENUM
#endif
```

⚠️ `__NEVER_DEFINED_MACRO__` **永遠不會被定義** ⇒ 這個檔案本身**不產生任何程式碼**。
實際使用時由 `FSM.h` 先 `#define _ENUM(V) ...` 再 `#include` 該檔案，
展開成三種表：**列舉值、狀態名字串、狀態處理函式指標陣列**。

> 這與 `EventID_*.h` 的手法完全相同（見 `03_packets.md` §2.1）—— 整個專案都靠這個技巧做「單一來源、多種展開」。

`STATE_ZERO_NO_USE` 的存在是為了讓 `S_INIT = 1`（0 保留給「未初始化」）。
`STATE_SENTINEL` 是最後一個，作為陣列長度。

### 3.3 各 FSM 的狀態（實測完整清單）

| FSM | 狀態 | 輸入 |
|---|---|---|
| **`BaseRoomFSM`** | `S_INIT`, `S_CLOSE`, `S_WAIT` | — |
| **`RoomFSM`** | `S_INIT`, `S_CLOSE`, `S_WAIT`, `S_TIME_COUNT`, `S_LOAD`, `S_PLAY`, `S_RESULT`, `S_RETURN_TO_FIELD`, `S_WAIT_FOR_DEFENCE` | `I_TO_INIT`, `I_TO_CLOSE`, `I_TO_WAIT`, `I_TO_TIME_COUNT`, `I_TO_LOAD`, `I_TO_PLAY`, `I_TO_RESULT`, `I_TO_RETURN_TO_FIELD`, `I_TO_WAIT_FOR_DEFENCE` |
| **`RoomUserFSM`** | `S_INIT`, `S_LOAD`, `S_PLAY`, `S_RESULT` | — |
| **`PersonalShopFSM`** | `S_INIT`, `S_CLOSE`, `S_WAIT`, `S_SHOP`, `S_STOP_SALE` | — |
| **`TradeFSM`** | `S_INIT`, `S_CLOSE`, `S_WAIT`, `S_CONFIRM`, `S_DB_UPDATE` | — |
| **`FieldFSM`** | `S_INIT`, `S_CLOSE`, `S_WAIT` | `I_TO_INIT`, `I_TO_CLOSE`, `I_TO_WAIT` |
| **`TRUserFSM`** | `STATE_REGISTERING`, `STATE_REGISTERED` | — |
| **`AutoPartyFSM`** / **`AutoPartyUserFSM`** | （GlobalServer） | — |
| **`MatchFSM`** / **`MatchUserFSM`** | （GlobalServer） | — |

**`RoomFSM` 的語意（副本/房間生命週期）**：

```
S_INIT ──I_TO_LOAD──► S_LOAD ──► S_PLAY ──► S_RESULT ──► S_CLOSE
                │                    │
                │                    └─I_TO_RETURN_TO_FIELD──► S_CLOSE
                └─I_TO_TIME_COUNT──► S_TIME_COUNT ──► S_PLAY     （戰場倒數）
                                     S_WAIT_FOR_DEFENCE ──► S_PLAY （守護副本）
                                     S_WAIT（等待玩家）
```

**`TradeFSM`（交易）**：`S_WAIT` → `S_CONFIRM`（雙方鎖定）→ `S_DB_UPDATE`（寫 DB）→ `S_CLOSE`。
⇒ **交易的原子性靠 FSM 的 `S_DB_UPDATE` 狀態**，不是資料庫交易。

### 3.4 FSM 巨集

```cpp
#define DeclareFSM_MT          // 多執行緒版（有鎖）
#define DeclareFSM_ST          // 單執行緒版
```

`KTRUser` 用 `DeclareFSM_MT`（因為跨 TR 工作執行緒）。

### 3.5 TS 重寫

```ts
// 狀態 = 純函式 (state, input) => nextState + effects
type FsmDef<S extends string, I extends string> = {
  initial: S;
  transitions: Record<S, Partial<Record<I, S>>>;
  onEnter?: Partial<Record<S, (ctx) => void>>;
  onExit?: Partial<Record<S, (ctx) => void>>;
};

class Fsm<S extends string, I extends string> {
  constructor(private def: FsmDef<S, I>, private ctx: unknown) {}
  private state = this.def.initial;
  send(input: I) {
    const next = this.def.transitions[this.state]?.[input];
    if (!next) return false;              // 未定義的轉移 = 忽略（與舊版一致）
    this.def.onExit?.[this.state]?.(this.ctx);
    this.state = next;
    this.def.onEnter?.[next]?.(this.ctx);
    return true;
  }
  get current() { return this.state; }
}
```

**與舊版的語意差異**：舊版 FSM 有「**輸入佇列**」（`PostEvent` 排隊後在 tick 內處理），
不是同步轉移。新架構若需要完全一致，應加上 `queue: I[]` 並在 tick 時 `drain()`。

### 3.6 FSM 的自動產生

`_def.h` 的 `_ENUM` 清單是**機械可讀的**：

```ts
// tools/gen-fsm.ts
// 讀 *_FSMState_def.h 與 *_FSMInput_def.h
// 產生 fsm/<name>.ts：
export const RoomFsm = defineFsm({
  initial: 'INIT',
  states: ['INIT','CLOSE','WAIT','TIME_COUNT','LOAD','PLAY','RESULT','RETURN_TO_FIELD','WAIT_FOR_DEFENCE'],
  inputs: ['TO_INIT','TO_CLOSE','TO_WAIT','TO_TIME_COUNT','TO_LOAD','TO_PLAY','TO_RESULT','TO_RETURN_TO_FIELD','TO_WAIT_FOR_DEFENCE'],
  transitions: { /* 手動填（轉移表在 .cpp 內，用巨集展開） */ },
});
```

⚠️ **轉移邏輯本身在 `.cpp` 內**（`RoomFSM.cpp` 用 `ON_##state` 巨集），無法自動抽取 ⇒ 需人工翻譯。

---

## 4. Actor / Proxy 架構

### 4.1 `KSimObject`

```cpp
class KSimObject : public boost::enable_shared_from_this<KSimObject>, public boost::noncopyable {
    const std::wstring& GetName() const;
    UidType GetUID() const;  void SetUID( UidType );
    int GetRefCount() const;
    template <class T> boost::shared_ptr<T> GetThisPtr();
protected:
    std::wstring m_strName;
    UidType      m_nUID;
};
```

⇒ 所有「有 UID 的東西」都是 `KSimObject`：房間、使用者、Proxy。

### 4.2 `KActorProxy`（跨伺服器的連線）

```cpp
class KActorProxy : public KSession {
    void SetHwnd( HWND );                          // 收到事件時投遞到哪個視窗
    void SetSendMsgCallBack( SEND_MSG_FUNC );
    int  ConnectNAuth( const WCHAR* pIP, int port, const KEvent&, DWORD timeout );

    void SetClassID( int );     // 事件分派用的 class id
    void SetServerMsgID( UINT );
    void SetLoad( int );        // 負載（用於選擇伺服器）
    void SetServerUID( UidType );
protected:
    void PostEvent( KEvent* );  // 投遞 Win32 訊息 或 加入佇列
};
```

**「事件」有兩種到達方式**（`m_bThrowWinMsg`）：

| 模式 | 行為 |
|---|---|
| `m_bThrowWinMsg = true` | `PostMessage(HWND, WM_USER+kClassID, ...)` → 在視窗訊息迴圈處理 |
| `false` | 加入佇列 → 在 `Tick()` 內處理（**較安全**，不會重入） |

⇒ **這是「伺服器也有訊息迴圈」的證據**：伺服器 GUI 是一個 Win32 視窗
（`SetHwnd` + `MsgProc`），事件可以走訊息或佇列。

**TS 版**：全部改成佇列 + 幀邊界 flush（不用「訊息」概念）。

### 4.3 Proxy 種類（各伺服器間的通訊端）

| Proxy | 方向 | 用途 |
|---|---|---|
| `KLoginProxy`（GameServer） | GS → LoginServer | 帳號驗證、踢人、公會查詢 |
| `KChannelLoginProxy`（ChannelServer） | CS → LoginServer | 同上 |
| `KCnProxy`（CenterServer） | 各伺服器 → CenterServer | 註冊、跨服事件 |
| `KGlobalProxy`（GameServer） | GS → GlobalServer | 配對請求 |
| `KGSProxy`（LoginServer） | LoginServer → GameServer | 使用者進入遊戲、踢人 |
| `KProxyManager` | 管理所有 Proxy 的集合 | `SiKProxyManager()->Tick()` |

**「Proxy」= 一個持久 TCP 連線 + 一套事件路由**。
事件編號就是 `EventID_Server.h` 的 `ERM_*` / `EGB_*` / `EPM_*`（見 `03_packets.md`）。

---

## 5. 路由與分派

（完整路由表見 `03_packets.md` §3；此處只列與伺服器結構相關的部分。）

### 5.1 `PC_*`（程序代號）

```
PC_PROXY        0x01    各種 Proxy 連線
PC_USER         0x02    使用者連線
PC_CHARACTER    0x03    角色
PC_SERVER       0x04    伺服器對伺服器
PC_ROOM         0x05    房間
PC_ACCOUNT_DB   0x06    AccountDB
PC_GAME_DB      0x07    GameDB
PC_LOG_DB       0x08    LogDB
PC_SMS_DB       0x09    SMS DB
PC_NX_WEB       0x0A    Nexon Web API
PC_NX_AUTH      0x0B    Nexon 認證
PC_PARTY        0x0C    組隊
PC_BILLING      0x0D/0x0E
PC_MATCH        0x0F    配對
PC_NX_SOAP      0x10    Nexon SOAP
PC_AUTO_PARTY   0x11
PC_GAME_DB_2ND  0x12    第二遊戲 DB
PC_LOG_DB_2ND   0x13
PC_GMTOOL       0x14
PC_CHAT_LOG     0x15
PC_KOG_BILLING  0x51-56
PC_AS_OTP       0x71    Asiasoft OTP
PC_GIANT        0x83-87  中國巨人網路
PC_ID_PCBANG    0x90    印尼網咖
PC_EVENT_DB     0x91
PC_SCRIPT_DB    0x92
PC_JP_RELAY     0xA0    日本中繼
```

### 5.2 `SC_*`（伺服器類別）

```
SC_CLIENT     0x100
SC_GAME       0x200
SC_CENTER     0x300
SC_CHANNEL    0x400
SC_LOGIN      0x500
SC_SIMULATION 0x600
SC_GLOBAL     0x700
mask          0xF00
ST_SAME_SERV_GROUP 0x1000   ← 同一伺服器群組旗標
```

分派邏輯在 `KNetLayer::Dispatch`：

```cpp
if (CompareServerLevel(dest, myLevel) == 0 || dest == 0)
    switch (dest & PC_MASK) { ... }   // 本地處理
else
    // 透過 Proxy 轉發
```

### 5.3 命名路由常數（實測）

| 常數 | 值 | 意思 |
|---|---|---|
| `PI_GS_PROXY` | 0x101 | GameServer 的 Proxy 通道 |
| `PI_GS_USER` | 0x202 | GameServer 的使用者 |
| `PI_GS_SERVER_SAME` | 0x1204 | 同群組的 GameServer |
| `PI_CN_USER` | 0x302 | CenterServer 的使用者 |
| `PI_CN_ROOM` | 0x305 | CenterServer 的房間 |
| `PI_CHANNEL_USER` | 0x402 | Channel 使用者 |
| `PI_LOGIN_USER` | 0x502 | Login 使用者 |
| `PI_GLOBAL_SERVER` | 0x704 | GlobalServer |

---

## 6. 各伺服器職責

### 6.1 `GameServer`（最大，149 個 `.cpp`）

**模組清單（依檔名，~130 個 `.h`）**：

| 群組 | 檔案 |
|---|---|
| **核心** | `GameServer`、`GSSimLayer`、`GSNetLayer`、`TRServer`、`TRUser`、`TRUserManager`、`TRIOCP`、`TRIOThread`、`TRSubThread`、`TRWorkerThread`、`TROThread` |
| **使用者** | `GSUser`、`UserManager`、`UserUnitManager`、`UserSkillTree`、`UserInventory`、`UserEDManager`、`UserQuestManager`、`UserTitleManager`、`UserStatManager`(推)、`UserSpiritManager`、`UserTutorialInfo`、`UserGameOption`、`UserLogManager`、`UserStatistics` |
| **使用者子系統** | `GSUserDungeon`、`GSUserPvp`、`GSUserBattleField`、`GSUserField`、`GSUserGuild`、`GSUserParty`、`GSUserNewParty`、`GSUserAutoParty`、`GSUserMatch`、`GSUserPet`、`GSUserRidingPet`、`GSUserRelationship`、`GSUserLetter`、`GSUserMessenger`、`GSUserCashShop`、`GSUserPersonalShop`、`GSUserTrade`、`GSUserSecurity`、`GSUserSession`、`GSUserRoomCommon`、`GSUserGameCommon`、`GSUserGiant`、`GSUserAdminCheat` |
| **房間** | `Field`、`FieldManager`、`FieldUser`、`FieldUserManager`、`FieldFSM`、`GSBattleFieldRoom`、`RoomList`、`RoomListManager`、`GSWeddingHall`、`WeddingHallListManager` |
| **PVP** | `PVPList`、`PVPLobbyManager`、`UserPvpManager`、`GSHenirRanking` |
| **配對** | `BattleFieldList`、`BattleFieldListManager`、`GSAutoPartyManager` |
| **委託 / FSM** | `TRUserFSM`、`FieldFSM`、`RoomFSM`、`RoomUserFSM`、`TradeFSM`、`PersonalShopFSM` |
| **DB 執行緒** | `GSAccountDBThread`、`GSGameDBThread`、`GSGameDBThread2nd`、`GSLogDBThread`、`GSLogDBThread2nd`、`GSEventDBThread`、`GSSMSDBThread`、`GSScriptDBThread`、`GSRelayDBThread`、`GSBillingDBThread`、`GSNXWebDBThread` |
| **計費** | `BillManager`、`BillingScriptManager`、`NexonBilling`、`NexonBillingManager`、`NexonBillingTCP`、`NexonBillingTCPManager`、`NexonBillingTCPPacket`、`NexonBillingTCP_def`、`NexonBillingOrder_def`、`NexonSOAP`、`NexonSOAPManager`、`NexonSOAP_def` |
| **管理 / 維運** | `GSScriptRefreshManager`、`GSScriptRefreshThread`、`GSChatLogDBThread`、`UserHackingManager`、`UserCheatManager`、`UserAbuserManager`、`AntiAddictionManager`、`BlackList`、`CompanyIPTable`、`CorruptionMonitor`、`RecommendUserTable`、`RobotTestManager`、`TutorialManager` |
| **其他** | `ChannelManager`、`ChannelingUserManager`、`CharLog`、`ClientScriptManager`、`ComeBackUserManager`、`CSPacket`、`GlobalProxy`、`Inventory`、`InventoryItem`、`InventoryLocker`、`ItemQuantityVariation`、`LoginProxy`、`NewPartyListManager`、`PersonalShopItemList`、`RewardTable`、`SectorID`、`ServerSNMaker`、`SpiritTable`、`SquareList`、`StatTable`、`TempInventory`、`TrainingCenterTable`、`UserAccountQuestManager`、`UserCashInventory`、`UserDungeonManager`、`UserEventManager`、`UserGuildManager`、`UserJumpingCharacterManager`、`UserLetterBox`、`UserLocalRankingInfo`、`UserPartyManager`、`UserPcBangManager`、`UserPersonalShopManager`、`UserPetManager`、`UserRankingManager`、`UserRecommendManager`、`UserRelationshipManager`、`UserRidingPetManager`、`UserSecurityManager`、`UserServerBuff`、`UserServerBuffManager`、`UserUnitSelectRewardManager`、`UserWishList`、`GSWorldMissionManager`、`GSGlobalMissionManager`、`GSContentManager`、`GSFieldBossManager`、`GSRankingManager`、`GSLocalRankingManager`、`XSLXmlParser`、`resource` |

**⇒ 這是重寫的最大單體**。實務上必須按「子系統」切成獨立模組（見 §10）。

### 6.2 `LoginServer`

| 職責 | 檔案 |
|---|---|
| 登入 / 認證 | `LoginServer`、`LoginUser`、`UserList`、`NexonAuth*`、`NexonBillingAuth*`、`DLLManager` |
| **公會**（在 LoginServer！） | `Guild`、`GuildManager`、`GuildBoardManager`、`GuildSkillTree`、`GuildAd` |
| 房間 | `LoginBaseRoom`、`LoginRoomManager`、`PersonalShopAgency`、`PersonalShopItem`、`PersonalShopItemManager` |
| 封鎖 | `AccountBlockManager` |
| 排行 | `RankingManager`、`HenirRanking`、`LoginLocalRankingManager`、`ServerCCUManager` |
| 婚禮 | `WeddingHallManager` |
| 活動 | `RandomItemEventManager` |
| 其他 | `BuffManager`、`LoginRMEventProcess`（右鍵選單事件） |
| DB 執行緒 | `LoginAccountDBThread`、`LoginBillingDBThread`、`LoginGameDBThread`、`LoginLogDBThread`、`LoginNXWebDBThread`、`LoginSMSDBThread` |
| 腳本 | `LoginScriptRefreshManager`、`LoginScriptRefreshThread` |

⚠️ **公會在 LoginServer 而非 GameServer**：因為公會是「跨伺服器」的資料，
且必須在進入遊戲前就可用（登入時顯示公會名）。

### 6.3 `ChannelServer`

`CCUToolManager`、`WaitQueueManager`（排隊）、`DDOSGuardSimulator`、
`MachineBlockManager`（機器封鎖）、`UserHackingManager`、`UserSecurityManager`、
`ChannelAccountDBThread`、`ChannelLogDBThread`、`ChannelSMSDBThread`、
`ChannelLoginProxy`、`ChannelNetLayer`、`ChannelSimLayer`、`ChannelServer`、`ChannelUser`。

⇒ **ChannelServer 是「容量與防護層」**，不處理遊戲邏輯。
`WaitQueueManager` 是「伺服器滿載時排隊」，`DDOSGuardSimulator` 是壓測工具。

### 6.4 `CenterServer`

| 檔案 | 職責 |
|---|---|
| `CnProxy`、`CnNetLayer`、`CnSimLayer` | 核心 |
| `BattleFieldGameManager`、`BattleFieldManager`、`BattleFieldMonsterManager`、`BattleFieldParty`、`BattleFieldRoom`、`BattleFieldUserManager` | **戰場（跨 GameServer）** |
| `BadAttitudeManager`、`BadAttitudeTable` | 不良行為 |
| `CnHackingCheckManager` | 外掛檢查（中國） |
| `CnAccountDBThread`、`CnGameDBThread`、`CnLogDBThread`、`CnEventDBThread` | DB |
| `CnBaseRoom` | 房間基底 |

⇒ **CenterServer 的獨特職責是「跨 GameServer 的戰場」**：多個 GameServer 的玩家
被拉到同一個「戰場」實例，由 CenterServer 協調。

### 6.5 `GlobalServer`

| 檔案 | 職責 |
|---|---|
| `GlobalServer`、`GlobalSimLayer`、`GlobalNetLayer` | 核心 |
| **配對** | `Match`、`MatchFSM`、`MatchUser`、`MatchUserFSM`、`MatchUserManager`、`MatchUserWaitList`、`MatchMakingManager`、`PvpMatchScriptManager` |
| **自動組隊** | `AutoParty`、`AutoPartyFSM`、`AutoPartyUser`、`AutoPartyUserFSM`、`AutoPartyUserManager`、`AutoPartyUserWaitList`、`AutoPartyMakingManager`、`AutoPartyMakingProcess` |
| **世界任務** | `WorldMissionManager`、`GlobalMissionManager` |
| **其他** | `ServerSNManager`、`ServerSNMaker`、`FieldBossManager`、`GlobalUser`、`GlobalUserList`、`GlobalServerCCUManager`、`BlockListManager`、`BlockData` |
| DB | `GlobalAccountDBThread`、`GlobalGameDBThread`、`GlobalLogDBThread`、`GlobalEventDBThread`、`GlobalSMSDBThread` |

⇒ **GlobalServer = 跨所有伺服器的「配對中心」**：PvP 配對、自動組隊、世界任務。

### 6.6 `GameClient`（內部測試客戶端）

「假客戶端」—— 用伺服器端的程式碼模擬 1 個或多個玩家連線，用於壓測。
新架構可以用 Playwright / 無頭 WebGPU 或純封包腳本取代。

---

## 7. 網路層（`NetLayer` / `Socket`）

### 7.1 檔案

```
Common/
 ├─ NetLayer.h/.cpp        監聽、分派、驗證
 ├─ Socket/
 │   ├─ Accepter.h/.cpp    接受連線
 │   ├─ Connector.h/.cpp   主動連線（Proxy）
 │   ├─ KSkTRUser.h/.cpp   TRUser 的 socket 包裝
 │   └─ ...
 ├─ SimLayer.h/.cpp        主 tick 迴圈
 ├─ BaseServer.h/.cpp
 └─ DBLayer.h/.cpp
```

### 7.2 記錄框與安全（詳見 `02_protocol.md`）

```
每一筆記錄：
  SPI(4) + Seq(4) + IV(8) + DES-CBC(payload) + ICV(10)
                            ↑                    ↑
                     pad 1..n + padLen      HMAC-MD5 截斷
```

- `MAX_PACKET_SIZE 32768`（`Common/Socket/Overlapped.h:3`）
- 8 bytes DES key、IV 8、ICV 10、block 8、`MaxExtraPadBlocks 1`
- 心跳 15 秒（**僅 Proxy 端主動送**）/ zombie 判定 60 秒 / `SetPacketAuthFailLimit(100)`
- 完整規格見 `02_protocol.md` §6-§8

⛔ **「SPI = 0 表示零金鑰（未加密）」是錯的** —— 本規格早期版本曾這樣寫，必須更正：

`SPI 0` 不是「不加密」，而是「**使用寫死的預設 SA**」。
`KSADatabase` 建構時插入 `SPI 0 → KSecurityAssociation()`，而該物件的金鑰是
**硬編碼的 CP949 韓文字串前 8 bytes**（`SecurityAssociation.cpp:38-39`）：

| 用途 | 8 bytes（hex） |
|---|---|
| `m_bsAuthKey` | `C0 D3 BD C3 B7 CE B8 B8` |
| `m_bsCryptoKey` | `C7 D8 C4 BF B5 E9 C0 FD` |

⇒ **SPI 0 的封包一樣走完整的 DES-CBC + HMAC-MD5**，只是金鑰公開。
它只用在第一個 `E_ACCEPT_CONNECTION_NOT`（此時客戶端還沒有正式金鑰），
且**SPI 0 不做序號檢查、也不遞增序號**（`Create_notRWM` 的
`if( !IsDefaultSPIndex() ) GetSA().IncrSequenceNum();`）。

重寫時若把 SPI 0 當成「明文通道」跳過加解密，握手會直接失敗。

### 7.3 TS 重寫要點

⚠️ **Node/Bun 沒有 DES** ⇒ 必須實作純 TS 的 DES（`packages/crypto/des.ts`）。
建議用 `BigInt` 或 `Uint32Array` 實作，並用已知測試向量驗證。

```ts
// 驗證用測試向量（FIPS 81）
// key=0123456789ABCDEF, plain=4E6F772069732074 → 3FA40E8A984D4815
```

---

## 8. DB 層

### 8.1 架構

```
KBaseServer
   └─ SendToAccountDB<T>( usEventID, data )    → 封包 → AccountDB 執行緒
   └─ SendToGameDB<T>( ... )                   → GameDB 執行緒
   └─ SendToLogDB<T>( ... )                    → LogDB 執行緒
```

⚠️ **上面這段是錯的，已由 §8.3 修正。** 正確的是：

1. `SendToAccountDB` / `SendToGameDB` / `SendToLogDB` 是**跨行程 TCP 呼叫**
   （`BaseServer.h:351-365` 的 `KncSend( ... PI_*_DB ... )`），不是本機函式呼叫。
2. 接收端（例如 `GameDB` 行程）由 `KDBLayer` 依 `PC_*` 選出 `DC_*` 連線，
   把事件放進 **`KDBThreadManager` 共用的單一佇列**（`Performer.h:82`）。
3. 該管理器下的 **N 個 worker 執行緒競爭同一條佇列**（N 來自 `AddDB` 第 3 參數，
   TWHK GameServer 是 `DC_GAME=15`）。
4. 每個 worker 有自己的 `KODBC` 連線，**沒有交易 API**，autocommit 模式。

⇒ **順序保證僅限單一事件內的 SP；跨事件完全沒有。** 詳見 §8.3。

### 8.2 DBLayer 與 SP 呼叫

```cpp
// Common/DBLayer.h
class KDBLayer {
    bool Init();
    // ODBC 連線池
};
```

**`exec dbo.*` 共有 1,194 個不同的 SP 名稱**，但**不在單一檔案**：實際散在 **31 個 `.cpp`** 中
（其中 27 個是 `*DBThread.cpp`，另 4 個是 `DBConnectionManager.cpp`、`StoredProcedure.cpp` 與金流模組）
（`GSGameDBThread.cpp`、`CnGameDBThread.cpp`、`ChannelAccountDBThread.cpp`、`LoginDBThread.cpp`…）
與 `Common/ODBC/StoredProcedure.cpp`（只有 12 處，負責通用查詢包裝）。
⇒ 抽 SQL 時要掃**整個 `KncWX2Server/`**，不能只讀 `StoredProcedure.cpp`。

#### 8.2.1 `FETCH_DATA` 的真實語意（比「位置綁定」更嚴格）

`FETCH_DATA` 只是 `try/catch` 包裝（`Common/ODBC/Odbc.h:26-41`）：

```cpp
#define THROW_INVALID_QUERY() { throw std::exception("DB Query Exception"); }

#define FETCH_DATA( varlist ) {                           try { m_kODBC >> varlist; }                           catch( std::exception& ex ) { dbg::cout << … ex.what() …; }   // ★ 只印 log
    catch( ... )               { dbg::cout << … "Unknown Exception Occured." … } }
```

⇒ **`FETCH_DATA` 永遠不會往外拋例外，也永遠沒有回傳值。** 查詢失敗時
變數**保持原值不動**（呼叫端通常是先 `= 0` 或 `= false` 初始化），流程繼續往下走。
這是舊系統最典型的「靜默失敗」：SP 不存在 → 只見到一行 log → 業務邏輯拿到預設值 → 玩家看到「背包是空的」。

真正的讀取是 `KODBC::operator>>`，語意如下（`Common/ODBC/Odbc.cpp:629-760`）：

| C++ 型別 | ODBC C 型別 | 備註 |
|---|---|---|
| `bool` | **`SQL_C_STINYINT`**（不是 `SQL_C_BIT`） | `val_ = !(val == 0)` ⇒ **任何非 0 都是 true** |
| `char` / `UCHAR` | `SQL_C_STINYINT` / `SQL_C_UTINYINT` | |
| `short` / `USHORT` | `SQL_C_SHORT` | |
| `int` / `UINT` / `DWORD` | **`SQL_C_SLONG`**（`UINT`、`DWORD` 也是） | ⚠️ 見下方溢位說明 |
| `float` | `SQL_C_FLOAT` | |
| `std::string` / `std::wstring` / `char*` | `SQL_C_CHAR` / `SQL_C_WCHAR` | |
| `KSerBuffer` | **BLOB**，走 `BLOB_DATA_PARAM_MARKER` 特例 | 圖片／序列化物件 |
| `time_t`、`LONGLONG`、`ULONGLONG` | 各自對應 | |

⚠️ **三個必須照抄的行為**：

1. **每次 `operator>>` 都會 `m_usColumNum++`**（成員變數，非區域），
   所以 `FETCH_DATA(a >> b >> c)` 依序讀第 1、2、3 欄。
   `BeginFetch()` / `Fetch()` 每次都會把 `m_usColumNum = 0` 歸零（`Odbc.cpp:583-619`）。
   ⇒ **SP 的 `SELECT` 欄位順序就是 API 契約**；改 SP 若調換欄位順序，
   程式會**靜默地**讀到錯的值（同型別不會報錯）。這點新架構必須改成具名映射。
2. **`NULL` 不是錯誤，也不會把變數清零**（`if( LenBin == SQL_NULL_DATA ) return *this;`）。
   ⇒ 若 SP 回傳 `NULL`，變數保留**呼叫端進來的值**。多數呼叫端宣告的是未初始化的區域變數
   ⇒ **讀到的是堆疊殘值**。重寫時若假設「NULL = 0」，某些欄位會與舊系統不同。
3. **`DWORD` / `UINT` 用 `SQL_C_SLONG`（有號 32 位）讀取**。
   ⇒ 資料庫中 `> 2,147,483,647` 的值（例如累計經驗、金幣、`BIGINT` 欄位）會**被截斷或溢位**。
   這是舊系統的天花板，不是文件寫錯 —— 重寫時若要支援更大數值，屬於**行為變更**，需明確標記。

`Fetch()` 的迴圈形式（`Odbc.cpp:610-619`）：

```cpp
m_usColumNum = 0;
SQLRETURN ret = ::SQLFetch( m_hStmt );
if( ret == SQL_NO_DATA ) EndFetch();    // SQLCloseCursor
return SQLOK(ret);
```

⇒ **`Fetch()` 回傳 `false` 時游標已被關閉**，不能再讀；典型用法是
`while( m_kODBC.Fetch() ) { FETCH_DATA( … ); }`，最後一輪自然結束。

#### 8.2.2 ⚠️ 字串一律截斷在 1024 bytes（舊系統的硬上限）

字串型別的 `operator>>` 全部用**固定 1,024 byte 堆疊緩衝**，且**沒有檢查實際長度**
（`Odbc.cpp:899-977`）：

```cpp
KODBC& KODBC::operator >>(std::string& val_) {
    char acBuffer[1024] = {0, };
    *this >> acBuffer;              // sqlGetData(SQL_C_CHAR, val_, 1024, ...)
    val_ = acBuffer;                // ← 超過 1023 的部分靜默消失
}
KODBC& KODBC::operator >>(std::wstring& val_) {
    wchar_t acBuffer[1024] = {0, }; // 注意：1024 是「元素數」，但傳給 SQLGetData 的是 1024 bytes
    *this >> acBuffer;              // ⇒ 實際只能容納 512 wchar_t
    val_ = acBuffer;
}
```

| 型別 | 緩衝 | **有效上限** | 後果 |
|---|---|---|---|
| `std::string` / `char*` | `char[1024]` | 1,023 bytes | 超過即截斷 |
| `std::wstring` / `wchar_t*` | `wchar_t[1024]`，但傳 `1024` 當 **bytes** | **511 個 wchar（約 511 字）** | 超過即截斷 |

⇒ **玩家名字、公會名、好友留言、暱稱這類欄位實際可用長度受此限制**，
不是資料庫欄位長度決定的。重寫時若放寬，上層的封包長度假設（`wstring` 的 DWORD 長度前綴
+ UTF-16LE）可能超出既有緩衝，**必須一起檢查**。

`KSerBuffer`（BLOB）反而是唯一正確處理長度的：以 `SQL_C_BINARY` **迴圈分塊讀**
（每次 1,024 bytes）直到 `SQL_NO_DATA`（`Odbc.cpp:1005-1042`），
⇒ 圖片、序列化物件不受 1 KB 限制。

`time_t` 走 `SQL_C_TYPE_TIMESTAMP` → `struct tm` → `mktime`（`Odbc.cpp:1046-1080`），
**用本地時區**換算，不是 UTC ⇒ 跨時區部署時時間會偏移。新架構應改存 UTC 或 `timestamptz`。

⇒ 新架構必須把「欄位順序 + 型別 + NULL 語意 + 長度上限」寫成可測試的契約（見 `08_database.md` §7）。

### 8.3 ⚠️ DB 執行緒模型（輪次 14 實測）—— 重寫時決定架構的關鍵

§8.1 的概述**不精確**：它把「送回請求方」寫成單一機制，實際上分成**兩段**，
而且第二段決定了整個系統的延遲特性。本節是實測結果。

#### 8.3.1 兩段式：跨行程網路 → 本機共用佇列 → 多 worker

```
GameServer 業務執行緒
   │ SendToGameDB<T>( usEventID, data )        ← BaseServer.h:356
   │   KncSend( ..., PI_GAME_DB, 0, NULL, usEventID, data )
   ▼
  ┌─────────────── TCP（跨行程）───────────────┐
  ▼                                           │
GameDB 行程（PC_GAME_DB）                      │
   │ KDBLayer::QueueingEvent( spEvent )        ← DBLayer.cpp:250
   │   switch( GetPerformerClass(...) )        ← 用 PC_* 選 DC_* 連線
   │   mit->second->QueueingEvent( spEvent )   ← DBLayer.cpp:428
   ▼
KDBThreadManager 的**共用** std::queue<KEventPtr>   ← Performer.h:82
   │ 由 N 個 KSubThread 同時 GetKEvent（同一把鎖）
   ▼
KGSGameDBThread::ProcessEvent()  → DO_QUERY / FETCH_DATA → 回 ack
```

⇒ **`SendToGameDB` 是網路呼叫，不是本機函式呼叫。** 一次「存檔」至少跨一次 TCP + 一次佇列排隊。
⇒ **`QueueingEvent` 只負責分派到 `KDBThreadManager`**，不負責送到「某一個」執行緒。

#### 8.3.2 ⚠️ 佇列是「管理器共用」，不是「每執行緒一條」

| 事實 | 程式碼 | 後果 |
|---|---|---|
| `m_queEvent` 是 `KPerformer` 的成員 | `Performer.h:82` | **一個 `KDBThreadManager` 只有一條佇列** |
| `Init(n)` 只建 N 個 `KThread` | `ThreadManager.cpp:118-129` | 執行緒各自擁有 `KODBC`（`DeclareDBThread` 巨集） |
| `GetKEvent()` 對共用佇列加鎖取出 | `ThreadManager.cpp:67-90` | 多 worker **競爭**同一條佇列 |
| 佇列**無上限、無背壓** | `Performer.cpp:72-80` | 只記錄 `m_kMaxQueueSize` 事後統計，**不拒絕、不丟棄** |

⇒ **同一個玩家「先扣錢、再給道具」的兩個事件，會被不同 worker 平行處理。**
⇒ 順序保證只在**單一事件的 SQL 內**（由 SP 的交易保證），**跨事件完全沒有保證**。
⇒ 這是為什麼所有多步驟業務都必須塞進**一支 SP**（見 §8.5.5）。

#### 8.3.3 TWHK 實際的執行緒數（`AddDB` 第 3 參數）

`DBLayer:AddDB( DC_*, '<dsn>', <thread 數>, <bool> )`（Lua 介面：`DBLayer.cpp:53`）

| 伺服器 | `DC_ACCOUNT` | `DC_GAME` | `DC_LOG` | 其他 | **TWHK 合計** |
|---|---|---|---|---|---|
| **GameServer** | 10 | **15** | 10 | `DC_PUBLISHER_BILLING` 5 + `DC_KOG_BILLING` 5 | **45** |
| **ChannelServer** | **20** | — | 3 | — | **23** |
| **CenterServer** | 5 | 15 | 5 | — | **25** |
| **LoginServer** | 5 | 15 | 5 | — | **25** |
| **GlobalServer** | 5 | — | 3 | — | **8** |

⚠️ **兩點必須注意**：

1. **`ServerGroupID` 不影響執行緒數，只換 DSN。**
   `config_gs_TW_SERVICE.lua:114-124` 三個分支（group 0 / 1 / else）都是 `DC_GAME=15`、`DC_LOG=10`，
   只是 `Game01_SOLES` ↔ `Game02_GAIA` 互換。
   ⇒ 每個 GameServer 行程固定 **15 個 Game DB worker、45 個 DB worker 總數**。
2. **TW 與 HK 的 `DC_ACCOUNT` 差了 4 倍**（Channel 20 vs 20；Game 10 vs 10；但 Channel 的
   `DC_LOG` 是 5/3/3 vs HK 的 5）—— **不要假設各地區參數一致。**

#### 8.3.4 `KSubThread` 的忙碌等待（真實輪詢間隔 1 ms）

```cpp
// Common/SubThread.h:44-51
while( true )
{
    ret = ::WaitForSingleObject( m_killEvent, 1 );   // ★ 1 ms timeout
    if( ret == WAIT_OBJECT_0 ) break;
    if( ret == WAIT_TIMEOUT ) Loop();
}
```

⇒ 每個 worker **每 1 ms 醒一次**去共用佇列搶事件。
⇒ GameServer 45 個 + 其他伺服器 ⇒ 整個 fleet 有數百個執行緒以 1 kHz 輪詢。
⇒ 佇列空時 CPU 仍會持續消耗（雖然 `WaitForSingleObject` 讓它多半在睡眠）。
⇒ **重寫時不要照抄**：改成 condition variable / 事件驅動，或直接用 async/await + 連線池。

#### 8.3.5 ⚠️ 沒有交易 API —— 交易邊界 100% 在 SP 裡

實測結果：

| 檢查項 | 結果 |
|---|---|
| `BeginTrans` / `CommitTrans` / `RollbackTrans` / `SQLEndTran` | **0 次** |
| `SQLSetConnectAttr` | **0 次** |
| `SQL_AUTOCOMMIT` 設定 | **從未設定** |
| `SQLMoreResults` | **0 次** |
| `Query()` 的實際呼叫 | `SQLExecDirectW( ... )` 單次執行（`Odbc.cpp:329`） |

⇒ **ODBC 層是 autocommit 模式，而且從不開啟交易。**
⇒ **所以「原子性」全靠 SP 內部的 `BEGIN TRAN` / `COMMIT` / `ROLLBACK` 與 `OUTPUT` 參數。**
⇒ 副作用：`DO_QUERY` 失敗時 `goto end_proc` 只終止**客戶端**流程，
   **已經執行的語句不會被回滾** —— 因為根本沒開交易。

**這是重寫時最危險的一點**：新架構一定會想用「一個請求 = 一個 transaction」，
但舊系統的「一個請求」可能只是**一支 SP 裡面的第 3 個 UPDATE**，
前 2 個 UPDATE 已經 commit 了。

#### 8.3.6 斷線重連是「靜默重試一次」

```cpp
// Odbc.cpp:344-379
if( ret == SQL_ERROR || ret == SQL_INVALID_HANDLE )
{
    wchar_t* err1 = L"08S01";  // Communication link failure
    wchar_t* err2 = L"24000";  // Invalid cursor state
    if( wcscmp( m_sqlState, err1 ) == 0 || wcscmp( m_sqlState, err2 ) == 0 )
    {
        Close();
        bRet = m_bDBConnStr ? DriverConnectString( ... ) : DriverConnectFileDSN( ... );
        if( bRet ) ret = ::SQLExecDirectW( m_hStmt, ..., SQL_NTS );   // ★ 直接重送
    }
}
```

⇒ **`08S01`（連線中斷）時會重連並「立刻重送同一句 SQL」。**
⇒ **但無法判斷該語句是否已經在伺服器端執行成功** ⇒ **可能重複執行**（例如重複扣點、重複發道具）。
⇒ 這與 §8.5.5「沒有交易」疊加，構成**舊系統的雙重扣款風險**。
⇒ **新架構必須改成 idempotency key（請求去重）+ 明確重試策略**，不能照抄「重送」。

#### 8.3.7 查詢長度上限 4,096 字元（只記錄，不阻止）

```cpp
// Odbc.h:61
QUERY_BUFFER_SIZE = 4096,

// Odbc.cpp:313-321
if( wstrQuery.length() > QUERY_BUFFER_SIZE )
{
    START_LOG( cerr, L"쿼리 스트링 길이가 너무 김!" ) ...;
    // return 하지 않는다. 길이가 길어도 실행시켜야 하니까..
}
```

⇒ **超過 4,096 字元只印 log 後照樣送出**（因為 `Query()` 用 `std::wstring` + `SQL_NTS`，不是固定緩衝）。
⇒ 但 §8.2.2 的字串**讀取**上限仍是 1,023 bytes / **511 wchar**（那是 `operator>>` 的固定緩衝）。
⇒ ⇒ **「寫入無上限、讀取有上限」** 是本卷最容易被誤解的一組數字。

#### 8.3.8 三個統計觀察點（重寫時要保留的 SLO）

| 機制 | 位置 | 內容 |
|---|---|---|
| 單一事件處理耗時 | `KThreadManager::CheckMaxProcessingInfo`（`ThreadManager.h:49-66`） | 超過歷史最大值就 `clog2` |
| 單一 SQL 耗時 | `KODBC::ms_kMaxProcessingInfo`（`Odbc.cpp:382-400`） | 同上，`clog2` |
| 佇列深度 | `KPerformer::m_kMaxQueueSize`（`Performer.cpp:75-79`） | 只記最大值與時間 |

⇒ 這三個是**舊系統唯一可得的延遲指標**，重寫時應轉成 Prometheus histogram（相同語意）。

### 8.4 DSN 與明碼憑證（實測規模遠大於「三條」）

標題原本寫「三個 DSN」，實測是 **519 個 `.dsn` 檔**（見 `08_database.md` §0.2），
其中 **518 個含明文 `PWD=`**（唯一例外是 `NXWeb.dsn`）。

典型內容（`GameServer/config/TW/game01_SOLES_INTERNAL.dsn`）：

```ini
[ODBC]
DRIVER=SQL Server
UID=elsword
Network=DBMSSOCN
DATABASE=Game01
WSID=ELSSERVER
APP=Microsoft Data Access Components
SERVER=192.168.199.137,7752
PWD=x2akstp!@#$        ← 明文，且全 repo 共用同一組
```

⇒ **同一組帳密寫在 518 個檔案裡**（`elsword` / `x2akstp!@#$`），
   換密碼要改 518 處，實務上等於從不更換。
⇒ 這是**必須替換**的項目，且新架構不可再保留 file-DSN 形式。

⚠️ 另有兩條非 DSN 的路徑（`SERV_DB_CONNECTION_SECURITY`）：
`DBLayer::AddDBConnectionByString` / `SetManagerDBConnectionInfo_LUA`
（`DBLayer.cpp:129` / `:158`），連線字串由外部傳入，**帳密走命令列參數**
（`KBaseServer::GetCmdArgs`，`DBLayer.cpp:98-116`）⇒ 會出現在 process list 與 shell history。

### 8.5 TS 重寫

| 舊 | 新 | 依據 |
|---|---|---|
| ODBC + 手寫 `FETCH_DATA` | Prisma / Kysely（型別安全）或 raw SQL + zod 驗證 | §8.2.1 |
| 專屬 TCP 協定到 DB 伺服器 | 直接連 DB（或保留一層「DB Proxy 服務」） | §8.3.1 |
| 每個 DB 一個執行緒 | 連線池 + async/await | §8.3.3 |
| **共用佇列 + 多 worker 競爭** | **每帳號/每角色序列化**（`SELECT ... FOR UPDATE` 或 per-key mutex） | §8.3.2 |
| **1 ms 忙碌輪詢** | 事件驅動 / `await` | §8.3.4 |
| **無交易（autocommit）** | **明確 `withTransaction()`，一個請求一個交易** | §8.3.5 |
| **斷線後重送同一句 SQL** | **idempotency key + 明確重試/回滾** | §8.3.6 |
| SP 位置綁定 | 明確的 `SELECT ... AS col` + 物件映射 | §8.2.1 |
| file-DSN + 明碼密碼 ×518 | 環境變數 / Secret Manager | §8.4 |
| 只記「歷史最大耗時」 | Prometheus histogram（事件/SQL/佇列深度） | §8.3.8 |

⚠️ **最不能照抄的三項**（照抄會直接把舊 bug 帶進新系統）：

1. **「無交易 + 斷線重送」** ⇒ 重複扣款。必須用 idempotency key。
2. **「共用佇列」** ⇒ 同一角色的「扣錢」「給道具」可能並行、順序不保證。
3. **「`%d` 拼 SQL」**（`08_database.md` §3.10.6）⇒ 64-bit UID 截斷 + SQL injection。

---

## 9. 計費與外部服務（不可移植）

| 服務 | 檔案 | 地區 |
|---|---|---|
| Nexon 計費 | `NexonBilling*`、`NexonBillingTCP*` | KR |
| Nexon SOAP | `NexonSOAP*` | KR |
| Nexon 認證 | `NexonAuth*`（LoginServer） | KR |
| GASH 計費 | `KGASHBillingTCPManager` | TW |
| Payletter | `PayletterBillingManager` | US |
| GameForge | `KGameForgeBillingManager` | EU |
| Purple | `PurpleBillingManager` | JP |
| CJ | `CJBillingManager` | ID |
| BR Payletter | `BRPayletterBillingManager` | BR |
| Naun | `NaunBillingManager` | IN |
| Asiasoft OTP | `PC_AS_OTP` 0x71 | TH |
| 巨人網路 | `PC_GIANT` 0x83-87 | CN |

**抽象設計**：

```ts
interface BillingProvider {
  // 購買
  charge(userId: string, itemId: number, price: Money): Promise<ChargeResult>;
  // 退款
  refund(transactionId: string): Promise<RefundResult>;
  // 查餘額
  getBalance(userId: string): Promise<Money>;
}

interface AuthProvider {
  verify(token: string): Promise<{ accountId: string; nickname: string } | null>;
}
```

⚠️ **`SimLayer:SetPublisherBillingConnectType(PBCT_DB)`** ⇒ 計費有兩種模式：
`PBCT_DB`（走 DB，非同步）與即時 TCP。新架構只保留 DB 模式。

---

## 10. TS 重寫的模組切分

### 10.1 套件結構

```
packages/
 ├─ protocol/         封包定義、序列化、EventID（由 codegen 產生）
 ├─ crypto/           DES、HMAC-MD5、zlib（legacy 相容）
 ├─ data/             ServerResource → JSON、型別
 ├─ db/               Prisma schema、migration、repository
 ├─ core/             Actor、FSM、Timer、EventBus、UID
 ├─ login/            LoginServer 等價
 ├─ channel/          ChannelServer 等價
 ├─ game/             GameServer 等價
 │   ├─ user/
 │   ├─ room/
 │   ├─ dungeon/
 │   ├─ pvp/
 │   ├─ battle-field/
 │   ├─ inventory/
 │   ├─ quest/
 │   ├─ party/
 │   ├─ guild/          （從 LoginServer 移過來）
 │   └─ cash-shop/
 ├─ center/           CenterServer 等價（跨服戰場）
 ├─ global/           GlobalServer 等價（配對）
 └─ gateway/          對外 WebSocket/WebTransport 入口
```

### 10.2 服務拓撲（新）

```
client (WebGPU)
   │  WSS / WebTransport
   ▼
gateway  ──┬──► login      （帳號、公會）
           ├──► channel    （排隊、容量）
           ├──► game       （世界、房間、副本、PvP）
           ├──► center     （跨服戰場）
           └──► global     （配對、世界任務）
                   │
                   ▼
           db-proxy / postgres
```

**與舊架構的對應**：

| 舊 | 新 | 說明 |
|---|---|---|
| `KLoginProxy` / `KGSProxy` | 內部 gRPC / HTTP | 不需要自訂二進位協定 |
| `KTRServer` + IOCP | Bun socket | 事件迴圈天然多工 |
| `KSimLayer` 1 ms tick | `core/timer` + 固定步長 | 見 §1.4 |
| `KActorManager` | `ActorRegistry` | 同上 |
| `KActorProxy::PostEvent` | `EventBus` | 統一非同步 |
| `SendToAccountDB<T>` | `repo.*` 呼叫 | 直接 await |

### 10.3 「legacy 相容轉接層」（使用者要求）

舊客戶端 **無法** 直接連新伺服器（DES 記錄框 + 自訂序列化）。
必須有一個 **`compat/` 服務**：

```
舊 client (x2.exe)  ──TCP──►  compat-gateway  ──gRPC──►  新 game server
                                 │
                                 └─ 實作：
                                     · DES 記錄框（解/加密）
                                     · KEvent 序列化（big-endian + zlib）
                                     · EventID 映射（3,381 個槽位 / 2,102 個 DECL_PACKET / 1,856 個實體）
                                     · 心跳 / 逾時語意
```

⇒ **`compat-gateway` 是「協定翻譯器」**，不是完整伺服器。
它把舊封包轉成新伺服器的內部介面，反之亦然。

新客戶端則直接連新 gateway（不需 DES，可用 TLS + 較現代的序列化）。

---

## 11. 併發與一致性

### 11.1 舊架構的鎖

```cpp
KncCriticalSection  // Windows CRITICAL_SECTION 包裝
KLocker             // RAII guard

mutable KncCriticalSection m_csSendInfo;     // 傳送統計
mutable KncCriticalSection m_csEventCount;   // 事件計數
```

**鎖的用途非常局部**：主要是統計計數器。遊戲邏輯本身幾乎是**單執行緒**（SimLayer）。
TR 工作執行緒只負責「**收封包 → 解析 → 投遞到 Actor 佇列**」，不直接改遊戲狀態。

⇒ **這是很好的設計**：遊戲狀態只有 SimLayer 執行緒能改，天然無競態。

### 11.2 新架構

**Bun 是單執行緒** ⇒ 天然無競態，與舊架構語意一致。
若需要多核（多個 GameServer 實例），用**進程隔離**而非多執行緒。

```
每個「房間」或「副本」是獨立的 async context，
彼此不共享可變狀態 ⇒ 可用單執行緒跑數千個房間。
```

### 11.3 定時器

舊架構用 `::GetTickCount()` + 手動比較時間戳：

```cpp
DWORD m_adwTickCount[TICKS_NUM];
void SetTick(ENUM_TICKS e) { m_adwTickCount[e] = ::GetTickCount(); }
DWORD GetTick(ENUM_TICKS e);
```

⚠️ `::GetTickCount()` 是 32 位，**49.7 天溢位**（舊伺服器長期執行會遇到）。

**新架構**用 `performance.now()`（浮點，無溢位）+ 最小堆定時器：

```ts
class TimerWheel {
  private heap: { at: number; cb: () => void }[] = [];
  schedule(delayMs: number, cb: () => void) { /* … */ }
  tick(now: number) {
    while (this.heap.length && this.heap[0].at <= now) {
      const t = pop(this.heap);
      t.cb();
    }
  }
}
```

---

## 12. 監控與維運

### 12.1 舊架構已有的（實測）

| 機制 | 檔案 / 巨集 |
|---|---|
| Tick 延遲檢查 | `SERV_SIMLAYER_TICK_PERFORMANCE_CHECK`、`TickDumper` |
| Tick 延遲寫 DB | `SERV_SIMLAYER_TICK_PERFORMANCE_DB_LOG`、`SimLayerTickChecker` |
| 封包監控 | `SiKPacketMornitoring()->Tick()` |
| 房間 tick dump | `SERV_ROOM_TICK_DUMP`、`ServerMornitoringConfig.lua` |
| 異常原因回報 | `ABNORMAL_REASON`（3,600 秒） |
| 最大佇列 dump | `SERV_MAX_QUEUE_SIZE_DUMP`、`DumpToLogFile()` |
| 統計 | `StatisticsManager` / `ThreadStatisticsManager` |
| 損壞監控 | `CorruptionMonitor`、`CorruptionMonitorConfig.lua` |

### 12.2 新架構

| 項目 | 方案 |
|---|---|
| 指標 | Prometheus（`prom-client`）+ `/metrics` |
| 追蹤 | OpenTelemetry |
| 日誌 | 結構化 JSON（`pino`），保留 `LogConfig.lua` 的等級語意 |
| 健康檢查 | `/health`、`/ready` |
| 除錯 | `/debug/actors`、`/debug/rooms`（僅內部網路） |

**必須保留的指標**（對應舊架構的 dump）：

```
sim_layer_tick_duration_ms{p50,p95,p99}
actor_count
room_count{state}
user_count{state}
event_queue_depth
packet_per_sec{direction,dest}
db_query_duration_ms{sp}
db_queue_depth
```

---

## 13. 遷移路徑

### 13.1 階段 0：只讀旁路（不影響線上）

```
舊伺服器 ──（唯讀）──► 新系統的資料鏡像（DB replica）
                          └─ 只做「資料驗證」：新舊讀出來的數值是否一致
```

目的：驗證「100 個 Lua + 216 張表」的解析是否正確，**不動任何寫入**。

### 13.2 階段 1：新客戶端 + 新伺服器（封閉測試）

新 client 只連新 gateway。舊伺服器仍在跑，兩邊資料庫**共用**（但有寫入隔離）。
用「只讀取、寫入走舊伺服器」的方式灰度。

### 13.3 階段 2：舊客戶端 + `compat-gateway` + 新伺服器

驗證 `compat-gateway` 的協定正確性。此時新伺服器已能服務舊 client。

### 13.4 階段 3：全切

舊伺服器下線。`compat-gateway` 保留（給尚未更新的舊 client）。

### 13.5 回滾設計

任一階段都必須能「切回舊系統」：

```
feature flag: USE_LEGACY_SERVER=true
  → gateway 把連線轉到舊伺服器
  → 資料庫寫入仍走舊路徑
```

⚠️ **前提**：新舊資料庫 schema 必須雙向相容（或至少「新寫入的資料舊系統能讀」）。
這是整個遷移最難的約束，見 `08_database.md` §9。

---

## 14. 程式碼規模估算（TS 重寫）

| 模組 | 舊（C++ 行） | 新（TS 行，估） | 說明 |
|---|---|---|---|
| protocol（產生） | ~3,500 | ~1,200 | codegen 產生大部分 |
| crypto | ~1,500 | ~800 | DES 需手寫 |
| data | ~86 檔 | ~2,000 | 轉成 TS 型別 |
| core（Actor/FSM/Timer） | ~2,000 | ~1,500 | |
| login | ~12,000 | ~5,000 | |
| channel | ~4,000 | ~1,500 | |
| game | **~120,000** | **~45,000** | 最大 |
| center | ~8,000 | ~3,000 | |
| global | ~6,000 | ~2,500 | |
| compat-gateway | — | ~3,000 | 新 |
| **合計** | ~156,000 | **~65,500** | |

⇒ **約 40% 的程式碼量**（TS 較精簡、無需記憶體管理、無 `#ifdef` 爆炸）。
但**大規模 `#ifdef` 的語意簡化是最大風險**：同一份程式碼在 12 個地區、3 種環境、
多個版本開關下有不同行為。必須先做「**單一組態的凍結**」（選定 TW SERVICE），
把 `#ifdef` 全部展開成具體值，再重寫。

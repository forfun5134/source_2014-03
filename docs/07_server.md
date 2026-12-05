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
該區間內一共有 **16 個呼叫點**，分成兩類：

| 類別 | 數量 |
|---|---|
| `Xxx()->Tick()` 呼叫 | **14**（含第 1 項 `KSimLayer::Tick()` 本身） |
| 非 Tick 的**定時**動作 | **2**（XTRAP 重載 120 s、異常原因回報 3,600 s） |

### 逐項實測（輪次 24，工具產生）

工具：`python3 tools/audit_simlayer_ticks.py`（`--md` 直接輸出下表）

| # | 行 | 呼叫 | TWHK | 條件 | 週期 |
|---|---|---|---|---|---|
| 1 | 1292 | `SiKBillManager()->Tick()` | ✅ | `ifdef SERV_GLOBAL_BILLING` | 每 tick |
| 2 | 1295 | `SiKGASHBillingTCPManager()->Tick()` | ❌ | `ifdef SERV_GLOBAL_BILLING & if defined(SERV_COUNTRY_TW)` | 每 tick |
| 3 | 1297 | `SiKNaunBillingManager()->Tick()` | ❌ | `ifdef SERV_GLOBAL_BILLING & if defined(SERV_COUNTRY_IN)` | 每 tick |
| 4 | 1306 | `（定時動作）` | ❌ | `ifdef SERV_USE_XTRAP & ifdef SERV_XTRAP_MAP_LOADING_AUTOMATION` | 120.0 秒 |
| 5 | 1315 | `SiKProxyManager()->Tick()` | ✅ | `—` | 每 tick |
| 6 | 1319 | `SiKReleaseTickManager()->Tick()` | ❌ | `ifdef SERV_CHANGE_EVENT_INFO_SCRIPT_TO_DB` | 每 tick |
| 7 | 1324 | `SiKGameEventManager()->Tick()` | ✅ | `—` | 每 tick |
| 8 | 1327 | `SiKAbuserLogManager()->Tick()` | ✅ | `—` | 每 tick |
| 9 | 1330 | `SiKStringFilterManager()->Tick()` | ❌ | `ifdef SERV_STRING_FILTER_USING_DB` | 每 tick |
| 10 | 1336 | `SiKPartyManager()->Tick()` | ❌ | `ifdef SERV_CHANNEL_PARTY` | 每 tick |
| 11 | 1341 | `SiKChannelManager()->Tick()` | ✅ | `—` | 每 tick |
| 12 | 1346 | `（定時動作）` | ✅ | `ifdef ABNORMAL_REASON` | 3600.0 秒 |
| 13 | 1357 | `SiKHackingProtectionManager()->Tick()` | ✅ | `ifdef SERV_HACKING_TOOL_LIST` | 每 tick |
| 14 | 1365 | `SiKMornitoringManager()->Tick_GSSimLayer()` | ❌ | `ifdef SERV_MORNITORING` | 每 tick |
| 15 | 1372 | `SiKPacketMornitoring()->Tick()` | ✅ | `ifdef SERV_SIMLAYER_TICK_PERFORMANCE_CHECK` | 每 tick |
| 16 | 1378 | `SiKEventDelaySystemManager()->Tick()` | ✅ | `ifdef SERV_OPEN_RANDOM_CUBE_DELAY_SYSTEM` | 每 tick |

⇒ **16 個呼叫點中，TWHK 實際生效 9 項**（8 個 Tick + 1 個定時回報），
**7 項不編譯**。

⚠️ **本表是輪次 24 用工具重算的，修正了輪次 14 手工判讀的三個錯誤**：

| # | 先前寫的 | 實測 | 原因 |
|---|---|---|---|
| 2 | `SiKGASHBillingTCPManager()->Tick()` ✅「TW 專屬分支」 | ❌ **不編譯** | `ServerDefine.h:4573` 的 `//#define SERV_COUNTRY_TW` 是**註解掉的**。TWHK 走的是 `SERV_COUNTRY_TWHK`，而這一段要求 `SERV_COUNTRY_TW` |
| 14 | `SiKMornitoringManager()->Tick_GSSimLayer()` ✅（`:530`） | ❌ **不編譯** | `ServerDefine_Global.h:59` 有 `#undef SERV_MORNITORING`，註解寫「海外團隊不需強化監控 - 10月14日 patch 完成」。**`ServerDefine.h:530` 的 `#define` 被它取消了** |
| 總計 | 「生效 12 項」 | **9 項** | 上述兩項 + 手工計數把 #2 算進「TW 專屬」 |

⚠️ **這次修正是「方法」層面的**：輪次 14 是「讀程式碼 + 查巨集定義」，
很容易漏掉 `ServerDefine_Global.h` 的 `#undef`（它與 `ServerDefine.h` 相距很遠、
且是海外共通層）。輪次 24 改成**求值完整 profile 後逐項判定**，與輪次 18–20 同一套方法。

⇒ **教訓：只要判「某巨集在 TWHK 開不開」，就必須把三個檔一起求值。**
只看 `ServerDefine.h` 會得到「全部開啟」的錯誤結論 —— 因為它是最上游的預設值。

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
     ├─ SimLayer:SetPublisherBillingConnectType(PBCT_UNUSUAL)   ← 見下方勘誤
     ├─ SimLayer:SetCheckCouponByPublisher(true)
     └─ Server:SetHackShieldHSBFilePath("…\X2.hsb")
4. DBLayer.Init()（ODBC 連線）
5. KSimLayer 啟動（新執行緒）
6. KBaseServer::Authenticate(10000)   ← 對 CenterServer 註冊（10 秒逾時）
7. NetLayer::Init()（開始監聽）
8. SetTagVersion()
9. SetServerReady(true) → OnServerReadyComplete()
```

> 🚨 **輪次 55 勘誤：上面第 3 步的 `PBCT_DB` 是錯的，`TW_SERVICE` 實際是 `PBCT_UNUSUAL`。**
>
> 逐行核對 `KncWX2Server/GameServer/config/TW/config_gs_TW_SERVICE.lua`：
>
> | 行 | 實際內容 |
> |---|---|
> | `:6` | `Server:SetUseVersion( VE_SERVICE )` |
> | `:9` | `Server:SetMailingList( "honnak@kog.co.kr" )` |
> | `:12` | `Server:SetShutDownWait( 60 * 1000 )` |
> | `:22` | `Server:SetHackShieldHSBFilePath( "C:\ELS_Server\GameServer\HackShield\X2.hsb" )` |
> | `:28` | `TRServer:TRWorkerThreadCount( 6 )` |
> | `:34` | `NetLayer:SetCheckSequenceNum( true )` |
> | `:35` | `NetLayer:SetPacketAuthFailLimit( 100 )` |
> | `:38` | `SimLayer:SetUseKogOTP ( true )` |
> | **`:48`** | **`SimLayer:SetPublisherBillingConnectType( PBCT_UNUSUAL )`** |
> | **`:49`** | **`SimLayer:SetCheckCouponByPublisher( true )`** |
>
> ⇒ 除了 `PBCT_*` 那一項，其餘 7 項完全吻合。
>
> ⚠️ **`PBCT_DB` 是 `config_gs_HK_SERVICE.lua` 的值**（R48 在 `05` §12.2 已更正過同一錯誤）。
> **兩個檔的值不同，不可互抄。** `PBCT_NONE=0 / NORMAL=1 / DB=2 / UNUSUAL=3`。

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

| Proxy | **定義所在的目錄** | 方向 | 用途 |
|---|---|---|---|
| `KLoginProxy` | `GameServer/` ✅ | GS → LoginServer | 帳號驗證、踢人、公會查詢 |
| `KChannelLoginProxy` | `ChannelServer/` ✅ | CS → LoginServer | 同上 |
| `KCnProxy` | **`GameServer/`**（不是 CenterServer） | GS → CenterServer | 註冊、跨服事件 |
| `KGlobalProxy` | `GameServer/` ✅ | GS → GlobalServer | 配對請求 |
| `KGSProxy` | **`GameClient/`**（不是 LoginServer） | 測試客戶端 → GameServer | 使用者進入遊戲、踢人 |
| `KProxyManager` | `Common/` ✅ | 管理所有 Proxy 的集合 | `SiKProxyManager()->Tick()` |

> 🚨 **輪次 55 更正：上表原寫 `KCnProxy` 在 CenterServer、`KGSProxy` 在 LoginServer，兩者都錯。**
>
> 實測（`ls` 各目錄的 `*Proxy*` + `grep "class KCnProxy\|class KGSProxy"`）：
>
> | 目錄 | `*Proxy` 相關檔案 |
> |---|---|
> | `GameServer/` | `LoginProxy`、`CnProxy`、`GlobalProxy` ✅ |
> | `ChannelServer/` | `ChannelLoginProxy` ✅ |
> | `GameClient/` | `GSProxy` ✅ |
> | **`CenterServer/`** | **只有 `tbbmalloc_proxy.dll`（Intel TBB，與本節無關）** |
> | **`LoginServer/`** | **只有 `tbbmalloc_proxy.dll`** |
>
> ⇒ **`CenterServer` 與 `LoginServer` 這兩個「被連線的對象」自己沒有 Proxy 類別**，
> 它們是被動接收端；Proxy 一律在**主動發起方**（GameServer / ChannelServer / GameClient）。
> `KGSProxy` 屬於 `GameClient`（內部測試客戶端），不是 LoginServer。
>
> 🔑 **這個錯誤的來源**：表格第二欄原本寫的是「（某Server）」，語意是
> 「**這條連線通往哪個伺服器**」還是「**這個類別定義在哪**」？
> 原文含糊，讀者會理解成後者而錯。已改成明確的「定義所在的目錄」。

**「Proxy」= 一個持久 TCP 連線 + 一套事件路由**。

**「Proxy」= 一個持久 TCP 連線 + 一套事件路由**。
事件編號就是 `EventID_Server.h` 的 `ERM_*` / `EGB_*` / `EPM_*`（見 `03_packets.md`）。

---

## 5. 路由與分派

（完整路由表見 `03_packets.md` §3；此處只列與伺服器結構相關的部分。）

### 5.1 三層位元編碼：`PI = SC | PC | (ST)`

路由位址不是「一個列舉」，而是 **三個遮罩疊起來的 32-bit 值**。
權威檔：`KncWX2Server/Common/KncSend.h`（`#define` + `enum ePerformerID`）。

```
  bit  15..12  11..8   7..0
      [ ST_ ][ SC_ ][ PC_ ]
      0xF000 0x0F00 0x00FF
```

| 遮罩 | 常數 | 值 | 成員數 | 取得函式（`KncSend.cpp:11-35`） |
|---|---|---|---|---|
| `PC_MASK_BIT` | `PC_*` | `0x0FF` | **38**（另有 `PC_MASK_BIT` 本身） | `GetPerformerClass()` |
| `SC_MASK_BIT` | `SC_*` | `0xF00` | **8** | `GetServerClass()` |
| `ST_MASK_BIT` | `ST_*` | `0xF000` | **2** | `GetSendType()` |

`SC_SIMULATION`(0x600) 有定義但**沒有任何 `PI_*` 用到它**。

#### 5.1.1 `PC_*`（performer 類別，完整 38 個 + 1 個遮罩）

| 值 | 常數 | 用途 | TWHK 是否啟用 |
|---|---|---|---|
| 0x01 | `PC_PROXY` | 各種 Proxy 連線 | ✅ |
| 0x02 | `PC_USER` | 使用者連線 | ✅ |
| 0x03 | `PC_CHARACTER` | 角色 | ✅ |
| 0x04 | `PC_SERVER` | 伺服器對伺服器 | ✅ |
| 0x05 | `PC_ROOM` | 房間 | ✅ |
| 0x06 | `PC_ACCOUNT_DB` | AccountDB | ✅ |
| 0x07 | `PC_GAME_DB` | GameDB | ✅ |
| 0x08 | `PC_LOG_DB` | LogDB | ✅ |
| 0x09 | `PC_SMS_DB` | SMS DB | ✅ `KGSSMSDBThread` / `KCnSMSDBThread`（`GameServer.cpp:445` `DC_SMS`） |
| 0x0A | `PC_NX_WEB_DB` | Nexon Web 點數 | ❌ `SERV_WEB_POINT_EVENT` 在 `ServerDefine.h:2970` 是 **`//#define`** ⇒ `KGSNXWebDBThread` 不編譯 |
| 0x0B | `PC_NX_AUTH` | Nexon 認證 | ❌ `KNexonAuthManager` 綁了但 `ProcessEvent` 無分派（見 §5A.5） |
| 0x0C | `PC_PARTY` | 組隊 | ✅ |
| 0x0D | `PC_NX_BILLING` | Nexon 計費 | ❌ 綁定但 `ProcessEvent` 無分派 |
| 0x0E | `PC_NX_BILLING_TCP` | Nexon 計費（TCP） | ✅ |
| 0x0F | `PC_MATCH_MAKING` | 配對 | ✅ |
| 0x10 | `PC_NX_SOAP` | Nexon SOAP | ❌ 綁定但無分派 |
| 0x11 | `PC_AUTO_PARTY` | 自動組隊 | ✅ |
| 0x12 | `PC_GAME_DB_2ND` | 第二 GameDB | ✅ |
| 0x13 | `PC_LOG_DB_2ND` | 第二 LogDB | ✅ |
| 0x14 | `PC_NX_GMTOOL_TCP` | GM 工具中介 | ⚠️ 只有 `SetData`，無監聽端 |
| 0x15 | `PC_CHAT_LOG_DB` | 聊天記錄 DB | ✅ |
| 0x51 | `PC_KOG_BILLING_MANAGER` | 韓國 KOG 計費管理器 | ❌ 非 TW |
| 0x52 | `PC_KOG_BILLING_DB` | 韓國 KOG 計費 DB | ❌ 非 TW |
| 0x53 | `PC_PUBLISHER_AUTH` | 發行商認證 | 依國別 |
| 0x54 | `PC_PUBLISHER_BILLING` | 發行商計費 | ✅ TW 走這個（`PI_GS_PUBLISHER_BILLING`） |
| 0x55 | `PC_PUBLISHER_BILLING_DB` | 發行商計費 DB | ✅ |
| 0x56 | `PC_PUBLISHER_AUTH_DB` | 發行商認證 DB | 依國別 |
| 0x71 | `PC_AS_OTP_THREAD` | Asiasoft OTP | ❌ 非 TW |
| 0x83 | `PC_GIANT_AUTH` | 中國巨人網路：認證 | ❌ 非 TW |
| 0x84 | `PC_GIANT_ROLEREG` | 同上：角色註冊 | ❌ 非 TW |
| 0x85 | `PC_GIANT_INFO` | 同上：資訊 | ❌ 非 TW |
| 0x86 | `PC_GIANT_BILLING` | 同上：計費 | ❌ 非 TW |
| 0x87 | `PC_GIANT_COUPON` | 同上：優惠券 | ❌ 非 TW |
| 0x90 | `PC_ID_PCBANG_AUTH_DB` | 印尼網咖 | ❌ 非 TW |
| 0x91 | `PC_EVENT_DB` | 活動 DB | ❌ `SERV_ADD_EVENT_DB` 只在 BR/JP 定義（TWHK 無）⇒ `KGSEventDBThread` 不編譯 |
| 0x92 | `PC_SCRIPT_DB` | 腳本 DB | ❌ `SERV_ADD_SCRIPT_DB` 只在 JP 定義（TWHK 無） |
| 0xA0 | `PC_JP_RELAY_DB` | 日本中繼 | ❌ 非 TW |

**判定方法**：`CreateDBThread()`（`GameServer/GameServer.cpp:437-500`、`CenterServer/CnServer.cpp:140-170`）
是唯一建立 DB 執行緒的工廠。它每個 `case KDBLayer::DC_*` 外面都包著 `#ifdef`；
**國別巨集由 `ServerDefine_TWHK.h` 決定：生效 `#define` 49 個、被註解掉的 `//#define` 25 個**。
本表的 ✅/❌ 就是照這個 `#ifdef` 鏈求值的結果。

> 🔧 **輪次 36 覆核**：`KncSend.h:6-91` 實測 **38 個 `#define PC_*`**（不含
> `PC_MASK_BIT` 本身）。本文原本寫「完整 **37** 個」，且用 `PC_KOG_BILLING_*`、
> `PC_PUBLISHER_*`、`PC_GIANT_*` 三個通配字串各代替 6/5 個具體常數
> —— 通配字串在文件裡**無法被搜尋**。現已全部展開成逐值表格，
> 並確認 38 個都列到了（`0x51`…`0x56` 六個、`0x83`…`0x87` 五個）。

**⚠️ 舊版本此表有多處錯誤**（本輪已修正）：
`PC_NX_WEB` → 實為 `PC_NX_WEB_DB`；`PC_BILLING` 不存在（實為 `PC_NX_BILLING` / `PC_NX_BILLING_TCP`）；
`PC_MATCH` → `PC_MATCH_MAKING`；`PC_GMTOOL` → `PC_NX_GMTOOL_TCP`；`PC_CHAT_LOG` → `PC_CHAT_LOG_DB`；
`PC_AS_OTP` → `PC_AS_OTP_THREAD`；`PC_JP_RELAY` → `PC_JP_RELAY_DB`。

#### 5.1.2 `SC_*` 與 `ST_*`

```
SC_CLIENT     0x100     SC_CHANNEL    0x400
SC_GAME       0x200     SC_LOGIN      0x500
SC_CENTER     0x300     SC_SIMULATION 0x600   ← 未被任何 PI_ 使用
                        SC_GLOBAL     0x700
SC_MASK_BIT   0xF00

ST_SAME_SERV_GROUP 0x1000   ← 只在此一處被讀（CnUser.cpp:302）
ST_MASK_BIT        0xF000
```

`ST_SAME_SERV_GROUP` **只在 `KCnUser::RoutePacket()` 內生效**（`CenterServer/CnUser.cpp:302`），
作用是在 `#ifdef SERV_INTEGRATION` 下擋掉「不同伺服器群組」的事件。
`KncSend()` 本身完全不看 `ST_*`。

---

### 5.2 ⚠️ 分派邏輯**不在** `KNetLayer::Dispatch`（舊版錯誤）

舊版本節寫「分派邏輯在 `KNetLayer::Dispatch`」，**原始碼中不存在該函式**。
真實的入口是 **`KncSend()`**（`Common/KncSend.cpp:37`）。這是全伺服器唯一的跨行程路由函式。

```cpp
void KncSend( DWORD dwPIFrom_, UidType nFrom_, KEventPtr spEvent_ )
{
    int iEval = CompareServerLevel( dest, dwPIFrom_ );   // dest.SC_ - from.SC_
    if( iEval == 0 || GetServerClass(dest) == 0 )        // 同層 或 dest 無 SC_ ⇒ 本行程
    {
        switch( GetPerformerClass(dest) ) {              // 用 PC_* 選本地處理器
        case PC_SERVER:    ...
        case PC_ACCOUNT_DB: case PC_GAME_DB: ... → SiKDBLayer()->QueueingEvent();
        case PC_USER:      → KActorManager::QueueingEvent()
        case PC_CHARACTER: → QueueingByCID()
        case PC_ROOM:      → KRoomManager::QueueingEventToRoom()
        default:           → LOG "잘못된 퍼포머" 且**直接丟棄**
        }
    }
    else if( iEval < 0 )   // dest 層級較低 ⇒ 沿 trace 回送
    else                   // dest 層級較高 ⇒ SiKProxyManager()->SendPacket() 往上轉
}
```

`CompareServerLevel()` 的權威語意（`KncSend.cpp:11-18` 的韓文註解）：

```cpp
// 0보다 큰 수   : 목적지가 더 상위 레벨   → 目的地層級較高 ⇒ 往上送 Proxy
// 0보다 작은 수 : 목적지가 더 하위 레벨   → 目的地層級較低 ⇒ 沿 trace 回送
// 0             : 동일 레벨               → 同層 ⇒ 本行程處理
return (dwDestPI & SC_MASK_BIT) - (dwCurrentPI & SC_MASK_BIT);
```

#### 5.2.1 ⚠️ `PC_PROXY` 在 `KncSend` 的 switch 裡**沒有 case**

實測 `grep -c "case PC_PROXY" KncSend.cpp` = **0**。因此送到 `PI_*_PROXY` 的事件會落到 `default`：

```cpp
default:
    START_LOG( cerr, L"잘못된 퍼포머로 보냄." )   // 只寫錯誤 log，不投遞
```

這條路徑**只在 `GetServerClass(dest) == 0`（`iEval == 0`）時**才會進入，
而三個 proxy 常數都是 `SC_GAME | PC_PROXY` = 0x201（非 0），
所以實務上一定走 `iEval` 分支，不會掉進 `default`。
⇒ **重寫時不要照抄這個 switch**；proxy 的正確語意見 §5.4。

#### 5.2.2 ⚠️ `CenterServer` 的 `KCnUser::RoutePacket()` 有**第二份**分派 switch

`CenterServer/CnUser.cpp:265-365` 自己重寫了一次，且與 `KncSend` **不一致**：

| 項目 | `KncSend.cpp` | `CnUser.cpp:335` |
|---|---|---|
| DB 類別 | 列了 13 個 `case` | **只列 `PC_ACCOUNT_DB` / `PC_LOG_DB` 兩個** |
| `PC_PARTY` | 無 | 有（`#ifdef SERV_CHANNEL_PARTY`） |
| `PC_PROXY` | 無 | 無 |
| `default` 行為 | log 後丟棄 | log 後**回傳 true（視為已處理）** |

⇒ `CenterServer` 收到送往 `PC_GAME_DB`／`PC_EVENT_DB`／`PC_SCRIPT_DB` 的事件時，
會落進 `default` 被**靜默丟棄**（只留一行 log）。這是舊架構的真實缺陷，重寫時勿複製。

### 5.3 `ePerformerID`：85 個具名路由（**不是** `_ENUM` 巨集）

⚠️ `PI_*` **不是** `_ENUM(...)` 巨集成員（`grep "_ENUM( *PI_"` 回 0），
而是 `KncSend.h` 內手寫的 `enum ePerformerID`（`:112-295`）。
每個成員是 `SC_y | PC_z` 的編譯期組合，**大量成員被行首 `//#ifdef` 註解掉**。

`tools/expand_performer_id.py` 展開結果（TWHK profile）：

| 所屬伺服器 | 具名路由數 |
|---|---|
| `SC_GAME` | 29 |
| `SC_LOGIN` | 22 |
| `SC_GLOBAL` | 10 |
| `SC_CENTER` | 9 |
| `SC_CHANNEL` | 9 |
| 無 `SC_`（`PI_ACCOUNT_DB` / `PI_LOG_DB` / `PI_EVENT_DB` / `PI_SCRIPT_DB`） | 4 |
| `SC_CLIENT` | 1 |
| **合計**（另加 `PI_NULL = -1`） | **84 + 1** |

#### 5.3.1 ⚠️ 兩個「同值不同名」的別名

| 值 | 別名 | 意義 |
|---|---|---|
| `0x000201` | `PI_CN_PROXY` / `PI_LOGIN_PROXY` / `PI_GLOBAL_PROXY` | **三個不同伺服器行程的同一個路由號**——靠各自的行程邊界區分，不是靠值 |
| `0x000554` | `PI_LOGIN_PUBLISHER_BILLING` / `PI_LOGIN_GARENA_BILLING` | PH 版別名，TWHK 不用 |

`ImplPfID( classname, id )`（`Performer.h:94`）只是把 id 存成靜態成員供 `GetPfID()` 回傳，
**沒有「以 PfID 為鍵」的註冊表**（`grep "map<.*ePerformerID"` 回 0）。
⇒ 同一個 PI 被多個類別綁定**不是 bug**，因為那些類別本來就在不同行程。

#### 5.3.2 舊版 §5.3 表格的訂正

| 常數 | 舊值 | 實測值 | 判定 |
|---|---|---|---|
| `PI_GS_PROXY` | 0x101 | **0x000101** | ✅ |
| `PI_GS_USER` | 0x202 | **0x000202** | ✅ |
| `PI_GS_SERVER_SAME` | 0x1204 | **0x001204** | ✅ |
| `PI_CN_USER` | 0x302 | **0x000302** | ✅ |
| `PI_CN_ROOM` | 0x305 | **0x000305** | ✅ |
| `PI_CHANNEL_USER` | 0x402 | **0x000402** | ✅ |
| `PI_LOGIN_USER` | 0x502 | **0x000502** | ✅ |
| `PI_GLOBAL_SERVER` | 0x704 | **0x000704** | ✅ |

（值全部正確，前綴只是寫法差異。`KncSend.h` 的 `enum ePerformerID` 就是這樣寫的。）

---

## 5A. 路由實測：出口、綁定、分派（輪次 17）

本節所有數字可用 `python3 tools/audit_server_routing.py` 重現。

### 5A.1 送包出口共 **4 類**，`KncSend` 只是其中一類

只掃 `KncSend` 會漏掉大半。實測（`KncWX2Server/` 全掃，已剝註解）：

| 出口 | 用法 | 呼叫點 | 目的地表示 | 去向 |
|---|---|---|---|---|
| **A** `KncSend( from, nFrom, to, ... )` | 跨行程 + 本行程 | **364**（`.h` 251 / `.cpp` 113） | `PI_*` 346、`PC_*` 8、變數 10 | `KncSend.cpp` 的 switch |
| **B** `spEvent->SetData( PI_, ... )` | 建好事件再手動 `Queueing*` | **282** | 見下表 | 由呼叫者自選 `Queueing*` |
| **C** `KSession::SendPacket/SendID( PI_, ... )` | 直接寫進 socket | **12** | 全是 `PI_*` | 不經分派，直接序列化 |
| **D** 本行程 `Queueing*` 家族 | 不經路由 | **381** | UID | `QueueingEvent`262 / `QueueingTo`76 / `QueueingToAll`23 / `QueueingEventToRoom`13 / `QueueingEventToMatch`5 / `QueueingByCID`2 |

**⚠️ 陷阱**：`KncSend` 有 **251/364 = 69% 的呼叫點在 `.h` 的 inline template 內**
（如 `GSUser.h:2943` 的 `SendToAccountDB`）。只掃 `.cpp` 會少算 69%。

`SetData(PI_NULL, ...)` 出現 **63/282 次**，那不是「送到 NULL」，而是
**「目的地稍後才決定」**——建立事件後交給 `QueueingToAll` 等本行程函式，`PI_NULL` 只是佔位。

### 5A.2 綁定：101 處 `ImplPfID`，覆蓋 62 個 PI（61 個非 NULL）

```
ImplPfID( KCnUser, PI_CN_USER );   →   const ePerformerID KCnUser::ms_ePfID( PI_CN_USER )
```

實測 **101 處**，其中 **26 處綁 `PI_NULL`**（IOCP、ThreadManager、ScriptRefresh 等不接收路由的物件）。
⇒ 實際接收路由的綁定 = **75 處**，分配到 **61 個** `PI_*`。

**⚠️ 一個 PI 綁多個類別（排除 `PI_NULL`）共 7 組**，全部是「同一支程式碼在
不同國別／不同行程被編譯成不同類別」：

| PI | 綁定類別 | 說明 |
|---|---|---|
| `PI_GS_PUBLISHER_BILLING` | BR/CN/EU/ID/IN/JP/TW/US **8 個**計費管理器 | 依國別 `#ifdef` 擇一編譯 |
| `PI_GS_PUBLISHER_BILLING_DB` | `KGSASBillingDBThread`(TH) / `KGSGASHBillingThread`(TW) | 同上 |
| `PI_LOGIN_NX_AUTH` | `KNexonAuthManager` / `KNexonBillingAuthManager` | 只有一個會編譯 |
| `PI_CN_PARTY` | `KCnParty` / `KCnPartyManager` / `KMatchMakingManager` | ⚠️ 見下 |
| `PI_CN_ROOM` | `KCnBaseRoom` / `KCnRMEventProcess` | 一個是資料容器、一個是處理器 |
| `PI_LOGIN_ROOM` | `KLoginBaseRoom` / `KLoginRMEventProcess` | 同上 |
| `PI_GLOBAL_AUTO_PARTY` | `KAutoParty` / `KAutoPartyMakingManager` | 同上 |

**⚠️ `GlobalServer/MatchMakingManager.cpp:135` 綁的是 `PI_CN_PARTY`**（`SC_CENTER`），
而 `GlobalServer` 是 `SC_GLOBAL`。這是**跨伺服器類別的誤用**，但因為同值 PI 不經過註冊表，
實際只影響 `GetPfID()` 的回報值，不影響路由。重寫時應給它專屬的
`PI_GLOBAL_MATCH_MAKING`（`Matching.cpp` 的 `KMatch` 已用 0x70F）。

### 5A.3 分派：**5 種**函式名、107 個類別、2,495 個相異 EventID

⚠️ 分派函式不只 `ProcessEvent`：

| 函式 | 實作數 |
|---|---|
| `ProcessEvent` | 102 |
| `ProcessNativeEvent` | **6** ← 舊版完全漏掉，`KPvPRoom` 的 33 條 `ERM_*` 全在這裡 |
| `ProcessRecvEvent` | 1 |
| `ProcessEventExpand` | 1 |
| `ProcessAdminEvent` | 1 |

#### ⚠️ 兩個「只看 grep 就會錯」的陷阱

**陷阱 1：`KGSUser` 的分派不是 `CASE()`，是 `EVENT_HANDLER()`**

`GameServer/GSUserFunction.cpp:15240` 在 `switch` 內**重新 `#define`** 巨集：

```cpp
#define EVENT_HANDLER( eventid ) CASE_CHECK_ERR( eventid )
```

而 `GSUser.h:1931` 又 `#undef EVENT_HANDLER` 改成 `DECL_ON_FUNC`。
⇒ 同一個巨集名在不同位置有三種展開；只認 `CASE(` 會讓 **`KGSUser` 的 1,250 條分派全部消失**。

實測語法分佈：

| 語法 | 次數 |
|---|---|
| `CASE` / `_CASE` / `CASE_NOPARAM` | 1,593 |
| `EVENT_HANDLER` | 767 |
| `_EVENT_HANDLER` | 390 |
| `EVENT_HANDLER_NOPARAM` | 109 |

**陷阱 2：`switch` body 由 `#include` 注入**

`GSUserFunction.cpp` 的 `switch` 內沒有任何一行 `CASE`，全部是
`#include "GSUserPvp.h"` 之類。**不展開 include 就統計不到**。

⚠️ 展開 include 時**去重必須只在「當前 include 鏈」上做**（防循環）。
若用全域集合去重，`GSUser*.h` 會先在檔案頂端（透過 `GSUser.h`）被展開一次，
等到 `ProcessEvent` 內真正 `#include "GSUserPvp.h"` 時就被整個丟掉
—— 實測這一個 bug 會讓 `KGSUser` 從 1,250 條掉到 27 條。

**陷阱 3：不能用大括號深度判斷函式邊界**

字串常數裡的 `'{'` / `'}'` 會讓深度永久失衡，導致該檔後面所有函式都不被辨識。
改用「到下一個 `::Process*Event*` 標頭為止」的區間法。

### 5A.4 分派最多的類別（前 10）

| 類別 | 分派 EventID 數 |
|---|---|
| `KGSUser` | **1,250** |
| `KGSGameDBThread` | 194 |
| `KLoginUser` | 153 |
| `KGSLogDBThread` | 101 |
| `KGameServer` | 94 |
| `KRoom` | 57 |
| `KGSAccountDBThread` | 54 |
| `KLoginServer` | 43 |
| `KNexonBillingTCP` | 42 |
| `KLoginGameDBThread` | 39 |

`KGSUser` 一個人就佔 **44%**（1,250/2,831）。⇒ 重寫時這是優先度最高的單一類別。

#### 5A.4.1 `KGSUser` 的 1,250 條有多少真的在 TWHK 生效？

`KGSUser` 共有 **1,250** 個相異分派目標，分佈在兩個函式：
`ProcessEvent` **995** 條、`ProcessEventExpand` **356** 條（數字為出現次數，去重後 1,250）。
下列比例以 `ProcessEvent` 的 995 條為分母：

| | 條數 |
|---|---|
| 總分派條數 | **995** |
| 在**條件編譯**區塊內 | **548（55.1%）** |
| ↳ 其中被 TWHK 關閉的巨集包住 | **62（6.2%）** |
| 無條件 | 447 |
| **⇒ TWHK 實際生效** | **933** |

包住最多分派的巨集（前 5，皆**在 TWHK 開啟**）：

| 巨集 | 包住條數 | TWHK 狀態 |
|---|---|---|
| `SERV_BATTLE_FIELD_SYSTEM` | 224 | ✅ `ServerDefine.h:2768` |
| `SERV_PSHOP_AGENCY` | 22 | ✅ |
| `SERV_GLOBAL_BILLING` | 18 | ✅ `ServerDefine.h:4613` |
| `SERV_ENTRY_POINT` | 14 | ✅ |
| `SERV_SECOND_SECURITY` | 13 | ✅ |

**TWHK 關閉的巨集**（`ServerDefine_Global.h` `#undef` 或 `ServerDefine.h` 的 `//#define`）：
`SERV_LOCAL_RANKING_SYSTEM`（12 條）、`SERV_RELATIONSHIP_EVENT_INT`（12 條）、
`SERV_EVENT_BINGO`（12 條）、`SERV_RECRUIT_EVENT_BASE`（9 條）、`SERV_NEXON_COUPON_SYSTEM`（8 條）。

⇒ **結論**：`KGSUser` 的分派**不是**「大部分被巨集關掉」，93.8% 在 TWHK 是活的。
重寫時這 933 條全部都要有對應處理。

⇒ **方法論告誡**：只用「條件編譯佔比」估死碼會嚴重高估（55% vs 實際 6.2%）。
必須先求值 `#ifdef` 鏈（§5.1.1 的判定方法）。

#### 5A.4.2 重寫工單：`KGSUser` 按子系統拆分（輪次 18）

「44% 在 `KGSUser`」對排工沒有用。按子系統拆開後才能分配人力。
工具：`python3 tools/audit_gsuser_subsystems.py`

| 子系統（`GameServer/GSUser*.h`） | 分派 | TWHK 生效 | 佔比 | 被哪個巨集關掉 |
|---|---|---|---|---|
| `GSUserGameCommon.h` | 212 | **151** | 13.9% | `SERV_UNIT_WAIT_DELETE` 等 |
| `GSUserRoomCommon.h` | 104 | **101** | 9.3% | `SERV_DUNGEON_REQUIRED_ITEM_BUG` |
| `GSUserAdminCheat.h` | 85 | **79** | 7.3% | `SERV_SKILL_PAGE_SYSTEM` |
| `GSUserInventory.h` | 104 | **74** | 6.8% | `SERV_TIME_OPEN_RANDOM_ITEM_EVENT` |
| `GSUserGuild.h` | 65 | **64** | 5.9% | `SERV_GUILD_CHANGE_NAME` |
| `GSUserPvp.h` | 68 | **63** | 5.8% | `SERVER_PVP_BASE_DEFENCE_TEST` |
| `GSUserRelationship.h` | 63 | **63** | 5.8% | — |
| `GSUserNewParty.h` | 63 | **62** | 5.7% | `SERV_FIX_MANUAL_PARTY_DUNGEON_POPUP_BUG` |
| `GSUserDungeon.h` | 59 | **56** | 5.2% | `SERV_STAGE_CLEAR_IN_SERVER` |
| `GSUserCashShop.h` | 76 | **48** | 4.4% | `SERV_NEXON_AUTH_SOAP` |
| `GSUserPersonalShop.h` | 45 | **44** | 4.1% | `SERV_TRADE_LOGIC_CHANGE_PERSONAL_SHOP` |
| `GSUserMessenger.h` | 39 | **39** | 3.6% | — |
| `GSUserSession.h` | 54 | **37** | 3.4% | `SERV_CHANNELING_SOAP` |
| `GSUserSecurity.h` | 39 | **31** | 2.9% | `SERV_CLIENT_SCRIPT` |
| `GSUserPet.h` | 32 | **30** | 2.8% | `SERV_EVENT_VC` |
| `GSUserBattleField.h` | 34 | **30** | 2.8% | `SERV_BATTLE_FIELD_BOSS` |
| `GSUserTrade.h` | 31 | **29** | 2.7% | `SERV_TRADE_LOGIC_CHANGE_TRADE` |
| `GSUserMatch.h` | 27 | **27** | 2.5% | — |
| `GSUserAutoParty.h` | 20 | **20** | 1.8% | — |
| `GSUserLetter.h` | 22 | **19** | 1.8% | `SERV_TRADE_LOGIC_CHANGE_LETTER` |
| `GSUserField.h` | 17 | **17** | 1.6% | — |
| `GSUserGiant.h` | 7 | **0** | 0.0% | `SERV_COUNTRY_CN`（TWHK 不含） |
| **合計** | **1,266** | **1,084** | 100% | |

**⚠️ `GSUserParty.h` 的 75 條在 TWHK 不編譯**：它位在
`#ifdef SERV_BATTLE_FIELD_SYSTEM` / `#else` 的 **`#else` 分支**，
而該巨集在 `ServerDefine.h:2768` 是**開啟**的 ⇒ 走的是 `GSUserNewParty.h`。

#### 數字對帳（三個數字都對，定義不同）

```
1,341 = 1,266（經 include 可見的子系統）+ 75（GSUserParty.h，不編譯）
1,250 = 1,341 − 91（同一 EventID 在 ProcessEvent 與 ProcessEventExpand 各出現一次）
1,084 = 1,266 中 TWHK 條件編譯成立的（出現次數）
```

⇒ 「`KGSUser` 有 1,250 個相異 EventID」與「TWHK 生效 1,084 條」**不衝突**，
前者是去重後的 EventID 數，後者是出現次數。引用時必須連度量名一起寫。

#### 重寫優先序（依 TWHK 生效量）

| 優先 | 子系統 | 生效分派 | 理由 |
|---|---|---|---|
| P0 | `GSUserGameCommon` + `GSUserRoomCommon` | **252（23%）** | 兩者合計近四分之一，且是房間/副本的核心狀態機 |
| P1 | `GSUserInventory` + `GSUserCashShop` + `GSUserPersonalShop` + `GSUserTrade` | **195（18%）** | 物品與交易，涉及金額，錯誤成本最高 |
| P2 | `GSUserAdminCheat` + `GSUserSecurity` | **110（10%）** | 反外掛，可先留 pass-through 但必須保留審計 |
| P3 | `GSUserPvp` + `GSUserNewParty` + `GSUserMatch` + `GSUserAutoParty` | **172（16%）** | PvP／組隊／配對，與 `GlobalServer` 強耦合 |
| P4 | `GSUserDungeon` + `GSUserField` + `GSUserBattleField` | **103（10%）** | 副本與戰場 |
| P5 | `GSUserGuild` + `GSUserRelationship` + `GSUserMessenger` + `GSUserLetter` | **185（17%）** | 社交，可獨立成服務 |
| — | `GSUserSession` + `GSUserPet` + 其他 | **67（6%）** | |
| ✗ | `GSUserGiant` | 0 | TWHK 不含，**整檔可刪** |

⇒ **`GSUserGiant.h` 的 7 條在 TWHK 全死**，重寫時直接不移植。
⇒ 這張表可以直接當成 7 個獨立 PR 的界線。

#### 5A.4.3 七個工單的完整 EventID 清單（輪次 21）

§5A.4.2 給的是「哪個子系統、幾條、佔幾個 %」。那個粒度能決定**先做哪一組**，
但不能派工 —— 工程師拿到「P1 共 195 條」仍然不知道要實作哪些 EventID。

工具：`python3 tools/expand_gsuser_workorders.py`
（`--count` 只印摘要、`--group P1` 只印某組）

**對帳**：本節 7 組合計 **1,084**，與 §5A.4.2 完全一致（逐組也一致，見下表）。

| 組 | 名稱 | 條數 | 相異 EventID | 與 §5A.4.2 |
|---|---|---|---|---|
| P0 | 房間/副本核心狀態機 | 252 | 252 | ✅ |
| P1 | 物品與交易（金額相關） | 195 | 195 | ✅ |
| P2 | 反外掛 | 110 | 110 | ✅ |
| P3 | PvP／組隊／配對 | 172 | 172 | ✅ |
| P4 | 副本與戰場 | 103 | 103 | ✅ |
| P5 | 社交 | 185 | 185 | ✅ |
| PX | 其餘 | 67 | 67 | ✅ |
| | **合計** | **1,084** | **1,084** | ✅ |

⇒ 每組「條數＝相異 EventID 數」不是巧合：**TWHK 生效的分派沒有重複 EventID**（見下方說明）。

##### 對帳式「−91」的真相：16 個 `#ifdef/#else` 互斥分支

`1,250 = 1,341 − 91` 的那個 91，本輪把它拆開了：

```
91 = 75（GSUserParty.h 在 TWHK 不編譯）
   + 16（同一 EventID 在兩處各出現一次）
```

那 16 個**全部**是 `#ifdef X / #else` 的互斥分支，逐一分佈如下：

| EventID | 活的那條 | 死的那條 | 分歧巨集 |
|---|---|---|---|
| `DBE_ACCOUNT_DELETE_UNIT_ACK` | `GameCommon:37` | `GameCommon:35` | `SERV_UNIT_WAIT_DELETE` |
| `DBE_ACCOUNT_SELECT_UNIT_ACK` | `GameCommon:44` | `GameCommon:47` | `SERV_SELECT_UNIT_PACKET_DIVISION` |
| `DBE_GAME_SELECT_UNIT_ACK` | `GameCommon:43` | `GameCommon:46` | `SERV_SELECT_UNIT_PACKET_DIVISION` |
| `EGS_ADMIN_AUTO_GET_ALL_SKILL_REQ` | `AdminCheat:213` | `AdminCheat:215` | `SERV_SKILL_PAGE_SYSTEM` |
| `EGS_ADMIN_CHEAT_GET_ALL_SKILL_REQ` | `AdminCheat:135` | `AdminCheat:137` | `SERV_SKILL_PAGE_SYSTEM` |
| `EGS_ADMIN_INIT_SKILL_TREE_REQ` | `AdminCheat:48` | `AdminCheat:50` | `SERV_SKILL_PAGE_SYSTEM` |
| `EGS_RESULT_SUCCESS_REQ` | `RoomCommon:125` | `RoomCommon:127` | `SERV_COLLECTION_OF_RELAY_AND_P2P_INFO` |
| `EPM_PARTY_GAME_START_OPINION_CHECK_NOT` | `NewParty:61` | `NewParty:63` | `SERV_FIX_MANUAL_PARTY_DUNGEON_POPUP_BUG` |
| `ERM_BUY_PERSONAL_SHOP_ITEM_COMPLETE_NOT` | `PersonalShop:47` | `PersonalShop:49` | `SERV_TRADE_LOGIC_CHANGE_PERSONAL_SHOP` |
| `ERM_DB_UPDATE_TRADE_COMPLETE_NOT` | `Trade:52` | `Trade:57` | `SERV_TRADE_LOGIC_CHANGE_TRADE` |
| `ERM_DUNGEON_SECRET_STAGE_ENTER_CHECK_NOT` | `Dungeon:53` | `Dungeon:55` | `SERV_STAGE_CLEAR_IN_SERVER` |
| `ERM_JOIN_BATTLE_FIELD_ACK` | `BattleField:30` | `BattleField:32` | `SERV_BATTLE_FIELD_BOSS` |
| `ERM_LEAVE_ROOM_ACK` | `RoomCommon:38` | `RoomCommon:40` | `SERV_DUNGEON_REQUIRED_ITEM_BUG` |
| `ERM_SERVER_CHECK_HACK_USER_NOT` | `Security:54` | `Security:60` | `SERV_SERVER_CHECK_HACK_USER_REQ_ACK` |
| `ERM_UDP_KICK_STATE_CHANGE_FIELD_NOT` | `GameCommon:376` | `Pvp:117` | `UDP_CAN_NOT_SEND_USER_KICK` |
| `ERM_USER_UNIT_DIE_ACK` | `RoomCommon:74` | `RoomCommon:76` | `SERV_ADD_TITLE_CONDITION` |

⚠️ **這 16 個不是重複分派 bug**。它們是「同一事件在兩種條件下用**不同的 handler 型別**
處理」，例如 `EVENT_HANDLER(...)` 與 `EVENT_HANDLER_NOPARAM(...)`，
或綁到不同的參數 struct。switch 裡**始終只有一條可達**。

⇒ 所以「TWHK 生效的分派**沒有任何 EventID 重複**」是成立的，
這是 §5A.4.2 表中每組「條數＝相異 ID 數」的原因。

##### 各組 EventID 清單

以下清單即「重寫時必須有對應處理」的完整集合。
格式：`` `EventID` `` ，分組按子系統；行號見工具原始輸出（`--group P0` 等）。

##### P0 房間/副本核心狀態機：252 條

**`GSUserGameCommon.h`（151 條）**

· `EGS_MY_UNIT_AND_INVENTORY_INFO_LIST_REQ` · `DBE_MY_UNIT_AND_INVENTORY_INFO_LIST_ACK` · `EGS_CREATE_UNIT_REQ`
· `DBE_GAME_CREATE_UNIT_ACK` · `DBE_ACCOUNT_CREATE_UNIT_ACK` · `EGS_DELETE_UNIT_REQ`
· `DBE_GAME_DELETE_UNIT_ACK` · `DBE_ACCOUNT_DELETE_UNIT_ACK` · `EGS_SELECT_UNIT_REQ`
· `DBE_GAME_SELECT_UNIT_ACK` · `DBE_ACCOUNT_SELECT_UNIT_ACK` · `EGS_GET_MY_INVENTORY_REQ`
· `EGS_ENTER_EQUIP_SHOP_REQ` · `EGS_ENTER_NPC_HOUSE_REQ` · `EGS_CHAT_REQ`
· `ERM_CHAT_ACK` · `ERM_CHAT_NOT` · `ELG_CHAT_ACK`
· `ELG_CHAT_NOT` · `EGS_NEW_QUEST_REQ` · `DBE_NEW_QUEST_ACK`
· `EGS_TALK_WITH_NPC_REQ` · `EGS_GIVE_UP_QUEST_REQ` · `EGS_GATHER_GIVE_UP_QUEST_REQ`
· `DBE_GIVE_UP_QUEST_ACK` · `EGS_ALL_COMPLETED_QUEST_COMPLETE_REQ` · `EGS_QUEST_COMPLETE_REQ`
· `DBE_QUEST_COMPLETE_ACK` · `ECN_NOTIFY_MSG_NOT` · `EGS_CHANGE_OPTION_PLAY_GUIDE_REQ`
· `EGS_CHANGE_OPTION_PLAY_GUIDE_ACK` · `EGS_SEARCH_UNIT_REQ` · `EGS_GET_CONNECTION_UNIT_INFO_REQ`
· `EGS_WATCH_UNIT_REQ` · `ELG_SEARCH_UNIT_ACK` · `DBE_SEARCH_UNIT_ACK`
· `ELG_GET_UNIT_INFO_REQ` · `ERM_GET_UNIT_INFO_REQ` · `ERM_SEARCH_UNIT_ACK`
· `EGS_GET_SKILL_REQ` · `DBE_INSERT_SKILL_ACK` · `EGS_CHANGE_SKILL_SLOT_REQ`
· `EGS_NEW_BLACKLIST_USER_REQ` · `ELG_SEARCH_BLACK_LIST_UNIT_ACK` · `DBE_NEW_BLACKLIST_USER_ACK`
· `EGS_DEL_BLACKLIST_USER_REQ` · `DBE_DEL_BLACKLIST_USER_ACK` · `EGS_UPDATE_COMMUNITY_OPTION_REQ`
· `EGS_FRAME_AVERAGE_REQ` · `EGS_CHANGE_NICK_NAME_REQ` · `DBE_CHANGE_NICK_NAME_ACK`
· `DBE_CHANGE_UNIT_CLASS_ACK` · `EGS_INIT_SKILL_TREE_REQ` · `DBE_INIT_SKILL_TREE_ACK`
· `EGS_RECOMMEND_USER_REQ` · `DBE_RECOMMEND_USER_ACK` · `ELG_RECOMMEND_USER_RESULT_NOT`
· `ERM_RESTORE_SPIRIT_NOT` · `EGS_DEL_TUTORIAL_REQ` · `DBE_DEL_TUTORIAL_ACK`
· `ELG_TUTORIAL_UPDATE_UNIT_INFO_NOT` · `ELG_DEL_TUTORIAL_NOT` · `EGS_TUTORIAL_STUDENT_LIST_REQ`
· `EGS_REQUEST_TUTORIAL_REQ` · `ELG_REQUEST_TUTORIAL_NOT` · `EGS_REQUEST_TUTORIAL_REPLY_NOT`
· `ELG_REQUEST_TUTORIAL_REPLY_NOT` · `DBE_INSERT_TUTORIAL_ACK` · `EGS_RESET_SKILL_REQ`
· `DBE_RESET_SKILL_ACK` · `EGS_CURRENT_TIME_REQ` · `DBE_EXPAND_INVENTORY_SLOT_ACK`
· `DBE_EXPAND_SKILL_SLOT_ACK` · `DBE_EXPAND_CHAR_SLOT_ACK` · `DBE_UPDATE_EVENT_TIME_ACK`
· `ELG_NEW_RECORD_RANKING_SUCCESS_NOT` · `EGS_GET_RANKING_INFO_REQ` · `EGS_EQUIP_TITLE_REQ`
· `DBE_INSERT_TITLE_ACK` · `ELG_INSERT_TITLE_NOT` · `DBE_DELETE_NICK_NAME_ACK`
· `DBE_UNSEAL_SKILL_ACK` · `ERM_CHAR_LEVEL_UP_NOT` · `EGS_USE_MEGAPHONE_REQ`
· `ECN_MEGAPHONE_MESSAGE_NOT` · `EGS_CHECK_TIME_EVENT_COMPLETE_REQ` · `DBE_CHECK_TIME_EVENT_COMPLETE_ACK`
· `EGS_GET_RECOMMEND_USER_LIST_REQ` · `DBE_GET_RECOMMEND_USER_LIST_ACK` · `ELG_GET_RECOMMEND_USER_LIST_ACK`
· `ELG_RECOMMEND_USER_INFO_NOT` · `DBE_EXPAND_SKILL_NOTE_PAGE_ACK` · `EGS_REG_SKILL_NOTE_MEMO_REQ`
· `DBE_REG_SKILL_NOTE_MEMO_ACK` · `EGB_UPDATE_WORLD_BUFF_NOT` · `EGB_THE_GATE_OF_DARKNESS_INDIVIDUAL_BUFF_NOT`
· `EGS_KEYBOARD_MAPPING_INFO_WRITE_REQ` · `DBE_KEYBOARD_MAPPING_INFO_WRITE_ACK` · `DBE_KEYBOARD_MAPPING_INFO_READ_ACK`
· `EGS_UPDATE_PLAY_STATUS_NOT` · `EPM_BROADCAST_PARTY_MEMBER_STATUS_NOT` · `EGS_USE_SKILL_BUFF_IN_PLAY_NOT`
· `ERM_USE_SKILL_BUFF_IN_PLAY_BROAD_NOT` · `EGS_CHAT_OPTION_INFO_WRITE_REQ` · `DBE_CHAT_OPTION_INFO_WRITE_ACK`
· `DBE_CHAT_OPTION_INFO_READ_ACK` · `EGS_UPDATE_USER_UNIT_BUFF_INFO_NOT` · `ERM_UPDATE_USER_UNIT_BUFF_INFO_BROAD_NOT`
· `EGS_UPDATE_NPC_UNIT_BUFF_INFO_NOT` · `ERM_UPDATE_NPC_UNIT_BUFF_INFO_BROAD_NOT` · `ERM_UPDATE_QUEST_INFO_NOT`
· `ELG_UPDATE_USER_UNIT_BUFF_INFO_ACK` · `DBE_NEW_ACCOUNT_QUEST_ACK` · `DBE_NEW_ACCOUNT_QUEST_GAME_DB_ACK`
· `DBE_ACCOUNT_QUEST_COMPLETE_ACK` · `DBE_ACCOUNT_QUEST_COMPLETE_GAME_DB_ACK` · `EGS_SUPPORT_MATERIAL_EVENT_TIME_REQ`
· `EGS_USER_COMMUNITY_SURVEY_NEW_REQ` · `EGS_CATCH_HACKUSER_INFO_NOT` · `EGS_GET_ADVERTISEMENT_EVENT_REQ`
· `EGS_WARP_BY_BUTTON_REQ` · `EGS_FORCE_RELAY_NOT` · `ERM_FORCE_RELAY_NOT`
· `ERM_UDP_KICK_STATE_CHANGE_FIELD_NOT` · `EGS_SKILL_USE_REQ` · `DBE_CHANGE_PET_ID_ACK`
· `EGS_2013_EVENT_MISSION_COMPLETE_REQ` · `DBE_2013_EVENT_MISSION_COMPLETE_ACK` · `EGS_2014_EVENT_MISSION_COMPLETE_REQ`
· `DBE_2014_EVENT_MISSION_COMPLETE_ACK` · `EGS_UNLIMITED_SECOND_CHANGE_JOB_NOT` · `EGS_START_CHECK_POWER_REQ`
· `DBE_START_CHECK_POWER_ACK` · `DBE_UPDATE_CHECK_POWER_ACK` · `EGS_KOM_FILE_CHECK_LOG_REQ`
· `EGS_GET_NEXT_SKILL_PAGE_ED_REQ` · `EGS_EXPAND_SKILL_PAGE_REQ` · `DBE_EXPAND_SKILL_PAGE_ACK`
· `EGS_DECIDE_TO_USE_THIS_SKILL_PAGE_REQ` · `DBE_DECIDE_TO_USE_THIS_SKILL_PAGE_ACK` · `EGS_CHARACTER_LIST_REQ`
· `EGS_CHARACTER_LIST_1ST_ACK` · `EGS_CHARACTER_LIST_ACK` · `EGS_CREATE_NEW_UNIT_REQ`
· `EGS_ENTRY_POINT_DELETE_UNIT_REQ` · `EGS_ENTRY_POINT_CHECK_NICK_NAME_REQ` · `EGS_ENTRY_POINT_CHECK_NICK_NAME_ACK`
· `EGS_GET_CREATE_UNIT_TODAY_COUNT_REQ` · `EGS_GET_CREATE_UNIT_TODAY_COUNT_ACK` · `EGS_GET_CREATE_UNIT_TODAY_COUNT_1ST_ACK`
· `EGS_ENTRY_POINT_CHANGE_NICK_NAME_REQ`

**`GSUserRoomCommon.h`（101 條）**

· `EGS_CREATE_ROOM_REQ` · `EGS_CREATE_TUTORIAL_ROOM_REQ` · `ERM_OPEN_ROOM_ACK`
· `EGS_JOIN_ROOM_REQ` · `ERM_JOIN_ROOM_ACK` · `ERM_JOIN_ROOM_NOT`
· `EGS_QUICK_JOIN_REQ` · `ERM_QUICK_JOIN_ACK` · `EGS_LEAVE_ROOM_REQ`
· `ERM_LEAVE_ROOM_ACK` · `ERM_LEAVE_ROOM_NOT` · `EGS_BAN_USER_REQ`
· `ERM_BAN_USER_ACK` · `ERM_BAN_USER_NOT` · `EGS_STATE_CHANGE_GAME_START_REQ`
· `EGS_GAME_LOADING_REQ` · `ERM_GAME_START_ACK` · `ERM_GAME_START_NOT`
· `ERM_GAME_LOADING_ACK` · `ERM_GAME_LOADING_NOT` · `ERM_GAME_LOADING_TIME_OUT_NOT`
· `ERM_GAME_LOADING_ALL_UNIT_OK_NOT` · `ERM_PLAY_START_NOT` · `EGS_END_GAME_REQ`
· `ERM_END_GAME_ACK` · `ERM_END_GAME_NOT` · `EGS_STATE_CHANGE_RESULT_REQ`
· `ERM_STATE_CHANGE_RESULT_ACK` · `ERM_STATE_CHANGE_RESULT_NOT` · `EGS_USER_UNIT_RE_BIRTH_POS_REQ`
· `ERM_USER_UNIT_RE_BIRTH_POS_ACK` · `ERM_USER_UNIT_RE_BIRTH_NOT` · `EGS_ROOM_LIST_REQ`
· `EGS_USER_UNIT_DIE_REQ` · `ERM_USER_UNIT_DIE_ACK` · `ERM_USER_UNIT_DIE_NOT`
· `EGS_USER_UNIT_DIE_COMPLETE_REQ` · `ERM_USER_UNIT_DIE_COMPLETE_ACK` · `ERM_USER_UNIT_DIE_COMPLETE_NOT`
· `ERM_REMAINING_PLAY_TIME_NOT` · `ERM_PLAY_TIME_OUT_NOT` · `EGS_MY_USER_UNIT_INFO_TO_SERVER_REQ`
· `ERM_MY_USER_UNIT_INFO_TO_SERVER_ACK` · `EGS_NPC_UNIT_CREATE_REQ` · `ERM_NPC_UNIT_CREATE_ACK`
· `ERM_NPC_UNIT_CREATE_NOT` · `EGS_NPC_UNIT_DIE_REQ` · `ERM_NPC_UNIT_DIE_ACK`
· `ERM_NPC_UNIT_DIE_NOT` · `ERM_BATTLE_FIELD_NPC_UNIT_DIE_NOT` · `ERM_DROP_ITEM_NOT`
· `EGS_GET_ITEM_REQ` · `ERM_GET_ITEM_ACK` · `ERM_GET_ITEM_NOT`
· `ERM_GET_ITEM_INSERT_TO_INVENTORY_NOT` · `DBE_GET_ITEM_INSERT_TO_INVENTORY_ACK` · `EGS_GET_TEMP_ITEM_REQ`
· `DBE_GET_TEMP_ITEM_ACK` · `EGS_DELETE_TEMP_ITEM_REQ` · `EGS_REFRESH_ROOM_REQ`
· `ERM_REFRESH_ROOM_ACK` · `ERM_CHECK_INVALID_ZOMBIE_USER_NOT` · `ERM_CHECK_INVALID_ROOM_NOT`
· `EGS_RESULT_SUCCESS_REQ` · `ERM_RESULT_SUCCESS_ACK` · `ERM_RESULT_ALL_UNIT_SUCCESS_NOT`
· `EGS_SQUARE_LIST_REQ` · `EGS_JOIN_SQUARE_REQ` · `ERM_JOIN_SQUARE_ACK`
· `ERM_JOIN_SQUARE_NOT` · `EGS_LEAVE_SQUARE_REQ` · `ERM_LEAVE_SQUARE_ACK`
· `ERM_LEAVE_SQUARE_NOT` · `EGS_SQUARE_UNIT_SYNC_DATA_REQ` · `ERM_SQUARE_UNIT_SYNC_DATA_NOT`
· `EGS_CREATE_TC_ROOM_REQ` · `ERM_OPEN_TC_ROOM_ACK` · `EGS_END_TC_GAME_REQ`
· `ERM_END_TC_GAME_ACK` · `EGS_SET_TC_REMAINING_TIME_REQ` · `ERM_SET_TC_REMAINING_TIME_ACK`
· `ERM_LEAVE_TC_ROOM_ACK` · `EGS_ADD_ON_STAT_REQ` · `ERM_ADD_ON_STAT_ACK`
· `ERM_ADD_ON_STAT_NOT` · `ERM_ZERO_ENDURANCE_ITEM_IN_ROOM_NOT` · `ERM_CHANGE_ROOM_USER_INFO_NOT`
· `ERM_CHANGE_SQUARE_USER_INFO_NOT` · `EGS_BUFF_SKILL_INFO_CONVEY_REQ` · `ERM_BUFF_SKILL_INFO_CONVEY_ACK`
· `ERM_BUFF_SKILL_INFO_CONVEY_NOT` · `ERM_CREATE_ATTRIB_NPC_NOT` · `ERM_ACTIVATE_BUFF_NOT`
· `ECN_PARTY_BUFF_UPDATE_NOT` · `ERM_UPDATE_BUFF_INFO_IN_ROOM_NOT` · `EGS_CHECK_EXIST_MONSTER_UID_REQ`
· `ERM_CHECK_EXIST_MONSTER_UID_ACK` · `EGS_UDP_PING_SCORE_NOT` · `ERM_CHECK_PING_SCORE_CHANGE_HOST_NOT`
· `EGB_TIME_ENCHANT_EVENT_DROP_NOT` · `ERM_UPDATE_BUFF_INFO_NOT`

##### P1 物品與交易：195 條

**`GSUserInventory.h`（74 條）**

· `EGS_BUY_ED_ITEM_REQ` · `DBE_BUY_ED_ITEM_ACK` · `EGS_SELL_ED_ITEM_REQ`
· `ERM_CHECK_SELL_ED_ITEM_ACK` · `DBE_INSERT_ITEM_ACK` · `EGS_CHANGE_INVENTORY_SLOT_ITEM_REQ`
· `DBE_CHANGE_INVENTORY_SLOT_ITEM_ACK` · `ERM_CHANGE_EQUIPPED_ITEM_IN_FIELD_NOT` · `ERM_CHANGE_EQUIPPED_ITEM_IN_SQUARE_NOT`
· `ERM_CHANGE_EQUIPPED_ITEM_IN_ROOM_NOT` · `EGS_DELETE_ITEM_REQ` · `EGS_USE_QUICK_SLOT_REQ`
· `EGS_USE_DEFENCE_DUNGEON_QUICK_SLOT_REQ` · `ERM_USE_QUICK_SLOT_NOT` · `EGS_REPAIR_ITEM_REQ`
· `ERM_REPAIR_ITEM_NOT` · `EGS_OPEN_RANDOM_ITEM_REQ` · `DBE_OPEN_RANDOM_ITEM_ACK`
· `EGS_ITEM_MANUFACTURE_REQ` · `DBE_ITEM_MANUFACTURE_ACK` · `EGS_RESOLVE_ITEM_REQ`
· `DBE_RESOLVE_ITEM_ACK` · `EGS_ENCHANT_ITEM_REQ` · `DBE_ENCHANT_ITEM_ACK`
· `EGS_SOCKET_ITEM_REQ` · `DBE_SOCKET_ITEM_ACK` · `EGS_ATTRIB_ENCHANT_ITEM_REQ`
· `DBE_ATTRIB_ENCHANT_ITEM_ACK` · `EGS_IDENTIFY_ITEM_REQ` · `DBE_IDENTIFY_ITEM_ACK`
· `EGS_USE_ITEM_IN_INVENTORY_REQ` · `DBE_USE_ITEM_IN_INVENTORY_ACK` · `EGS_RESTORE_ITEM_REQ`
· `DBE_RESTORE_ITEM_ACK` · `EGS_ENCHANT_ATTACH_ITEM_REQ` · `DBE_ENCHANT_ATTACH_ITEM_ACK`
· `EGS_ITEM_EXCHANGE_REQ` · `DBE_ITEM_EXCHANGE_ACK` · `EGS_GET_MY_BANK_INFO_REQ`
· `EGS_SEAL_ITEM_REQ` · `DBE_SEAL_ITEM_ACK` · `EGS_UNSEAL_ITEM_REQ`
· `DBE_UNSEAL_ITEM_ACK` · `ERM_CLEAR_TEMP_INVENTORY_NOT` · `DBE_RESET_PERIOD_ITEM_ACK`
· `EGS_ATTRIB_ATTACH_ITEM_REQ` · `DBE_ATTRIB_ATTACH_ITEM_ACK` · `EGS_SORT_CATEGORY_ITEM_REQ`
· `DBE_ITEM_EXCHANGE_LIMIT_CHECK_ACK` · `DBE_SHARING_BACK_OPEN_ACK` · `EGS_GET_SHARE_BANK_REQ`
· `DBE_GET_SHARE_BANK_ACK` · `DBE_UPDATE_SHARE_ITEM_ACK` · `DBE_UPDATE_SHARE_ITEM_FOR_MOVE_SLOT_ACK`
· `EPUBLISHER_CHARGE_POINT_ACK` · `EGS_ITEM_EVALUATE_REQ` · `DBE_ITEM_EVALUATE_ACK`
· `EGS_RESTORE_ITEM_EVALUATE_REQ` · `DBE_RESTORE_ITEM_EVALUATE_ACK` · `EGS_ITEM_CONVERT_REQ`
· `DBE_ITEM_CONVERT_ACK` · `EGB_TIME_ENCHANT_EVENT_CUBE_NOT` · `EGB_EXCHANGE_LIMIT_ACK`
· `EGS_ITEM_EXTRACT_REQ` · `DBE_ITEM_EXTRACT_ACK` · `EGS_USE_FINALITY_SKILL_REQ`
· `DBE_USE_FINALITY_SKILL_ACK` · `EGS_EXPAND_BANK_SLOT_ED_REQ` · `DBE_EXPAND_BANK_INVENTORY_ACK`
· `EGS_GET_NEXT_BANK_ED_REQ` · `EGS_EXPAND_INVENTORY_ED_REQ` · `EGS_GET_NEXT_INVENTORY_ED_REQ`
· `EGS_SOCKET_EXPAND_ITEM_REQ` · `DBE_SOCKET_EXPAND_ITEM_ACK`

**`GSUserCashShop.h`（48 條）**

· `EGS_BILL_PRODUCT_INFO_REQ` · `EGS_BILL_INVENTORY_INQUIRY_REQ` · `EBILL_INVENTORY_INQUIRY_ACK`
· `EBILL_PREPARE_BUY_PRODUCT_ACK` · `EBILL_BUY_PRODUCT_ACK` · `EGS_BILL_GET_PURCHASED_CASH_ITEM_REQ`
· `EBILL_PICK_UP_ACK` · `EBILL_GIFT_ITEM_ACK` · `DBE_GET_NICKNAME_BY_UNITUID_ACK`
· `EPUBLISHER_BILLING_BALANCE_ACK` · `EBILL_CHECK_BALANCE_ACK` · `EGS_EXCHANGE_CASH_REQ`
· `EBILL_EXCHANGE_CASH_ACK` · `DBE_PRESENT_CASH_ITEM_CHECK_NICKNAME_ACK` · `EBILL_PREPARE_GIFT_ITEM_ACK`
· `EGS_CHECK_BALANCE_REQ` · `EGS_APPLY_COUPON_REQ` · `EBILL_USE_COUPON_ACK`
· `EBILL_USE_COUPON_RESERVE_ACK` · `EBILL_USE_COUPON_RESULT_ACK` · `EGS_PURCHASED_CASH_ITEM_LIST_REQ`
· `EGS_GET_PURCHASED_CASH_ITEM_REQ` · `ENX_BT_NISMS_INVENTORY_PICK_UP_ACK` · `ENX_BT_NISMS_INVENTORY_PICK_UP_ONCE_ACK`
· `DBE_INSERT_PURCHASED_CASH_ITEM_ACK` · `DBE_INSERT_PURCHASED_CASH_PACKAGE_ACK` · `EGS_CASH_PRODUCT_INFO_REQ`
· `EGS_BUY_CASH_ITEM_REQ` · `ENX_BT_PURCHASE_ITEM_ACK` · `EGS_PRESENT_CASH_ITEM_REQ`
· `ENX_BT_PURCHASE_GIFT_ACK` · `ELG_PRESENT_CASH_ITEM_ACK` · `EGS_BUY_CASH_ITEM_AUTOMATIC_PAYMENT_REQ`
· `ENX_BT_CHECK_AUTO_PAYMENT_USER_ACK` · `EGS_GET_PURCHASED_PACKAGE_CASH_ITEM_REQ` · `ENX_BT_NISMS_INVENTORY_PICK_UP_FOR_PACKAGE_ACK`
· `EGS_CHECK_PRESENT_CASH_INVENTORY_NOT` · `ELG_PRESENT_MESSAGE_TO_RECEIVER_NOT` · `DBE_INSERT_CASH_SKILL_POINT_ACK`
· `DBE_EXPIRE_CASH_SKILL_POINT_ACK` · `DBE_GET_WISH_LIST_ACK` · `EGS_GET_WISH_LIST_REQ`
· `EGS_MODIFY_WISH_LIST_REQ` · `EGS_CASH_ITEM_REFUND_REQ` · `ENX_BT_REFUND_ACK`
· `DBE_BUY_UNIT_CLASS_CHANGE_ACK` · `EGS_VISIT_CASH_SHOP_NOT` · `DBE_INSERT_WARP_VIP_ACK`

**`GSUserPersonalShop.h`（44 條）**

· `EGS_CREATE_PERSONAL_SHOP_REQ` · `ERM_CHECK_OPEN_PERSONAL_SHOP_ACK` · `ERM_OPEN_PERSONAL_SHOP_ACK`
· `EGS_REG_PERSONAL_SHOP_ITEM_REQ` · `ERM_REG_PERSONAL_SHOP_ITEM_ACK` · `EGS_JOIN_PERSONAL_SHOP_REQ`
· `ERM_CHECK_JOIN_PERSONAL_SHOP_ACK` · `ERM_JOIN_PERSONAL_SHOP_ACK` · `EGS_BREAK_PERSONAL_SHOP_REQ`
· `ERM_BREAK_PERSONAL_SHOP_ACK` · `ERM_BREAK_PERSONAL_SHOP_NOT` · `EGS_LEAVE_PERSONAL_SHOP_REQ`
· `ERM_LEAVE_PERSONAL_SHOP_ACK` · `EGS_BUY_PERSONAL_SHOP_ITEM_REQ` · `ERM_BUY_PERSONAL_SHOP_ITEM_ACK`
· `ERM_UPDATE_SQUARE_PERSONAL_SHOP_INFO_NOT` · `ERM_CONFIRM_BUY_PERSONAL_SHOP_ITEM_REQ` · `ERM_UPDATE_PERSONAL_SHOP_ITEM_INFO_NOT`
· `ERM_BUY_PERSONAL_SHOP_ITEM_COMPLETE_NOT` · `DBE_INSERT_BUY_PERSONAL_SHOP_ITEM_ACK` · `EGS_SEARCH_TRADE_BOARD_REQ`
· `DBE_INSERT_PERIOD_PSHOP_AGENCY_ACK` · `ERM_CHECK_MY_PSHOP_AGENCY_INFO_ACK` · `EGS_CREATE_PSHOP_AGENCY_REQ`
· `ERM_OPEN_PSHOP_AGENCY_ACK` · `ERM_CHECK_OPEN_PSHOP_AGENCY_ACK` · `EGS_REG_PSHOP_AGENCY_ITEM_REQ`
· `ERM_CHECK_FOR_REG_PSHOP_AGENCY_ITEM_ACK` · `DBE_PREPARE_REG_PSHOP_AGENCY_ITEM_ACK` · `ERM_REG_PSHOP_AGENCY_ITEM_ACK`
· `EGS_JOIN_MY_PSHOP_AGENCY_REQ` · `ERM_JOIN_MY_PSHOP_AGENCY_ACK` · `EGS_LEAVE_PSHOP_AGENCY_REQ`
· `ERM_LEAVE_PSHOP_AGENCY_ACK` · `ERM_BREAK_PSHOP_AGENCY_NOT` · `ELG_PSHOP_AGENCY_MESSAGE_NOT`
· `ERM_BUY_PSHOP_AGENCY_ITEM_COMPLETE_NOT` · `EGS_STOP_SALE_PSHOP_AGENCY_REQ` · `ERM_STOP_SALE_PSHOP_AGENCY_ACK`
· `EGS_PICK_UP_FROM_PSHOP_AGENCY_REQ` · `ERM_PREPARE_PICK_UP_FROM_PSHOP_AGENCY_REQ` · `ERM_PICK_UP_FROM_PSHOP_AGENCY_ACK`
· `DBE_INSERT_TO_INVENTORY_PICK_UP_FROM_PSHOP_AGENCY_ACK` · `ERM_CHECK_ZOMBIE_USER_REQ`

**`GSUserTrade.h`（29 條）**

· `EGS_REQUEST_TRADE_REQ` · `ERM_REQUEST_TRADE_NOT` · `EGS_REQUEST_TRADE_REPLY_NOT`
· `ERM_REQUEST_TRADE_REPLY_NOT` · `ERM_OPEN_TRADE_ACK` · `ERM_ACCEPT_JOIN_TRADE_NOT`
· `ERM_JOIN_TRADE_ACK` · `ERM_JOIN_TRADE_NOT` · `EGS_BREAK_TRADE_REQ`
· `ERM_BREAK_TRADE_REQ` · `ERM_BREAK_TRADE_ACK` · `ERM_BREAK_TRADE_NOT`
· `EGS_UPDATE_TRADE_ITEM_REQ` · `ERM_UPDATE_TRADE_ITEM_ACK` · `ERM_UPDATE_TRADE_ITEM_NOT`
· `EGS_UPDATE_TRADE_ED_REQ` · `ERM_UPDATE_TRADE_ED_ACK` · `ERM_UPDATE_TRADE_ED_NOT`
· `EGS_OFFER_TRADE_REQ` · `ERM_OFFER_TRADE_ACK` · `ERM_OFFER_TRADE_NOT`
· `EGS_APPROVE_TRADE_REQ` · `ERM_APPROVE_TRADE_ACK` · `ERM_APPROVE_TRADE_NOT`
· `ERM_CONFIRM_TRADE_REQ` · `ERM_CONFIRM_TRADE_NOT` · `ERM_DB_UPDATE_TRADE_COMPLETE_NOT`
· `DBE_TRADE_COMPLETE_ACK` · `ERM_CHANGE_TRADE_NOT`

##### P2 反外掛：110 條

**`GSUserAdminCheat.h`（79 條）**

· `EGS_SEND_STATISTICS_LOCLOG_REQ` · `EGS_SEND_STATISTICS_DBLOG_REQ` · `EGS_ADMIN_QUEST_COMPLETE_REQ`
· `EGS_ADMIN_SERVER_STATUS_REQ` · `DBE_ADMIN_SERVER_STATUS_ACK` · `EGS_NOTIFY_MSG_REQ`
· `EGS_ADMIN_MODIFY_UNIT_LEVEL_REQ` · `DBE_ADMIN_MODIFY_UNIT_LEVEL_ACK` · `EGS_ADMIN_CHANGE_AUTH_LEVEL_REQ`
· `DBE_ADMIN_CHANGE_AUTH_LEVEL_ACK` · `EGS_ADMIN_GET_AUTH_LEVEL_LIST_REQ` · `DBE_ADMIN_GET_AUTH_LEVEL_LIST_ACK`
· `EGS_ADMIN_CHANGE_ED_REQ` · `DBE_ADMIN_CHANGE_ED_ACK` · `EGS_ADMIN_KICK_USER_REQ`
· `ELG_ADMIN_KICK_USER_ACK` · `EGS_ADMIN_CHANGE_SKILL_POINT_REQ` · `EGS_ADMIN_INIT_SKILL_TREE_REQ`
· `DBE_ADMIN_INIT_SKILL_TREE_ACK` · `EGS_ADMIN_INCREASE_PARTY_FEVER_POINT_NOT` · `EGS_ADMIN_CHANGE_SPIRIT_REQ`
· `EGS_ADMIN_SET_PC_BANG_REQ` · `EGS_ADMIN_CHANGE_VSPOINT_REQ` · `EGS_ADMIN_CHANGE_UNIT_CLASS_REQ`
· `EGS_ADMIN_GET_TITLE_CHEAT_REQ` · `EGS_ADMIN_GET_ITEM_SET_NOT` · `EGS_ADMIN_GUEST_USER_MODE_NOT`
· `EGS_ADMIN_GET_GUILD_SKILL_POINT_REQ` · `ELG_ADMIN_GET_GUILD_SKILL_POINT_ACK` · `EGS_ADMIN_CHANGE_PET_INFO_NOT`
· `EGS_ADMIN_SHOW_ED_CHEAT_REQ` · `ELG_ADMIN_SHOW_ED_CHEAT_REQ` · `ELG_ADMIN_SHOW_ED_CHEAT_ACK`
· `EGS_ADMIN_PSHOP_AGENCY_CHEAT_REQ` · `EGS_ADMIN_CHANNELING_CODE_CHEAT_NOT` · `EGS_ADMIN_HENIR_REWARD_CHEAT_NOT`
· `EGS_ADMIN_ED_MONITORING_CHEAT_NOT` · `EGS_ADMIN_NPC_UNIT_CREATE_REQ` · `ERM_ADMIN_NPC_UNIT_CREATE_ACK`
· `ERM_ADMIN_NPC_UNIT_CREATE_NOT` · `EGS_ADMIN_CASH_SKILL_POINT_DATE_CHANGE_REQ` · `DBE_ADMIN_CASH_SKILL_POINT_DATE_CHANGE_ACK`
· `EGS_ADMIN_CHEAT_GET_ALL_SKILL_REQ` · `DBE_ADMIN_CHEAT_GET_ALL_SKILL_ACK` · `EGS_BATTLE_FIELD_DANGEROUS_VALUE_NOT`
· `ERM_BATTLE_FIELD_DANGEROUS_VALUE_ACK` · `EGS_ADMIN_HERO_PVP_USER_LIST_REQ` · `EGB_ADMIN_HERO_PVP_USER_LIST_ACK`
· `EGS_ADMIN_HERO_PVP_USER_ADD_REQ` · `EGB_ADMIN_HERO_PVP_USER_ADD_ACK` · `EGS_ADMIN_HERO_PVP_USER_REMOVE_REQ`
· `EGB_ADMIN_HERO_PVP_USER_REMOVE_ACK` · `EGS_ADMIN_NOTIFY_HERO_PVP_USER_REQ` · `EGB_ADMIN_NOTIFY_HERO_PVP_USER_ACK`
· `EGB_ADMIN_NOTIFY_HERO_PVP_USER_NOT` · `EGB_ADMIN_HERO_PVP_USER_CONNECTION_NOT` · `EGB_ADMIN_HERO_PVP_USER_TOURNAMENT_CONNECTION_CHECK_NOT`
· `EGS_ADMIN_OBSERVER_MODE_REQ` · `EGS_ADMIN_DELETE_GUILD_ADD_NOT` · `EGS_ADMIN_DELETE_HENIR_RANKING_RANK_NOT`
· `EGS_ADMIN_DELETE_HENIR_RANKING_NICKNAME_NOT` · `EGS_ADMIN_DELETE_HENIR_RANKING_UNITUID_NOT` · `EGS_ADMIN_BATTLE_FIELD_INCREASE_DANGER_REQ`
· `ERM_ADMIN_BATTLE_FIELD_INCREASE_DANGER_ACK` · `EGS_ADMIN_CHANGE_COUPLE_DATE_REQ` · `DBE_ADMIN_CHANGE_COUPLE_DATE_ACK`
· `DBE_ADMIN_CHANGE_UNIT_CLASS_ACK` · `EGS_ADMIN_AUTO_GET_ALL_SKILL_REQ` · `DBE_ADMIN_AUTO_GET_ALL_SKILL_ACK`
· `EGS_ADMIN_GET_SKILL_REQ` · `DBE_ADMIN_GET_SKILL_ACK` · `EGS_SET_MULTIPLYER`
· `EGS_ADMIN_BOSS_FIELD_GATE_OPEN_REQ` · `EGB_ADMIN_BOSS_FIELD_GATE_OPEN_ACK` · `EGS_ADMIN_BOSS_FIELD_GATE_CLOSE_NOT`
· `EGS_ADMIN_GET_TOTAL_DANGEROUS_VALUE_REQ` · `EGB_ADMIN_GET_TOTAL_DANGEROUS_VALUE_ACK` · `EGS_ADMIN_SET_TOTAL_DANGEROUS_VALUE_REQ`
· `EGB_ADMIN_SET_TOTAL_DANGEROUS_VALUE_ACK`

**`GSUserSecurity.h`（31 條）**

· `EGS_KNPROTECT_AUTH_CHECK_NOT` · `EGS_AGREE_HACK_USER_REQ` · `DBE_AGREE_HACK_USER_ACK`
· `EGS_REPORT_HACK_USER_NOT` · `EGS_NPROTECT_HACKING_USER_NOT` · `EGS_HACKSHIELD_CHECK_ACK`
· `EGS_DUNGEON_KILLALLNPC_CHECK_REQ` · `ERM_DUNGEON_KILLALLNPC_CHECK_ACK` · `EGS_REQUEST_HACKSHIELD_CHECK_NOT`
· `ERM_SERVER_CHECK_HACK_USER_NOT` · `EGS_MODULE_INFO_UPDATE_NOT` · `ELG_TRADE_BLOCK_NOT`
· `DBE_GET_SECOND_SECURITY_INFO_ACK` · `EGS_AUTH_SECOND_SECURITY_REQ` · `DBE_SEUCCESS_SECOND_SECURITY_ACK`
· `DBE_FAILED_SECOND_SECURITY_ACK` · `EGS_CREATE_SECOND_SECURITY_REQ` · `DBE_CREATE_SECOND_SECURITY_ACK`
· `EGS_DELETE_SECOND_SECURITY_REQ` · `EGS_DELETE_SECOND_SECURITY_VERIFY_REQ` · `DBE_DELETE_SECOND_SECURITY_ACK`
· `EGS_CHANGE_SECOND_SECURITY_PW_REQ` · `DBE_CHANGE_SECOND_SECURITY_PW_ACK` · `EGS_COMPARE_SECOND_SECURITY_PW_REQ`
· `EGS_CHECK_SECOND_SECURITY_PW_CHRACTER_LIST_REQ` · `EGS_CHECK_MACHINE_ID_REQ` · `ELG_CHECK_MACHINE_ID_ACK`
· `EGS_SERVER_CHECK_HACK_USER_ACK` · `ERM_DUNGEON_KILLALLNPC_CHECK_NOT` · `EGS_GET_SECOND_SECURITY_INFO_REQ`
· `DBE_GET_PURE_SECOND_SECURITY_INFO_ACK`

##### P3 PvP／組隊／配對：172 條

**`GSUserPvp.h`（63 條）**

· `EGS_OPEN_PVP_ROOM_LIST_REQ` · `EGS_CHANGE_PVP_ROOM_LIST_REQ` · `EGS_INVITE_PVP_ROOM_REQ`
· `ELG_INVITE_PVP_ROOM_ACK` · `ELG_INVITE_PVP_ROOM_NOT` · `EGS_STATE_CHANGE_GAME_INTRUDE_REQ`
· `ERM_STATE_CHANGE_GAME_INTRUDE_ACK` · `ERM_STATE_CHANGE_GAME_INTRUDE_NOT` · `EGS_INTRUDE_START_REQ`
· `ERM_INTRUDE_START_ACK` · `ERM_INTRUDE_START_NOT` · `EGS_CHANGE_MOTION_REQ`
· `ERM_CHANGE_MOTION_ACK` · `ERM_CHANGE_MOTION_NOT` · `EGS_CHANGE_TEAM_REQ`
· `ERM_CHANGE_TEAM_ACK` · `ERM_CHANGE_TEAM_NOT` · `EGS_CHANGE_READY_REQ`
· `ERM_CHANGE_READY_ACK` · `ERM_CHANGE_READY_NOT` · `EGS_CHANGE_PITIN_REQ`
· `ERM_CHANGE_PITIN_ACK` · `ERM_CHANGE_PITIN_NOT` · `EGS_CHANGE_MAP_REQ`
· `ERM_CHANGE_MAP_ACK` · `ERM_CHANGE_MAP_NOT` · `EGS_CHANGE_SLOT_OPEN_REQ`
· `ERM_CHANGE_SLOT_OPEN_ACK` · `ERM_CHANGE_SLOT_OPEN_NOT` · `EGS_CHANGE_PLAY_TIME_LIMIT_REQ`
· `ERM_CHANGE_PLAY_TIME_LIMIT_ACK` · `ERM_CHANGE_PLAY_TIME_LIMIT_NOT` · `EGS_CHANGE_WINNING_NUM_KILL_REQ`
· `ERM_CHANGE_WINNING_NUM_KILL_ACK` · `ERM_CHANGE_WINNING_NUM_KILL_NOT` · `ERM_CURRENT_KILL_SCORE_NOT`
· `ERM_CURRENT_TEAM_KILL_SCORE_NOT` · `EGS_LEAVE_GAME_REQ` · `ERM_LEAVE_GAME_ACK`
· `ERM_LEAVE_GAME_NOT` · `ERM_END_GAME_PVP_RESULT_DATA_NOT` · `ERM_DECREASE_ENDURANCE_PVP_NOT`
· `ERM_UPDATE_PVP_UNIT_INFO_NOT` · `ERM_PVP_USER_STATISTICS_NOT` · `EGS_CREATE_PVP_ITEM_REQ`
· `ERM_CREATE_PVP_ITEM_ACK` · `ERM_CREATE_PVP_ITEM_NOT` · `ERM_CHANGE_PVP_ITEM_NOT`
· `EGS_CHANGE_PVP_ITEMMODE_REQ` · `ERM_CHANGE_PVP_ITEMMODE_ACK` · `ERM_CHANGE_PVP_ITEMMODE_NOT`
· `EGS_CHANGE_PVP_ITEM_POS_REQ` · `ERM_CHANGE_PVP_ITEM_POS_ACK` · `ERM_CHANGE_PVP_ITEM_POS_NOT`
· `EGS_CHANGE_PVP_ROOM_PUBLIC_REQ` · `ERM_CHANGE_PVP_ROOM_PUBLIC_ACK` · `ERM_CHANGE_PVP_ROOM_PUBLIC_NOT`
· `EGS_CHANGE_PVP_ROOM_NAME_REQ` · `ERM_CHANGE_PVP_ROOM_NAME_ACK` · `ERM_CHANGE_PVP_ROOM_NAME_NOT`
· `EGS_PVP_REMATCH_REQ` · `ERM_PVP_REMATCH_ACK` · `ERM_PVP_REMATCH_NOT`

**`GSUserNewParty.h`（62 條）**

· `EGS_INVITE_PARTY_REQ` · `EPM_INVITE_PARTY_ACK` · `EPM_INVITE_PARTY_NOT`
· `ELG_INVITE_PARTY_GET_RECEIVER_USER_INFO_REQ` · `EGB_INVITE_PARTY_GET_RECEIVER_USER_INFO_REQ` · `ELG_INVITE_PARTY_FIND_RECEIVER_ACK`
· `EGB_INVITE_PARTY_FIND_RECEIVER_ACK` · `EGS_INVITE_PARTY_REPLY_NOT` · `EPM_INVITE_PARTY_DENY_NOT`
· `EPM_LEAVE_CANDIDATE_PARTY_NOT` · `EPM_CREATE_PARTY_BY_INVITE_ACK` · `EPM_JOIN_PARTY_NOT`
· `EPM_CLOSE_PARTY_NOT` · `EGS_LEAVE_PARTY_REQ` · `EPM_LEAVE_PARTY_ACK`
· `EPM_LEAVE_PARTY_NOT` · `EGS_PARTY_CHANGE_READY_REQ` · `EGS_PARTY_CHANGE_DUNGEON_REQ`
· `EGS_QUICK_START_DUNGEON_GAME_REQ` · `EPM_CHECK_DUNGEON_GAME_PLAY_CONDITION_REQ` · `EPM_PARTY_GAME_START_OPINION_CHECK_NOT`
· `EGS_PARTY_GAME_START_OPINION_CHECK_REPLY_NOT` · `ERM_SINGLE_OPEN_DUNGEON_ROOM_ACK` · `ERM_LEAVE_BATTLE_FIELD_FOR_DUNGEON_GAME_START_ACK`
· `EPM_PARTY_GAME_START_FAILED_NOT` · `ERM_PARTY_OPEN_DUNGEON_ROOM_ACK` · `ERM_PARTY_OPEN_DUNGEON_ROOM_NOT`
· `EGS_PARTY_CHANGE_HOST_REQ` · `EGS_PARTY_BAN_USER_REQ` · `ERM_PARTY_BAN_USER_ACK`
· `EGS_PARTY_CHANGE_GET_ITEM_TYPE_REQ` · `EGS_PARTY_CHANGE_NUM_OF_PER_REQ` · `EGS_PARTY_LIMIT_LEVEL_REQ`
· `EPM_UPDATE_PARTY_USER_INFO_BROAD_NOT` · `EPM_PARTY_CHANGE_READY_ACK` · `EPM_PARTY_CHANGE_READY_NOT`
· `EPM_PARTY_CHANGE_DUNGEON_ACK` · `EPM_PARTY_CHANGE_DUNGEON_NOT` · `EPM_PARTY_GAME_START_ACK`
· `EPM_CHECK_FOR_PARTY_GAME_START_REQ` · `EPM_PARTY_OPEN_DUNGEON_ROOM_NOT` · `EPM_CHECK_PARTY_CHANGE_HOST_REQ`
· `EPM_PARTY_CHANGE_HOST_ACK` · `EPM_PARTY_CHANGE_HOST_NOT` · `EPM_PARTY_CHANGE_NUM_OF_PER_ACK`
· `EPM_PARTY_CHANGE_NUM_OF_PER_NOT` · `EPM_PARTY_CHANGE_GET_ITEM_TYPE_ACK` · `EPM_PARTY_CHANGE_GET_ITEM_TYPE_NOT`
· `EPM_PARTY_BAN_USER_ACK` · `EPM_PARTY_BAN_USER_NOT` · `EPM_DUNGEON_SECRET_STAGE_ENTER_CHECK_ACK`
· `EPM_CHAT_ACK` · `EPM_CHAT_NOT` · `EPM_CHANGE_PARTY_FEVER_STATE_NOT`
· `EPM_PARTY_FEVER_POINT_NOT` · `EPM_SEND_UPDATE_PARTY_MEMBER_LIST_NOT` · `EPM_QUICK_SLOT_COOL_TIME_RESET_NOT`
· `EGS_PARTY_CHANGE_CHECK_MIN_LEVEL_REQ` · `EPM_PARTY_CHANGE_CHECK_MIN_LEVEL_ACK` · `EPM_PARTY_CHANGE_CHECK_MIN_LEVEL_NOT`
· `EPM_CHANGE_COME_BACK_BUFF_NOT` · `ERM_GAME_START_TIME_COUNT_NOT`

**`GSUserMatch.h`（27 條）**

· `EGS_CHANGE_PARTY_TYPE_REQ` · `EPM_CHANGE_PARTY_TYPE_ACK` · `EPM_CHANGE_PARTY_TYPE_NOT`
· `EGS_PVP_PARTY_CHANGE_MATCH_INFO_REQ` · `EPM_PVP_PARTY_CHANGE_MATCH_INFO_ACK` · `EPM_PVP_PARTY_CHANGE_MATCH_INFO_NOT`
· `EGS_REQUEST_MATCH_MAKING_REQ` · `EPM_GET_PARTY_INFO_FOR_MATCH_MAKING_ACK` · `EGB_REQUEST_MATCH_MAKING_ACK`
· `EGB_REG_MATCH_WAIT_LIST_SUCCESS_NOT` · `EGS_CANCEL_MATCH_MAKING_REQ` · `EGB_CANCEL_MATCH_MAKING_ACK`
· `EGB_MATCH_MAKING_SUCCESS_NOT` · `EGS_MATCH_MAKING_SUCCESS_REPLY_NOT` · `EGB_UNREG_MATCH_WAIT_LIST_NOT`
· `EGB_MATCH_CLOSE_NOT` · `EGB_REMATCH_MAKING_USER_NOT` · `EGB_GET_ROOM_USER_INFO_FOR_MATCH_REQ`
· `EGB_OPEN_PVP_ROOM_FOR_MATCH_REQ` · `ERM_OPEN_PVP_ROOM_FOR_MATCH_ACK` · `ERM_LEAVE_BATTLE_FIELD_FOR_PVP_GAME_START_ACK`
· `ERM_GAME_START_PVP_MATCH_NOT` · `EGS_PVP_NPC_UNIT_RE_BIRTH_POS_REQ` · `ERM_PVP_NPC_UNIT_RE_BIRTH_POS_ACK`
· `EGS_PVP_NPC_UNIT_INFO_TO_SERVER_REQ` · `ERM_PVP_NPC_UNIT_INFO_TO_SERVER_ACK` · `EGB_CHECK_INVALID_MATCH_NOT`

**`GSUserAutoParty.h`（20 條）**

· `EGS_AUTO_PARTY_DUNGEON_GAME_REQ` · `EPM_CHECK_FOR_AUTO_PARTY_MAKING_REQ` · `EPM_GET_PARTY_INFO_FOR_AUTO_PARTY_MAKING_ACK`
· `EGB_REQUEST_AUTO_PARTY_MAKING_ACK` · `EGB_REG_AUTO_PARTY_WAIT_LIST_SUCCESS_NOT` · `EGB_AUTO_PARTY_MAKING_SUCCESS_NOT`
· `EGS_AUTO_PARTY_MAKING_SUCCESS_REPLY_NOT` · `EGS_CANCEL_AUTO_PARTY_MAKING_REQ` · `EGB_CANCEL_AUTO_PARTY_MAKING_ACK`
· `EGB_UNREG_AUTO_PARTY_WAIT_LIST_NOT` · `EGB_REMAKING_AUTO_PARTY_NOT` · `EGB_AUTO_PARTY_CLOSE_NOT`
· `EGB_GET_REGROUP_PARTY_INFO_REQ` · `EGB_REGROUP_PARTY_FOR_AUTO_PARTY_DUNGEON_GAME_REQ` · `EPM_REGROUP_PARTY_FOR_AUTO_PARTY_DUNGEON_GAME_ACK`
· `EPM_REGROUP_PARTY_NOT` · `EPM_LEAVE_PARTY_BY_AUTO_PARTY_NOT` · `EPM_PREPARE_FOR_REGROUP_PARTY_AND_CHECK_NEW_HOST_NOT`
· `EGS_REQUEST_GET_AUTO_PARTY_BONUS_INFO_NOT` · `EGB_AUTO_PARTY_WAIT_USER_COUNT_NOT`

##### P4 副本與戰場：103 條

**`GSUserDungeon.h`（56 條）**

· `EGS_DUNGEON_PLAY_INFO_TO_SERVER_NOT` · `EGS_DUNGEON_STAGE_LOAD_REQ` · `ERM_DUNGEON_STAGE_LOAD_ACK`
· `ERM_DUNGEON_STAGE_LOAD_NOT` · `EGS_DUNGEON_STAGE_LOAD_COMPLETE_REQ` · `ERM_DUNGEON_STAGE_LOAD_COMPLETE_ACK`
· `ERM_DUNGEON_STAGE_LOAD_COMPLETE_NOT` · `ERM_DUNGEON_STAGE_START_NOT` · `EGS_DUNGEON_SUB_STAGE_OPEN_REQ`
· `ERM_DUNGEON_SUB_STAGE_OPEN_ACK` · `ERM_DUNGEON_SUB_STAGE_OPEN_NOT` · `EGS_DUNGEON_SUB_STAGE_GO_NEXT_REQ`
· `ERM_DUNGEON_SUB_STAGE_GO_NEXT_ACK` · `ERM_DUNGEON_SUB_STAGE_GO_NEXT_ALL_NOT` · `EGS_DUNGEON_SUB_STAGE_LOAD_COMPLETE_REQ`
· `ERM_DUNGEON_SUB_STAGE_LOAD_COMPLETE_ACK` · `ERM_DUNGEON_SUB_STAGE_START_NOT` · `EGS_DUNGEON_SECRET_STAGE_ENTER_CHECK_REQ`
· `ERM_DUNGEON_SECRET_STAGE_ENTER_CHECK_ACK` · `ERM_DUNGEON_SECRET_STAGE_ENTER_CHECK_NOT` · `EGS_DUNGEON_SECRET_STAGE_ENTER_SELECT_NOT`
· `ERM_DUNGEON_SECRET_STAGE_ENTER_RESULT_NOT` · `ERM_END_GAME_DUNGEON_RESULT_DATA_NOT` · `ERM_UPDATE_DUNGEON_UNIT_INFO_NOT`
· `EGS_RESURRECT_TO_CONTINUE_DUNGEON_REQ` · `EGS_RESURRECT_TO_CONTINUE_DUNGEON_ACK` · `EGS_RESURRECT_TO_CONTINUE_DUNGEON_NOT`
· `EGS_STOP_DUNGEON_CONTINUE_TIME_REQ` · `ERM_STOP_DUNGEON_CONTINUE_TIME_ACK` · `EGS_SKIP_CONTINUE_DUNGEON_NOT`
· `ERM_DECREASE_ENDURANCE_DUNGEON_NOT` · `ERM_DUNGEON_EFFECT_REMAINING_TIME_NOT` · `ERM_DUNGEON_EFFECT_TIME_OUT_NOT`
· `ERM_DUNGEON_USER_STATISTICS_NOT` · `ERM_TC_USER_STATISTICS_NOT` · `EGS_WORLD_TRIGGER_RELOCATION_REQ`
· `ECN_WORLD_TRIGGER_RELOCATION_ACK` · `ECN_WORLD_TRIGGER_RELOCATION_NOT` · `EGS_BAD_ATTITUDE_USER_CHECK_INFO_NOT`
· `ERM_BAD_ATTITUDE_USER_MSG_NOT` · `ERM_BAD_ATTITUDE_USER_NOT` · `EGS_FORCED_EXIT_VOTE_REQ`
· `EGS_DEFENCE_DUNGEON_WAVE_ID_NOT` · `ERM_FORCED_EXIT_VOTE_ACK` · `ERM_BAD_ATTITUDE_USER_LOG_NOT`
· `ERM_PREPARE_FOR_DEFENCE_DUNGEON_REQ` · `ERM_DECISION_ENTER_DEFENCE_DUNGEON_NOT` · `ERM_DEFENCE_DUNGEON_GAME_START_NOT`
· `ERM_CHANGE_GAME_STAT_INFO_IN_ROOM_NOT` · `ERM_CHANGE_DEFENCE_DUNGEON_PHASE_NOT` · `EGS_ENTER_DEFENCE_DUNGEON_POPUP_REPLY_NOT`
· `ERM_LEAVE_ROOM_BEFORE_DEFENCE_DUNGEON_START_NOT` · `EGS_DUNGEON_SUB_STAGE_CLEAR_REQ` · `ERM_DUNGEON_SUB_STAGE_CLEAR_ACK`
· `EGS_SECRET_STAGE_LOAD_REQ` · `ERM_SECRET_STAGE_LOAD_ACK`

**`GSUserField.h`（17 條）**

· `EGS_STATE_CHANGE_FIELD_REQ` · `ERM_LEAVE_FIELD_ACK` · `EGS_FIELD_LOADING_COMPLETE_REQ`
· `ERM_JOIN_FIELD_ACK` · `EGS_LEAVE_FIELD_NOT` · `ERM_LEAVE_ROOM_FOR_ENTER_THE_VILLAGE_ACK`
· `EGS_FIELD_UNIT_SYNC_DATA_NOT` · `ERM_FIELD_UNIT_SYNC_DATA_BROAD_NOT` · `EGS_COMMUNITY_USER_LIST_REQ`
· `ERM_FIELD_USER_LIST_ACK` · `EGS_OPTION_UPDATE_REQ` · `EGS_UPDATE_FRIEND_INFO_REQ`
· `ELG_FIND_FRIEND_UNIT_INFO_ACK` · `EGS_ED_MONITORING_BLOCK_REQ` · `EGS_COMMUNITY_USER_LIST_MONITORING_MODE_REQ`
· `ERM_FIELD_USER_STATISTICS_NOT` · `EGS_TOGGLE_INVISIBLE_REQ`

**`GSUserBattleField.h`（30 條）**

· `EGS_JOIN_BATTLE_FIELD_REQ` · `EPM_GET_PARTY_INFO_FOR_JOIN_BATTLE_FIELD_ACK` · `ERM_LEAVE_ROOM_FOR_JOIN_BATTLE_FIELD_ACK`
· `ERM_LEAVE_BATTLE_FIELD_FOR_JOIN_BATTLE_FIELD_ACK` · `ERM_OPEN_BATTLE_FIELD_ACK` · `ERM_JOIN_BATTLE_FIELD_ACK`
· `ERM_JOIN_BATTLE_FIELD_NOT` · `ERM_LEAVE_BATTLE_FIELD_NOT` · `ERM_BATTLE_FIELD_GAME_LOADING_ACK`
· `EGS_BATTLE_FIELD_JOIN_USER_LOAD_COMPLETE_NOT` · `ERM_BATTLE_FIELD_NPC_LOAD_NOT` · `EGS_BATTLE_FIELD_NPC_LOAD_COMPLETE_REQ`
· `ERM_BATTLE_FIELD_NPC_LOAD_COMPLETE_ACK` · `ERM_BATTLE_FIELD_NPC_P2P_SYNC_NOT` · `ERM_BATTLE_FIELD_EVENT_MESSAGE_NOT`
· `EGS_UPDATE_BATTLE_FIELD_USER_POS_NOT` · `EPM_UPDATE_MOVE_TO_PARTY_MEMBER_INFO_NOT` · `ERM_BATTLE_FIELD_ZU_ECHO_REQ`
· `ERM_UPDATE_VISIT_CASH_SHOP_NOT` · `ERM_COMMUNITY_IN_BATTLE_FIELD_ACK` · `ERM_NPC_UNIT_CREATE_MIDDLE_BOSS_NOT`
· `EGS_SYNC_BATTLE_FIELD_DAMAGED_MAP_REQ` · `ERM_BATTLE_FIELD_NPC_DAMAGED_MAP_ACK` · `EGS_BATTLE_FIELD_NPC_DAMAGED_MAP_ACK`
· `ERM_SYNC_BATTLE_FIELD_DAMAGED_MAP_NOT` · `EGS_BOSS_FIELD_INTRUDE_RESTRICTION_REQ` · `ERM_BOSS_FIELD_INTRUDE_RESTRICTION_ACK`
· `ERM_BOSS_FIELD_CLOSE_PROCESS_NOT` · `ERM_BOSS_FIELD_RETURN_PROCESS_NOT` · `EGS_BOSS_FIELD_LOG_NOT`

##### P5 社交：185 條

**`GSUserGuild.h`（64 條）**

· `EGS_CREATE_GUILD_REQ` · `ELG_CREATE_GUILD_ACK` · `ELG_CREATE_GUILD_RESULT_ACK`
· `ELG_GET_GUILD_INFO_ACK` · `EGS_GET_GUILD_USER_LIST_REQ` · `ELG_GET_GUILD_USER_LIST_ACK`
· `ELG_GUILD_INFO_NOT` · `ELG_GUILD_MESSAGE_NOT` · `EGS_INVITE_GUILD_REQ`
· `ELG_INVITE_GUILD_FIND_USER_REQ` · `ELG_INVITE_GUILD_ACK` · `DBE_INVITE_GUILD_NICKNAME_CHECK_ACK`
· `EGS_INVITE_GUILD_REPLY_REQ` · `ELG_INVITE_GUILD_REPLY_ACK` · `ELG_INVITE_GUILD_REPLY_DENY_NOT`
· `ELG_JOIN_GUILD_ACK` · `EGS_CHANGE_GUILD_MEMBER_GRADE_REQ` · `ELG_CHECK_CHANGE_GUILD_MEMBER_GRADE_ACK`
· `DBE_CHANGE_GUILD_MEMBER_GRADE_ACK` · `EGS_CHANGE_GUILD_MESSAGE_REQ` · `DBE_CHANGE_GUILD_MESSAGE_ACK`
· `EGS_KICK_GUILD_MEMBER_REQ` · `DBE_KICK_GUILD_MEMBER_ACK` · `EGS_CHANGE_GUILD_MEMBER_MESSAGE_REQ`
· `DBE_CHANGE_GUILD_MEMBER_MESSAGE_ACK` · `EGS_DISBAND_GUILD_REQ` · `DBE_DISBAND_GUILD_ACK`
· `ELG_CHECK_EXPAND_GUILD_MAX_MEMBER_ACK` · `EGS_CHANGE_GUILD_NAME_CHECK_REQ` · `ELG_CHANGE_GUILD_NAME_CHECK_ACK`
· `EGS_CHANGE_GUILD_NAME_REQ` · `ELG_CHANGE_GUILD_NAME_ACK` · `ELG_CHANGE_GUILD_NAME_TIME_CHECK_ACK`
· `EGS_GET_GUILD_SKILL_REQ` · `ELG_GET_GUILD_SKILL_ACK` · `ELG_GET_GUILD_SKILL_NOT`
· `EGS_RESET_GUILD_SKILL_REQ` · `ELG_RESET_GUILD_SKILL_ACK` · `ELG_RESET_GUILD_SKILL_DEL_ITEM_REQ`
· `DBE_RESET_GUILD_SKILL_ACK` · `ELG_RESET_GUILD_SKILL_NOT` · `EGS_INIT_GUILD_SKILL_REQ`
· `ELG_INIT_GUILD_SKILL_ACK` · `ELG_INIT_GUILD_SKILL_DEL_ITEM_REQ` · `DBE_INIT_GUILD_SKILL_ACK`
· `ELG_INIT_GUILD_SKILL_NOT` · `ELG_EXPIRE_GUILD_CASH_SKILL_POINT_NOT` · `ERM_CHANGE_SKILL_INFO_IN_ROOM_NOT`
· `EGS_GET_GUILD_AD_LIST_REQ` · `ELG_GET_GUILD_AD_LIST_ACK` · `EGS_GET_GUILD_SKILL_IN_BOARD_REQ`
· `ELG_GET_GUILD_SKILL_IN_BOARD_ACK` · `EGS_REGISTRATION_GUILD_AD_REQ` · `ELG_REGISTRATION_GUILD_AD_ACK`
· `EGS_MODIFY_REG_GUILD_AD_REQ` · `ELG_MODIFY_REG_GUILD_AD_ACK` · `EGS_APPLY_JOIN_GUILD_REQ`
· `ELG_APPLY_JOIN_GUILD_ACK` · `EGS_GET_APPLY_JOIN_GUILD_LIST_REQ` · `ELG_GET_APPLY_JOIN_GUILD_LIST_ACK`
· `EGS_ACCEPT_JOIN_GUILD_REQ` · `ELG_ACCEPT_JOIN_GUILD_ACK` · `EGS_DELETE_APPLY_JOIN_GUILD_REQ`
· `ELG_DELETE_APPLY_JOIN_GUILD_ACK`

**`GSUserRelationship.h`（63 條）**

· `EGS_COUPLE_PROPOSE_REQ` · `DBE_COUPLE_PROPOSE_USER_FIND_ACK` · `ELG_COUPLE_PROPOSE_CHECK_CONNECT_USER_ACK`
· `ELG_COUPLE_PROPOSE_NOT` · `EGS_COUPLE_PROPOSE_AGREE_NOT` · `ELG_COUPLE_PROPOSE_AGREE_CHECK_NOT`
· `DBE_COUPLE_MAKING_SUCCESS_ACK` · `ERM_COUPLE_PROPOSE_RESULT_FAIL_NOT` · `ELG_COUPLE_PROPOSE_RESULT_SUCCESS_NOT`
· `ERM_COUPLE_MAKING_SUCCESS_NOT` · `EGS_RELATIONSHIP_INFO_REQ` · `ELG_RELATIONSHIP_INFO_ACK`
· `ELG_RELATIONSHIP_INFO_GAME_SERVER_REQ` · `EGS_RELATIONSHIP_EFFECT_NOT` · `ERM_RELATIONSHIP_EFFECT_NOT`
· `EGS_WEDDING_PROPOSE_REQ` · `DBE_WEDDING_PROPOSE_ACK` · `EGS_CHECK_NICK_NAME_REQ`
· `DBE_CHECK_NICK_NAME_ACK` · `EGS_WEDDING_ITEM_INFO_REQ` · `DBE_WEDDING_ITEM_INFO_ACK`
· `ELG_WEDDING_ITEM_FIND_INFO_ACK` · `DBE_WEDDING_ITEM_DELETE_ACK` · `EGS_CALL_MY_LOVER_REQ`
· `ELG_CALL_MY_LOVER_FIND_USER_VILLAGE_ACK` · `ELG_CALL_MY_LOVER_VILLAGE_NOT` · `EGS_CALL_MY_LOVER_AGREE_VILLAGE_NOT`
· `ELG_CALL_MY_LOVER_AGREE_RESULT_VILLAGE_NOT` · `ELG_CALL_MY_LOVER_STATE_CHANGE_FIELD_NOT` · `ERM_CALL_MY_LOVER_LEAVE_FIELD_ACK`
· `ERM_CALL_MY_LOVER_CHECK_ROOM_ACK` · `ELG_CALL_MY_LOVER_FIND_USER_ROOM_ACK` · `ELG_CALL_MY_LOVER_ROOM_NOT`
· `EGS_CALL_MY_LOVER_AGREE_ROOM_NOT` · `ELG_CALL_MY_LOVER_JOIN_BATTLE_FIELD_NOT` · `ELG_CALL_MY_LOVER_AGREE_RESULT_ROOM_NOT`
· `ERM_LEAVE_BATTLE_FIELD_FOR_CALL_MY_LOVER_ACK` · `ERM_CALL_MY_LOVER_JOIN_BATTLE_FIELD_ACK` · `ELG_CALL_MY_LOVER_JOIN_BATTLE_FIELD_FAILD_NOT`
· `EGS_JOIN_WEDDING_HALL_REQ` · `ELG_CHECK_WEDDING_HALL_INFO_ACK` · `ERM_LEAVE_BATTLE_FIELD_FOR_JOIN_WEDDING_HALL_ACK`
· `ERM_OPEN_WEDDING_HALL_ACK` · `ERM_LEAVE_WEDDING_HALL_NOT` · `ERM_JOIN_WEDDING_HALL_ACK`
· `ERM_JOIN_WEDDING_HALL_NOT` · `EGS_LEAVE_WEDDING_HALL_REQ` · `ERM_LEAVE_WEDDING_HALL_ACK`
· `EGS_CHECK_BREAK_UP_REQ` · `EGS_BREAK_UP_REQ` · `DBE_BREAK_UP_ACK`
· `ELG_BREAK_UP_NOT` · `EGS_START_WEDDING_REQ` · `ERM_CHECK_START_WEDDING_ACK`
· `ERM_CHECK_START_WEDDING_NOT` · `EGS_START_WEDDING_ASK_ACK` · `ERM_START_WEDDING_AGREE_NOT`
· `ERM_START_WEDDING_NOT` · `EGS_CHANGE_LOVE_WORD_REQ` · `DBE_CHANGE_LOVE_WORD_ACK`
· `ELG_CHANGE_LOVE_WORD_NOT` · `DBE_INSERT_WEDDING_REWARD_ACK` · `DBE_WRITE_RELATIONSHIP_INFO_LOG_ACK`

**`GSUserMessenger.h`（39 條）**

· `EGS_KNM_REQUEST_NEW_FRIEND_INFO_REQ` · `ELG_KNM_REQUEST_NEW_FRIEND_INFO_ACK` · `DBE_KNM_REQUEST_NEW_FRIEND_INFO_ACK`
· `EGS_KNM_INVITE_REQ` · `ELG_KNM_INVITE_ACK` · `ELG_KNM_INVITE_NOT`
· `EGS_KNM_INVITE_RESULT_NOT` · `EGS_KNM_TOGETHER_REQ` · `ELG_KNM_TOGETHER_ACK`
· `ELG_KNM_TOGETHER_BY_UNIT_INFO_REQ` · `EGS_GET_MY_MESSENGER_SN_REQ` · `DBE_GET_MY_MESSENGER_SN_ACK`
· `EGS_REQUEST_FRIEND_REQ` · `DBE_REQUEST_FRIEND_ACK` · `EGS_REQUEST_FRIEND_NOT`
· `EGS_ACCEPT_FRIEND_REQ` · `DBE_ACCEPT_FRIEND_ACK` · `EGS_ACCEPT_FRIEND_NOT`
· `EGS_DENY_FRIEND_REQ` · `DBE_DENY_FRIEND_ACK` · `EGS_DENY_FRIEND_NOT`
· `EGS_BLOCK_FRIEND_REQ` · `DBE_BLOCK_FRIEND_ACK` · `EGS_BLOCK_FRIEND_NOT`
· `EGS_UNBLOCK_FRIEND_REQ` · `DBE_UNBLOCK_FRIEND_ACK` · `EGS_UNBLOCK_FRIEND_NOT`
· `EGS_DELETE_FRIEND_REQ` · `DBE_DELETE_FRIEND_ACK` · `EGS_DELETE_FRIEND_NOT`
· `EGS_MOVE_FRIEND_REQ` · `DBE_MOVE_FRIEND_ACK` · `EGS_MAKE_FRIEND_GROUP_REQ`
· `DBE_MAKE_FRIEND_GROUP_ACK` · `EGS_RENAME_FRIEND_GROUP_REQ` · `DBE_RENAME_FRIEND_GROUP_ACK`
· `EGS_DELETE_FRIEND_GROUP_REQ` · `DBE_DELETE_FRIEND_GROUP_ACK` · `EGS_FRIEND_POSITION_UPDATE_NOT`

**`GSUserLetter.h`（19 條）**

· `DBE_INSERT_REWARD_TO_POST_ACK` · `EGS_GET_POST_LETTER_LIST_REQ` · `DBE_GET_POST_LETTER_LIST_ACK`
· `EGS_SEND_LETTER_REQ` · `DBE_PREPARE_INSERT_LETTER_TO_POST_ACK` · `DBE_INSERT_LETTER_TO_POST_ACK`
· `ELG_FIND_USER_SEND_LETTER_NOT` · `EGS_READ_LETTER_REQ` · `EGS_GET_ITEM_FROM_LETTER_REQ`
· `DBE_GET_ITEM_FROM_LETTER_ACK` · `EGS_DELETE_LETTER_REQ` · `EGS_GET_POST_BLACK_LIST_REQ`
· `EGS_NEW_POST_BLACK_LIST_REQ` · `DBE_NEW_POST_BLACK_LIST_ACK` · `EGS_DEL_POST_BLACK_LIST_REQ`
· `DBE_DEL_POST_BLACK_LIST_ACK` · `DBE_WRITE_LETTER_AND_TRADE_MOINTORING_ACK` · `DBE_SYNC_ED_ACK`
· `EGS_RENEWAL_LETTER_REQ`

##### PX 其餘：67 條

**`GSUserSession.h`（37 條）**

· `DBE_UPDATE_UNIT_INFO_ACK` · `EGS_CONNECT_REQ` · `EGS_VERIFY_ACCOUNT_REQ`
· `ELG_NEXON_USER_AUTHENTICATE_ACK` · `ELG_REGISTER_USER_ACK` · `ELG_REGISTER_USER_GLOBAL_PUBLISHER_ACK`
· `ELG_REGISTER_NEXON_USER_ACK` · `ELG_REGISTER_NEXON_CHANNEL_CHANGE_USER_ACK` · `ENX_AUTH_TERMINATE_NOT`
· `ENX_AUTH_MESSAGE_NOT` · `E_KICK_USER_NOT` · `ENX_USER_TERMINATE_NOT`
· `ENX_MESSAGE_NOT` · `EGS_NEW_USER_JOIN_REQ` · `DBE_NEW_USER_JOIN_ACK`
· `EGS_STATE_CHANGE_SERVER_SELECT_REQ` · `EGS_GET_SERVER_SET_DATA_REQ` · `EGS_SELECT_SERVER_SET_REQ`
· `EGS_CHECK_CHANNEL_CHANGE_REQ` · `ECN_CHECK_CHANNEL_CHANGE_ACK` · `EGS_CONNECT_CHANNEL_CHANGE_REQ`
· `ELG_CHANNEL_CHANGE_NEXON_USER_AUTHENTICATE_ACK` · `ELG_CHANNEL_CHANGE_REGISTER_USER_ACK` · `DBE_CHANNEL_CHANGE_GAME_SELECT_UNIT_ACK`
· `DBE_CHANNEL_CHANGE_ACCOUNT_SELECT_UNIT_ACK` · `EGS_JOIN_FIELD_CHANNEL_CHANGE_REQ` · `ERM_JOIN_FIELD_CHANNEL_CHANGE_ACK`
· `EGS_GET_CHANNEL_LIST_REQ` · `EGS_DISCONNECT_FOR_SERVER_SELECT_REQ` · `EGS_DISCONNECT_FOR_CHANNEL_CHANGE_REQ`
· `ELG_USER_DISCONNECT_ACK` · `EGS_CLIENT_QUIT_REQ` · `E_DISABLE_HB_CHECK_REQ`
· `E_RESERVE_DESTROY` · `E_CHECK_SEQUENCE_COUNT_NOT` · `EGS_ENTRY_POINT_GET_CHANNEL_LIST_REQ`
· `EGB_UPDATE_BLOCK_RESULT_NOT`

**`GSUserPet.h`（30 條）**

· `EGS_CREATE_PET_REQ` · `DBE_CREATE_PET_ACK` · `EGS_GET_PET_LIST_REQ`
· `EGS_SUMMON_PET_REQ` · `DBE_SUMMON_PET_ACK` · `ERM_SUMMON_PET_NOT`
· `EGS_COMMANDS_FOR_PETS_REQ` · `ERM_PET_ACTION_NOT` · `ERM_DECREASE_PET_SATIETY_NOT`
· `ERM_CHANGED_PET_SATIETY_NOT` · `ERM_CHANGED_PET_INTIMACY_NOT` · `ERM_CHANGED_PET_SATIETY_INTIMACY_NOT`
· `EGS_FEED_PETS_REQ` · `EGS_SET_AUTO_FEED_PETS_REQ` · `EGS_PET_EVOLUTION_REQ`
· `ERM_PET_EVOLUTION_NOT` · `EGS_CHANGE_PET_NAME_REQ` · `DBE_CHANGE_PET_NAME_ACK`
· `EGS_GET_RIDING_PET_LIST_REQ` · `EGS_SUMMON_RIDING_PET_REQ` · `EGS_UNSUMMON_RIDING_PET_REQ`
· `EGS_CREATE_RIDING_PET_REQ` · `DBE_GET_RIDING_PET_LIST_ACK` · `DBE_CREATE_RIDING_PET_ACK`
· `EGS_RELEASE_RIDING_PET_REQ` · `DBE_RELEASE_RIDING_PET_ACK` · `ERM_SUMMON_RIDING_PET_NOT`
· `ERM_UNSUMMON_RIDING_PET_NOT` · `EGS_UPDATE_RIDING_PET_NOT` · `DBE_RELEASE_PET_ACK`

##### 使用方式

**1,084 條的前綴分佈**（決定「要寫幾種 handler」）：

| 前綴 | 條數 | 方向 |
|---|---|---|
| `EGS_` | **424** | 遊戲伺服器 ↔ 客戶端 |
| `ERM_` | **277** | 房間內部 |
| `DBE_` | **163** | DB 執行緒回覆 |
| `ELG_` | **95** | Login/Global 伺服器 |
| `EPM_` | **53** | 隊伍（Party Manager） |
| `EGB_` | **38** | GlobalServer 廣播 |
| `ENX_` / `EBILL_` / `ECN_` / `E_` / `EPUBLISHER_` | 34 | Nexon／計費／Center 等，多為條件編譯 |

⇒ **`EGS_` + `DBE_` 合計 587 條（54.2%，587÷1,084）**。
若要做最小可行子集，這兩類是唯一能只靠「客戶端 + 遊戲伺服器 + DB」就閉環的部分
（`ERM_`/`ELG_`/`EPM_`/`EGB_` 都需要房間或 GlobalServer 先存在）。
⚠️ 但「54% 的 handler 就能玩」是**未經驗證的推測** —— 這份原始碼沒有任何可執行的
伺服器，無法確認能否跑起來。真要評估，得先做完 §5A.5 的 41 個空殼類別。

**其他注意**：

1. 每個 `P*` 組開一個 PR，`P0` 先做（房間/副本狀態機是其他一切的基礎）。
2. 清單中的 `EGS_*_REQ` 是**客戶端發來**的請求，`DBE_*_ACK` / `DBE_*_NOT` 是 **DB 執行緒回覆**，
   `ERM_*` / `ELG_*` 是**房間/公會內部轉發**。
3. ⚠️ 本清單只涵蓋「`KGSUser` 收進來的事件」。
   **其他 6 個分派類別**（`KGSGameDBThread` 194、`KLoginUser` 153、`KGameServer` 94…）
   不在這 1,084 條內，重寫時要另外對帳（見 §5A.4 前 10 名表）。

### 5A.5 ⚠️ 41 個類別「綁了 PI 但完全沒有分派」

這些類別有 `ImplPfID`，但 `ProcessEvent` 內一個 `case` 都沒有。
落到 `default` 的事件會被 log 後丟棄：

| 群組 | 類別 |
|---|---|
| 非 TW 計費/認證（不會編譯） | `KAsiaSoftAuthManager`、`KBRPayletterBillingManager`、`KCJBillingManager`、`KFunizenAuthManager`、`KGASHAuthManager`、`KGASHBillingTCPManager`、`KGameForgeAuthManager`、`KGameForgeBillingManager`、`KGiantAuthManager`、`KGiantBillingManager`、`KGiantCouponManager`、`KGiantInfoManager`、`KGiantRoleRegManager`、`KK3RComboAuthManager`、`KLevelUpAuthManager`、`KLoginNetCafeManager`、`KNaunBillingManager`、`KPurpleAuthManager`、`KPurpleBillingManager`、`KPayletterBillingManager` |
| 基礎設施（`PI_NULL`） | `KCnScriptRefreshManager`、`KChannelScriptRefreshManager`、`KDBThreadManager`、`KGarenaBillingIocp`、`KGarenaBillingThreadManager`、`KIocp`、`KGSScriptRefreshManager`、`KGlobalScriptRefreshManager`、`KLoginScriptRefreshManager`、`KTCPThreadManager`、`KTRIocp`×2、`KTRThreadManager` |
| ⚠️ **TWHK 有編譯、但收到事件只會 log 後丟棄** | `KCnAccountDBThread`(`PI_CN_ACCOUNT_DB`)、`KCnBaseRoom`、`KLoginBaseRoom`、`KNexonAuthManager`、`KNexonBillingAuthManager`(`PI_LOGIN_NX_AUTH`)、`KNexonBillingManager`、`KNexonBillingTCPManager`、`KNexonSOAPManager` |

這 41 個是**工具輸出**的完整清單（上表前兩組共 33 個 + 第三組 8 個）。
⚠️ 注意 `KGSUser` **不在**清單裡——它的 1,250 條分派用 `EVENT_HANDLER` 語法，
工具初版用 `CASE` 判斷時曾把它誤判成「無分派」（見 §5A.3 陷阱 1）。

### 5A.6 23 個 PI 從未被當「目的地」使用

| PI | 值 | 綁定類別 |
|---|---|---|
| `PI_GS_ACCOUNT_DB` | 0x206 | `KGSAccountDBThread` |
| `PI_GS_PARTY` | 0x20C | **無** |
| `PI_GS_NX_BILLING` | 0x20D | `KNexonBillingManager` |
| `PI_GS_NX_SOAP` | 0x210 | `KNexonSOAPManager` |
| `PI_GS_PUBLISHER_AUTH` | 0x253 | **無** |
| `PI_GS_SCRIPT_DB` | 0x292 | `KGSScriptDBThread` |
| `PI_CN_ACCOUNT_DB` | 0x306 | `KCnAccountDBThread` |
| `PI_CN_GAME_DB` | 0x307 | `KCnGameDBThread` |
| `PI_CN_LOG_DB` | 0x308 | `KCnLogDBThread` |
| `PI_CN_SMS_DB` | 0x309 | `KCnSMSDBThread` |
| `PI_CN_EVENT_DB` | 0x391 | `KCnEventDBThread` |
| `PI_CHANNEL_LOGIN_PROXY` | 0x401 | `KChannelLoginProxy` |
| `PI_CHANNEL_GAME_DB` | 0x407 | **無** |
| `PI_CHANNEL_EVENT_DB` | 0x491 | **無** |
| `PI_LOGIN_KOG_BILLING_MANAGER` | 0x551 | **無** |
| `PI_LOGIN_PUBLISHER_AUTH` | 0x553 | **無** |
| `PI_LOGIN_PUBLISHER_BILLING` | 0x554 | **無** |
| `PI_LOGIN_PUBLISHER_BILLING_DB` | 0x555 | **無** |
| `PI_LOGIN_GIANT_AUTH` | 0x583 | `KGiantAuthManager` |
| `PI_LOGIN_EVENT_DB` | 0x591 | **無** |
| `PI_GLOBAL_ACCOUNT_DB` | 0x706 | `KGlobalAccountDBThread` |
| `PI_GLOBAL_LOG_DB` | 0x708 | `KGlobalLogDBThread` |
| `PI_GLOBAL_EVENT_DB` | 0x791 | `KGlobalEventDBThread` |

⚠️ **不要直接判成死碼**：多數是透過 `SendToAccountDB` 之類的 inline 包裝送出，
包裝內寫的是**別的 PI**（例如 `KGSUser::SendToAccountDB` 實際送 `PI_ACCOUNT_DB` 0x006，
不是 `PI_GS_ACCOUNT_DB` 0x206）。⇒ 這 23 個是「定義了但沒有任何送包路徑指向」，
重寫時可安全省略，但**要先確認沒有 `#define` 別名**。

其中 **8 個連 `ImplPfID` 都沒有**（`PI_GS_PARTY`、`PI_GS_PUBLISHER_AUTH`、
`PI_CHANNEL_GAME_DB`、`PI_CHANNEL_EVENT_DB`、`PI_LOGIN_KOG_BILLING_MANAGER`、
`PI_LOGIN_PUBLISHER_AUTH`、`PI_LOGIN_PUBLISHER_BILLING`、`PI_LOGIN_EVENT_DB`）
—— 這些是**確定的死常數**。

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
| **其他** | `ServerSNManager`、`FieldBossManager`、`GlobalUser`、`GlobalUserList`、`GlobalServerCCUManager`、`BlockListManager`、`BlockData` |
| DB | `GlobalAccountDBThread`、`GlobalGameDBThread`、`GlobalLogDBThread`、`GlobalEventDBThread`、`GlobalSMSDBThread` |

⇒ **GlobalServer = 跨所有伺服器的「配對中心」**：PvP 配對、自動組隊、世界任務。

> 🚨 **輪次 55 更正：上表原本把 `ServerSNMaker` 列在 GlobalServer，這是錯的。**
>
> 實測（`ls` + `find -iname '*ServerSN*'`）：
>
> | 目錄 | `ServerSNMaker` | `ServerSNManager` |
> |---|---|---|
> | `GlobalServer/` | ❌ **不存在** | ✅ `.cpp` + `.h` |
> | `ChannelServer/` | ✅ `.cpp` + `.h` | ❌ |
> | `GameServer/` | ✅ `.cpp` + `.h` | ❌ |
>
> ⇒ **GlobalServer 只有 `ServerSNManager`**；`ServerSNMaker` 是
> ChannelServer／GameServer 的產號器（產生序號），而 GlobalServer 是**管理**端。
> 兩者名稱相近但**分屬不同伺服器** —— 這正是 R45（`CKTDXStringLoader` 死類別）
> 與 R54（`WayOfSwordConstTable`）那一族「近名檔案」錯誤。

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
其中 **519 個（全部）含明文 `PWD=`**。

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

⇒ **同一組帳密寫在 519 個檔案裡**（`elsword` / `x2akstp!@#$`），
   換密碼要改 519 處，實務上等於從不更換。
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
| file-DSN + 明碼密碼 ×519（全部） | 環境變數 / Secret Manager | §8.4 |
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
                                     · EventID 映射（3,386 個槽位 / 2,090 個 DECL_PACKET / 1,947 個 schema）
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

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

`KGSSimLayer::Tick()`（GameServer）在其後追加 **14 個子系統**（`GameServer/GSSimLayer.cpp:1287-1381`）：

| 順序 | 子系統 | 週期 |
|---|---|---|
| 1 | `KSimLayer::Tick()` | 每 tick |
| 2 | `SiKBillManager()->Tick()` | 每 tick（`SERV_GLOBAL_BILLING`） |
| 3 | `SiKGASHBillingTCPManager()->Tick()` | 每 tick（TW） |
| 4 | XTRAP 地圖重載 | **120 秒** |
| 5 | `SiKProxyManager()->Tick()` | 每 tick |
| 6 | `SiKReleaseTickManager()->Tick()` | 每 tick |
| 7 | `SiKGameEventManager()->Tick()` | 每 tick |
| 8 | `SiKAbuserLogManager()->Tick()` | 每 tick |
| 9 | `SiKStringFilterManager()->Tick()` | 每 tick |
| 10 | `SiKPartyManager()->Tick()` | 每 tick |
| 11 | `SiKChannelManager()->Tick()` | 每 tick |
| 12 | 異常原因回報 | **3,600 秒** |
| 13 | `SiKHackingProtectionManager()->Tick()` | 每 tick |
| 14 | `SiKMornitoringManager()->Tick_GSSimLayer()` | 每 tick |
| 15 | `SiKPacketMornitoring()->Tick()` | 每 tick |
| 16 | `SiKEventDelaySystemManager()->Tick()` | 每 tick |

⇒ **新架構必須保留「1 ms 級別的 tick 頻率」語意**：
遊戲邏輯（房間 FSM、使用者 FSM）是「**每 tick 都可能推進**」，
不是「每 16 ms 推進一次」。若改成 60 Hz，某些計時（如 1 ms 級的攻擊判定視窗）會失真。

**建議**：新架構用 **1,000 Hz 的邏輯 tick**（`setInterval(…, 1)` 不可靠，
改用 `performance.now()` 驅動的固定步長迴圈，一次跑 N 個 1 ms 步），
渲染/網路各自獨立節奏。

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

- `MAX_PACKET_SIZE 32768`
- 8 bytes DES key
- SPI = 0 表示零金鑰（未加密）
- 心跳 15 秒 / 僵屍判定 60 秒 / `SetPacketAuthFailLimit(100)`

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

每個 DB 執行緒是一個獨立執行緒 + 一條 TCP 連線到 DB 伺服器，
用 `CommonPacket.h` 的 `DECL_DATA` 結構序列化請求，
回來的結果以 `KEvent` 送回請求方。

### 8.2 DBLayer 與 SP 呼叫

```cpp
// Common/DBLayer.h
class KDBLayer {
    bool Init();
    // ODBC 連線池
};
```

**`exec dbo.*` 共有 1,194 個不同的 SP 名稱**，但**不在單一檔案**：實際散在 **31 個 `.cpp`** 中（其中 27 個是 `*DBThread.cpp`，另 4 個是 `DBConnectionManager.cpp`、`StoredProcedure.cpp` 與金流模組）
（`GSGameDBThread.cpp`、`CnGameDBThread.cpp`、`ChannelAccountDBThread.cpp`、`LoginDBThread.cpp`…）
與 `Common/ODBC/StoredProcedure.cpp`（只有 12 處，負責通用查詢包裝）。
⇒ 抽 SQL 時要掃**整個 `KncWX2Server/`**，不能只讀 `StoredProcedure.cpp`。

```cpp
// 形式
FETCH_DATA( a >> b >> c );   // 位置綁定：第 1 欄 → a，第 2 欄 → b，第 3 欄 → c
```

⚠️ **`FETCH_DATA` 是位置綁定** ⇒ **SP 的 `SELECT` 欄位順序就是 API 契約**。
改 SP 時若調換欄位順序，程式會**靜默地**讀到錯的值（型別相同時不會報錯）。

⇒ 新架構必須把「欄位順序」寫成可測試的契約（見 `08_database.md` §7）。

### 8.3 三個 DSN、三條連線

```
game01_SOLES_INTERNAL.dsn     → DATABASE=Game01
（Account / Log 各自有 DSN）

SERVER=192.168.199.137,7752
UID=elsword
PWD=x2akstp!@#$      ← 明文在檔案中（必須替換）
```

### 8.4 TS 重寫

| 舊 | 新 |
|---|---|
| ODBC + 手寫 `FETCH_DATA` | Prisma / Kysely（型別安全）或 raw SQL + zod 驗證 |
| 專屬 TCP 協定到 DB 伺服器 | 直接連 DB（或保留一層「DB Proxy 服務」） |
| 每個 DB 一個執行緒 | 連線池 + async/await |
| SP 位置綁定 | 明確的 `SELECT ... AS col` + 物件映射 |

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
                                     · EventID 映射（3383 個槽位）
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

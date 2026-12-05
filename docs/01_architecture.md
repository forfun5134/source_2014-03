# 01 — 系統架構

## 1. 原始系統拓撲

```
                    ┌──────────────┐
                    │ GlobalServer │  伺服器清單、跨伺服器公告、地區控管
                    └──────┬───────┘
                           │ (Global packet, SC_GLOBAL / SC_SAME_SERV_GROUP)
   ┌──────────────┐  ┌─────┴──────┐  ┌───────────────┐
   │ LoginServer  │──│ChannelServer│──│ CenterServer  │
   └──────┬───────┘  └─────┬──────┘  └──────┬────────┘
          │                │                │
          │          ┌─────┴──────┐         │
          └──────────│ GameServer │─────────┘
                     └─────┬──────┘
                           │ TCP (KEvent + KSecureBuffer)
                     ┌─────┴──────┐
                     │  Client x2 │  (DX9, X2Lib)
                     └────────────┘
```

### 1.1 各進程職責

| 進程 | 專案 | 職責 |
|---|---|---|
| `LoginServer` | `KncWX2Server/LoginServer` | 帳號驗證、伺服器群組（ServerSet）清單、伺服器選擇、頻道切換前置檢查、帳號封鎖（`KAccountBlockInfo`） |
| `ChannelServer` | `KncWX2Server/ChannelServer` | 頻道（Channel）管理、排隊（`WaitQueueManager`）、使用者分配至 GameServer、雙重登入偵測 |
| `GlobalServer` | `KncWX2Server/GlobalServer` | 跨伺服器全域狀態、伺服器線上人數匯總、`KServerInfo` 廣播、活動旗標 |
| `CenterServer` | `KncWX2Server/CenterServer` | **房間層**：PvP 房、副本房、廣場（Square）、戰場（BattleField）、結婚禮堂、交易房；房間 FSM、結算 |
| `GameServer` | `KncWX2Server/GameServer` | **單位層**：使用者/角色、道具、技能、任務、公會、寵物、信件、個人商店、掉落、領域（Field）移動、DB 寫入 |
| `GameClient` | `KncWX2Server/GameClient` | 無畫面自動化測試客戶端（僅開發用） |

### 1.2 兩層房間模型（重要）

舊系統把「人在哪裡」拆成兩層，這是理解整體架構的關鍵：

1. **GameServer 管 Unit**（角色、道具、數值、背包），以 `User*` 系列類別承載。
2. **CenterServer 管 Room**（誰跟誰在一起玩），以 `Room*` / `CnParty*` / `BattleField*` 承載。
3. 兩者以 EventID 的 `SC_*` 家族互傳：`SC_GAME 0x200`、`SC_CENTER 0x300`、`SC_CHANNEL 0x400`、`SC_LOGIN 0x500`、`SC_GLOBAL 0x700`，
   並以 mask `0xF00` 判斷目標層級；`ST_SAME_SERV_GROUP = 0x1000` 表示同伺服器群組內。

> **重寫決策**：新架構保留「Unit 層 / Room 層」的**邏輯分工**，但**不保留多進程**強制性。
> 建議以單一 Bun 進程 + 多個 `Realm`（Actor 隔離單元）實作；若需水平擴展，`Realm` 可拆成獨立進程，
> 其間通訊改用新協定的內部傳輸（見 `02_protocol.md` §7）。

---

## 2. 核心分層（伺服器）

```
┌───────────────────────────────────────────────────────────┐
│  Application Layer                                        │
│  GameServer(User*/Field*/Drop)  CenterServer(Room*/Party*)│
├───────────────────────────────────────────────────────────┤
│  Actor 層  KActor / KActorManager / KPerformer / KProxy   │
│   - 以 EventID 為單位的訊息派送與 Actor 定址              │
├───────────────────────────────────────────────────────────┤
│  FSM 層    KFSM / KFSMState / KFSMInput（樣板化狀態機）   │
│   - Room FSM、Party FSM(TRUserFSM)、Field FSM、GS FSM     │
├───────────────────────────────────────────────────────────┤
│  SimLayer  KSimLayer / KBaseServer / KDBLayer             │
│   - 固定 tick 主迴圈、DB 請求佇列、Proxy 心跳             │
├───────────────────────────────────────────────────────────┤
│  NetLayer  KNetLayer / KSession / KSocketObject / IOCP    │
│   - TCP 收送、KSecureBuffer 加解密、序號驗證、逾時踢除    │
├───────────────────────────────────────────────────────────┤
│  Serializer  KSerializer / KSerBuffer（大端序二進位）     │
└───────────────────────────────────────────────────────────┘
```

### 2.1 `KEvent`：伺服器內部訊息單位

```cpp
// KncWX2Server/Common/Event.h:35-53
struct KPerformerInfo {
    enum { MAX_UID_NUM = 2000 };
    DWORD              m_dwPerformerID;   // 目標 Actor 的 Performer ID
    // …
protected:
    std::set<UidType>  m_setUID;          // 群組成員（房間/隊伍廣播）
};

// Event.h:101-109
class KEvent {
    KPerformerInfo      m_kDestPerformer;  // ★ 不是 m_kPerformerInfo
    UidType             m_anTrace[2];      // 來源追蹤：[0] 首送者、[1] 末送者
    unsigned short      m_usEventID;       // EventID_*.h 中的列舉
    KSerBuffer          m_kbuff;           // 序列化後的封包內容
};
```

> 🚨 **輪次 57 更正：上面三個欄位名原本全寫錯。**
>
> | 原寫 | 實際（`Event.h`） |
> |---|---|
> | `m_kPerformerInfo` | **`m_kDestPerformer`**（`:101`） |
> | `performerID` | **`m_dwPerformerID`**（`:43`） |
> | `memberUID` | **`m_setUID`**（`:52`，且是 `protected`） |
>
> ⇒ 這三個名字在整個 repo **都不存在**。若重寫時照這份文件命名，
> 與 `Event.cpp` 的 `SERIALIZE_DEFINE_PUT` 對不上（那裡用的是 `m_kDestPerformer`）。
> `03_packets.md` §5 用的是正確名字，**本卷是唯一寫錯的地方** — 典型的手抄漂移。

派送規則（`KncWX2Server/Common/Event.cpp`）：

- 若 `EventID` 屬於**目前層級** → 直接 `_CASE(...)` 解序列化並呼叫 `ON_<id>()`。
- 若目標層級**較低**（例如 Game → Center）→ 送入 `KActorManager` 的佇列，於下一 tick 處理。
- 若目標層級**較高**（例如 Center → Game）→ 交 `KProxyManager::SendPacket()` 走 proxy socket。

`_CASE` 巨集的語意（`Event.h:140`）：

```cpp
case id: {
    KSerializer ks; ks.BeginReading( &spEvent_->m_kbuff );
    packet kPacket;
    if( !ks.Get(kPacket) ) START_LOG(...);
    else ON_##id( spEvent_->m_anTrace, kPacket );
    break;
}
```

**新架構對映**：`KEvent` → `GameMessage { to: RealmAddress; trace: [bigint, bigint]; id: number; body: Uint8Array }`。
`performerID` 對映為 `RealmAddress`（`{kind, id}`），`memberUID` 對映為廣播群組。派送規則（同層/低層入列/高層轉送）**保留**，
因為它決定了訊息順序語意。

### 2.2 Actor / Performer / Proxy

| 類別 | 檔案 | 說明 |
|---|---|---|
| `KPerformer` | `Common/Performer.*` | 可定址物件的基底，持有 `KPerformerInfo` |
| `KActor` / `KActorManager` | `Common/Actor.*`、`ActorManager.*` | 純邏輯 Actor（無 socket），tick 驅動 |
| `KActorProxy` / `KProxyManager` | `Common/ActorProxy.*`、`ProxyManager.*` | 跨進程 Proxy，負責把 Event 轉成 socket 封包 |
| `KActionDecider` | `Common/ActionDecider.cpp` | 依 EventID 決定「本地處理 / 入列 / 轉送」 |

Proxy 種類（客戶端 → 伺服器連線時使用）：

- `GSPROXY`（GameServer）、`RTPROXY`（CenterServer，房間/交易）、`CHPROXY`（ChannelServer）、`CSPROXY`（全域/Login）。

**新架構對映**：`KPerformer` → `Actor`；`KProxyManager` → `RealmRouter`。
在單進程模式下 `RealmRouter` 退化為「直接函式呼叫 + 微任務排程」。

### 2.3 固定 tick 主迴圈

`KSimLayer::Run`（`Common/SimLayer.cpp`）的實質內容：

```cpp
while(true) {
    if (::WaitForSingleObject(m_hKillEvent, 1) == WAIT_OBJECT_0) break;  // 1 ms 等待
    Tick();
}
void KSimLayer::Tick() {
    KActorManager::Tick();
    KBaseServer::Tick();      // 含 DB 佇列排空、Proxy 心跳、tick 延遲監測
}
```

- 這是**自由奔跑 + 1 ms 節流**的迴圈，不是嚴格的固定步長。
- `SERV_SIMLAYER_TICK_PERFORMANCE_CHECK` 啟用時會記錄 tick 耗時並在超標時寫 DB（`P_LServerSimLayerTickLog_INS`）。
- 客戶端邏輯另有自己的節奏：`CKTDXApp::m_fConstElapsedTime = 1.0f/85.0f`（約 11.76 ms，85 Hz 邏輯步）；
  落後時以 `while(fRealElapsedTime > m_fConstElapsedTime)` 追趕，`X2OPTIMIZE_SIMULATION_LAG_LIMIT` 於落後超過 1 秒時直接放棄追趕。

**新架構對映**：`SimLoop` 採「固定步長 20 ms（50 Hz）邏輯 + 可變渲染幀」；
戰鬥判定所需的高頻輸入（連段、位移）以子步插值處理。客戶端保留 85 Hz 的**輸入取樣**，但模擬以伺服器 tick 為準。

### 2.4 FSM 框架

`Common/FSM/FSMclass.h` + `support_FSM.h` 提供的樣板狀態機：

```cpp
template<class T_Owner, class E_State, class E_Input>
class KFSM { ... };
```

使用實例（每組各有 `*FSM.h/.cpp` + `*FSMState_def.h` + `*FSMInput_def.h`）：

| FSM | 檔案前綴 | 擁有者 |
|---|---|---|
| GameServer 使用者 | `GSFSM` | `GSUser` |
| 房間（Center） | `CHFSM` / `DefaultFSM` | `Room` |
| 戰場（Center） | `FieldFSM` | `BattleFieldRoom` |
| 交易（GameServer） | `TRUserFSM` | `TRUser`（交易對象） |
| 隊伍（Center） | `CnPartyFSM` | `CnParty` |

狀態/輸入列舉皆以 `_ENUM( NAME )` 巨集展開；`EventID_*.h` 亦使用同一巨集。
**注意**：`TRUserFSMState_def.h` 的 `_ENUM` 解析結果為空，實際狀態定義在 `TRUserFSM.h` 內以區域列舉宣告。

**新架構對映**：以 `type State<S,I> = { onEnter?, onExit?, onInput(s: S, i: I): S|void }` 的純函式表取代樣板類別；
狀態機**不得**持有可變副作用，副作用統一由 `Effect` 佇列在 tick 末執行（便於錄影/回放與測試）。

---

## 3. 核心分層（客戶端）

```
┌──────────────────────────────────────────────────────┐
│ CX2Main        X2_STATE 狀態機、畫面切換、訊息迴圈   │
├──────────────────────────────────────────────────────┤
│ CX2Game        場景容器：Unit 清單、Effect、Damage   │
│  ├ CX2World / CX2WorldManager   場景、光照、天空     │
│  ├ CX2Dungeon / Stage / SubStage 副本結構            │
│  └ CX2SquareGame / CX2BattleFieldGame / CX2PVPGame   │
├──────────────────────────────────────────────────────┤
│ CX2Unit 階層   CX2GUNPC / CX2GUUser / CX2PET ...     │
│  ├ CX2UnitManager / CX2NPCAI / CX2AllyNPCAI          │
│  └ CX2SkillTree / CX2Stat / CX2DamageManager         │
├──────────────────────────────────────────────────────┤
│ UI 層  CX2UI*（≈70 個）＋ CKTDGUI*（40 個控制項）    │
├──────────────────────────────────────────────────────┤
│ 引擎層 KTDXLIB：CKTDXApp / CKTDXDevice* / CKTDG*     │
└──────────────────────────────────────────────────────┘
```

### 3.1 客戶端狀態機 `X2_STATE`

`X2Lib/X2Main.h:756`（TWHK 服務版：`ELSWORD_NEW_BEGINNING` 未定義 ⇒ 走 `XS_SERVER_SELECT` 分支）：

| 值 | 名稱 | 對應實作檔 |
|---|---|---|
| 0 | `XS_INVALID` | — |
| 1 | `XS_START_UP` | `X2StateStartUp.cpp` |
| 2 | `XS_LOGIN` | `X2StateLogin.cpp` |
| 3 | `XS_JOIN` | `X2StateJoin.cpp` |
| 4 | `XS_LOADING` | `X2StateLoading.cpp` |
| 5 | `XS_SERVER_SELECT` | `X2StateServerSelect.cpp` |
| 6 | `XS_CREATE_UNIT` | `X2StateCreateUnit.cpp` |
| 7 | `XS_PVP_LOBBY` | `X2StatePvPLobby.cpp` |
| 8 | `XS_PVP_ROOM` | `X2StatePVPRoom.cpp` |
| 9 | `XS_PVP_GAME` | `X2StatePVPGame.cpp` |
| 10 | `XS_DUNGEON_ROOM` | `X2StateDungeonRoom.cpp` |
| 11 | `XS_DUNGEON_GAME` | `X2StateDungeonGame.cpp` |
| 12 | `XS_PVP_RESULT` | `X2StatePVPResult.cpp` |
| 13 | `XS_DUNGEON_RESULT` | `X2StateDungeonResult.cpp` |
| 14 | `XS_VILLAGE_MAP` | `X2StateField.cpp` |
| 15 | `XS_SQUARE_GAME` | `X2StateSquareGame.cpp` |
| 16 | `XS_TRAINING_SCHOOL` | `X2StateTrainingSchool.cpp` |
| 17 | `XS_TRAINING_GAME` | `X2StateTrainingGame.cpp` |
| 18 | `XS_TRAINING_RESULT` | `X2StateTrainingResult.cpp` |
| 19 | `XS_CLASS_CHANGE` | `X2StateClassChange.cpp` |
| 20 | `XS_ARCADE_RESULT` | `X2StateArcadeResult.cpp` |
| 21 | `XS_ARCADE_GAME` | `X2StateArcadeGame.cpp` |
| 22 | `XS_ARCADE_LOBBY` | `X2StateArcadeLobby.cpp` |
| 23 | `XS_ARCADE_ROOM` | `X2StateArcadeRoom.cpp` |
| 24 | `XS_BATTLE_FIELD` | `X2StateBattleField.cpp` |
| 25 | `XS_WEDDING_GAME` | `X2StateWeddingGame.cpp` |
| 26 | `XS_END` | — |

> ⚠️ **輪次 26 補註**：上表是 **TWHK 實際編譯的版本**。值 5 在原始碼中位於 `#ifdef` 二選一
> （`X2Lib/X2Main.h:761-765`）：
>
> ```cpp
> #ifdef ELSWORD_NEW_BEGINNING
>             XS_BEGINNING,        // 值 5
> #else
>             XS_SERVER_SELECT,    // 值 5  ← 實際生效
> #endif
> ```
>
> `ELSWORD_NEW_BEGINNING` 的唯一定義點是 `KTDXLIB/InHouse3.h:486`，而且是**註解掉的**
> （`//#define ELSWORD_NEW_BEGINNING`）⇒ 實際走 `XS_SERVER_SELECT`。
> 但這代表「啟用該巨集後所有 5 以後的狀態值會全部位移」——重寫時若把狀態值寫死，
> 必須知道這個位移來自哪個開關。

輔助狀態（不在此列舉，但由 `X2StateMenu`、`X2StateOption`、`X2StateUnitSelect` 等實作）。

狀態切換由 `CX2Main::ChangeState()` 完成，伴隨 `ReservedMessagePopUp`（跨狀態的彈窗訊息：
`m_vecTargetState` + `m_Message` + `m_iOKMsg`）。

**新架構對映**：以 `Scene` 介面 + `SceneRouter` 取代；狀態 ID 保留為列舉（利於封包與錄影比對）。
`ReservedMessagePopUp` → `PendingDialog { targetScenes, text, okMsgId }`。

### 3.2 `CX2Game` 與單位的組成

`CX2Game`（`X2Game.h`）持有：

```cpp
enum GAME_STATE  { ... };   // 遊戲內階段
enum GAME_TYPE   { ... };
enum CONNECT_TYPE{ ... };
enum ALARM_COLOR_TYPE { ... };
```

以及 `CX2UnitManager`（單位清單與搜尋，含「依物件名稱找物件」的輔助查詢）、
`CX2DamageManager`、`CX2EffectSet`、`CX2Camera`、粒子系統（`MajorParticle` / `MinorParticle`）。

**新架構對映**：`World` 容器 + ECS 風格元件（`Transform`、`UnitState`、`Renderable`、`Collider`）；
但**技能與連段邏輯保留既有資料結構語意**（`SkillTemplet`、`DamageData`），因為它們直接對應企劃資料表。

---

## 4. 資料流：一次「按鍵 → 傷害」的完整路徑

以舊系統為例（重要，因為它定義了同步語意）：

1. 客戶端輸入 → `CX2GUUser` 動作狀態機 → 產生本地動作（動畫、位移）。
2. 客戶端以 `KDYNAMIC_UNIT_USER_SYNC`（P2P UDP）向外廣播自身狀態差分（見 §5）。
3. 命中判定在**客戶端**以 `CX2DamageManager::DamageProcess` 計算；傷害資料由 `SetDamageDataFromLUA()` 從技能 Lua 讀出。
4. 客戶端把傷害結果以 `EGS_*` 封包送伺服器；伺服器做基本合法性檢查（數值上限、冷卻、狀態）後落 DB 或轉發給其他玩家。
5. 其他玩家的客戶端收到同步與傷害封包，播放被擊動畫與傷害數字。

**這是「客戶端權威」的設計**，也是舊版可被外掛濫用的根因之一。
**新架構決策**：改為「**伺服器權威 + 客戶端預測**」：

- 技能觸發、命中判定、傷害計算在伺服器（`07_server.md` §6）。
- 客戶端即時預測表現（動畫、位移、傷害數字），伺服器以 `DamageConfirm` / `DamageCorrect` 修正。
- 同步封包語意沿用差分模型（§5），但方向改為「伺服器 → 客端」為主，客戶端只上行輸入意圖。

---

## 5. 空間模型與同步

### 5.1 Sector 空間分割

`SectorID` 為 `__int32`，把 X/Y/Z 索引打包成 3 個 byte：

```
SectorID (int32)
  bits 16..23 : X index
  bits  8..15 : Y index
  bits  0..7  : Z index
mask 0x00ff0000 / 0x0000ff00 / 0x000000ff ；MAX_SECTOR = 255
```

`KSectorID` 介面（`GameServer/SectorID.h`）：`ExtractX/Y/Z`、`SetX/Y/Z`、`SetIndex`、
`ExtractAdjacentSector`（取得相鄰 sector）、`FindRemainder`。

**意義**：以 sector 為單位做「廣播可見性剔除」與「碰撞候選集縮減」。
**新架構對映**：`SectorGrid`，同樣採 8-bit 三分量打包（方便序列化），
但因 WebGPU 端可見範圍以攝影機視錐為準，sector 主要用於**伺服器端廣播剔除**與 **AOI（Area of Interest）**。

### 5.2 Field / Tile / Map

`KField`（`GameServer/Field.h`）繼承 `KPerformer`，擁有自己的 FSM 與 `KFieldUserManager`；
`KFieldManager`（`FieldManager.h`）以 `std::map<UidType, KFieldPtr> m_mapFiledList` 管理，
並保有 `m_mapEmptyFieldList`（可回收的空 field）與 `m_spFieldFSM`（共用 FSM 實例）。

Field 的建立資料來自 `ServerResource/FieldData.lua`：

```lua
FieldManager:AddFieldInfo {
    ID = VILLAGE_MAP_ID["VMI_RUBEN"],
    TILE_INFO = { NUM_X = 4, NUM_Y = 1, NUM_Z = 1,
                  SIZE_X = 1500, SIZE_Y = 800, SIZE_Z = 1500 },
    MAP_INFO  = { MIN_X = 655, MIN_Y = 58, MIN_Z = -682,
                  MAX_X = 4988, MAX_Y = 593, MAX_Z = 682 },
}
```

- `TILE_INFO` = 每個 sector 的尺寸（單位：遊戲世界單位，約 100 u = 1 m 量級）。
- `MAP_INFO` = 該地圖的有效世界座標範圍。

### 5.3 客戶端 P2P 狀態同步（差分編碼）

`KDYNAMIC_UNIT_USER_SYNC`（**`X2Lib/X2UDPPacket.h:237`**，不是 `X2FrameUDPPack.h`）
是本專案最有價值的設計之一：以 `USHORT m_usDataFieldFlag` 的**位元遮罩**表示「哪些欄位有變」，
只序列化變動的欄位。

**欄位表（實測，含真實型別）**：

| bit | 遮罩常數 | 欄位 | **型別** | 說明 |
|---|---|---|---|---|
| 0 | `nowState` | `m_ucNowState` | `UCHAR` | 單位狀態 ID |
| 1 | `nowAction` | `m_ucNowAction` | `UCHAR` | 動作 ID |
| 2 | `stateChangeNum` | `m_cStateChangeNum` | `char` | 狀態切換序號 |
| 3 | `PosX` | `m_usPosX` | **`USHORT`＝`half`** | **IEEE 754 binary16 位元樣式**（不是整數、不是 f32） |
| 4 | `PosY` | `m_fPosY` | **`float`** | 高度（`SERV_9TH_NEW_CHARACTER` 相關的特殊處理） |
| 5 | `PosZ` | `m_usPosZ` | **`USHORT`＝`half`** | 同上 |
| 6 | `lastTouchLineIndex` | `m_ucLastTouchLineIndex` | `UCHAR` | 所在線段索引 |
| 7 | `NowHpPercent` | `m_fNowHp` | **`float`** | 常數名是 Percent，但**實際是 float 值** |
| 8 | `NowMpPercent` | `m_fNowMp` | **`float`** | 同上 |
| 9 | `EncodedData` | `m_cEncodedData` | `char` | 位元打包（見下） |
| 10 | `EncodedDataFromCannonBallCountAndEtc` | `m_sEncodedDataFromCannonBallCountAndEtc` | **`SHORT`**（`SERV_9TH_NEW_CHARACTER`）／`char`（舊） | 砲彈數 + 其他 |
| 11 | `RandomTableIndex` | `m_usRandomTableIndex` | **`USHORT`** | **亂數表索引**（見下，關鍵） |
| 12 | `HitCount` | `m_ucHitCount` | `UCHAR` | 攻擊次數 |
| 13 | `HittedCount` | `m_ucHittedCount` | `UCHAR` | 被擊次數 |
| 14 | `NumOfDeBuff` | `m_ucNumOfDeBuff` | `UCHAR` | debuff 數 |
| 15 | `RelativePos` | `m_dwRelativePos` | `DWORD` | **16 個單位 × 2 bit 的「左右方位」位元圖**（見下） |

> ✅ **輪次 57 逐值驗證 `X2Lib/X2UDPPacket.h:237-315`**：
> 16 個 bit 的遮罩常數 `eUnitUserSync_DataField_* = (1 << 0) … (1 << 15)`
> **與上表一一對應、完全無誤**；欄位型別也全部吻合
> （`m_usPosX/Z` = `USHORT`、`m_fPosY` = `float`、`m_fNowHp/Mp` = `float`、
> `m_usRandomTableIndex` = `USHORT`、`m_dwRelativePos` = `DWORD`）。
>
> 🆕 **文件漏了一個關鍵事實：bit 15（`RelativePos`）是「無條件生效」的。**
>
> 原始碼裡 bit 15 與 `m_dwRelativePos` 都被
> `//#ifdef  X2OPTIMIZE_USER_USER_PUSH_PASS_SYNC` 包住，看起來像是條件編譯。
> **但那兩個 `#ifdef` 前面都有 `//`** —— 而 `X2OPTIMIZE_USER_USER_PUSH_PASS_SYNC`
> 本身也是 `//#define`（`KTDXLIB/KTDX.h:289`，註解掉）。
>
> ⇒ **`//#ifdef` 是註解，`#endif` 也是註解 ⇒ 中間的程式碼永遠參與編譯。**
> 所以 **16 個 bit 全部有效、`m_dwRelativePos` 一定存在**。
>
> ⚠️ 重寫時若把 `//#ifdef` 當成真的條件編譯而「跳過」那一段，
> 會少掉 bit 15 與 4 bytes 的欄位。**這是本卷最容易誤讀的 4 行。**
>
> 📌 同族陷阱第 5 次：R47 `//_ENUM`、R53「集合 1」、R55 `S_DEFENCE`、
> R56 `SERV_*` 的 75 vs 47 —— 全部都是「**`//#ifdef` 不是 `#ifdef`**」。

⚠️ **⚠️ 三個「規格書常寫錯」的地方**：

1. **`PosX` / `PosZ` 是 `half`（IEEE 754 binary16）的位元樣式，`PosY` 才是 `float`。**
   本遊戲是「線性地圖」模型：X/Z 是沿線段的參數化位置，用 `floatToHalf()` 壓成 16 bit
   （`KTDXLIB/KTDXCommonFunc.h:641-727`），接收端以 `halfToFloat()` 還原
   （`X2GUUser.cpp:32469`、`:32473`；`_DecodeUserSyncPos`）。

   ⚠️ **輪次 26 補上一個關鍵細節（漏掉它會得到完全不同的數值）**：
   寫入 `m_usPosX` / `m_usPosZ` 的**不是絕對座標，而是「相對該線段起點」的偏移量**。
   `X2GUUser.cpp:36664-36688` 的 `_EncodeUserSyncPos` 有兩條路徑：

   ```cpp
   if (線段查詢失敗) {
       usPosX = floatToHalf( position.x );                        // 絕對座標
   } else {
       usPosX = floatToHalf( position.x - pLineData->startPos.x ); // 相對線段起點
   }
   ```

   正常情況走**減法**那條。⇒ 重寫時若只寫 `floatToHalf(position.x)`，
   數值會落在 half 的表示範圍外（大地圖絕對座標常 > 65504，直接溢位成 +Inf），
   且與舊客戶端不同步。`m_ucLastTouchLineIndex` 就是「要用哪一條線段的起點」，
   所以它與 PosX/PosZ **必須同進同出**，不可分開傳送或分開丟棄。
   **不要**把三者都當 f32 —— 封包會多 8 bytes/單位/次且與舊客戶端 wire format 不相容；
   **也不要**當成「整數定點」—— 它是**真正的半精度浮點**，尾數 10 bit，
   數值誤差半徑隨值域縮放（這是同步畫面抖動的來源之一）。
2. **`NowHpPercent` 遮罩名與實際型別不符**：欄位是 `float m_fNowHp`（血量值，非 0–1 百分比），
   常數名只是歷史遺留。
3. **`RandomTableIndex` 是 `USHORT`，隨每個同步封包傳送，且它是「狀態」不是「消耗品」。**
   發送方（該單位的擁有者）決定索引值，接收方**直接覆寫**（`X2GUUser.cpp:32448`
   `m_usRandomTableIndex = SyncPacket.m_usRandomTableIndex;`）。
   索引值本身由 32,000 筆亂數表的排列決定（`CKTDXRandomNumbers::RANDOM_NUMBER_COUNT`），
   每個單位在建立時以 `rand() % RANDOM_NUMBER_COUNT` 播種（`X2GUUser.h:844`、
   `X2GUUser.cpp:7357`），並在部分動作後遞增重播（如 `X2GUNPC.cpp:8413` 的 `+ 1234`）。

   消費者端一律以 `GetRandomInt(offset)` / `GetRandomFloat(offset)` 讀：
   `X2GUUser.h:1771-1776` 的 `GetRandomIntFuture/GetRandomFloatFuture` 使用
   **`m_FrameDataFuture.syncData.m_usRandomTableIndex`**（預測／未來幀），
   非 Future 版使用 `m_FrameDataNow`。
   ⇒ 這是「**客戶端權威、且帶預測幀**」的隨機數設計：同一單位的攻擊判定、
   爆擊、掉寶都在擁有者端算完後以索引同步給對手。
   **重寫時必須保留兩個語意**：(a) 索引是同步狀態而非 RNG 內部游標；
   (b) Now / Future 兩份索引並存（否則 rollback 預測會與舊客戶端不同步）。

**bit 15 `RelativePos` 的內容（很容易被誤讀成座標）**：

不是位置，是**「自己相對其他單位的左右方位」2-bit 位元圖**。

```cpp
// X2Lib/X2GUUser.h:4156 — 讀取第 iUnitIndex 個單位的方位
int GetRelativePos( int iUnitIndex ) const {
    return ( GetSyncData( true ).m_dwRelativePos >> ( iUnitIndex * 2 ) ) & 0x3;
}
```

| 值 | 意義 |
|---|---|
| 0 | 無／不在範圍內（未寫入即 0） |
| 1 | 主機視角的「左」（寫入端已做左右翻轉，見下） |
| 2 | 主機視角的「右」 |

寫入端在 `CX2GUUser::PhysicProcess_UpdateRelativePos`（`X2GUUser.cpp:36759-36846`）：
只有 `iNewLocalDirection == 1 || == 2` 才寫入（`:36844`），
且當「主機說左、我看到右」時會**交換 1↔2**（`:36814-36822` 的 `case 1: →2` / `case 2: →1`），
因為每個客戶端的「左」是相對自己面朝方向的。

容量上限：`MAX_GAME_USER_UNIT_NUM = 16`（`X2Lib/X2Define.h:49`）⇒ 16 × 2 = 32 bit 剛好塞滿 `DWORD`。
**若要支援超過 16 個單位，這個欄位就必須換成 2 個 `DWORD`** —— 這是「房內人數上限 16」的硬性來源之一，
不只是 UI 限制。

**序列化實作**（`X2Lib/X2UDPPacket.cpp:189` / `:285`）：

```cpp
void KDYNAMIC_UNIT_USER_SYNC::Serialize( BYTE*& pbyBuffer, const KDYNAMIC_UNIT_USER_SYNC* pPrevSync )
{
    m_usDataFieldFlag = eUnitUserSync_DataField_No;
    if( pPrevSync == NULL || pPrevSync->m_ucNowState != m_ucNowState )
        m_usDataFieldFlag |= eUnitUserSync_DataField_nowState;
    // … 逐欄位比對 …
    _Serialize( pbyBuffer, m_usDataFieldFlag );        // 先寫 flag 本身
    if ( m_usDataFieldFlag & eUnitUserSync_DataField_nowState )
        _Serialize( pbyBuffer, m_ucNowState );
    // … 依 flag 逐欄位寫 …
}
```

`_Serialize` / `_Deserialize` 是**純 POD 拷貝 + 邊界檢查**（`X2UDPPacket.cpp:3-23`）：

```cpp
template<typename T> static inline void _Serialize( BYTE*& pbyBuffer, const T& tData_ ) {
    *( (T*) pbyBuffer ) = tData_;      // ★ 直接指派，native little-endian，無對齊填充
    pbyBuffer += sizeof(T);
}
template<typename T> static inline bool _Deserialize( const BYTE*& pbyBuffer, const BYTE* pbyEnd, T& tData_ ) {
    if( pbyEnd - pbyBuffer >= sizeof(T) ) {
        tData_ = *( (const T*) pbyBuffer );
        pbyBuffer += sizeof(T);
        return true;
    }
    return false;
}
```

⇒ **每一位元組都是 native little-endian，且欄位之間沒有任何 padding**
（雖然 C++ struct 在記憶體中有 padding，但序列化是逐欄位寫，所以 wire 上沒有）。
**唯一的例外是 `m_usDataFieldFlag` 自己**：它是最先寫的 2 bytes LE。

`m_cEncodedData` 的位元打包：

| 位元 | 遮罩 | 意義 |
|---|---|---|
| 7 | `0x80` | `IsRight`（面朝右） |
| 6 | `0x40` | `FrameStop` |
| 5 | `0x20` | `DirectChange` |
| 4–2 | `0x1C` | **未使用**（`DecodeStateChangeNum` 只存在於 `X2UDPPacket.h:613` 的**註解區塊**；現行版本改用獨立的 `m_cStateChangeNum` 欄位，見 bit 2） |
| 1–0 | `0x03` | `HyperModeCount` |

編碼器在 `X2Lib/X2UDPPacket.h:385-455`（`EncodeIsRight` / `EncodeFrameStop` /
`EncodeDirectChange` / `EncodeHyperModeCount`）；每個 setter 都是「先清遮罩再 OR」，
`EncodeHyperModeCount` 會先 `&= 0xFC`。⇒ 現行版本 `m_cEncodedData` **只有 4 個欄位**
（`0x80` / `0x40` / `0x20` / `0x03`），bits 4–2 恆為 0。

`m_sEncodedDataFromCannonBallCountAndEtc`（`SERV_9TH_NEW_CHARACTER`，**已啟用**，`ServerDefine.h:4323`）
由 1 byte 擴充為 **`SHORT`（2 bytes）**，且**不再做位元打包**：
`EncodeCannonBallCount(SHORT)` 直接 `= 0; |= count;`，`DecodeCannonBallCount()` 直接轉 `int`。
（舊版是 `count & 0x7F` 左移 1 位，擠在 1 byte 內。）⇒ **TWHK 服務版是完整 2 bytes 整數**，
不要沿用舊的 7-bit 佈局。

**新架構對映**：保留差分模型 + baseline 版本號：

```ts
type SyncFieldSpec =
  | { bit: number; name: string; kind: 'u8' | 'i8' | 'u16' | 'i16' | 'u32' | 'f32' | 'f16' };

const USER_SYNC_FIELDS: SyncFieldSpec[] = [
  { bit: 0,  name: 'nowState',            kind: 'u8'  },
  { bit: 1,  name: 'nowAction',           kind: 'u8'  },
  { bit: 2,  name: 'stateChangeNum',      kind: 'i8'  },
  { bit: 3,  name: 'posX',                kind: 'f16' },   // ★ half 位元樣式
  { bit: 4,  name: 'posY',                kind: 'f32' },
  { bit: 5,  name: 'posZ',                kind: 'f16' },   // ★ half 位元樣式
  { bit: 6,  name: 'lastTouchLineIndex',  kind: 'u8'  },
  { bit: 7,  name: 'nowHp',               kind: 'f32' },   // 遮罩名是 Percent
  { bit: 8,  name: 'nowMp',               kind: 'f32' },
  { bit: 9,  name: 'encodedData',         kind: 'i8'  },
  { bit: 10, name: 'cannonBallEtc',       kind: 'i16' },   // SERV_9TH_NEW_CHARACTER
  { bit: 11, name: 'randomTableIndex',    kind: 'u16' },   // ★ 狀態同步，非消耗
  { bit: 12, name: 'hitCount',            kind: 'u8'  },
  { bit: 13, name: 'hittedCount',         kind: 'u8'  },
  { bit: 14, name: 'numOfDeBuff',         kind: 'u8'  },
  { bit: 15, name: 'relativePos',         kind: 'u32' },
];
```

伺服器對每個 Actor 維護一份 baseline 快照，客戶端以 `ackBaselineSeq` 回報已確認的基準，
超出 delta 鏈長度時強制送完整快照（full resync）。

TS 端需要自己實作 half 轉換（`Float16Array` 只支援讀寫陣列，不支援「u16 ↔ f32」單值轉換語意）：

```ts
function halfToFloat(h: number): number { /* 對照 KTDXCommonFunc.h:641-727 的 halfToFloatI */ }
function floatToHalf(f: number): number { /* 同上，注意 denormal / Inf / NaN 分支 */ }
```

⚠️ 舊版的 `halfToFloatI` **不是**使用硬體 `_cvtss_sh`，而是手寫位元運算，含 denormal 正規化迴圈
（`KTDXCommonFunc.h:670-700`）。重寫時若改用硬體轉換，**denormal 區間的結果可能差 1 ULP**；
若要與舊客戶端 bit-exact 對齊，必須照抄位元演算法。

### 5.4 UDP 通道

`CKTDNUDP`（`KTDXLIB/KTDNUDP.h`）定義系統封包：

```
SP_CONNECT_TEST_REQ (1) / SP_CONNECT_TEST_ACK (2)
SP_DEFENCE_PORT (3)
SP_RETRY_INTERNAL_CONNECT_REQ (4) / ACK (5)
SP_CONNECT_RELAY_REQ (6) / ACK (7)
SP_RELAY_SET_UID_LIST_REQ (8) / ACK (9)
SP_RELAY_PRECONFIG (10)
SP_RELAY (11)
SP_CONNECT_CHECK_REQ (12) / ACK (13)
SP_HEART_BEAT_REQ (14) / ACK (15)
SP_END
```

在 `SP_END` 之後才是 `X2_PACKET_TYPE`：

```
XPT_BASIC = CKTDNUDP::SP_END,
XPT_PORT_CHECK_REQ, XPT_PORT_CHECK_ACK, XPT_PING_TEST_REQ, XPT_PING_TEST_ACK,
XPT_UDP_PACKET_PACK,
XPT_UNIT_NPC_SYNC_PACK, XPT_UNIT_NPC_MINISYNC_PACK,
XPT_UNIT_PET_SYNC_PACK,                  // SERV_PET_SYSTEM
XPT_UNIT_USER_SYNC_PACK,
XPT_UNIT_USER_SYNC_PACK_FOR_WEDDING_HALL
```

`XPT_UDP_PACKET_PACK` 是「多封包聚合」：把多個小同步封包打包成一個 UDP datagram 以降低封包數。
實作在 `X2Lib/X2FrameUDPPack.{h,cpp}`（`CX2FrameUDPPack`，**446 行**），細節如下 —— 
這是一段**很容易在重寫時出錯**的邏輯，請逐條照抄語意：

**緩衝區佈局**（`X2FrameUDPPack.cpp:432-446` 的 `ResetFrameUDPPack`）：

```
[ XPT_UDP_PACKET_PACK_PREFIX ][ group0 ][ group1 ] … [ groupN ]
   UidType (4) + DWORD (4)     ↑
   = 8 bytes，`m_wFrameUDPPackCurOffset` 起始值
```

每個 **group** = `WORD dataSize` + 負載，負載開頭是 `char ID`。
* `AddFrameUDPPack(ID, data, size)`：**每個呼叫自成一個 group**（`WORD size` + `ID` + `data`），
  不與前面的合併。
* `AddFrameUDPPack_IDPack(ID, data, size)`：**同 ID 連續呼叫會合併進同一個 group** ——
  負載變成 `ID + UCHAR count + data…`，`count` 上限 **255**（`X2FrameUDPPack.cpp:179`
  `m_abFrameUDPPack[ m_wFrameUDPPackCurIDOffset + 1 ] < 255`）。
  這是「一次送多個同類型子封包」的壓縮手段。

**`WORD dataSize` 的最高位元是壓縮旗標**：

```cpp
*pwSize = ( (WORD) ulDstSize ) | 0x8000;   // 0x8000 = 此 group 內含 raw-deflate
```

⇒ **讀取端必須先判斷 `dataSize & 0x8000`**，再去掉旗標取長度、用 `uncompress()` 展開。
這與 `.kom` 一樣是 **zlib**（`compress()` / `uncompress()`），不是 LZMA。

**每次寫入前的空間檢查**：若放不下，會**先把「目前這個 group」就地壓縮**試圖騰出空間
（`compress()` 到暫存 buffer，只有 `ulDstSize < *pwSize` 才採用，否則 flush）；
若仍放不下就 `FlushFrameUDPPack()` 廣播一個 datagram 後重開。這個「先壓縮再 flush」的順序是
**效能關鍵**：小封包常常壓得下來，可以少送一個 datagram。

**MTU 是動態的**：`UpdateUDPMaxSize()`（`:6-18`）呼叫
`g_pData->GetGameUDP()->EstimateEffectiveMTUSize()`，**不是**固定 `CKTDNUDP_MTU_MAX`（508，`KTDXLIB/KTDNUDP.h:11`）。
508 只是**陣列上限**（`m_abFrameUDPPack[CKTDNUDP_MTU_MAX]`）。⇒ 重寫時 MTU 必須可探測，
不可寫死 508；WebRTC 下改由 `getStats()` 的 `currentRoundTripTime`/MTU 推估，
或直接固定 1,200 bytes（IPv6 安全值）並保留可調。

**廣播對象**：目前程式碼是 `BroadCast( XPT_UDP_PACKET_PACK, … )`（全房廣播，`X2FrameUDPPack.cpp:424`），
「只送給同步清單內玩家」的版本（`m_vecSyncUserList`）已被註解掉。⇒ 舊版會把每個玩家的同步包
送給房內所有人（含自己）；重寫時**不要**假設有訂閱裁剪（subscription culling），
否則某些客戶端行為（例如旁觀者看到的光環）會消失。

**新架構對映**：WebRTC DataChannel（unreliable/unordered）取代 UDP；
`XPT_UDP_PACKET_PACK` 的聚合概念保留為 `SyncBatch`。若部署環境不支援 P2P，
退化為「經伺服器中繼」（`SP_CONNECT_RELAY_*` 的語意本來就已存在）。

---

## 6. 事件與時間

- 客戶端動畫時間以 `float` 秒為單位，動畫長度來自 `.x` AnimationSet 或 `.xet` 的 `m_fAniMaxTime`。
- 伺服器端的 buff 時間用 `__int64`（毫秒級 epoch）表示：`KBuffInfo.m_iBuffStartTime / m_iBuffEndTime`，
  `KUnitBuffInfo.m_iInsertTime`。
- 每日任務重置時點：`HOUR_TO_REFRESH_DAILY_QUEST`（KR 為 0 點，其他地區 6 點；`X2Define.h:199`）。
- 副本限時：`DungeonData::m_fTimeLimit`（秒）。
- PvP 一場時間：`KRoomInfo::m_fPlayTime`（秒）。

**新架構決策**：所有時間欄位改用 **`number` 毫秒 + 伺服器單一時間源**；
跨越日界線的重置以「伺服器時區 + 可設定的重置時點」計算，並以 `DailyResetLog` 保證冪等。

---

## 7. 舊 → 新 模組對映總表

| 舊模組 | 新模組（Bun/TS） | 備註 |
|---|---|---|
| `KNCSDK/Include/Serializer` | `packages/legacy-codec` | 相容層，逐位元等價 |
| `KNCSDK/Include/KncSecurity` | `packages/legacy-secure` | DES-CBC + HMAC-MD5 |
| `Common/Event.*`、`Performer.*`、`Actor*` | `packages/core-message` | `GameMessage` / `Actor` / `RealmRouter` |
| `Common/NetLayer.*`、`Socket/*` | `packages/net` | TCP/WebSocket/TLS；IOCP → `Bun.listen` / `node:net` |
| `Common/FSM/*` | `packages/fsm` | 純函式狀態機 |
| `Common/Room/*`、`GameServer/TRUser*` | `packages/room` | 房間/交易/隊伍 |
| `Common/Enum/*` | `packages/enums` | ID 列舉（數值凍結） |
| `Common/X2Data/XSL*` | `packages/xsl` | Lua 資料表 → 型別化載入器 |
| `GameServer/*` | `packages/gameserver` | 單位/道具/技能/任務 |
| `CenterServer/*` | `packages/centerserver` | 房間/結算/戰場 |
| `KTDXLIB/KGCMassFileManager`、`X2Patcher/kom.cpp` | `packages/kom` | v0.3 讀取器 |
| `KTDXLIB/KTDXApp*`、`KTDXDevice*`、`KTDG*` | `packages/render` | WebGPU |
| `KTDXLIB/KTDGUI*`、`X2Lib/X2UI*` | `packages/ui` | DOM overlay + Canvas2D 混合 |
| `X2Lib/X2Main`、`X2State*` | `packages/client` | Scene 路由 |
| `ScriptData/*.xls` | `tools/scriptdata-import` | 匯入為 JSON/TS 型別 |
| `KNCSDK/Include/lua*`、`LuaCommon` | `packages/script` | 以 Lua 5.4 WASM 或 `fengari` 執行既有腳本 |

---

## 8. 非功能需求（由舊系統反推）

| 項目 | 舊系統實測 | 新系統目標 |
|---|---|---|
| 單一 GameServer 線上人數 | `KServerInfo.m_nMaxUser`，實務約 500–1500 | 單 `Realm` 1000 單位；可水平擴展 |
| 邏輯 tick | 自由奔跑（≈1 ms 節流） | 固定 50 Hz |
| 心跳 | 15 s（TCP） | 10 s（WebSocket ping）+ 30 s 逾時 |
| 最大封包 | 32,768 bytes | 64 KiB（WebSocket frame），應用層仍限 32 KiB 以相容 |
| 客戶端邏輯步 | 85 Hz | 渲染自適應；輸入取樣 120 Hz |
| 資產總量 | 173 KOM ≈ 3.01 GB | 按需串流，首包 < 3 s |
| 首次載入 | 全量 KOM 索引（150 個檔） | 索引由伺服器彙整，客戶端只抓需要的 chunk |

---

## 9. 架構圖：新系統

```
┌─────────────────────────────────────────────────────────┐
│ Browser (WebGPU)                                        │
│  ├ SceneRouter / World / Renderer(WebGPU)               │
│  ├ Net: WebSocket(binary) + WebRTC DataChannel          │
│  └ AssetClient: HTTP Range + KomChunk stream            │
└───────────────┬─────────────────────────────────────────┘
                │  TLS
┌───────────────┴─────────────────────────────────────────┐
│ Bun 1.4.5                                               │
│  ├ gateway (WebSocket/HTTP2, auth, rate-limit, legacy)  │
│  ├ realm ×N (Actor, Room, Field, FSM, 50Hz SimLoop)     │
│  ├ komd (KOM 串流服務, 解壓, 快取, ETag)                │
│  ├ script (資料表載入, Lua VM 沙箱)                     │
│  └ persistence (Postgres/SQLite + 事件日誌)             │
└─────────────────────────────────────────────────────────┘
```

舊系統的「五進程 + DB 分庫」在重寫後對應為「gateway + realm 群 + 單一關聯式資料庫」，
但 **訊息語意、路由層級、EventID 數值、封包結構全部保留**，以確保相容層可與舊客戶端互通，且舊資料（DB 匯出）可直接遷移。

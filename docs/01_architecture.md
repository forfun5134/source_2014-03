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
struct KPerformerInfo {
    DWORD              performerID;   // 目標 Actor 的 Performer ID
    std::set<UidType>  memberUID;     // 群組成員（房間/隊伍廣播）
};

class KEvent {
    KPerformerInfo  m_kPerformerInfo;
    UidType         m_anTrace[2];     // 來源追蹤：[0] 首送者、[1] 末送者
    u_short         m_usEventID;      // EventID_*.h 中的列舉
    KSerBuffer      m_kbuff;          // 序列化後的封包內容
};
```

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

`KDYNAMIC_UNIT_USER_SYNC`（`X2Lib/X2FrameUDPPack.h`）是本專案最有價值的設計之一：

```cpp
USHORT m_usDataFieldFlag;   // 位元遮罩，指出「哪些欄位有變」
```

| bit | 欄位 | 型別 |
|---|---|---|
| 0 | `nowState` | 1 byte |
| 1 | `nowAction` | 1 byte |
| 2 | `stateChangeNum` | 1 byte |
| 3 | `PosX` | float |
| 4 | `PosY` | float |
| 5 | `PosZ` | float |
| 6 | `lastTouchLineIndex` | byte |
| 7 | `HP` | int |
| 8 | `MP` | int |
| 9 | `EncodedData` | byte |
| 10 | `CannonBall/Etc` | 7 bits |
| 11 | `RandomTableIndex` | byte |
| 12 | `HitCount` | byte |
| 13 | `HittedCount` | byte |
| 14 | `NumOfDeBuff` | byte |
| 15 | `RelativePos` | DWORD |

`Serialize(pbyBuffer, pPrevSync)` 對照「上一個已送出的快照」算出 flag，只寫變動欄位；
`Deserialize` 把收到的欄位 **OR 進**現有狀態（不是覆蓋整個結構）。
`m_cEncodedData` 位元打包：`IsRight(0x80)`、`FrameStop(0x40)`、`DirectChange(0x20)`、`HyperModeCount(0x03)`。
砲彈數量在一般版本佔 7 bits（左移存放）；`SERV_9TH_NEW_CHARACTER` 版本改用完整 `SHORT`。

`_Serialize` / `_Deserialize` 為帶邊界檢查的 POD `memcpy`（`X2UDPPacket.cpp:4`）。

**新架構對映**：保留差分模型，欄位表改成 `SyncField[]` 的描述式定義：

```ts
type SyncFieldSpec = { bit: number; name: string; kind: 'u8'|'f32'|'i32'; };
```

並加入 **baseline 版本號**：伺服器對每個 Actor 維護一份 baseline 快照，
客戶端以 `ackBaselineSeq` 回報已確認的基準，超出 delta 鏈長度時強制送完整快照（full resync）。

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

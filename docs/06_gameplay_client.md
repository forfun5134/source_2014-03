# 06 — 客戶端遊戲邏輯與呈現

本卷說明 `X2Lib/`（客戶端邏輯）與 `KTDXLIB/`（DX9 引擎 + GUI）的結構，
以及每一層在 WebGPU 版對應到什麼。

---

## 0. 全域圖

```
X2/                 exe 入口（WinMain、D3D 初始化、視窗）
 └─ X2Lib/          遊戲邏輯（305 .h / 288 .cpp，123,005 行 header）
     ├─ CX2Main     狀態機總管（X2_STATE），持有 m_pNowState
     ├─ CX2State*   32 個「畫面狀態」
     ├─ CX2Game     戰鬥場景（副本/PvP/戰場）
     │   ├─ CX2GameUnit  單位基底（201 virtual）
     │   │   ├─ CX2GUUser   玩家角色（4,216 行）
     │   │   └─ CX2GUNPC    怪物/NPC（4,482 行）
     │   ├─ CX2World      場景、地形、光照、粒子
     │   └─ CX2DamageManager 傷害計算
     └─ CX2UIManager  34 個 UI_MENU_* 面板
 └─ KTDXLIB/        DX9 引擎層（裝置、GUI、動畫、音效、網路）
```

**行數分佈（實測前 10 大 header）**：

| 檔案 | 行數 | 角色 |
|---|---|---|
| `X2GameUnit.h` | 4,600 | 單位基底 |
| `X2GUNPC.h` | 4,482 | 怪物 |
| `X2GUUser.h` | 4,216 | 玩家 |
| `X2UnitManager.h` | 2,912 | 單位樣板索引（1,899 個 `NUI_*`） |
| `X2Main.h` | 2,807 | 總管 |
| `X2Unit.h` | 2,725 | 單位資料（`UnitData`） |
| `X2SkillTree.h` | 2,659 | 技能樹 |
| `X2GuEve.h` | 2,629 | 伊芙專屬 |
| `X2ServerPacketDef.h` | 2,134 | 封包結構 |
| `X2Define.h` | 2,045 | 全域常數 |

⇒ **`X2GameUnit.h` 是整個重寫的核心難點**：4,600 行、201 個 `virtual`、涵蓋移動/攻擊/狀態/碰撞/渲染。

> 🔧 **輪次 32 覆核**（`tools/audit_client_scale.py`，64 項中 47 項相符）：
> 上表 10 個行數、201 個 `virtual` 全部正確。`NUI_*` 由 **1,869 更正為 1,899**
> （舊值是「未用 CP949 解碼」造成的漏算，見下方陷阱說明）。
> `enum NPC_UNIT_ID` 本體內也是 1,899 個，差額為 0。

---

## 1. 頂層狀態機（`CX2Main`）

### 1.1 `X2_STATE`（列舉 27 項，`X2Main.cpp` 實際 `new` 出 21 個場景）

```cpp
enum X2_STATE {
    XS_INVALID = 0,
    XS_START_UP, XS_LOGIN, XS_JOIN, XS_LOADING,
#ifdef ELSWORD_NEW_BEGINNING
    XS_BEGINNING,        // ← 服務版不啟用
#else
    XS_SERVER_SELECT,    // ← 服務版走這個（兩者列舉值都是 5）
#endif
    XS_CREATE_UNIT,
    XS_PVP_LOBBY, XS_PVP_ROOM, XS_PVP_GAME, XS_PVP_RESULT,
    XS_DUNGEON_ROOM, XS_DUNGEON_GAME, XS_DUNGEON_RESULT,
    XS_VILLAGE_MAP,
    XS_SQUARE_GAME,
    XS_TRAINING_SCHOOL, XS_TRAINING_GAME, XS_TRAINING_RESULT,
    XS_CLASS_CHANGE,
    XS_ARCADE_RESULT, XS_ARCADE_GAME, XS_ARCADE_LOBBY, XS_ARCADE_ROOM,
    XS_BATTLE_FIELD,
    XS_WEDDING_GAME,
    XS_END,
};
```

`X2Lib/X2State*.h` 共 **32 個檔案**，但只有 21 個被 `X2Main::OnFrameMove` 的
`switch (m_NextStateID)` 以 `new CX2State*()` 建立（`X2Main.cpp:5164-5429`）。
`Menu`、`Option`、`UnitSelect`、`CommonBG`、`AutoChanger` 等是輔助類別，不是場景。

**已死（程式碼被註解）**：
- `XS_CLASS_CHANGE` → `CX2StateClassChange` 整個 `.cpp` 被註解掉（`X2StateClassChange.cpp:7-141`）。
- `XS_ARCADE_RESULT/GAME/LOBBY/ROOM` → 同樣被註解（`X2StateArcade*.cpp`）。
- `XS_BEGINNING` 與 `XS_SERVER_SELECT` 由 `ELSWORD_NEW_BEGINNING` **二選一**
  （`X2Main.h:762-766`，列舉本身也被 `#ifdef` 切開 ⇒ **兩者的列舉值都是 5**）。
  **TWHK 服務版 = `XS_SERVER_SELECT`（`CX2StateServerSelect`）**：
  - `KTDXLIB/InHouse3.h:486` 是 `//#define ELSWORD_NEW_BEGINNING`（已註解）。
  - 更關鍵：`InHouse*.h` 只在 `_IN_HOUSE_` 時才被 `KTDX.h:492-501` 引入，
    而 `TW_SERVICE` / `HK_SERVICE` 組態**沒有定義 `_IN_HOUSE_`**
    （`X2/X2_2010.vcxproj` 的 `PreprocessorDefinitions`；
    只有 `Debug_TW`、`Debug_HK`、`TW_INTERNAL` 等內部組態有）。
  ⇒ 出貨版本**根本看不到 `ELSWORD_NEW_BEGINNING` 這個名字**，必然走 `#else` 分支。

⇒ **`X2_STATE` 列舉原始碼寫了 28 個識別字（`XS_BEGINNING` 與 `XS_SERVER_SELECT`
共用同一個值 5，所以值是 27 個）；`X2Main.cpp:5162` 的 `switch` 有 21 個 `case`；
服務版實際可達 20 個場景（`XS_BEGINNING` 的那一個 `case` 被編譯掉）。**

> 🔧 **輪次 32 覆核**（`tools/audit_client_scale.py`）：該 `switch` 區塊 279 行，
> 21 個 `case XS_*`、21 個 `new CX2State*`，三者一致。
> ⚠️ 其中 **2 個 `new` 沒寫括號**（`new CX2StateBeginning;`、`new CX2StateServerSelect;`），
> 用 `new \w+\(` 這種正則會少算成 19 ⇒ 計數器必須容忍 `;`。

> ⚠️ 這也說明 `ADDED_RELATIONSHIP_SYSTEM`（結婚場景 `XS_WEDDING_GAME`）**是啟用的**：
> 它在 `KTDXLIB/Always.h:1759` 無條件定義（所有組態都會看到），
> 所以 `case XS_WEDDING_GAME` 會存在，`XS_WEDDING_GAME` 是第 20 個可達狀態。

### 1.2 `CX2State` 基底（`KTDXStage` 子類）

```cpp
class CX2State : public CKTDXStage {
    virtual HRESULT OnFrameMove( double fTime, float fElapsedTime );
    virtual HRESULT OnFrameRender();
    virtual bool    MsgProc( HWND, UINT, WPARAM, LPARAM );
    virtual void    SetLuaFrameMoveFunc_LUA( const char* pFuncName );
    virtual bool    UIEventProc( HWND, UINT, WPARAM, LPARAM );
    virtual bool    UICustomEventProc( ... );
    virtual bool    UICustomFuncProc( ... );
    virtual bool    UIServerEventProc( ... );
    virtual bool    UIServerTimeOutProc( ... );
    virtual bool    UIP2PEventProc( ... );
    // + 數十個 Handler_EGS_*_REQ / _ACK / _NOT
};
```

**狀態切換機制**（`X2Main.cpp:5164-5444`，`switch( stateID )` 在 5163 行、`case` 至 5440）：
`CX2Main::OnFrameMove` 內以 `switch( m_NextStateID )` **`new` 出新的 `CX2State*`**，
先 `SAFE_DELETE(m_pNowState)`（`m_pNowState = NULL`）再建立新的。
⇒ 每次切換都**完整重建**畫面物件（不是物件池）。這是舊架構的效能來源之一。

| `X2_STATE` | 類別 |
|---|---|
| `XS_START_UP` | `CX2StateStartUp` |
| `XS_LOGIN` / `XS_JOIN` / `XS_LOADING` | `CX2StateLogin` / `Join` / `Loading` |
| `XS_SERVER_SELECT`（服務版） | `CX2StateServerSelect` |
| ~~`XS_BEGINNING`~~（內部版） | `CX2StateBeginning` |
| `XS_CREATE_UNIT` | `CX2StateCreateUnit` |
| `XS_PVP_LOBBY` / `_ROOM` / `_GAME` / `_RESULT` | `CX2StatePvPLobby` / `PVPRoom` / `PVPGame` / `PVPResult` |
| `XS_DUNGEON_ROOM` / `_GAME` / `_RESULT` | `CX2StateDungeonRoom` / `DungeonGame` / `DungeonResult` |
| **`XS_VILLAGE_MAP`** | **`CX2StateField`** ← 注意名稱不一致 |
| `XS_SQUARE_GAME` | `CX2StateSquareGame` |
| `XS_TRAINING_SCHOOL` / `_GAME` / `_RESULT` | `CX2StateTrainingSchool` / `Game` / `Result` |
| `XS_BATTLE_FIELD` | `CX2StateBattleField` |
| `XS_WEDDING_GAME` | `CX2StateWeddingGame` |

### 1.3 WebGPU 對應

| 舊 | 新 |
|---|---|
| `CKTDXStage` 繼承 + `new`/`delete` | `interface Scene { enter(); update(dt); render(pass); exit(); }` + `SceneManager`（保留 `new` 的語意：每次切換重建，避免殘留狀態） |
| `MsgProc(HWND,...)` Win32 訊息 | DOM 事件（`pointerdown`、`keydown`）+ `InputState` |
| `UIServerEventProc` 等 5 個 `*Proc` | 統一 `EventBus.emit(channel, payload)` |
| `SetLuaFrameMoveFunc_LUA("func")` | 每個 Scene 內嵌一個 TS class，編譯期綁定 |

---

## 2. 單位系統（`CX2GameUnit`）

### 2.1 階層

```
CX2GameUnit  : CKTDGObject, CKTDXDeviceHolder, KObservable<CX2GameUnit>
 ├─ CX2GUUser  : 玩家（每個角色職業一個子類）
 │    ├─ CX2GUElsword_SwordMan (1,652 行)
 │    ├─ CX2GUAisha / CX2GUArme_VioletMage (1,572)
 │    ├─ CX2GULire_ElvenRanger (1,944)
 │    ├─ CX2GURaven (1,846)
 │    ├─ CX2GuEve (2,629)
 │    ├─ CX2GUChung (1,943)
 │    ├─ CX2GUAra (1,428)
 │    └─ CX2GUAdd (1,379)
 └─ CX2GUNPC   : 怪物 / NPC（含 AI）
```

**職業 ID（`UNIT_CLASS`，實測）**：

| 範圍 | 意義 |
|---|---|
| 0 | `UC_NONE` |
| 1–9 | 初始職業（Elsword、Arme、Lire、Raven、Eve、Chung、Ara、Elesis、Add） |
| 10–32 | 一轉（含 `UC_ELSWORD_KNIGHT`10、`UC_ARA_LITTLE_DEVIL`31、`UC_ADD_PSYCHIC_TRACER`32） |
| 100–122 | 二轉（`UC_ELSWORD_LORD_KNIGHT`100 … `UC_ADD_LUNATIC_PSYKER`122） |
| `UC_VALIDE_END` / `UC_END` | 上限 |

⚠️ **ID 不連續**（10–32、100–122），且大量被 `#ifdef` 包住 ⇒ 必須以「固定列舉值」重現，不能用索引。

**`UNIT_TYPE`**：`UT_NONE`0, `UT_ELSWORD`, `UT_ARME`, `UT_LIRE`, `UT_RAVEN`, `UT_EVE`, `UT_CHUNG`, `UT_ARA`, `UT_ELESIS`, `UT_ADD`, `UT_END`(10)。

### 2.2 `InputData`（76 個 bool）

玩家的輸入是 **76 個獨立 bool**，每個按鍵三態：

| 後綴 | 意義 |
|---|---|
| `pure<Key>` | 按住（持續） |
| `one<Key>` | 這一幀按下（邊緣觸發） |
| `pureDouble<Key>` | 連按兩次後仍在按 |
| `oneDouble<Key>` | 連按兩次的那一幀 |

按鍵集合（19 個 × 4 = 76）：`Left, Right, Up, Down, Z, X, C, A, S, D, F, Q, W, E, R, LShift, LAlt, Space, LCtr`。

**連段判定巨集**（`X2GUUser.h:31-190`）大量使用這 4 態組合，例如：

```cpp
#define IS_INPUT_DIR_CHANGED() \
    ( ( m_InputData.pureRight && !m_FrameDataFuture.syncData.bIsRight ) || ... )
```

⇒ 新架構保留 4 態語意：

```ts
interface KeyState { held: boolean; pressed: boolean; heldDouble: boolean; pressedDouble: boolean }
type InputData = Record<KeyName, KeyState>;   // 19 keys
```

### 2.3 單位狀態機（`GAME_UNIT_STATE_ID` + `USER_STATE_ID`）

```cpp
enum GAME_UNIT_STATE_ID {
    GUSI_NONE=0, GUSI_LOADING, GUSI_READY, GUSI_PLAY, GUSI_DIE, GUSI_END,
};
```

玩家另有 **84 個 `USI_*`**（`USI_BASE = GUSI_END+1`）：

| 群組 | 狀態 |
|---|---|
| 死亡 | `USI_DIE_FRONT`, `USI_DIE_BACK` |
| 開場 | `USI_START`, `USI_START_INTRUDE`, `USI_WIN`, `USI_LOSE` |
| 移動 | `USI_WAIT`, `USI_WALK`, `USI_JUMP_READY`, `USI_JUMP_UP`, `USI_JUMP_DOWN`, `USI_JUMP_LANDING`, `USI_DASH`, `USI_DASH_END`, `USI_DASH_JUMP`, `USI_DASH_JUMP_LANDING`, `USI_HYPER_MODE` |
| 受擊（地面） | `USI_DAMAGE_GROGGY`, `USI_DAMAGE_SMALL_FRONT/BACK`, `USI_DAMAGE_BIG_FRONT/BACK`, `USI_DAMAGE_DOWN_FRONT/BACK`, `USI_DAMAGE_STANDUP_FRONT/BACK` |
| 受擊（空中） | `USI_DAMAGE_AIR_SMALL`, `USI_DAMAGE_AIR_DOWN`, `USI_DAMAGE_AIR_DOWN_INVINCIBLE`, `USI_DAMAGE_AIR_DOWN_LANDING`, `USI_DAMAGE_AIR_FALL`, `USI_DAMAGE_AIR_UP`, `USI_DAMAGE_AIR_FLY_FRONT/BACK` … |

### 2.4 狀態執行模型（關鍵設計）

每個狀態是一個**資料結構 + 9 個回呼**：

```cpp
struct UserUnitStateData {
    UCHAR  stateID;              // USI_*
    char   m_SPLevel;
    float  m_fPowerRate;         // 技能倍率
    CX2SkillTree::SKILL_ID m_eSkillID;
    bool   m_bHyperState;        // 是否為狂怒狀態

    GUStateCBFunc StateInit;
    GUStateCBFunc StateStartFuture;
    GUStateCBFunc StateStart;
    GUStateCBFunc OnFrameMoveFuture;
    GUStateCBFunc OnFrameMove;
    GUStateCBFunc OnCameraMove;
    GUStateCBFunc OnEventProcess;
    GUStateCBFunc StateEndFuture;
    GUStateCBFunc StateEnd;

    CX2ComboAndSkillChainInfoPtr m_ptrComboAndSkillChainInfo;
};
typedef std::map<UCHAR, UserUnitStateData> UserUnitStateDataMap;
```

**`m_StateList` 是 `map<UCHAR, UserUnitStateData>`**，以 `stateID` 索引。

### 2.5 雙緩衝時間軸（Future / Now）

單位同時維護 **兩個 `FrameData`**（`m_FrameDataNow` / `m_FrameDataFuture`），
這是**網路同步的核心**：

```cpp
void CX2GUUser::DoStateEndStartFuture() {
    if (m_FrameDataFuture.syncData.stateChangeNum != m_FrameDataFuture.unitCondition.stateChangeNum) {
        m_FrameDataFuture.syncData.stateChangeNum = m_FrameDataFuture.unitCondition.stateChangeNum;
        // 1) 舊狀態 StateEndFuture()
        // 2) 切到新狀態 m_StateList[nowState]
        // 3) 新狀態 StateStartFuture()
    }
}
void CX2GUUser::DoStateEndStart() { /* 同上的 Now 版 */ }
void CX2GUUser::DoFrameMoveFuture() {
    if (m_FutureStateData.OnFrameMoveFuture) ... else CommonFrameMoveFuture();
    if (m_FutureStateData.OnEventProcess) m_FutureStateData.OnEventProcess();
}
void CX2GUUser::DoFrameMove() {
    if (m_NowStateData.OnFrameMove) ... else CommonFrameMove();
}
```

**語意**：

| 時間軸 | 用途 |
|---|---|
| **Future** | 伺服器已確認、客戶端「預測」的下一狀態（領先） |
| **Now** | 實際渲染/顯示的狀態（落後 Future，用於插值與平滑） |

`syncData.stateChangeNum` 與 `unitCondition.stateChangeNum` **不相等就代表該換狀態了**。
`BeginTableByReference(stateID)` 會在呼叫回呼前把該狀態的 Lua table 推上堆疊
（`LuaCommon/KLuaManager.cpp:498`，內部 `lua_getref(m_iLuaTableRef); lua_rawgeti(-1, iInRef_+1)`）。

⇒ **新架構**：`StateMachine` 持有 `now` 與 `future` 兩個 `UnitFrameData`，
每次 tick 先跑 `future`（輸入 → 意圖 → 狀態轉移），再讓 `now` 追趕（平滑 / 播放動畫）。

### 2.6 物理參數（`PhysicParam`）

```cpp
struct PhysicParam {
    D3DXVECTOR2 nowSpeed;      // 當前速度 X,Y
    D3DXVECTOR2 passiveSpeed;  // 被動附加速度
    float fDownAccel;          // 落下加速度
    float fReloadAccel;        // 速度恢復率
    float fGAccel;             // 重力加速度
    float fMaxGSpeed;          // 最大落下速度 (Y)
    float fWalkSpeed;          // 走路
    float fRunSpeed;           // 跑步
    float fJumpSpeed;          // 一般跳躍初速
    float fDashJumpSpeed;      // 衝刺跳躍初速
};
```

**重力/速度的雙重縮放（`CX2GameUnit.cpp:3216-3237`）**：

```cpp
if (g_pX2Game->GetWorld()->GetGravityAndSpeedRate() != 1.f) {
    const float fScale = world->GetGravityAndSpeedRate();
    float MAGIC_GRAVITY_SCALE = 0.5f;
    if (fScale > 1.f) MAGIC_GRAVITY_SCALE = 1.5f;    // 非線性！

    fReloadAccel    *= fScale;
    fGAccel         *= fScale * MAGIC_GRAVITY_SCALE;
    fMaxGSpeed      *= fScale * MAGIC_GRAVITY_SCALE;
    fWalkSpeed      *= fScale;
    fRunSpeed       *= fScale;
    fJumpSpeed      *= fScale;
    fDashJumpSpeed  *= fScale;
}
```

⇒ **這個 `0.5 / 1.5` 的魔術數字必須保留**，否則重力異常的副本（某些 Boss 場地）手感會錯。

---

## 3. 傷害系統（`CX2DamageManager`）

### 3.1 架構定位

**傷害計算在客戶端**，伺服器只做「信任 + 驗證」。

```
客戶端：
  Lua 技能資料 (DAMAGE_DATA)  ──►  SetDamageDataFromLUA(表名, fPowerRate)
                                      ▼
                               DamageData（103 個欄位）
                                      ▼
                          CalcHitDodgePercent / 各職業加成
                                      ▼
                              defender->DamageReact(damageData)
                                      ▼
                          實際扣血 + 特效 + 擊退（客戶端）

伺服器：
  收到 EGS_*_DAMAGE_REQ ──► 驗證（等級、MP、冷卻、距離）──► 寫入 DB
```

### 3.2 列舉（實測）

| 列舉 | 數量 | 說明 |
|---|---|---|
| `DAMAGE_TRIGGER_TYPE` | 7 | `DTT_NONE`0, `DTT_RAVEN_RAGE_ATTACK`, `DTT_EVE_THOUSAND_STAR`, `DTT_MARK_OF_COMMANDER`, `DTT_SHARP_KICK_RELATE_ACTIVE_SKILL_INCREASE_MP_RATE`, `DTT_EVE_MANEUVER_ATTACK`, `DTT_END` |
| `DAMAGE_TYPE` | 7 | `DT_PHYSIC`, `DT_MAGIC`, `DT_MIX`, `DT_WEAPON_PHYSIC`, `DT_WEAPON_MAGIC`, `DT_WEAPON_MIX`, `DT_BUFF` |
| `ATTACK_TYPE` | 2 | `AT_NORMAL`, `AT_SPECIAL` |
| `HIT_TYPE` | **55** | `HT_NO_SOUND`(-1), `HT_DEFAULT`0, `HT_SWORD_SLASH`, `HT_SWORD_HIT`, `HT_ROD_*`, `HT_PUNCH_*`, `HT_KICK_*`, `HT_ARROW_*`, `HT_FIRE`, `HT_BOMB`, `HT_WOOD`, … |
| `REACT_TYPE` | **23** | `RT_ABSORB_MAGIC`, `RT_AVOIDANCE`, `RT_BIG_DAMAGE`, `RT_BOUNDING`, `RT_CREATE_DAMAGE_EFFECT`, `RT_CREATE_EFFECT_SET`, `RT_DOWN`, `RT_DRAG_UP`, `RT_DUMMY_DAMAGE`, `RT_FLIP_DIFF_DIR`, `RT_FLIP_SAME_DIR`, `RT_FLY`, `RT_GRAPPLE`, `RT_GROGGY`, `RT_GUARD`, `RT_NEW_GRAPPLE`, `RT_NO_DAMAGE`, `RT_REFLECT`, `RT_REVENGE`, `RT_SENSOR`, `RT_SMALL_DAMAGE`, `RT_THROW`, `RT_UP` |
| `EXTRA_DAMAGE_TYPE` | **112** | `EDT_NONE`0, `EDT_POISON`, `EDT_SLOW`, `EDT_FIRE`, `EDT_CURSE`, `EDT_SILENCE`, `EDT_LIGHTNING`, `EDT_COLD`, `EDT_FROZEN`, `EDT_STUN`, `EDT_MANA_DAMAGE`, `EDT_LEG_WOUND`, `EDT_WEAPON_BREAK`, `EDT_ARMOR_BREAK`, `EDT_TIME_BOMB`, `EDT_AGING`, … |
| `REACTER_TYPE` | — | 攻擊者分類（決定加成表） |

`HIT_TYPE` 的 55 個值同時決定「打擊音效 + 打擊粒子 + 畫面震動」（`HIT_TYPE` → 資源名的對照在 Lua）。

⚠️ **輪次 24 修正**：本表先前寫 `REACT_TYPE` **24**、`EXTRA_DAMAGE_TYPE` **115**，實測為
**23** 與 **112**。`HIT_TYPE` 的 55 是對的（`X2DamageManager.h:79` 的 enum 有 56 個識別字，
扣掉哨兵 `HIT_TYPE_COUNT`）。

**三個 enum 的 `#ifdef` 實測**（`tools/audit_damage_enums.py`）：

| enum | 全部值 | TWHK 生效 | 被 `#ifdef` 關掉 |
|---|---|---|---|
| `HIT_TYPE` | 55（+哨兵） | **49** | **6** |
| `REACT_TYPE` | 23 | 23 | 0 |
| `EXTRA_DAMAGE_TYPE` | 112 | 112 | 0 |

被關掉的 6 個 `HIT_TYPE`：`HT_GROUND_HIT`（`#ifdef GROUND_HIT`）、`HT_AREA_HIT`（`#ifdef AREA_HIT`）、
`HT_POLE_BRANDISH_WEAK` / `HT_POLE_BRANDISH_STRONG` / `HT_SHORTSWORD_SLASH` / `HT_SHORTSWORD_PIERCE`
（`#ifdef ARA_CHARACTER_BASE`）。

⇒ **重寫時「打擊音效表」只需要 49 個條目**，不是 55 個 —— 但列舉的**數值**仍要保留 55 個位置，
否則 `HIT_TYPE_COUNT` 會變小、`m_DamageSoundName[HIT_TYPE_COUNT][HITTED_TYPE_COUNT]` 的陣列會縮小。

### 3.3 `DamageData` 結構（**103 個資料成員** + 7 個函式／巢狀型別，實測核心）

```cpp
struct DamageData {
    DAMAGE_TYPE  damageType;
    REACTER_TYPE attackerType, defenderType;
    ATTACK_TYPE  attackType;
    HIT_TYPE     hitType;
    REACT_TYPE   reActType, reActResult;

    Damage damage;                 // { float fPhysic, fMagic; }

    bool  m_bMeleeAttack;          // 近戰?
    bool  m_bDrain, m_bDrainMana;  // 吸血 / 吸魔
    bool  m_bAttackAllTeam;
    float m_fDungeonRate;          // 副本難度係數

    std::vector<CX2BuffFactorPtr> m_vecBuffFactorPtr;
    ExtraDamageData m_ExtraDamage;          // 技能附加
    ExtraDamageData m_BufExtraDamage;       // Buff 附加
    ExtraDamageData m_SocketExtraDamage;    // 鑲嵌附加（不疊加）
    std::vector<ExtraDamageData> m_MultipleExtraDamage;  // 可疊加

    AttackerGet attackerGet;       // 攻擊者獲得 HP/MP
    D3DXVECTOR2 backSpeed;         // 擊退速度
    float fForceDownValue, fGroggyTime;
    float fHitAddMP, fHitAddHPPer;
    float fStopTimeAtt, fStopTimeDef;

    CKTDGCamera::SHAKE_TYPE m_eCameraShakeType;
    float fCameraCrashGap, fCameraCrashTime;
    int   clearScreen;  D3DXCOLOR clearScreenColor;

    bool  bForceFly, bCanRevenge, bCanReflexMagic, bReAttack, m_bGuard, m_bPenetrate;
    float fHitGap;
    std::vector<HitUnit> hitUnitList;
    D3DXVECTOR3 impactPoint;
    std::wstring m_wstrCreateDamageEffectName, m_wstrCreateEffectSetName;
    std::vector<std::wstring> m_vecHitParticleName;

    float m_fCriticalRate, m_fRateModifier;
    float m_fHitDamageEffectInvokeRate, m_fHitDamageEffectDamageRate;
    bool  m_bIgnoreDefence, m_bNoMiss, m_bNoBuff;
};
```

⇒ **`DamageData` 是「一次攻擊的完整意圖」**，包含傷害、控制、特效、鏡頭震動。
新架構應保持為一個 immutable 的 `DamageEvent`，由 `DamageSystem` 消費。

> 🔴 **輪次 32 更正：本節標題原寫「~50 欄位」，實測是 103 個資料成員 —— 低估一倍。**
> 量測口徑（`tools/audit_client_scale.py`）：`struct DamageData` 本體（`X2DamageManager.h:872-1331`）、
> 深度 0、去掉成員函式與 `#ifdef`/`#else` 兩分支後去重 ⇒ **103**。
>
> 🚨 **輪次 54 更正：範圍原本寫「872-1522」，是錯的。正確是 872-1331。**
>
> 用「先剝註解 + 大括號配對」實測（就是本節自己說的正確方法）：
> `struct DamageData` 在 **:872** 開始、**:1331** 結束（`:1331` 是 `};`）。
> **`:1334` 起是另一個 struct `WayOfSwordConstTable`**（被 `#ifdef ELSWORD_WAY_OF_SWORD` 包住），
> 而 `:1516` 的 `m_DamageSoundName` 與 `:1522` 的 `};` **屬於 `WayOfSwordConstTable`，不是 `DamageData`。**
>
> ⇒ **`DamageData` 的 103 個成員裡「沒有」`m_DamageSoundName`。**
> 下面「漏掉的 53 個成員」清單最後一項寫了 `m_DamageSoundName[HIT_TYPE_COUNT][HITTED_TYPE_COUNT]`
> —— **那一項是錯的，它不屬於這個 struct。**
>
> ⚠️ **但「列舉位置不能刪」的結論仍然成立**（`HIT_TYPE_COUNT` 仍被
> `WayOfSwordConstTable` 或其他地方使用），**只是理由要改**。
>
> 上面那段節錄只是「核心」，**不是全部**。文件漏掉的 53 個成員中包含幾個關鍵角色：
> `m_eDamageTrigger`（`DAMAGE_TRIGGER_TYPE`）、`m_eUsedSkillID`、`m_eFirstAttack`、
> `m_RelateSkillData`、`m_DPRateType`（`DYNAMO_PARTICLE_RATE_TYPE`）、
> `m_NaturalForceType`、`m_WayofSwordType`、`m_fPvpRate`、`m_bApplyBackAttack`、
> `m_iLaserGroupID`、`m_bIsLaughterDamage`、`m_fApplyCriticalDamage`、
> `m_fAnimationSpeedUp`/`m_fAnimationSpeedUpRate`、`m_bIgnoreStateDefence`、
> `m_bIgnoreDefence`、`m_bNoMiss`、`m_bNoBuff`、`m_bNoDamage`、`m_ResistType`、
> `m_bAttackOurTeam`、`m_bApplyMotionOffset`、`m_bLvDamage`、`m_bOnlyAttackBasic`、
> `m_bRelaxNPCReactionStateCheck`、`m_bCreateEffectSetTraceUnit`、
> `m_bTraceUnitDieDeleteEffectSet`、`m_bFlipDirOnHit`、`m_bWBackSpeed`、
> `m_bGuard`、`m_bPenetrate`、`m_iDamageUnitNum`、`m_eDamageAreaType`、
> `m_vecHitParticleName` 等。
> ~~`m_DamageSoundName[HIT_TYPE_COUNT][HITTED_TYPE_COUNT]`~~ ← **輪次 54 移除：它屬於 `WayOfSwordConstTable`（`:1516`），不在 `DamageData` 內。**
>
> ⚠️ **重寫時最容易漏的兩件事**：
> 1. `WayOfSwordConstTable::m_DamageSoundName` 是**二維陣列成員**（`:1516`），不是指標；
>    它的維度綁死 `HIT_TYPE_COUNT`，所以 §3.2 才會說「列舉位置不能刪」。
>    ⚠️ **輪次 54 更正**：本項原本被歸到 `DamageData`，實際它在
>    `#ifdef ELSWORD_WAY_OF_SWORD` 內的 `WayOfSwordConstTable` 裡。
>    ⇒ **`HIT_TYPE_COUNT` 的約束來源是 `WayOfSwordConstTable`，不是 `DamageData`。**
> 2. 有 **2 組成員是 `#ifdef` 二選一**（`hAttackerEffect`/`pAttackerEffect`、
>    `pDefenderEffect` 只在 `!X2OPTIMIZE_PARTICLE_AND_ETC_HANDLE`），
>    改寫時要先決定走哪個分支，不能兩個都保留。
>
> 🪤 **量測陷阱（我這次踩到）**：`DamageData` 的成員一堆行尾註解裡有 `{` `}`，
> 直接對原文做大括號配對會**跨過 struct 結尾**，把後面的 `WayOfSwordConstTable`
> 也算進來（一度得到 131）。必須先剝註解再配對 ⇒ 103。

### 3.4 命中/閃避公式（`CalcHitDodgePercent`，`X2DamageManager.cpp:2688-2864`）

**完整邏輯（依原始碼順序，任一早期 return 都會短路後面的分支）**：

```cpp
float CX2DamageManager::CalcHitDodgePercent( CX2GameUnit* pAttacker, CX2GameUnit* pDefender )
{
    if( NULL == pAttacker ) return 1.f;            // ①
    if( NULL == pDefender ) return 1.f;

#ifdef NOMISS_REVENGE                              // ② 反擊/反射視窗 → 必中
    if( pDefender->GetGameUnitType() == GUT_USER ) {
        const FrameData& fd = pUser->GetNowFrameData();
        if( fd.stateParam.fRevengeStartTime     < animTime && animTime < fd.stateParam.fRevengeEndTime
            && fd.unitCondition.bAttackerFront )      return 1.f;
        if( fd.stateParam.fReflexMagicStartTime < animTime && animTime < fd.stateParam.fReflexMagicEndTime
            && fd.unitCondition.bAttackerFront )      return 1.f;
    }
#endif

#ifdef SERV_ARA_CHANGE_CLASS_SECOND                // ③ 亞拉反射魔法 buff → 必中
    if( false == pDefender->GetVecReflectMagicByBuffPtr().empty() ) return 1.f;
#endif

    // ④ 攻擊者是 NPC 時，防禦者可能有「對該 NPC」的額外閃避（SMA）
    float fExtraEvadeRate = 0.f;
    if( pAttacker->GetGameUnitType() == GUT_NPC )
        fExtraEvadeRate = pDefender->GetEvadeUpPerBySMA( pGUNPC->GetNPCTemplet().m_nNPCUnitID );

    // ⑤ 基礎式
    float fAttackerHitRate = 1.f;
    fAttackerHitRate *= pAttacker->GetAccuracyPercent();
#ifdef NEW_SKILL_2010_11
    fAttackerHitRate *= pAttacker->GetAttackRateByAbnormalityBlind();   // EDT_BLIND
#endif

    // ⑥ ★ 兩邊都是「以 1.0 為基準的倍率」，不是 0~100 的百分比
    float fDefenderEvadeRate = pDefender->GetAvoidancePercent() + fExtraEvadeRate - 1.0f;
    float fHitRate = fAttackerHitRate - fDefenderEvadeRate;

    // ⑦ 職業被動加成
    //    Chung Deadly Chaser : SI_P_CDC_ACCURATE_MARKMANSHIP → SA_ACCURACY_PERCENT_ABS
    //    Raven Blade Master  : SI_P_RST_EXQUISITE_SWORDMANSHIP
    //    亞拉（NEW_CHARACTER_EL）: pGUUser->GetAddAccuaracyPercent()
    fHitRate += <技能值 或 0>;

    if( pDefender->GetInvincible() == true )
        fHitRate = 1.f;                            // ⑧ 無敵 → 1.0（不是 0！）

    return fHitRate;                               // ⑨ ★ 沒有 clamp
}
```

**判定端**（`X2DamageManager.cpp:1448`、`:1766`、`:2157`、`:2384` 四處，各自又有
`DUNGEON_ITEM` 的兩種分支 ⇒ 實際 8 個呼叫點）：

```cpp
float fHitPercent = CalcHitDodgePercent( pAttacker, pDefender );
#ifdef UPGRADE_RAVEN
    if( pDamageData->m_bNoMiss == true )  fHitPercent = 1.f;   // ★ 覆寫，不是「跳過判定」
#endif
if ( pDefender->GetRandomFloat( CKTDXRandomNumbers::SRO_HIT_DODGE ) > fHitPercent )
    bMiss = true;
```

⇒ **語意是「`fHitRate` 是命中機率」**，用 `>`（不是 `>=`）比較。
`m_bNoMiss` 來自 Lua 的 `NO_MISS`（`X2DamageManager.cpp:368`），
它是把 `fHitPercent` **覆寫成 1.0**（而 1.0 仍可能 miss，見下方第 2 點）。

**miss 的表現方式**（`X2DamageManager.cpp:1507`、`:1826`、`:2219`、`:2422` 四處完全相同的片段）：

```cpp
if ( bCheckMiss == true )
{
    D3DXVECTOR3 numPos = pDefender->GetBonePos( pDefender->GetHeadBoneName().c_str() );
    numPos.y += 70.0f;
    g_pX2Game->GetMajorParticle()->CreateSequence( (CKTDGObject*)pDefender, L"EvasionHit01", numPos );
    /*
    if( NULL != g_pData->GetPicChar() )
        g_pData->GetPicChar()->DrawText( L"Miss!", numPos, ... );   // ★ 已被註解掉
    */
    pDamageData->reActResult = CX2DamageManager::RT_NO_DAMAGE;
    // GUILD_SKILL_PART_2: 攻守雙方都觸發 SI_GP_COMMON_CHANCE_TO_REVERSE
}
```

⇒ **原版沒有「Miss」字樣**，只有 `EvasionHit01` 粒子序列，掛在**頭部骨骼 + 70 單位**的高度。
`reActResult` 被改成 `RT_NO_DAMAGE`，所以後續所有「依 `reActResult` 分支」的邏輯
（擊退、浮空、鏡頭震動）都會走無傷害路徑 —— 這是重寫時不可省略的副作用。

⚠️ **`DUNGEON_ITEM` 的「補血攻擊無視閃避」分支**（`:1454-1472`、`:2394-2410`）：
若這次傷害帶有 `m_fHpPercentUp > 0`、`m_fMpPercentUp > 0`，
或 `SERV_CHUNG_TACTICAL_TROOPER` 下的 `m_fIncreaseMP > 0`，
則**直接把 `bMiss` 設為 `false`、完全不抽隨機數**。
⇒ 這對「亂數狀態」有副作用：這一擊**不會推進防禦者的亂數游標**。
重寫時若為了「統一流程」而在這條分支也抽一次亂數，會讓後續所有命中判定錯位一格。

⚠️ **五個必須保留的細節**：

1. **`GetAvoidancePercent()` 的 1.0 基準**：原始碼註解寫
   「基本的回避率為 0、但 `Avoidance` 值以 1.0 為基準，所以減 1.0」。
   ⇒ 兩個 accessor 回傳的都是**倍率**（1.0 = 100%），不是 0~100 的整數。
   若移植時把 `StatTable` 的整數值直接當百分比，公式會完全錯。
2. **沒有 clamp**：`fHitRate` 可以 < 0（永遠 miss）或 > 1（永遠命中）。
   **不要**加 `Math.min(1, Math.max(0, x))`。
3. **`GetInvincible()` 時是 `1.f`（必中）**，不是 0。
   無敵的實際效果在**傷害計算階段**被削成 0，不是在命中判定階段。
4. **`NOMISS_REVENGE`、`SERV_ARA_CHANGE_CLASS_SECOND`、`NEW_SKILL_2010_11`、
   `UPGRADE_SKILL_SYSTEM_2013`、`NEW_CHARACTER_EL` 皆已啟用**
   （皆在 `KTDXLIB/Always.h` / `InHouse*.h` 無條件或服務版 `#define`）。
   ⇒ 這些分支**不是選配**，重寫時必須全部實作。
5. **隨機源是防禦者的**：`pDefender->GetRandomFloat(SRO_HIT_DODGE)` ——
   索引 `m_usRandomTableIndex` 是**每個單位各自持有**（`X2GUUser.h:844`，`rand()%32000` 初始化後由伺服器同步）。
   ⇒ 同一場戰鬥中，不同防禦者用不同的隨機子流；這是 PvP 可重現性的關鍵。
6. **`SRO_HIT_DODGE` 這個 offset 的值是 `2`，不是 `0`**（`KTDXLIB/KTDXRandomNumbers.h:10-11`）：

   ```cpp
   enum SPECIAL_RANDOM_OFFSET {
       SRO_ATTACK_CRITICAL = 1,
       SRO_HIT_DODGE,            // = 2
       SRO_BONE_SHIELD,          // = 3
       SRO_ATTACK_SPEED_UP,      // = 4
       SRO_ICE_NOVA,             // = 5
   };
   ```

   設計意圖（原始碼註解）：同一擊若同時「爆擊 5%」與「命中 5%」，兩者會永遠同時成立；
   用**固定 offset 錯開**就能得到（近似）獨立的判定。⇒ 命中判定讀 `table[idx + 2]`，
   爆擊讀 `table[idx + 1]`。
7. **亂數表的值域是 `0..31999` 的整數排列，不是連續浮點**（`KTDXRandomNumbers.cpp:3-6`、`:30-49`）：

   ```cpp
   GetRandomFloat(i) = s_RandomTable[i % 32000] / 32000.0f;   // ⇒ [0, 0.99997]
   GetRandomInt(i)   = (int)( s_RandomTable[i % 32000] / 32000.0f * 100.f );  // ⇒ [0, 99]
   ```

   ⚠️ 兩個必須照抄的細節：
   * **`GetRandomFloat` 的最大值是 `31999/32000 = 0.99996875`，永遠到不了 1.0**
     （表是 0..31999 的排列）。⇒ `fHitRate = 1.0` 時仍可能 miss
     （機率 `1/32000 ≈ 0.0031%`），這是**原始行為**，不要「修正」成永遠命中。
   * **`GetRandomInt` 是 `0..99` 的整數，不是 `0..100`**；`MIN_PROBABILITY_RATE = 2/32000`
     是「兩格」的解析度（0.00625%），即最小可表示的機率。

### 3.5 附加傷害（`ExtraDamageData::GetCalcPerDamage`）

**每種 `EDT_*` 有固定的「每秒基礎傷害」**（硬編碼）：

| 類型 | 基礎每秒傷害 |
|---|---|
| `EDT_POISON` | 80.0 |
| `EDT_FIRE` | **145.0** |
| `EDT_COLD` | 60.0 |
| `EDT_LEG_WOUND` | 82.0 |

接著依等級縮放：

```cpp
float fPerDamage = 0.f;
int iLevel = m_iLevel;

if (m_iLevel < 0)                 return m_DamagePerSec;   // ① 固定值（時間型 DoT）
if (m_iLevel == 0) { iLevel = iUnitLevel + m_iAddLevel; }  // ② 0 = 「跟隨施術者等級」
iLevel -= 1;                                               // ③ ★ 先減 1
if (iLevel < 0)                   return m_DamagePerSec;

switch (m_ExtraDamageType) {                               // ④ 只有 4 種有基礎值
    case EDT_POISON:    fPerDamage = 80.f;  break;
    case EDT_FIRE:      fPerDamage = 145.f; break;
    case EDT_COLD:      fPerDamage = 60.f;  break;
    case EDT_LEG_WOUND: fPerDamage = 82.f;  break;
    // ★ 其餘 111 種 EDT_* 都是 fPerDamage = 0（見下）
}

if (g_pX2Game->GetGameType() == CX2Game::GT_PVP) {
    if (pvpChannelClass == PCC_FREE || PCC_PLAY || PCC_TOURNAMENT) {
        /* 自由/正式/錦標賽：不縮放（iLevel 等效為 0） */
    } else {
        // 其他 PvP 頻道：iLevel 乘 0.1
        fPerDamage = fPerDamage + fPerDamage * 0.2f * (iLevel * 0.1f);
    }
} else {
    // 副本：每級 +20%
    fPerDamage = fPerDamage + fPerDamage * 0.2f * iLevel;
}

fPerDamage *= (1.f - (fResist / CX2EnchantItem::EAR_MAX_VALUE));   // ⑤ 抗性
return fPerDamage;
```

⚠️ **五個必須保留的細節**：

1. **`iLevel -= 1` 在縮放之前**：Lv.1 的 DoT ⇒ `iLevel = 0` ⇒ **不加成**。
   換算成公式是 `fPerDamage * (1 + 0.2 * (level - 1))`。
2. **只有 4 種 `EDT_*` 有基礎值**（`EDT_POISON` / `EDT_FIRE` / `EDT_COLD` / `EDT_LEG_WOUND`）。
   其餘 111 種走 `switch` 的「無 case」⇒ `fPerDamage` 維持 **0**，
   最終傷害 = `0 * (1 + 0.2*level) * 抗性 = 0`。
   ⇒ 這些型別的效果**不是**用傷害體現（是 buff/debuff 行為），重寫時不要「補上」猜測值。
3. **PvP 有三個頻道不縮放**（`PCC_FREE` / `PCC_PLAY` / `PCC_TOURNAMENT`），但**仍會乘抗性**。
4. **`m_iLevel == 0` 的語意是「動態跟隨施術者等級」**，不是「等級 1」。
5. **`EAR_MAX_VALUE = 500`**（`X2EnchantItem.h:81`，`CX2EnchantItem` 的列舉常數）。
   ⇒ 抗性公式是 `1 - resist/500`，**線性**（抗性 250 ⇒ 減傷 50%；抗性 500 ⇒ 免疫）。
   抗性值來自 `AttribEnchantTable.lua`，**上限就是 500**（不是 100 或 1000）。

### 3.6 萬用劍系統（`ELS_WAY_OF_SWORD`，Elsword 專屬）

```cpp
enum WAY_OF_SWORD_TYPE {
    WST_NONE, WST_VIGOR_NORMAL, WST_VIGOR_ACTIVE, WST_VIGOR_SPECIAL,
    WST_DESTRUCTION_NORMAL, WST_DESTRUCTION_ACTIVE, WST_DESTRUCTION_SPECIAL,
};
```

兩條能量條（Vigor / Destruction），每次攻擊依 `wayOfSwordType` 累積點數，
狀態值 `iWayOfSwordState`（`-2` … `+2`）決定加成幅度。
係數來自 `m_WayOfSwordConstTable`（6 個 float，由 Lua 載入）。

### 3.7 `CX2DamageEffect`（傷害特效）

```
EFFECT_TYPE   { DEET_NONE, DEET_BASIC }
POSITION_TYPE { DEPT_BONE, DEPT_UNIT_BONE, DEPT_IMPACT_POINT, DEPT_POS, DEPT_DIE_POS }
UNIT_SELECT   { DEUS_ALL, DEUS_FOCUS, DEUS_MY }
LOCK_ON_TYPE  { LOT_NONE, LOT_POS_BLACK_HOLE, LOT_UID_BLACK_HOLE, LOT_POS_VECTOR,
                LOT_UID_VECTOR, LOT_NEARST_UID_VECTOR, LOT_NEARST_UID_VECTOR_IN_RANGE,
                LOT_UID_BONE_POS }
DAMAGE_EFFECT_TYPE { DET_NONE(-1) … DET_SEED_OF_RUIN_GROUND(14) }   // Rena Night Watcher
```

`ParticleData`（每個特效可帶多個粒子）：

```cpp
struct ParticleData {
    POSITION_TYPE posType;
    wstring particleName, boneName;
    bool  bApplyRotate, bForceDie, bForceDieHit;
    int   triggerCount;
    float triggerTime, fEventTime;
    float fOffsetX, fOffsetY, fOffsetZ;
    D3DXVECTOR3 vScale, vMoveAnglePerFrame, vRotateAngleDegree;
    bool  bTrace, bTraceMore, bApplyRotatedOffset, bUseGlobalTime, bTraceDefenderUnit;
    bool  bScaleByMainEffectScaleY;
};
```

⇒ 粒子系統是「**資料描述 + 引擎播放**」，`ParticleData` 只是參數袋。

---

### 3.8 技能系統（`CX2SkillTree` → 狀態機 → Lua 動作表）

> 本節是輪次 11 新增。技能是「三個資料層的交匯點」：
> **Excel 技能表** → **`SKILL_ID` 列舉** → **客戶端 Lua 動作表**。
> 三層之間**沒有自動驗證**，任何一層改動都可能靜默失效。

#### 3.8.1 `SKILL_ID` 有**兩套完全不同的編號**

`X2Lib/X2SkillTree.h:81` 的 `enum SKILL_ID` 被 `#ifdef UPGRADE_SKILL_SYSTEM_2013` 切成兩份：

| | 生效條件 | 客戶端名稱數 | 伺服器名稱數 | ID 範圍 | 起始值 |
|---|---|---|---|---|---|
| **NEW** | `UPGRADE_SKILL_SYSTEM_2013` **已定義** | **521** | **576** | `-1` … `9,600` | `SI_P_COMMON_PHYSIC_ATTACK_BEGINNER = 100` |
| **OLD** | 未定義 | **356** | **417** | `-1` … `9,600` | `SI_P_COMMON_PHYSIC_ATTACK_BEGINNER = 1` |

> ⚠️ **口徑更正（輪次 43，`gcc -E` 實測）**：本表舊值「490 / 557、值域 `-1`…`7,601`、
> 309 名不同、只新 180 / 只舊 247」**全部作廢**。原因見下方「三個獨立陷阱」。

**三個獨立陷阱（這是本節最容易算錯的地方）：**

1. **`#else` 之後還有共用尾段。** `enum` 不在行 1,405 結束 ——
   `#endif //UPGRADE_SKILL_SYSTEM_2013`（行 1,405）之後還有行 1,406–1,541
   （엘리시스 / 애드 兩角色），**兩個分支共用**。舊的「490」是只數
   `#ifdef` 主分支（行 85–676）的結果，漏掉這 86 個共用名。
2. **旗標有兩份，且交集為零。** 客戶端旗標在 `KTDXLIB/Always.h`（`_ALWAYS_` 經
   `KTDX.h:37` 硬連線）、伺服器旗標在 `KncWX2Server/Common/ServerDefine.h`。
   `enum` 涉及的 22 個旗標中，**9 個只在 `Always.h`、13 個只在 `ServerDefine.h`，
   交集 0 個**（伺服器用 `SERV_*` 前綴的平行版本）。把兩邊旗標一起開會得到
   一個**兩邊都不是**的假 profile（576／474）。
3. **伺服器根本不編譯 `X2SkillTree.h`。** 伺服器用
   `KncWX2Server/Common/X2Data/XSLSkillTree.h`（`enum SKILL_ID` 在行 51，
   切換旗標是 `SERV_UPGRADE_SKILL_SYSTEM_2013`，`ServerDefine.h:3693` 已定義）。
   `X2SkillTree.h` 檔頭自己就寫「수정되면 xslskilltree.h에도 update」。

**交叉驗證（兩份獨立檔案）**：`XSLSkillTree.h` 求值 **576 名** vs
`X2SkillTree.h` 全旗標 **576 名** ⇒ 共有 **573**、值不同 **0**、各只有 3 個獨有名。
⇒ **兩份列舉是同步的，576 可信。**

**NEW vs OLD 的同平台差異**（同平台比較才有意義）：

| 平台 | NEW | OLD | 共有 | 值不同 |
|---|---|---|---|---|
| 客戶端 | 521 | 356 | 238 | **204** |
| 伺服器 | 576 | 417 | 291 | **202** |

⇒ 舊文「309 名數值不同」在任何**真實編譯 profile** 都無法重現。
實測 309 來自「把兩個分支的所有內層 `#ifdef` 全算進去」的假想口徑（574／557）——
可複現但**不對應任何實際組態**，僅供追查舊數字來源用，不可當結論。

**復現方式**（`gcc -E` 是唯一可靠裁決者，手寫 `#ifdef` 求值器會算錯）：

```bash
# 1. 抽出 enum（行 81 起到配對的 '};'），移除 #pragma
# 2. 客戶端：只帶 Always.h 的 8 個旗標 + UPGRADE_SKILL_SYSTEM_2013
gcc -E -P -x c -DADDED_RELATIONSHIP_SYSTEM -DARA_CHANGE_CLASS_FIRST \
  -DARA_CHARACTER_BASE -DELSWORD_SHEATH_KNIGHT -DEVE_ELECTRA \
  -DGUILD_SKILL -DNEW_SKILL_2010_11 -DRAVEN_WEAPON_TAKER \
  -DUPGRADE_SKILL_SYSTEM_2013 enum.c -o cl_new.i
# 3. 伺服器：改帶 ServerDefine.h 的 13 個 SERV_* 旗標（再加 SERV_UPGRADE_SKILL_SYSTEM_2013）
# 4. 求值：逐行配 'SI_名 = 值,' 或 'SI_名,'（後者 = 前值 +1）
```

**哪一份在編譯？⇒ NEW。**

```
X2Lib/X2Main.h:7      #include "KTDX.h"
  └─ KTDXLIB/KTDX.h:37   #define _ALWAYS_          ← 硬寫死，沒有 #ifdef 包
       └─ KTDXLIB/KTDX.h:189  #ifdef _ALWAYS_
            └─ include "Always.h"
                 └─ KTDXLIB/Always.h:1643  #define UPGRADE_SKILL_SYSTEM_2013
```

⚠️ **`Always.h` 只在 `_ALWAYS_` 定義時才被 include，而 `KTDX.h:37` 無條件定義它**
⇒ 這不是「可選旗標」，是**硬連線**。修改這裡會同時影響 490 + 557 兩個列舉與所有封包。

#### 3.8.2 ⚠️ `NewSkillTreeTable.xlsm` 的 `ID` 欄與程式碼**完全不一致**

`ScriptData/NewSkillTreeTable.xlsm` 的 `SkillTable`（1,412 列）有 `ID` 與 `ID_ENUM` 兩欄。
用 `ID_ENUM` 去對 `SKILL_ID` 實測 141 個技能：

| 對照對象 | 相符數 | 說明 |
|---|---|---|
| **OLD 列舉（`= 1` 起）** | **131 / 141** | ✅ 幾乎全部吻合 |
| **NEW 列舉（`= 100` 起）** | **0 / 141** | ❌ 一個都不吻合 |

⇒ **Excel 是用「舊版」的 `SKILL_ID` 編號在填 `ID` 欄，而程式碼編譯的是「新版」。**

**三個後果**：

1. `SkillTable.ID` **不能**直接當作 `m_iSkillID`（`XSLSkillTree.cpp:236` 的 `LUA_GET_VALUE( L"m_eID" )`）。
2. 另外還有 **66 個技能名只存在於 OLD 列舉**（例：`SI_P_COMMON_PHYSIC_DEFENCE_BEGINNER`、
   `SI_SA_ES_MEGASLASH`、`SI_P_EN_CLOAKING_UP`）——它們在新版被刪掉/改名了。
3. **3 個技能名帶尾端空格**（`'SI_A_EAT_OBERON_GUARD '`、`'SI_SA_EAT_SPACE_WRENCH '`、
   `'SI_A_ROT_WEAPON_BRAKE '`）—— 任何 `strcmp` 式的查表都會 miss。

⇒ **重寫時的第一件事：把 Excel 的 `ID_ENUM` 重新對到 NEW 列舉，並記錄 66 個孤兒技能的處置。**
不要假設「Excel 是對的」。

#### 3.8.3 技能 → 狀態機 → Lua 動作表（三層對應）

技能不是「一個函式」，而是**註冊一個狀態**。以 `CX2GUAdd` 為例（`X2Lib/X2GUAdd.cpp:609`）：

```cpp
void CX2GUAdd::SetEquippedSkillFuncBySkillSlotIndex( SKILL_ID eSkillID_, int iSlotIndex_, bool bSlotB_ )
{
    // 1. 4 個技能欄位 → 固定的 stateID
    int iNormalStateID = aNormalSkillStateID[ iSlotIndex_ ];   // USI_SPECIAL_ATTACK_1..4
    int iHyperStateID  = aHyperSkillStateID [ iSlotIndex_ ];   // USI_SPECIAL_ATTACK_HYPER_1..4

    // 2. 依 SKILL_TYPE 決定「用哪一組 callback」
    switch( pSkillTemplet->m_eType )
    {
    case ST_BUFF:   // 「ANSI_COMMON_BUFF」+ COMMON_BUFF_FrameMove/_EventProcess，然後 return
    case ST_ACTIVE: case ST_SPECIAL_ACTIVE: case ST_HYPER_ACTIVE_SKILL:
                    // 落到下面的 per-skill switch
    }

    // 3. 依 SKILL_ID 綁定 Lua 動作表與三個 callback
    switch( eSkillID_ )
    {
    case SI_SA_AN_VOID_BREAKER:
        m_LuaManager.MakeTableReference( "ANSI_SA_AN_VOID_BREAKER", normalStateData.stateID );
        normalStateData.StateInit     = SET_CB_FUNC( CX2GUAdd, ANSI_SA_AN_VOID_BREAKER_Init );
        normalStateData.OnFrameMove   = SET_CB_FUNC( CX2GUAdd, ANSI_SA_AN_VOID_BREAKER_FrameMove );
        normalStateData.OnEventProcess= SET_CB_FUNC( CX2GUAdd, ANSI_SA_AN_VOID_BREAKER_EventProcess );
        break;
    }
}
```

**`SKILL_ID` 與 Lua 表名的命名規則**：把 `SI_` 前綴換成**角色專屬前綴**——

| 角色 | 類別 | 前綴 | `SKILL_ID` 範例 | Lua 表名 |
|---|---|---|---|---|
| Add | `CX2GUAdd` | `ANSI_` | `SI_SA_AN_VOID_BREAKER` | `ANSI_SA_AN_VOID_BREAKER` |
| Ara | `CX2GUAra` | `ASI_` | `SI_SA_ARA_TEMPEST_DANCE` | `ASI_SA_ARA_TEMPEST_DANCE_START` |
| Chung | `X2GUChung` | `CSI_` | | |
| Elsword | `X2GUElsword_SwordMan` | `ESSI_` | | |
| Eve | `X2GuEve` | `ENSI_` | | |
| Lire (Rena) | `X2GULire_ElvenRanger` | `LESI_` | | |
| Raven | `X2GURaven` | `RSI_` | | |
| EL / VioletMage | `X2GUEL` / `X2GUArme_VioletMage` | `ESI_` / `AVSI_` | | |

⚠️ **這個規則是「慣例」不是「保證」**：實測 336 個 `case SI_* → MakeTableReference` 配對中，
只有 **125 個（37%）** 符合規則。其餘是後綴變化（`_START` / `_READY`）、
縮寫不一致（`SI_A_AM_*` → `ASI_A_ARA_*`）、或整表改用別名
（`SI_ETC_WS_COMMON_LOVE` → `ANSI_THROW_ITEM`）。
⇒ **重寫時必須把「技能 → Lua 表名」做成**明確對照表**，不能靠字串變換產生。**

#### 3.8.4 全部 Lua 動作表的規模（實測）

`MakeTableReference` 的字面量表名（`X2Lib/**/*.cpp`，遞迴）：

> 🔴 **輪次 32 更正：下表幾乎全錯，且「次數」與「唯一表名」混用。** 正確值見表右側。

| 前綴 | 角色 | 文件舊值（錯） | **實測出現次數** | **實測唯一表名** |
|---|---|---|---|---|
| `CSI_` | Chung | 391 | **399** | **302** |
| `LESI_` | Lire / Rena | 289 | **294** | **251** |
| `ESSI_` | Elsword | 274 | **280** | **241** |
| `AVSI_` | Arme / VioletMage | 245 | **266** | **225** |
| `RSI_` | Raven | 243 | **251** | **216** |
| `ENSI_` | Eve | 229 | **242** | **216** |
| `ESI_` | EL | 227 | **229** | **183** |
| `ASI_` | Ara | 201 | **214** | **196** |
| `ANSI_` | Add | 174 | **179** | **156** |
| `SI_` | （泛用） | 19 | **19** | **13** |
| `RVC_` / `RBM_` / `RRF_` / `RWT_` / `ABM_` | Raven 的連段／普攻 | 32/6/5/2/2 | **34/6/5/2/2** | **30/6/5/2/2** |
| **合計** | | 2,339 / 1,964 | **2,422** | **2,044** |

**舊表的兩個獨立錯誤**：

1. **各列相加 = 2,339**，剛好等於它自己寫的「合計呼叫」，但它同時又宣稱「唯一表名 1,964」
   —— 同一張表混用兩種單位。實測兩者是 **2,422 次呼叫 / 2,044 個唯一表名**。
2. **15 個前綴全部偏離，且偏離量不等**（+2 … +21），不是單一系統性偏移
   ⇒ 無法用「多算了幾行註解」或「只掃了 `X2Lib/*.cpp` 沒遞迴」解釋。

⇒ **正確的陳述**：**2,044 個唯一的 Lua 動作表**，全部**不在 repo 內**
（`grep -rl "ANSI_" --include=*.lua` = 0 命中）。它們在 `.kom` 內的客戶端腳本裡，
屬於 **`04` 卷 §7.2 那 913 個之外的「資料型 Lua」**。

原始舊表（保留供對照，**不要引用**）：

| 前綴 | 角色 | 筆數 |
|---|---|---|
| `CSI_` | Chung | 391 |
| `LESI_` | Lire / Rena | 289 |
| `ESSI_` | Elsword | 274 |
| `AVSI_` | Arme / VioletMage | 245 |
| `RSI_` | Raven | 243 |
| `ENSI_` | Eve | 229 |
| `ESI_` | EL | 227 |
| `ASI_` | Ara | 201 |
| `ANSI_` | Add | 174（另 19 個 `SI_`） |
| `RVC_` / `RBM_` / `RRF_` / `RWT_` / `ABM_` | Raven 的連段/普通攻擊 | 32 / 6 / 5 / 2 / 2 |
| **合計呼叫 / 唯一表名** | | **2,339 / 1,964** |

⇒ **2,044 個唯一的 Lua 動作表**，全部**不在 repo 內**（`grep -rl "ANSI_" --include=*.lua` = 0 命中）。
它們在 `.kom` 內的客戶端腳本裡，屬於 **`04` 卷 §7.2 那 913 個之外的「資料型 Lua」**。

#### 3.8.5 ⚠️ Lua 表查不到時**靜默失敗**

```cpp
// LuaCommon/KLuaManager.cpp:459
bool KLuaManager::MakeTableReference( const char* pszName, int iInRef_, bool bLogOutput )
{
    if ( iInRef_ < 0 ) return false;
    if ( Get(pszName) == true )        // lua_getglobal / lua_gettable
    {
        if ( lua_istable(...) != 0 )
        {
            lua_rawseti( ..., iInRef_ + 1 );   // ← 注意：索引 +1
            return true;
        }
        ...
    }
    return false;
}
```

三個必須注意的點：

1. **回傳值**：`X2Lib` 全 repo **沒有任何地方檢查 `MakeTableReference` 的回傳值**
   （實測 `if( ... == false )` 對它 0 命中）。⇒ **Lua 表名打錯 = 該技能永遠不動，且不報錯。**
2. **索引是 `iInRef_ + 1`**：Lua 陣列從 1 起算，所以 `stateID = 0` 會存在 `[1]`。
   ⇒ **`stateID` 不能直接用 Lua 端讀；跨層對照必須 `±1`。**
3. **`bLogOutput` 參數存在但上面那條路徑沒用到**（`Get()` 不帶 log）。
   ⇒ 正式版（非 debug）下**完全沒有診斷資訊**。

#### 3.8.6 `SLV_MAX_LEVEL = 30` 與「靜默回 0」的設計

`KncWX2Server/Common/X2Data/XSLSkillTree.h:1514`：

```cpp
enum SKILL_LEVEL_VALUE { SLV_MASTER_LEVEL = 20, SLV_MAX_LEVEL = 30 };

const float GetSkillAbilityValue( SKILL_ABILITY_TYPE eType, int iSkillLevel ) const
{
    if ( m_mapSkillAbility.empty() )            return 0.f;
    auto it = m_mapSkillAbility.find( eType );
    if ( m_mapSkillAbility.end() == it )        return 0.f;
    if ( it->second.size() != SLV_MAX_LEVEL )   return 0.f;   // ← 長度不是 30 就整組失效
    if ( iSkillLevel > SLV_MAX_LEVEL ) iSkillLevel = SLV_MAX_LEVEL;
    return (float)it->second[ iSkillLevel - 1 ];
}
```

而載入時的檢查是（`XSLSkillTree.cpp:621`）：

```cpp
if( vecSkillAbility.empty() != false && vecSkillAbility.size() != SkillTemplet::SLV_MAX_LEVEL )
```

⚠️ **這個條件寫錯了**：`empty() != false` 等於 `empty() == true`，
所以只有「**空陣列**」才會檢查長度。**長度 1..29 的非空陣列會被無聲接受**，
然後在 `GetSkillAbilityValue` 裡因為 `size() != 30` **整組回 0**。

⇒ **行為**：Lua 若只寫了 10 級資料（Excel 的 `SkillTable` 正好是 **10 列/技能**，
而 `SLV_MAX_LEVEL` 是 **30**），這個技能的 **`SA_*` 加成全部變成 0**，不報錯。
⇒ 重寫時必須把這個「10 vs 30」的落差當成**明確的資料契約**處理，不能沿用 `!=30 → 0`。

#### 3.8.7 重寫檢查清單（技能）

| 檢查 | 舊系統狀態 | 新系統必須 |
|---|---|---|
| `SKILL_ID` 編號 | 兩套並存（NEW 生效） | **只保留一套**，且記錄舊→新映射 |
| Excel `ID` 欄 | 用舊編號（對 NEW 0%） | 從 `ID_ENUM` 重新產生 |
| 技能 → Lua 表名 | 37% 符合命名規則 | **明確對照表**（2,044 筆） |
| Lua 表缺失 | 靜默、（正式版無 log） | **啟動時驗證**，缺表即報錯 |
| `stateID` 索引 | Lua 端 `+1` | 明確定義 `0-based` vs `1-based` 邊界 |
| 技能等級上限 | `SLV_MAX_LEVEL=30` vs Excel 10 列 | 統一，且**長度不符要報錯** |
| `SA_*` 陣列長度檢查 | `empty() && size()!=30`（寫錯） | `size() != N` 就報錯 |

---

## 4. 場景與地形（`CX2World`）

### 4.1 職責

```cpp
class CX2World {
    HRESULT OnFrameMove( double fTime, float fElapsedTime );
    void AddWorldObject(CX2WorldObject*);
    void RemoveWorldObject(CX2WorldObject*);
    void SetFogWorld(...); void ToggleFog(bool);
    void SetLookAt(D3DXVECTOR3); void SetEye(D3DXVECTOR3);
    void SetDistanceColor(bool);
    void AddSyncObject(CX2WorldObject*);   // 同步物件（非單位，如移動平台）
    void FrameMoveSyncObject(float fx, float fy);
    void PlayEffectBGM(bool); void Play3DEffectBGM(bool);
    void SetGravityAndSpeedRate(float);
};
```

### 4.2 線性地圖（`KTDGLineMap`）

3D 場景**不是** mesh-based 碰撞，而是「**線段圖**」：

```cpp
enum LINE_TYPE {
    LT_NORMAL, LT_WALL, LT_POTAL, LT_HOLE, LT_JUMP_UP_REL, LT_JUMP_UP_ABS,
    LT_BUNGEE, LT_MONSTER_ROAD, LT_UNIT_ROAD, LT_OTHER_ROAD, LT_CLIFF,
};
```

每條線的屬性（見 `04_assets.md` §7）：

| 欄位 | 意義 |
|---|---|
| `LINE_TYPE` | 線的種類 |
| `ENABLE` | 是否啟用 |
| `POTAL_GROUP` | 傳送門群組 |
| `STOP_FACTOR` | 停下時的摩擦 |
| `DUST_TYPE` | 腳步塵埃類型 |
| `BEFORE_LINE` / `NEXT_LINE` | 前後連接線（形成圖） |
| `CAN_DOWN` | 能否從上面落下 |
| `LINE_SET` | 所屬線集 |
| `SPEED` | 輸送帶速度 |
| `JUMP_SPEED_X/Y` | 彈跳速度 |
| `TELEPORT_LINE` | 傳送到哪條線 |
| `MONSTER_ALLOWED` / `CAN_PASS` | 怪物可否通行 |
| `CLIFF_HEIGHT` | 懸崖高度 |
| `CAMERA_INDEX` | 對應的鏡頭設定 |

**單位的位置 = (所在線段索引, 沿線的參數 t, 離線的高度 y)**。
`SetPositionOnLine(vPosition, iLineIndex)` 是把 3D 座標投影回線段的唯一入口。

### 4.3 鏡頭（`CameraData`）

每張地圖有多個 `CameraData`（由 `CAMERA_INDEX` 索引），包含：位置、LookAt、FOV、
`SHAKE_TYPE`（震動模式）。`CameraCrashGap / CameraCrashTime` 是「螢幕撞擊」參數。

### 4.4 空間分割（`SectorID`）

```cpp
// SectorID = int32 X | Y | Z
#define SECTOR_X 0x00ff0000
#define SECTOR_Y 0x0000ff00
#define SECTOR_Z 0x000000ff
#define MAX_SECTOR 255
```

⇒ 場景被切成 256³ 的格子（實際只用很小的範圍），物件註冊到所屬格子以加速查詢。

### 4.5 碰撞（`CKTDXCollision`）

```cpp
enum CollisionType { CT_LINE = 0, CT_SPHERE, CT_GUARD };
struct CollisionData {
    wstring m_Name;
    bool m_bEnable;
    CollisionType m_CollisionType;
    wstring m_FrameName, m_FrameNameLineEnd;   // 綁到哪根骨骼（線段需要兩端）
    D3DXMATRIX *m_pCombineMatrix, *m_pCombineMatrixLineEnd;
    D3DXMATRIX *m_pTransformMatrix, *m_pTransformMatrixLineEnd;
    D3DXMATRIX *m_pBaseMatrix, *m_pBaseMatrixLineEnd;
    D3DXVECTOR3 m_Offset, m_OffsetLineEnd;
    float m_fRadiusScale, m_fRadius;
    CKTDXDevice* m_pDeviceMesh;     // 只有 CT_GUARD 才用 mesh
};
```

⇒ **三種碰撞**：線（長條攻擊判定）、球（身體/拳頭）、盾（精確 mesh，用於格擋）。
`CT_SPHERE` 的 `m_fRadiusScale` 用於「變大變小」（如巨人化藥水）。

---

## 5. NPC AI（`CX2NPCAI`）

```cpp
enum NPC_AI_TYPE {
    NAT_NORMAL,     // 一般怪物（主動）
    NAT_ALLY,       // 友方 NPC（召喚物、護衛）
    NAT_NO_BRAIN,   // 無腦（木樁、裝飾）
    NAT_FIELD,      // 領域型（村莊 NPC）
};
```

AI 分三層：

1. **感知**：`RT_SENSOR`（`REACT_TYPE`）決定 AI 何時「發現」玩家。
2. **決策**：每個怪物在 Lua 有一組 `OnFrameMove` 狀態回呼（與玩家同一套 9 回呼機制）。
3. **動作**：透過 `CX2Game::CreateNPCReq(...)` / 攻擊 API 執行。

⇒ **怪物 AI 也是資料驅動的**：`NPCTemplet.lua` 定義數值，狀態機由共用引擎跑，
個別 Boss 的特殊行為寫在 `DungeonData.lua` / 專屬 Lua 中。

---

## 6. DX9 渲染 → WebGPU 對應

### 6.1 裝置層（`KTDXDevice` 家族）

| 類別 | 職責 | WebGPU 對應 |
|---|---|---|
| `CKTDXDevice` | 抽象基底 | `interface RenderDevice` |
| `CKTDXDeviceTexture` | 載入 `.tga/.dds/.bmp`，`D3DXCreateTextureFromFileInMemoryEx` | `GPUTexture` + `createImageBitmap` |
| `CKTDXDeviceXMesh` | `.x` mesh | `GPUBuffer` + `GPURenderPipeline` |
| `CKTDXDeviceXSkinMesh` | KSM 骨骼動畫 mesh | `GPUBuffer` + skinning compute/shader |
| `CKTDXDeviceRenderTargetTexture` | 離屏渲染 | `GPUTexture` (RENDER_ATTACHMENT) |
| `CKTDXDeviceXET` | `.xet` 貼圖變換 | uniform buffer 更新 |

### 6.2 著色器（`.fx` 原始碼在倉庫內）

倉庫裡有 **三個 `.fx`**（都在 `X2Viewer/dat/System/FX/`，是 X2Viewer 工具專案附帶的副本）：

| 檔案 | 行數 | `technique` | `compile` | 有骨骼 palette？ |
|---|---|---|---|---|
| `XRenderer.fx` | 563 | **14** | 16 | ✗ 無 `BLENDINDICES`、無 `amPalette` |
| `XSkinRenderer.fx` | 946 | **14** | **60**（12 組 × 5） | ✓ 有 `amPalette[26]` + `BLENDINDICES` |
| `GCSkin.fx` | 138 | 2 | 2 | ✗ 極簡版 |

> ### ⚠️ 倉庫裡的 `.fx` **不是出貨客戶端實際載入的那一份**
>
> 1. **執行期只載入 `XRenderer.fx` 一個檔**：
>    `KTDXLIB/KTDGXRenderer.cpp:1156` 的 `LoadDataFile(L"XRenderer.fx")`
>    （另一個是 `KTDGPostEffect.cpp:147` 的 `XPostEffect.fx`）。
>    `XSkinRenderer.fx` 在**整個 C++ 原始碼中只出現在兩行被註解的舊程式碼**裡
>    （`KTDGXRenderer.cpp:1168`、`:1181`）。
> 2. **但程式碼要求 19 個 technique**：`KTDGXRenderer::RENDER_TYPE`（`KTDGXRenderer.h:8-36`）
>    依序是
>    `RT_REAL_COLOR`、`RT_CARTOON_BLACK_EDGE`、`RT_CARTOON_COLOR_EDGE`、`RT_CARTOON`、
>    **`RT_ADD_CARTOON_BLACK_EDGE`、`RT_ADD_CARTOON_COLOR_EDGE`、`RT_ADD_CARTOON`**、
>    `RT_BLACK_EDGE`、`RT_COLOR_EDGE`、8 個 `RT_LIGHT_FLOW_*`、
>    **`RT_CARTOON_FADE`、`RT_CARTOON_FADE_NONTEX`**，共 **19**（`RT_END`）。
>    而倉庫的 `.fx` **只有 14 個**，缺的正是
>    `ADD_CARTOON*`（3 個）與 `CARTOON_FADE*`（2 個）。
> 3. **程式碼要求骨骼調色盤**：`KTDGXRenderer.cpp:874` 對
>    `g_amWorldPalette` 呼叫 `SetMatrixArray(..., 20)`，但 `XRenderer.fx` 裡**沒有這個參數**。
>
> ⇒ 結論：**KOM 內的 `dat/System/FX/XRenderer.fx` 才是權威版本**
> （同時含 19 個 technique、`g_amWorldPalette` 與 `BLENDINDICES`，是把倉庫裡
> `XRenderer.fx` 與 `XSkinRenderer.fx` 合併後的成品）。
> 倉庫內的兩份是 2010 年前後拆開維護的**工具端副本**，落後於出貨版。
>
> **重寫前的必要動作（列入 Phase 0）**：
> 從 `dataNNN.kom` 取出 `dat/System/FX/XRenderer.fx` 與 `XPostEffect.fx`，
> 確認 technique 清單 = 19、參數清單 = `g_amWorldPalette` / `g_mWorld` / `g_mViewProj` /
> `g_mWorldViewProj` / `g_Color` / `g_TexOffSet01` / `g_LightPos` / `g_OutLineColor` /
> `g_LightFlowPoint` / `g_fTexOffSet2X` / `g_fTexOffSet2Y` / `g_fOutLineWide` /
> `g_fLightFlowImpact` / `g_fLightFlowWide`（`KTDGXRenderer.cpp:62-100` 的完整清單）。
> 在那之前，本卷的 WGSL 翻譯以 `XSkinRenderer.fx`（有 palette 的那份）為藍本。

**`XSkinRenderer.fx` 的 14 個 technique（實測）**：

```
REAL_COLOR            — 基礎貼圖 × 頂點色
CARTOON_BLACK_EDGE    — 卡通著色 + 黑邊（2 pass）
CARTOON_COLOR_EDGE    — 卡通著色 + 彩邊（2 pass）
CARTOON               — 純卡通
BLACK_EDGE            — 純黑邊
COLOR_EDGE            — 純彩邊
LIGHT_FLOW_WORLD_X/Y/Z/POINT  — 世界座標流光（4）
LIGHT_FLOW_LOCAL_X/Y/Z/POINT  — 局部座標流光（4）
```

（`XRenderer.fx` 的 14 個**名稱完全相同**，只是沒有骨骼分支、
每個 technique 只有 1 個 `compile` 而非 5 個。）

**頂點格式**（`VS_INPUT`）：

```hlsl
struct VS_INPUT {
    float4 Pos          : POSITION;
    float3 BlendWeights : BLENDWEIGHT;
    float4 BlendIndices : BLENDINDICES;   // 注意：4 個 index，但只有 3 個 weight
    float3 Normal       : NORMAL;
    float3 Tex0         : TEXCOORD0;
};
```

**頂點著色器陣列（為了繞過 DX9 的常數暫存器限制）**：

```hlsl
VertexShader vsArrayRealColor11[5] = {
    compile vs_1_1 VertRealColor(),              // 0 骨骼（靜態）
    compile vs_1_1 VertSkinningRealColor(1),     // 1 骨骼
    compile vs_1_1 VertSkinningRealColor(2),     // 2 骨骼
    compile vs_1_1 VertSkinningRealColor(3),     // 3 骨骼
    compile vs_1_1 VertSkinningRealColor(4),     // 4 骨骼
};
// technique 內：VertexShader = ( vsArrayRealColor11[ CurNumBones ] );
```

⇒ **DX9 的 vs_1_1 只有 96 個常數暫存器，一個 4×4 矩陣吃 4 個，
所以 20 根骨骼的 palette 塞不進單一 shader**。解法是「每個骨骼數編譯一份 shader，用陣列索引」。

**WebGPU 完全不需要這個技巧**：`@group(0) @binding(0) var<uniform> palette: array<mat4x4f, 20>;`
直接用 storage buffer + 迴圈。

**標準常數**：

```hlsl
float4x4 amPalette[MATRIX_PALETTE_SIZE_DEFAULT];   // 26（fx 內預設）
float4x4 g_mWorld, g_mViewProj, g_mWorldViewProj;
float4   g_Color, g_LightPos, g_OutLineColor, g_LightFlowPoint, g_TexOffSet01;
float    g_fOutLineWide, g_fLightFlowImpact, g_fLightFlowWide;
float    g_fTexOffSet2X, g_fTexOffSet2Y;
```

> ⚠️ **兩個 palette 大小（必須以 C++ 端的 20 為準）**：
> `KTDXDeviceXSkinMesh.h:22` 是 `#define MATRIX_PALETTE_SIZE_DEFAULT 20`（**唯一的 `#define`**）。
> `XSkinRenderer.fx:10` 的 `#define ... 26` 被包在 `#ifndef` 裡，只要 C++ 端有定義就不會生效；
> 而 `KTDXDeviceXSkinMesh.cpp:2716-2718` 明確把 `m_dwNumPaletteEntries` 夾在
> `MATRIX_PALETTE_SIZE_DEFAULT`（=20）：
> ```cpp
> if( dwNumBones > MATRIX_PALETTE_SIZE_DEFAULT )
>     pMC->m_dwNumPaletteEntries = MATRIX_PALETTE_SIZE_DEFAULT;
> else
>     pMC->m_dwNumPaletteEntries = dwNumBones;
> ```
> 且 `KTDGXRenderer.cpp:874-876` 送進 `SetMatrixArray(g_amWorldPalette, ..., m_dwNumPaletteEntries)`
> 的數量就是這個值。⇒ 執行期**上限 20**，`26` 永遠不會出現。
> 新架構取 **20**，並在載入時驗證 `KSMHeader.numFrames ≤ 20`（超過就拆分批次）。

### 6.3 固定功能管線（`D3DXCreateEffect` 的混合模式）

`.fx` 的 pass 裡有大量的 **DX8/9 固定功能狀態**（不是 shader）：

```
AlphaOp[0] = Modulate; AlphaArg1[0] = Texture; AlphaArg2[0] = Diffuse;
ColorOp[0] = Modulate; ColorArg1[0] = Texture; ColorArg2[0] = Diffuse;
ColorOp[1] = Modulate; ColorArg1[1] = Current; ColorArg2[1] = Texture;  // 第二層貼圖
AddressU[1] = Clamp;
AlphaBlendEnable = True; SrcBlend = Zero; DestBlend = Zero; CullMode = CW;   // 黑邊 pass
```

⇒ 這些是 **texture stage state**，WebGPU 沒有對應物，必須轉成：
- `ColorOp/AlphaOp = Modulate` → fragment shader 內的 `texture * diffuse`
- 多層 `Texture` → 多個 `@binding` sampler + 手動乘
- `AddressU/V = Clamp` → `GPUSampler.addressModeU = 'clamp-to-edge'`
- `SrcBlend=Zero, DestBlend=Zero` → **把目標寫成 0（純黑）**，不是「保留 dst」。
  DX9 的混色式是 `result = src*SrcBlend + dst*DestBlend`，兩個都 `Zero` 就是 **0**。
  WebGPU 用 `{ srcFactor:'zero', dstFactor:'zero', operation:'add' }` 並讓 `fs` 回 `vec4(0,0,0,1)`。

### 6.4 卡通著色與黑邊（重點美術特徵）

艾爾之光是**查表式卡通渲染**（不是 shader 內量化光照）：

1. **Main pass**（`CARTOON`）：頂點著色器把 `dot(worldNormal, g_LightPos)` 這個**純量**
   寫進 `Tex1`（第 2 層貼圖的 U 座標），固定功能管線用
   `ColorOp[1] = Modulate; ColorArg2[1] = Texture; AddressU[1] = Clamp`
   去取樣 `Cartoon*.bmp`——**一張 1D 灰階帶狀圖**。
   ⇒ 明暗階數與臨界值**由美術的 BMP 決定**，程式碼裡沒有任何魔術數字。
   共 10 張 ramp（`CartoonNormal/Fire/Green/Violet/CounterLight/Damage/Invincible/Petrified/SkyBlue/Scarlet.bmp`）。
   細節見 `09_webgpu_client.md` §3.4。
2. **Edge pass**（`BLACK_EDGE`，technique 的第二個 `pass p1`）：
   - `CullMode = CW`（**反向剔除**，只畫背面）
   - 頂點著色器：`o.Pos = mul(i.Pos, g_mWorld); o.Pos += mul(i.Normal, g_mWorld) * g_fOutLineWide; o.Pos = mul(o.Pos, g_mViewProj);`
     ⇒ **在世界空間沿法線外推**（不是螢幕空間均勻擴張，所以粗細會隨視距變化）
   - `SrcBlend = Zero, DestBlend = Zero` ⇒ `result = 0*src + 0*dst = 0` ⇒ **寫入黑色**
   - 沒有 `PixelShader`，所以顏色是「頂點色 × 貼圖階段」的預設值，實務上就是黑

⇒ WebGPU 需要**兩個 draw call**（WebGPU 無 geometry shader ⇒ 只能兩 pass 或預先展開背面）。
⚠️ 因為 `SrcBlend=DestBlend=Zero` 會把 framebuffer 寫成 0，
WebGPU 必須用 `color: { srcFactor: 'zero', dstFactor: 'zero', operation: 'add' }` +
`fs → vec4(0,0,0,1)`，**不能**用「保留 dst」的 `one/zero`（那會什麼都不畫）。

### 6.5 渲染管線對照表

| DX9 | WebGPU |
|---|---|
| `IDirect3DDevice9::DrawIndexedPrimitive` | `pass.drawIndexed(n, 1, 0, 0, 0)` |
| `SetVertexDeclaration` | `GPUVertexBufferLayout` |
| `SetStreamSource` | `setVertexBuffer(slot, buf)` |
| `SetIndices` | `setIndexBuffer(buf, 'uint16'|'uint32')` |
| `SetTexture(stage, tex)` | `setBindGroup(group, bg)` |
| `SetVertexShaderConstantF` | uniform / storage buffer |
| `D3DXCreateEffectFromFile` | 離線編譯 WGSL（建置期） |
| `BeginScene/EndScene` | `encoder.beginRenderPass()` |
| `Present` | `device.queue.submit([cb]);` |
| `AlphaBlendEnable` | `target.blend` |
| `CullMode` | `primitive.cullMode` |
| `ZEnable/ZWriteEnable` | `depthStencil.depthCompare/depthWriteEnabled` |
| `TextureStageState` | fragment shader 手動實作 |
| `D3DXMatrixMultiply` | `mat4` 乘法（保留**左手座標系**！） |

⚠️ **座標系**：D3D 是左手座標 + `[0,1]` 深度範圍；WebGPU 用右手座標 + `[0,1]` 深度。
轉換方式：**投影矩陣乘一個 `diag(1,1,-1,1)`，並反轉面剔除方向**。

---

## 7. GUI 系統（`KTDGUI*`，20 個標頭 / 22 個 `CKTDGUI*` 類別）

`KTDXLIB/KTDGUI*` 有 **20 個 `.h` + 20 個 `.cpp`**。這是一套**自製的即時模式 GUI**，
不是 Windows 控制項。

> 🔴 **輪次 32 更正：原文寫「`KTDXLIB/KTDGUI*.h` 有 40 個 GUI 類別」——這句是錯的，有兩個層次的問題。**
>
> 1. **「40」是檔案數，不是類別數**：`KTDXLIB/KTDGUI*.h` 只有 **20 個**，
>    `KTDXLIB/KTDGUI*.cpp` 另有 **20 個**，合計 40 個檔案
>    （`tools/audit_client_scale.py`）。「40 個檔案」被寫成「40 個類別」。
> 2. **實際的類別數**：全 `KTDXLIB` 的 `class CKTDGUI*` 唯一 **22 個**；
>    若連 `KTDGUI*.h` 內的輔助 `struct`（`ListBoxItem`、`UITextureData`…）一起算是 **38 個**。
>    換句話說「40」不是任何一個自然口徑的類別數。
>
> 🔴 **更嚴重：下面這張表格有 8 個類別名在全 repo 出現 0 次**（`grep -rn` 逐個確認）：
> `CKTDGUIObject`、`CKTDGUITextBox`、`CKTDGUIRichTextBox`、`CKTDGUIProgressBar`、
> `CKTDGUITab`、`CKTDGUIAniButton`、`CKTDGUIImageBox`、`CKTDGUISliderBar`、`CKTDGUIFreeTypeFont`
> —— 18 個名字裡只有 9 個真的存在。**重寫時絕對不要照這張表去對應類別。**
>
> 實際清單見下方表格（22 個，逐一有標頭出處）。

**實際存在的 22 個 `CKTDGUI*` 類別**（依 `KTDXLIB/KTDGUI*.h` 檔名分組；輪次 32 逐一以 `class`/`struct`
宣告確認，見 `tools/audit_client_scale.py`）：

| 標頭 | 類別 | 備註 |
|---|---|---|
| `KTDGUIControl.h` | `CKTDGUIControl` | 所有控制項的基底（**沒有** `CKTDGUIObject`） |
| `KTDGUIDialog.h` | `CKTDGUIDialog`、`CKTDGUIDialogHandle` | 對話框本體 + 控制代碼 |
| `KTDGUIDialogManager.h` | `CKTDGUIDialogManager`、`CKTDGUIDialogManagerAccess` | 管理器 + 存取器 |
| `KTDGUIButton.h` | `CKTDGUIButton` | 按鈕（**無** `CKTDGUIAniButton`） |
| `KTDGUICheckBox.h` | `CKTDGUICheckBox` | 勾選框 |
| `KTDGUIRadioButton.h` | `CKTDGUIRadioButton` | 選項鈕 |
| `KTDGUIEditBox.h` | `CKTDGUIEditBox` | 輸入框 |
| `KTDGUIIMEEditBox.h` | `CKTDGUIIMEEditBox` | 中文／韓文輸入法輸入框 |
| `KTDGUIListBox.h` / `KTDGUIListControl.h` / `KTDGUIControlList.h` | `CKTDGUIListBox`、`CKTDGUIListControl`、`CKTDGUIContolList`（**原文拼字如此，少一個 `r`**） | 清單三兄弟 |
| `KTDGUIComboBox.h` | `CKTDGUIComboBox` | 下拉選單 |
| `KTDGUIScrollBar.h` | `CKTDGUIScrollBar` | 捲軸 |
| `KTDGUISlider.h` | `CKTDGUISlider` | 滑桿（**不是** `CKTDGUISliderBar`） |
| `KTDGUIStatic.h` | `CKTDGUIStatic` | 靜態文字／圖片（**沒有** `CKTDGUITextBox` / `CKTDGUIRichTextBox`） |
| `KTDGUIItem.h` | `CKTDGUIItem` | 清單項目 |
| `KTDGUISlot.h` | `CKTDGUISlot`、`CKTDGUISlotData` | 道具格 |
| `KTDGUINavigation.h` | `CKTDGUINavigation` | 導覽 |
| `KTDGUIUniBuffer.h` | `CKTDGUIUniBuffer` | Unicode 字串緩衝 |

⇒ **重寫時的實際工作量比文件原本暗示的小**：沒有 `ProgressBar`、`Tab`、`ImageBox`、
`AniButton`、`FreeTypeFont` 這些類別 —— 這些「功能」在這個引擎裡是靠在 `CKTDGUIStatic`
與 `CKTDGUIControl` 上疊狀態實作的（`KTDGUIStatic.h` 內可見）。原文那張表是把
「該有的 UI 元件」當成「實際存在的類別」寫出來的**推測**，不是原始碼事實。

**UI 定義在 Lua**：`DLG_*.lua`（如 `DLG_Cash_Shop_Mainpage.lua`）描述每個面板的
控制項位置、尺寸、貼圖、事件。`CX2UIManager` 有 **34 個 `UI_MENU_*`** 面板
（輪次 32 由「~48」更正；`tools/audit_client_scale.py`，`X2Lib/**/*` 全遞迴）：
`UI_MENU_INVEN`、`UI_MENU_SKILL`、`UI_MENU_QUEST_NEW`、`UI_MENU_GUILD`、
`UI_MENU_PERSONAL_SHOP`、`UI_MENU_MANUFACTURE`、`UI_MENU_PET_LIST`、
`UI_MENU_RANKING_INFO`、`UI_MENU_WEDDING_EVENT_LETTER`…

⇒ **新架構的 UI 選擇**：

| 方案 | 優點 | 缺點 |
|---|---|---|
| **HTML/CSS overlay**（React/Svelte） | 開發快、可無障礙、文字排版好 | 與 3D 混合（如血條跟隨角色）需手動同步 |
| **Canvas2D overlay** | 完全控制、可直接讀 DLG Lua 座標 | 全部自己畫（文字、捲軸、輸入框） |
| **WebGPU in-world UI** | 效能最好 | 開發最慢 |

**建議：混合** —— 主面板（背包、技能、商店）用 HTML/CSS；
世界內 UI（血條、傷害數字、名稱）用 WebGPU sprite batch。

**`DLG_*.lua` 的再利用**：這些檔案是「座標 + 貼圖 + 事件名」的宣告式資料，
可以寫一個轉換器把 `DLG_*.lua` → JSON → styled-components / CSS（詳見下一節）。

## 8. 客戶端 Lua（913 個檔案）

**實測口徑**：`X2Lib/**/*.cpp`（**遞迴包含 `OnlyGlobal/` 等子目錄**）中以
**寬字串字面值 `L"...lua"`** 出現的 `.lua` 共 **913 個不同檔名**。這才是
「客戶端會載入的腳本」的正確數字。

> 🔧 **輪次 32 覆核**（`tools/audit_client_scale.py`）：913 可重現，但**口徑必須寫死**，
> 否則會得到別的數字。三個必要條件：
>
> | 條件 | 913 需要的設定 | 改掉會得到 |
> |---|---|---|
> | 掃描範圍 | `X2Lib/**/*.cpp` **遞迴** | 只掃 `X2Lib/*.cpp` ⇒ **913（不變）**，但 `OnlyGlobal/ID/` 等 4 個子目錄檔會漏看 |
> | 註解 | **不剝除**（`//` 註解掉的行也算） | 剝除後 ⇒ **855**（少 58 個） |
> | 檔名大小寫 | **區分** | 不區分 ⇒ **918**（多 5 個，同一檔名大小寫不同的版本） |
>
> ⚠️ 換句話說**原本的 913 把 58 個「只出現在註解裡」的檔名也算進去了**
> （例如 `DLG_Post_Box.lua` 只在一行被 `//` 註解掉的 `new CKTDGUIDialog(...)` 裡出現）。
> 這**不算錯**（那些腳本過去確實存在過），但**必須標明**：真正的「目前會載入」數量是 **855**。
> 剩餘 853 個檔名（855 − 2 個大小寫重複）才是逐字可用的清單。
> 文件下方「三個容易搞混的數字」（913/919/719）也需要加上這條。

> ⚠️ 三個容易搞混的數字：
> * **913** —— `L"...lua"` 寬字串字面值（本節採用）。
> * **919** —— 同一批再加窄字串 `"..."`（含 `.h`），多出 6 個以 `char*` 傳入的 `Config_*` 變體。
> * **719** —— **repo 內** `.lua` 檔案總數（含 `luajitLib/` 18 個）。**與 913 無關**，
>   幾乎全是伺服器腳本（見 `04_assets.md` §7.2）。

這些 Lua **不在倉庫中**，全部打包在 `dataXXX.kom` 裡。

**實測分類（依檔名前綴，總和 = 913）**：

| 前綴 | 數量 | 用途 |
|---|---|---|
| `DLG_*` | **681** | UI 面板／對話框定義（**74.6%**） |
| `Config*` | **37** | 各地區/環境的設定（見下方矩陣） |
| 角色職業表 | **5** | `ELSWORD_SWORDMAN`、`RAVEN_FIGHTER`、`EVE_NASOD`、`CHUNG_IRON_CANNON`、`ARA_MARTIAL_ARTIST` |
| 其他資料／系統腳本 | **190** | 道具、技能、任務、世界、商店、字串、特效等 |

⚠️ **AISHA 與 RENA 沒有專屬的職業腳本檔**，她們的連段／技能資料併在
`SkillData.lua` / `NewSkillTemplet.lua` 內。重寫時不要假設「一個角色一個檔」。

**`Config_<REGION>_<ENV>.lua` 的完整矩陣**（實測 37 個檔案，`<REGION>_<ENV>` 兩軸）：

```
Config.lua                  ← 不含地區的基底
Config_SERVICE.lua          Config_TEST.lua          Config_INTERNAL.lua      ← 無地區的三個
Config_TW_SERVICE.lua       Config_TW_TEST.lua       Config_TW_INTERNAL.lua
Config_HK_SERVICE.lua       Config_HK_TEST.lua       Config_HK_INTERNAL.lua
Config_JP_SERVICE.lua       Config_JP_OPENTEST.lua   Config_JP_INTERNAL.lua
Config_US_SERVICE.lua       Config_US_TEST.lua       Config_US_INTERNAL.lua
Config_CN_SERVICE.lua       Config_CN_TEST.lua       Config_CN_INTERNAL.lua
Config_BR_SERVICE.lua       Config_BR_OPEN_TEST.lua  Config_BR_INTERNAL.lua
Config_TH_SERVICE.lua       Config_TH_TEST.lua       Config_TH_INTERNAL.lua
Config_ID_SERVICE.lua       Config_ID_OPEN_TEST.lua  Config_ID_INTERNAL.lua
Config_PH_SERVICE.lua       Config_PH_OPEN_TEST.lua  Config_PH_INTERNAL.lua
Config_IN_SERVICE.lua       Config_IN_TEST.lua       Config_IN_INTERNAL.lua
Config_EU.lua               Config_EU_TEST.lua       Config_EU_INTERNAL.lua
```

⇒ **37 個組態檔**（1 基底 + 3 無地區 + 11 地區 × 3）。
注意不一致處：`Config_EU.lua`（無 `_SERVICE`）、`Config_JP/US/BR/ID/PH` 用 `OPENTEST`/`OPEN_TEST`
而非 `TEST` —— 這些是**檔名層級的例外**，用程式生成時必須逐個白名單，不能靠正則推導。
新架構用一份 JSON schema + 環境變數覆蓋，不再需要 37 個檔案。

**`DLG_*.lua` 的再利用**：681 個檔案都是「座標 + 貼圖 + 事件名」的宣告式資料，
**不是可執行的 UI 邏輯**。可以寫一個轉換器把 `DLG_*.lua` → JSON → CSS/DOM，
這 681 個是全套腳本中**唯一能 100% 自動轉換**的部分（見 `09` 的 UI 章節）。

---

## 9. 音效（`CKTDXSound`）

- 載入 `.ogg`（資產庫有 135 個），透過 `DirectShow` / `OggVorbis`。
- `KTDXLIB` 內有 `CKTDXSound`、`CKTDXSoundManager`、`CKTDXSound3D`。
- 3D 音效（`Play3DEffectBGM`）使用距離衰減 + 都卜勒。

**WebGPU 版**：`AudioContext` + `PannerNode`。
Safari 不支援 OGG ⇒ 需 `ffmpeg` 預轉 `.m4a`（見 `04_assets.md` §8）。

---

## 10. 網路層（客戶端側）

| 檔案 | 職責 |
|---|---|
| `X2UDPPacket.h`（1,461 行） | UDP 封包定義（P2P / 房間同步） |
| `X2FrameUDPPack.h` | UDP 打包/解包 |
| `X2ServerPacket.h/.cpp` | TCP 封包收發 |
| `X2ServerEvent.h/.cpp` | 伺服器事件處理分派 |
| `X2SimpleEncryption.h/.cpp` | 封包簡單加密 |

**雙通道**：

| 通道 | 協定 | 用途 |
|---|---|---|
| **TCP** | 自訂長度前綴 + DES 記錄框 | 登入、大廳、商店、DB 操作 |
| **UDP** | 自訂 frame（`USHORT totalLen`） | 戰鬥即時同步（位置、動作） |

戰鬥中每個單位的同步資料是 **`KDYNAMIC_UNIT_USER_SYNC`** 位元欄位集
（`nowState`, `nowAction`, `stateChangeNum`, `PosX/Y/Z`, `lastTouchLineIndex`,
`HP`, `MP`, `EncodedData`, `CannonBall`, `RandomTableIndex`, `HitCount`, `HittedCount`,
`NumOfDeBuff`, `RelativePos`），見 `03_packets.md`。

⇒ **新架構**：WebSocket（TCP 等價）+ WebTransport/WebRTC DataChannel（UDP 等價）。
**必須保留**：位元欄位語意、`stateChangeNum` 遞增規則、`EncodedData` 的 4 個旗標。

---

## 11. 主迴圈

### 11.1 舊架構

```
WinMain
 └─ CKTDXApp::Run
     ├─ PeekMessage → MsgProc
     ├─ CX2Main::OnFrameMove(fTime, fElapsedTime)
     │    ├─ switch (m_pNowState) → m_pNowState->OnFrameMove(...)
     │    ├─ 網路輪詢（TCP/UDP）
     │    └─ 反作弊檢查
     └─ CX2Main::OnFrameRender()
          ├─ m_pNowState->OnFrameRender()
          └─ Present()
```

- `fElapsedTime` 是**未夾限**的實際經過時間（沒有 `min(dt, 1/30)` 之類的保護）。
- 沒有固定時間步長；所有邏輯都是可變 dt。
- 幀率由 `Present` 的 vsync 決定（或無限制）。

### 11.2 WebGPU 版

```ts
// 主迴圈
let last = performance.now();
function frame(now: number) {
  const dt = Math.min((now - last) / 1000, 1 / 20);   // 夾限 50 ms（防跳格）
  last = now;

  input.beginFrame();
  scenes.current.update(dt);        // 邏輯
  net.poll();                       // 收封包 → 事件佇列
  events.flush();                   // 處理事件（可能切場景）

  const enc = device.createCommandEncoder();
  const pass = enc.beginRenderPass({ colorAttachments: [...] });
  scenes.current.render(pass, dt);
  pass.end();
  device.queue.submit([enc.finish()]);

  input.endFrame();
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
```

**關鍵差異**：

| 項目 | DX9 版 | WebGPU 版 |
|---|---|---|
| 時間步長 | 可變且未夾限 | 可變但夾限 50 ms |
| 事件處理時機 | `MsgProc` 隨時插隊 | 幀邊界統一 flush（避免重入） |
| 資源重建 | 裝置遺失時 `OnLostDevice/OnResetDevice` | WebGPU 天然處理（`device.lost` promise） |
| 多螢幕 | 只支援一個 | ResizeObserver 支援任意尺寸 |

---

## 12. 不可移植的部分（必須替換）

| 系統 | 檔案/位置 | 處理方式 |
|---|---|---|
| **HackShield**（AhnLab） | `HShield/`、`SERV_HACKING_TOOL_LIST` 大量 `#ifdef` | 全部丟棄；改為伺服器端統計驗證 |
| **XTRAP** | `XTRAP/` | 同上 |
| **XignCode** | `IGA/` | 同上 |
| **Themida / VMProtect** | `ELSWORD_VIRTUALIZER_START` 巨集 | 丟棄（Web 無需） |
| **Nexon 帳號 / 計費** | `OnlyGlobal/`（JP/ID 等） | 抽象成 `AuthProvider` / `BillingProvider` 介面 |
| **Steam** | `Steamworks/` | 可選整合（`steamworks.js`） |
| **RegKey 儲存** | `RegSetValueEx` 設定 | `localStorage` / IndexedDB |
| **檔案系統路徑** | `C:\...`、`GetPullPath` | 全部走 `KomArchive` 虛擬路徑 |
| **Win32 視窗 | `HWND`、`MsgProc` | DOM / `canvas` |
| **IME（韓文/中文輸入）** | `ImmGetContext` 等 | `compositionstart/update/end` 事件 |
| **多執行緒** | `_beginthreadex`、`CRITICAL_SECTION` | Web Worker + `SharedArrayBuffer`（或單執行緒） |

---

## 13. 重寫策略

### 13.1 分層順序（由下往上）

```
1. 資產層     KomArchive → 解析器（.x / KSM / .tet / .xet / .ess / .ogg）
2. 渲染層     WebGPU device → mesh pipeline → skinning → 卡通+黑邊 → 粒子
3. 場景層     SceneManager → 各 Scene（Village / Dungeon / PvP / Result）
4. 單位層     Unit → GameUnit → GUUser（8 職業）/ GUNPC（AI）
5. 戰鬥層     DamageSystem → BuffSystem → SkillSystem
6. UI 層      HTML overlay + 世界內 sprite UI
7. 網路層     WebSocket（TCP）+ WebTransport（UDP 等價）
```

每一層都可以**獨立運作**（只要有 mock 上層）：渲染層可以用假 mesh 開發，
單位層可以用假網路開發。

### 13.2 第一階段里程碑（可玩 = 能在魯本村走動）

1. 載入 `data000.kom`（或對應村莊 KOM）。
2. 解析 `FieldData.lua` 的 `VMI_RUBEN` → 建出 tile 與邊界。
3. 解析該村莊的 `.x` 地形 mesh → 上傳 GPU。
4. 載入 Elsword 的 KSM + 動畫 → 播放 `USI_WAIT` / `USI_WALK`。
5. 實作 `LineMap` 的線段碰撞 → 能走路、跳、上下平台。
6. 卡通著色 + 黑邊。

### 13.3 第二階段（能打 = 單人副本）

1. UDP 等價通道 + `KDYNAMIC_UNIT_USER_SYNC` 收發。
2. `DamageData` 全套 + `CalcHitDodgePercent`。
3. NPC AI 基礎（`NAT_NORMAL`）。
4. 掉落與結算畫面。

### 13.4 第三階段（能玩 = 完整）

1. PvP / 戰場。
2. 技能樹 / 道具 / 商店 / 任務。
3. 寵物、結婚、公會。

---

## 14. 效能預算（目標）

| 項目 | 目標 |
|---|---|
| 幀率 | 60 fps @ 1080p（中階獨顯） |
| draw call / 幀 | < 800 |
| 頂點 / 幀 | < 2M |
| 記憶體 | < 1.5 GB（含資產快取） |
| 首次可操作（村莊） | < 8 秒（光纖）；< 20 秒（4G） |
| 副本切換 | < 3 秒 |
| `EnterDungeon` → 第一個可渲染幀 | < 1.5 秒 |

**實作重點**：

1. **Instancing**：同種怪物（一個副本內常 10–30 隻）用 instanced draw。
2. **Frustum culling**：用 `SectorID` 的格子做粗剔除。
3. **LOD**：KSM 的 `numFrames` 分層，遠處只畫主體。
4. **紋理圖集**：卡通著色的貼圖多為小圖（128–256 px），合併成 array texture。
5. **骨骼動畫**：palette 用 storage buffer（20 × 64 B = 1,280 B/單位），
   同材質的單位可批次上傳。

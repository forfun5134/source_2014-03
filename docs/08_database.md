# 08 — 資料庫

本卷說明 `DataBase/` 內的 SQL Server 專案、資料表的時間語意、
SP 的位置綁定契約、以及遷移到 PostgreSQL/Prisma 的策略。

---

## 0. 規模與分庫

### 0.1 兩個 SQL Server 專案

```
DataBase/
 ├─ Database2/
 │   ├─ Database1/    "Account" 主庫（220 個 table、395 個 SP、21 個 function、5 個 view）
 │   └─ Database2/    "Game" 遊戲庫（71 個 table、132 個 SP）
 └─ SQL_Project/      散落的 SP 腳本（5 個，`USE [Account]`，2009 年的舊版）
```

⚠️ **`Database1` / `Database2` 不是資料庫名稱**，而是 Visual Studio 的「Database Project」名稱。
實際的資料庫名稱見 §0.2。

### 0.2 實際的資料庫（由 519 個 `.dsn` 統計）

```
DATABASE=Statistics      167 個 DSN   ← 統計（帳號數、上線數、營收）
DATABASE=Account         140          ← 帳號、公會、個人商店、排行
DATABASE=Game01           53          ← 遊戲資料（角色、道具、任務）
DATABASE=ES_BILLING       48          ← 計費
DATABASE=Game10001        20          ← 分區遊戲庫
DATABASE=SMS              16          ← 簡訊
DATABASE=Game06           12
DATABASE=ManagerDB         9          ← GM 工具
DATABASE=Nxcom_ElswordSP   6          ← Nexon 專用
DATABASE=Game102/101/10002/05/03   5 each
DATABASE=Game              5
DATABASE=NetmarbleWarnet   4          ← 印尼網咖
DATABASE=GameEvent         3
DATABASE=Game02            4
DATABASE=ScriptDB          1
```

⇒ **共 22 個 `DATABASE=` 值、519 個 DSN 設定檔**（每個地區 × 環境 × 伺服器組合一個）。

⚠️ **輪次 15 稽核修正**：
- 上方明細少了 `ChatLog`(1) / `Billing`(1) 兩列（原表只列到 `ScriptDB`）。
- `ES_BILLING`(48) 與 `ES_Billing`(1) **大小寫不同但是同一個資料庫**
  （SQL Server 的 `DATABASE=` 值不分大小寫）⇒ **相異資料庫實為 21 個、`DATABASE=` 字面值 22 種。**
- **519 個 `.dsn` 全部含明文 `PWD=`**（先前誤記為 518，`NXWeb.dsn` 也有）。
`Game01` / `Game02` / `Game06` / `Game10001` / `Game10002` / `Game101` / `Game102` 是
**同 schema 的不同「世界」實例**（分服）。

### 0.3 連線資訊（實測）

```ini
[ODBC]
DRIVER=SQL Server
UID=elsword
PWD=x2akstp!@#$
DATABASE=Game01
WSID=ELSSERVER
APP=Microsoft Data Access Components
SERVER=192.168.199.137,7752      ; 內網，非預設埠
Network=DBMSSOCN                 ; TCP/IP
```

⚠️ **密碼以明文存在 519 個檔案中**。遷移時必須全部替換成 secrets。

---

## 1. 三個資料庫的職責

| 資料庫 | 專案 | 職責 |
|---|---|---|
| **Account** | `Database1` | 帳號（`MUser`）、授權（`MUserAuthority`）、公會（`GuildInfo`）、個人商店、排行、活動票券、點數 |
| **Game\<NN\>** | `Database2` | 角色（`GUnit`）、道具（`GItem`）、技能（`GSkill`）、任務（`GQuests`）、好友、排行榜（`GRank_*`） |
| **Statistics** | （無專案） | 統計：`uservalue`、`StatPlayTime`、`StatModeCount`、`TotalConnectUsers` |
| **ES_BILLING** | （無專案） | 計費交易 |
| **SMS** | （無專案） | 簡訊門號與發送紀錄 |
| **ManagerDB** | （無專案） | GM 工具 |
| **ScriptDB** | （無專案） | 腳本版本（`SERV_CHANGE_EVENT_INFO_SCRIPT_TO_DB`） |

⇒ **`Statistics` / `ES_BILLING` / `SMS` / `ManagerDB` / `ScriptDB` 的 schema 不在倉庫中**（只有 DSN 指向它們）。

---

## 2. 命名慣例（極重要）

### 2.1 表名前綴

| 前綴 | 意義 | 例子 |
|---|---|---|
| `M*` | **M**aster / 帳號層 | `MUser`, `MUserAuthority`, `MInternalID` |
| `G*` | **G**ame / 角色層 | `GUnit`, `GItem`, `GSkill`, `GQuests` |
| `C*` | **C**ash / 現金 | `CashItemList`, `CashItemDetailList` |
| `P*` | **P**romotion / 活動 | `CPPromotion`, `CPDailyCount` |
| `E*` | **E**vent | `EventLottoB/N/P/R/U`, `ESanta*` |
| `S*` | **S**tatistics | `StatPlayTime`, `StatModeCount` |
| `T*` | **T**ool / 時間 | `TCGTitleCollection`, `TDNDataNo`, `TEGTimerEvent*` |
| `W*` | **W**eb / 外部 | `WebEventCoupon`, `WIItem`, `WISupplier` |
| `DQST*` | DB **Qu**eue **St**atistics | `DQSTDbQueue` |
| `FH*` | **F**riend **H**istory | `FHInviteInfo`, `FHInviteUser` |
| `Indigo*` | 特定活動（Indigo Island） | `IndigoBesta`, `IndigoRank` |
| `GRank_*` | 排行（Game 庫） | `GRank_Elsword`, `GRank_Aisha`, `GRank_Arcade` |

**SP 前綴**（`dbo.<prefix>_<table>_<verb>`）：

| 前綴 | 意義 |
|---|---|
| `gup_` | **G**ame **up**date（Game 庫的 CRUD） |
| `lup_` | **L**og **up**date |
| `mup_` | **M**aster（Account 庫）**up**date |
| `P_G*` | **P**rocedure **G**ame（新版，`SERV_ALL_RENEWAL_SP`） |
| `P_L*` / `P_M*` | 新版 Log / Master |
| `AAA_` / `BIGA_` / `CGGA_` / `CGDB_` / `CMG_` / `CSGA_` / `CSDB_` / `CMD_` / `PIGA_` / `MGG_` | **舊版**（2007–2008 的命名，已逐步淘汰但仍在用） |

⚠️ **新舊 SP 並存**：同一個功能常有兩份（`gup_create_unit` 與 `P_GUnit_INS`），
由 `#ifdef SERV_ALL_RENEWAL_SP` 在**呼叫端**選擇。這是最大的遷移陷阱：
**必須確認哪一個是「線上實際使用的」**。

```cpp
#ifdef SERV_ALL_RENEWAL_SP
    DO_QUERY( L"exec dbo.P_GUnit_INS", ... );
#else
    DO_QUERY( L"exec dbo.gup_create_unit", ... );
#endif
```

⇒ **以 `ServerDefine.h` 的實際 `#define` 為準**（見 §10）。

---

## 3. 核心表結構

### 3.1 帳號層（Account）

⚠️ **`MUser` / `MUserAuthority` / `MUserSkillOption` / `MInternalID` / `userauthlevel`
的 DDL 不在倉庫中**（`Database1` 專案只含 216 張表的 `.sql`，帳號主表不在其中；
只有 `SQL_Project/` 的 5 個 SP 腳本以 `USE [Account]` 引用它們）。

下表是**由 `mup_auth_user` / `mup_create_user` 的欄位引用與 INSERT 語句反推**的結構，
欄位型別以 SP 的參數宣告與隱含轉換為依據，**不是官方 DDL**：

```sql
-- 反推（非官方 DDL，見上方警告）
CREATE TABLE [dbo].[MUser] (
    [UserUID]      bigint IDENTITY,     -- 主鍵
    [UserID]       nvarchar(20),
    [Password]     nvarchar(20),
    [UserName]     nvarchar(16),
    [RegDate]      smalldatetime,
    [DelDate]      smalldatetime,
    [PlayGuide]    bit,
    [GuestUser]    bit,
    [Age]          int,
    [Deleted]      bit,                 -- 由 RegDate/DelDate 推導
    [IsRecommend]  bit,
    [PublisherSN]  int
);
```

⚠️ **`Password nvarchar(20)` 是明文**（`mup_auth_user` 直接 `@strPassword_ <> @strPassword` 比對）。
遷移時必須：
1. 加一欄 `password_hash`（bcrypt/argon2）。
2. 首次登入時「明文驗證 → 立刻改寫成 hash」（漸進式遷移）。
3. 最終移除明文欄。

另外 `uservalue`（Statistics 庫）記錄整體營運指標：

```sql
CREATE TABLE [dbo].[uservalue] (
    [Date] datetime, [MaxUser] int, [AvgUser] int,
    [WeeklyAvgUser] int, [MonthlyAvgUser] int, [MaxTime] datetime,
    [NumRegUsers] int, [NumUniqueUsers] int, [TotalUser] int
);
```

### 3.2 角色層（Game）

```sql
CREATE TABLE [dbo].[GUnit] (
    [UnitUID]      bigint   IDENTITY(1,1) NOT NULL,   -- 角色唯一 ID
    [UserUID]      bigint   NOT NULL,                 -- → MUser
    [UnitClass]    tinyint  NOT NULL,                 -- UNIT_CLASS（1–122）
    [Exp]          int      NOT NULL,                 -- 注意：int，不是 bigint！
    [Level]        tinyint  NOT NULL,
    [GamePoint]    int      NOT NULL,                 -- ED（遊戲幣）
    [VSPoint]      int      NOT NULL,                 -- PvP 點數
    [VSPointMax]   int      NULL,
    [BaseHP]       smallint NOT NULL,                 -- ⚠️ smallint（最大 32767）
    [AtkPhysic]    tinyint  NOT NULL,                 -- ⚠️ tinyint（最大 255）
    [AtkMagic]     tinyint  NOT NULL,
    [DefPhysic]    tinyint  NOT NULL,
    [DefMagic]     tinyint  NOT NULL,
    [SPoint]       int      NOT NULL,                 -- 技能點
    [Win]          int      NOT NULL,
    [Lose]         int      NOT NULL,
    [Seceder]      int      NOT NULL,
    [RegDate]      smalldatetime NOT NULL,
    [DelDate]      smalldatetime NOT NULL,
    [LastDate]     smalldatetime NOT NULL,
    [LastPosition] int      NOT NULL,                 -- 最後所在（20000 = 村莊）
    [PlayDayCnt]   int      NOT NULL,
    [LoginCount]   int      NOT NULL,
    [Deleted] AS (CASE [RegDate] WHEN [DelDate] THEN (0) ELSE (1) END)
);
```

**三個重大發現**：

#### (1) `BaseHP smallint` 與 `AtkPhysic tinyint` 遠小於客戶端數值

`StatTable.lua` 的 `SetUnitStat(1, 30, {AtkPhysic=655, HP=60,187.5})` —— **655 超過 255**，
**60,187 超過 32,767**。

⇒ **`GUnit` 的 `AtkPhysic` / `BaseHP` 不是「實際能力值」，而是「裝備前的基礎值」或「已廢棄欄位」**。
實際戰鬥數值由 `StatTable.lua` + 裝備 + 等級**即時計算**，不存 DB。

**驗證**：`gup_update_unit_info` 的參數（見 §4.1）不含 Atk/Def，
而 `gup_update_Attribute` / `gup_update_Enchant` / `gup_update_Socket` 才更新戰鬥相關欄位。

⇒ **新架構**：`GUnit` 保留這 5 個欄位以維持相容（舊程式仍會讀），
但**戰鬥公式完全不使用它們**（用 `StatTable` + 裝備）。

#### (2) `Exp int` 而非 `bigint`

`fnLevelToExp(75) = 1,865,394,200`（18.6 億）—— 接近 `int` 上限（21.47 億）。
累計經驗在 Lv.76 就會**溢位**。

⚠️ 這是**真實的 bug**（2014 年的等級上限 65，還沒炸）。
新架構必須用 `bigint`，但**必須處理「舊資料的負值 Exp」**（溢位後變成負數的帳號）。

#### (3) `Deleted` 是計算欄位

```sql
[Deleted] AS (CASE [RegDate] WHEN [DelDate] THEN (0) ELSE (1) END)
```

⇒ **軟刪除的語意**：`RegDate == DelDate` 表示「活著」，不相等表示「已刪除（`DelDate` 是刪除時間）」。
新架構要用同樣語意，否則舊程式的 `WHERE Deleted = 0` 會抓錯資料。

### 3.3 道具

```sql
CREATE TABLE [dbo].[GItem] (
    [ItemUID]           bigint IDENTITY(1,1) NOT NULL,
    [UnitUID]           bigint NOT NULL,
    [ItemID]            int    NOT NULL,       -- 道具樣板 ID（3984 個）
    [InventoryCategory] tinyint NOT NULL,
    [SlotID]            tinyint NOT NULL,
    [RegDate]           smalldatetime NOT NULL,
    [DelDate]           smalldatetime NOT NULL,
    [Deleted] AS (CASE [RegDate] WHEN [DelDate] THEN (0) ELSE (1) END)
);
```

**道具的「屬性」不在 `GItem`**，而是另一組表：

| 表 | 內容 |
|---|---|
| `GItemAttribute` | 附加屬性（附魔的屬性值） |
| `GItemEnchant` | 強化等級 |
| `GItemSocket` | 鑲嵌石 |
| `GItemEndurance` | 耐久度 |
| `GItemPeriod` | 期限道具的到期時間 |
| `GItemQuantity` | 數量（堆疊） |
| `GItemCode` | 唯一序號（`ItemUID` 之外的玩家可見編號） |
| `GItemInventorySize` | 背包擴充格數 |
| `GItemWishList` | 願望清單 |
| `GItemToolHistory` | GM 工具操作紀錄 |
| `GStrongItem` / `GStrongItemInfo` / `GStrongItemLog` | 強化（另一套，較新） |

⇒ **一件道具在 DB 中可能跨越 6–8 張表**。這是「一列一物件」關聯式設計的極限。

**新架構建議**：把「道具」做成一個 `jsonb` 欄位（`{ attributes, enchant, sockets, ... }`）
+ 幾個常用欄位獨立（`ItemID`, `SlotID`, `Category`）以便索引。
但**必須保留舊表的讀寫**（相容層）。

### 3.4 技能與任務

| 表 | 內容 |
|---|---|
| `GSkill` / `GSkillCode` / `GSkillSlot` / `GSkillSlot2` | 已學技能、技能欄位（兩套） |
| `STGSkillTreeGroup` / `STGSkillTreeID` / `STGSkillTreeSP` / `STGSkillTreeSet` / `STGSkillTreeSetEquip` / `STLSkillTreeID` / `STLSkillTreeSP` | 技能樹（`STG` = Static Game，`STL` = Static Log？） |
| `GQuestCode` / `GQuests` / `GQuests_Complete` / `GQuests_Repeat` | 任務（進行中 / 已完成 / 可重複） |
| `GDungeonClear` / `GDungeonCode` | 副本通關紀錄 |
| `GTitle_Complete` / `GTitle_Mission` / `TCGTitleCollection*` | 稱號 |
| `GTutor` / `gup_get_tutor` | 教學進度 |
| `GTrainingCenter` | 訓練場 |
| `GSpirit` | 精靈（共鳴） |

### 3.5 排行（`GRank_*`）

```
GRank_              GRank_Old
GRank_Elsword       GRank_Elsword_Old
GRank_Aisha         GRank_Aisha_Old
GRank_Rena         GRank_Rena_Old
GRank_Arcade        GRank_Arcade_Server
```

⇒ 每個角色一個表（歷史遺留），且都有 `_Old` 版本（上一季）。

**新架構**：一張 `rankings` 表 + `(season, character, mode)` 複合鍵。

### 3.6 活動表（數量最多）

`EventLottoB/N/P/R/U`、`ESanta*`（9 張）、`Indigo*`（7 張）、`WebEventCoupon*`、
`ComicBookCoupon*`、`GPointBag*`（8 張）、`GMSMissionSystem*`（4 張）…

⇒ **每個活動一套表**，活動結束後表仍留著。
新架構應有通用的 `events` / `event_participations` / `event_rewards`。

---

## 3.9 ⚠️ 呼叫端 × 定義對撞（輪次 12 實測）

這是本卷先前**完全沒有做過**的核對：把 31 個 `*DBThread.cpp` 裡的 `exec dbo.*`,
逐一對到 `DataBase/Database2/` 的 SP 定義檔，**並且用 TWHK 的 `#ifdef` profile 過濾掉死分支**。

### 3.9.1 三個層級的數字（先分清楚，別混用）

| 指標 | 數量 |
|---|---|
| `exec dbo.*` **呼叫點**（原始碼，含所有 `#ifdef` 分支） | **2,007** |
| `exec dbo.*` **相異 SP 名**（原始碼） | **1,194** |
| ⬆ 以 **TWHK profile 過濾後**的活呼叫點 | **715** |
| ⬆ 以 **TWHK profile 過濾後**的活 SP 名 | **489** |
| **SP 定義檔**（`.proc.sql`） | **527**（Database1 395 + Database2 132） |
| 表定義檔 | **291**（Database1 220 + Database2 71） |
| 呼叫點集中的檔案 | 31 個 `*DBThread.cpp` |

**呼叫點分佈（前 5，原始碼）**：

| 檔案 | `exec dbo.*` |
|---|---|
| `GameServer/GSGameDBThread.cpp` | **858** |
| `GameServer/GSLogDBThread.cpp` | 279 |
| `GameServer/GSAccountDBThread.cpp` | 162 |
| `LoginServer/LoginGameDBThread.cpp` | 144 |
| `CenterServer/CnLogDBThread.cpp` | 95 |

### 3.9.2 ⚠️ 定義只覆蓋活呼叫的 **11%**

TWHK profile（`SERV_COUNTRY_TWHK`）下對撞：

| 結果 | 數量 |
|---|---|
| 活呼叫 **∩** 定義 | **53** |
| 活呼叫、**無定義** | **436**（佔 89.2%） |
| 有定義、**不在活路徑** | **474** |

**依前綴看（TWHK 活路徑）**：

| 前綴 | 活呼叫點 | 活 SP 名 | 有定義 | **無定義** |
|---|---|---|---|---|
| **`P_`** | 346 | **249** | **0** | **249** |
| `gup_` | 261 | 159 | 53 | 106 |
| `mup_` | 63 | 43 | 0 | 43 |
| `EBP_` | 25 | 20 | 0 | 20 |
| `lup_` | 11 | 9 | 0 | 9 |
| `up_` | 0 | 0 | 128 | — |

**（原始碼不分 profile 的話）**：`P_` 1,277 點 / 778 名 / **0 定義**；
`gup_` 391 / 195 / 148；`lup_` 160 / 94 / 3；`mup_` 90 / 55 / 0；`EBP_` 34 / 25 / 0。

⇒ **兩個方向都是問題**：
- **`P_` 系列在 repo 內完全沒有定義檔**，卻是 TWHK 活路徑上最多的一族（249 個名字）。
- **`up_` 有 128 個定義，活路徑一次都沒被呼叫** —— 全部是被 `gup_` 取代的舊版。

⇒ **`DataBase/Database2/` 不是完整 schema，只是 `gup_` / `up_` 的一部分。**
把它當「權威」會嚴重誤判。

### 3.9.3 ⚠️ `#ifdef` 決定「哪一支 SP 是活的」——本卷最容易出錯的地方

**實測的 profile 狀態（TWHK）**：

| 旗標 | 定義位置 | TWHK |
|---|---|---|
| `SERV_RENEWAL_SP` | `ServerDefine_Global.h:167` | **ON** |
| `SERV_ALL_RENEWAL_SP` | `ServerDefine_IN.h:199`（**只有內測版**） | **off** |
| `SERV_LUP_SP` | 未定義 | off |

⇒ **TW/HK 用的是 `SERV_RENEWAL_SP` 開、`SERV_ALL_RENEWAL_SP` 關**的組合。
⇒ **IN（內測）版才是全 `P_` 化**；TWHK 有 **931 個呼叫點（569 個 SP 名）**
   落在死分支裡，**沒有被編進 TWHK 執行檔**。

典型三層結構（`GSLogDBThread.cpp:1051`）：

```cpp
#ifdef SERV_RENEWAL_SP            // TWHK: 成立
#ifdef SERV_ALL_RENEWAL_SP        // TWHK: 不成立
    DO_QUERY( L"exec dbo.P_LServerList_UPD_Enable", ... );   // ← IN 版才走
#else //SERV_ALL_RENEWAL_SP
    DO_QUERY( L"exec dbo.P_LServerList_UPD", ... );          // ← TWHK 走這支
#endif
#endif
```

⚠️ **這代表「熱點 SP 排行」在不同 profile 下完全不同**：

| SP | 原始碼 | TWHK 活 |
|---|---|---|
| `P_GPost_INS` | 15 | **0**（死） |
| `P_GSkill_New_MER` | 13 | **0**（死） |
| `P_LServerList_UPD_Enable` | 11 | **0**（死） |
| `P_LServerList_UPD` | 11 | **11**（活） |
| `P_ReleaseTick_SEL` | 18 | **8** |
| `P_QueryStats_INS` | 18 | **5** |

⇒ **重寫的優先序必須用「活路徑」排序，不能用原始碼字面次數排序。**

### 3.9.4 ⚠️ 參數是「printf 字串拼接」，不是繫結參數

所有 SP 呼叫都走這個巨集（`KncWX2Server/Common/SubThread.h:86`）：

```cpp
#define DO_QUERY(query,argtype,arg)                                        \
{                                                                          \
    std::wstring wstrQuery;                                                \
    try { wstrQuery = boost::str( boost::wformat( query L" " argtype ) arg ); } \
    catch (const boost::io::format_error& e) { ... goto end_proc; }        \
    KSPProfileHelper Helper( m_kProfiler, query );                         \
    if( !m_kODBC.Query( wstrQuery ) ) { ... goto end_proc; }               \
}
```

呼叫端（`LoginGameDBThread.cpp:1160`）：

```cpp
DO_QUERY( L"exec dbo.P_GGuild_BBS_INS", L"%d, N\\'%s\\', %d",
        % kPacket_.m_iGuildUID
        % kPacket_.m_wstrAdMessage     // ← 直接進 SQL
        % kPacket_.m_sPeriod );
```

⇒ **不是 `SQLBindParameter`，是把整句 SQL 拼成一個 `wstring` 再 `SQLExecDirect`。**
⇒ 引號 `N'...'` 是**手寫在格式字串裡**的，不是驅動程式加的。
⇒ **`%s` 內容若含 `'` 就直接跳脫字串邊界。**

**`%s` 參數統計（原始碼 1,711 個 `DO_QUERY(exec dbo.*)`）**：

| 指標 | 數量 |
|---|---|
| 格式字串含 `%s` | **507** |
| 單一呼叫最多 `%s` | 3（`P_AConnectLog_INS`） |

**按檔案看「有沒有消毒」**（檔案內是否出現 `RemoveInvalidMark` / `IsInvalidMarkIn`）：

| 檔案 | `%s` 數 | 有消毒 |
|---|---|---|
| `GSGameDBThread.cpp` | **173** | ❌ |
| `GSLogDBThread.cpp` | **76** | ❌ |
| `GSAccountDBThread.cpp` | 56 | ✅ |
| `LoginLogDBThread.cpp` | **36** | ❌ |
| `LoginGameDBThread.cpp` | **30** | ❌ |
| `CnLogDBThread.cpp` | 26 | ✅ |
| `ChannelAccountDBThread.cpp` | 25 | ✅ |
| `GlobalLogDBThread.cpp` | **24** | ❌ |
| `LoginAccountDBThread.cpp` | **22** | ❌ |
| `ChannelLogDBThread.cpp` | **14** | ❌ |
| 其餘 ~10 檔 | ~25 | 混合 |
| **合計** | **507** | 有 107 / **無 400（79%）** |

⇒ 注意：這只是「**檔案內出現過**消毒函式」的粗略指標，函式層級仍有漏用。

### 3.9.5 ⚠️ 消毒函式本身會破壞資料（比沒消毒更陰險）

`KODBC::RemoveInvalidMark`（`KncWX2Server/Common/ODBC/Odbc.cpp:1300`）：

```cpp
void KODBC::RemoveInvalidMark( IN OUT std::wstring& strData )
{
    for( int i = 0; i < NUM_ELEMENTS( g_szInvalidMark ); i++ )
        boost::replace_all( strData, g_szInvalidMark[i], L"*" );   // 換成 '*'
}
```

而 `g_szInvalidMark[]`（`Odbc.cpp:1132`）**包含一般空格與全形空格**：

```cpp
static const wchar_t* g_szInvalidMark[] = {
    L"'",  L"\"",  L";",  L"--",
    L" ",        // ← 一般空格
    L"\u3000",   // 全形空格
    L"\t",  L",",  L"`",
    L"^",  L"&",  L"*",  L"+",  L"=",  L"|",  L"{",  L"}",  L":",  L"?",  L"<",  L">",  L"\u00B7",
};
```

⇒ **`RemoveInvalidMark` 會把每一個空格換成 `*`。**
⇒ 有消毒的 107 個站點，寫進 DB 的字串是「**空格全變星號**」的版本。
⇒ 沒消毒的 400 個站點，**空格保留但引號沒擋**。
⇒ **同一欄位在不同寫入路徑下有兩種格式** ⇒ 「看起來有防護、其實是資料損毀」。

**重寫對策**：

| 項目 | 舊 | 新 |
|---|---|---|
| 參數傳遞 | `boost::wformat` 拼字串 | **繫結參數**（`$1`/`?`） |
| 引號 | 手寫 `N'%s'` | 驅動程式負責 |
| 消毒 | `RemoveInvalidMark`（含空格） | **只檢查長度/控制字元，不改內容** |
| 驗證 | 無 | `CHECK` 約束 + 應用層 schema |

### 3.9.6 重寫前的必要動作：把 SP 從執行中的資料庫撈出來

```sql
-- 1. 全量匯出（含 P_ 系列）
SELECT o.name, m.definition
FROM   sys.sql_modules m JOIN sys.objects o ON o.object_id = m.object_id
WHERE  o.type = 'P';

-- 2. 逐支取參數合約
EXEC sp_helptext 'dbo.P_GGuild_BBS_INS';
```

⇒ `DB_Backup/*`（`DB_080326` / `DB_080424`）是 **SQL Server TAPE 備份映像**
（`od` 前 4 bytes = `TAPE`），**不是可解析的 SQL**，不能當 schema 來源（見 §6）。
⇒ 最低限度：以**呼叫端的格式字串**反推每支 `P_*` 的 signature（position-bound，見 §4）。

## 3.10 SP 合約反推（輪次 13 實測）—— 沒有定義檔時唯一的辦法

§3.9.2 已證明 **436 個活 SP 在 repo 內沒有定義**。本節是把它們**從呼叫端反推**成可用合約的結果，
以及過程中抓到的 3 個**真 bug**。

### 3.10.1 反推的資料來源與可達精度

| 合約要素 | 來源 | 可達精度 |
|---|---|---|
| SP 名稱 | `DO_QUERY` 第 1 個字面量 | ✅ 完全 |
| **參數個數** | 格式字串的 `%` 轉換數 | ✅ **98.9%**（695/703） |
| **參數順序** | `%` 運算子鏈的順序 | ✅ 完全 |
| **參數型別** | `%d`（整數）/ `%s`（字串） | ⚠️ 只能分兩類；`__int64` 也是 `%d` |
| 參數名稱 | 只有手寫 `// @xxx` 註解時才有 | ❌ 多數沒有 |
| **輸出欄位數** | 後續 `FETCH_DATA(... >> ...)` 的 `>>` 個數 | ✅ 完全 |
| 輸出欄位型別 | `>>` 的目標變數 C++ 型別 | ✅ 完全 |
| 輸出欄位名 | 無（SELECT 的欄名在 SP 內） | ❌ |
| OUTPUT 參數 | 只能靠「回傳第 1 欄常是 `iOK`」推測 | ⚠️ 弱 |

**解析方法**（`/tmp/extract.py` 的邏輯，可重跑）：

1. 逐檔掃 `#ifdef` 堆疊，用 **TWHK profile** 判定每行死活
2. 抓 `DO_QUERY[A-Z_]*\(\s*L"exec dbo\.(SP)"\s*(,\s*L"(fmt)")?`
3. 續行收集：**括號未平衡**或**下一行以 `%` 開頭**就併入
4. 以 `%` 切開後，先剝掉 `//` 註解（註解裡常有 `@iSoket1 smallint` 這種寶貴資訊），
   再截到第一個頂層逗號
5. 往後 60 行找 `FETCH_DATA`，抓所有 `>>`

### 3.10.2 三種呼叫巨集（不是只有 `DO_QUERY`）

| 巨集 | 位置 | 用途 | 呼叫點 |
|---|---|---|---|
| `DO_QUERY(query, argtype, arg)` | `SubThread.h:86` | 有參數、有 profiler | **1,793** |
| `DO_QUERY_NO_ARG(query)` | `SubThread.h:105` | **無參數**或已拼好的字串 | **106** |
| `DO_QUERY_NO_PROFILE(query, argtype, arg)` | `SubThread.h:124` | 有參數、不計 profiler | **90** |

⚠️ **`DO_QUERY_NO_ARG` 有兩種完全不同的用法**：
- `DO_QUERY_NO_ARG( L"exec dbo.lup_get_event" )` —— 真的沒參數
- `DO_QUERY_NO_ARG( wstrQuerySP.c_str() )` —— **執行期才拼出來的長字串**，
  反推器看不到格式字串（例如 `CnGameDBThread.cpp:440-514` 的交易 SP）

另有 **2 處**用 `DO_QUERY( L"exec dbo.XXX" )` **完全不帶第二參數**
（`GSScriptDBThread.cpp:170,190`，即 `P_ReleaseTick_SEL` / `P_SStringFilter_SEL`）。

### 3.10.3 ✅ 一個反直覺的好消息：參數完全一致

| 檢查 | 結果 |
|---|---|
| 有 **2 種以上**格式字串簽名的 SP | **4 / 483** |
| 其中簽名差異**只是空白** | 2 |
| 簽名差異**只是最後一個常數**（`0`/`1`） | 1（`P_LServerList_UPD`） |
| 簽名差異**參數個數不同** | **1**（`gup_insert_item`，有 `#ifdef` 解釋） |

⇒ **在同一個 `#ifdef` profile 內，所有呼叫點的參數順序與個數都一致。**
⇒ 這是因為 SP 是**位置綁定**的（§4），參數錯位會立刻炸掉，所以歷史上是靠紀律維持的。
⇒ 對重寫的意義：**反推出的 signature 可信度高**，不需要擔心「同一支 SP 多種用法」。

### 3.10.4 三個真 bug（反推過程發現，先前各卷都沒抓到）

#### bug 1 — `P_GSkill_New_UPD` 格式字串漏逗號（**活路徑**）

```cpp
// GSGameDBThread.cpp:11658  與  16226
DO_QUERY( L"exec dbo.P_GSkill_New_UPD", L"%d, %d, %d, %d %d",
        % kPacket_.m_iUnitUID
        % kPacket_.m_iSkillID
        % kPacket_.m_iSkillLevel
        % kPacket_.m_iCSPoint
        % kPacket_.m_iActiveSkillPageNumber );
```

⇒ 實際送到 SQL Server 的是 `exec dbo.P_GSkill_New_UPD 123, 45, 3, 7 9`
⇒ **`7 9` 解析失敗**（`Incorrect syntax near '9'`）
⇒ `m_kODBC.Query()` 回 false ⇒ `START_LOG` ⇒ **`goto end_proc`**，技能更新**靜默失效**
⇒ 同一支 SP 另外 **5 處**寫法正確（`%d, %d, %d, %d, %d`）⇒ 純粹是複製貼上漏字
⇒ 觸發條件：`SERV_SKILL_PAGE_SYSTEM`（`ServerDefine.h:4314`，**TWHK 開啟**）
   且 `SERV_ALL_RENEWAL_SP` 關閉（**TWHK 正是如此**）⇒ **2 個站點在 TWHK 全部活著**

#### bug 2 — `EBP_BuyCashItemTake_SET` 兩條路徑參數個數不同（活路徑）

```cpp
// GSBillingDBThread.cpp:790  4 個參數
DO_QUERY_NO_PROFILE( L"exec dbo.EBP_BuyCashItemTake_SET", L"%d, %d, %d, %d",
    % iTransNo % iUserUID % iServerGroupID % iUnitUID );

// GSBillingDBThread.cpp:839  5 個參數（SERV_GLOBAL_CASH_PACKAGE）
DO_QUERY_NO_PROFILE( L"exec dbo.EBP_BuyCashItemTake_SET", L"%d, %d, %d, %d, %d",
    % iTransNo % iUserUID % iServerGroupID % iUnitUID % iProductPackageNUM );
```

⇒ **同一支 SP 被兩種 arity 呼叫**。SP 若定義了 `@iProductPackageNUM`（第 5 個）而無預設值，
　則第一條路徑必定失敗；若有預設值，則第一條路徑會把 package 記成預設值。
⇒ **兩種情況都是錯的**，差別只在「失敗」或「記錯」。
⇒ `SERV_GLOBAL_CASH_PACKAGE` 在 `ServerDefine.h:4618`（`SERV_GLOBAL_COMMON` 區塊，**TWHK 開啟**）
⇒ **TWHK 兩條路徑都活著。**

#### bug 3 — `RemoveInvalidMark` 已被套用過的字串被重複消毒（真 bug，見 §3.9.5）

`RemoveInvalidMark` 是**原地修改**（`IN OUT std::wstring&`），對呼叫端可見：
被消毒過的字串若再流進另一條寫入路徑，會**被消毒第二次**（第一次的 `*` 不會變，但空格已經沒了）。
⇒ 加上 §3.9.5 的「空格→`*`」，等於**公會公告、聊天訊息、信件內容的空格在部分路徑下永久消失**。

### 3.10.5 反推結果：26 支高頻活 SP 的合約

（`sites` = TWHK 活呼叫點數；`cols` = 可由 `FETCH_DATA` 觀測到的輸出欄位數）

| SP | sites | 參數格式字串 | cols | 主要呼叫檔 |
|---|---|---|---|---|
| `P_LServerList_UPD` | 11 | `%d, %d, 1` / `%d, %d, 0` | 10 | Channel/Cn/GS/Global/Login LogDBThread |
| `P_ReleaseTick_SEL` | 8 | `%d`（另 2 處無參數） | 5 | Channel/Cn/GS LogDBThread |
| `gup_get_unit_uid` | 8 | `N\'%s\'` | 8 | GS/Global/Login GameDBThread |
| `gup_insert_post_item` | 8 | `%d, %d, %d, %d, %d, N\'%s\'` | 9 | GS/Login GameDBThread |
| `gup_update_item_seal` | 7 | `%d, %d` | 0 | Cn/GS GameDBThread |
| `P_GSkill_New_UPD` | 7 | `%d, %d, %d, %d, %d`（2 處漏逗號） | 0 | GSGameDBThread |
| `gup_update_guild_skill_point` | 6 | `%d, %d` | 8 | GS/Login GameDBThread |
| `gup_insert_querystats` | 5 | `N\'%s\', %d ×6` | 0 | Cn/GS/GSRelay GameDBThread |
| `gup_update_item` | 5 | `%d, %d, %d, %d` | 0 | Cn/GS GameDBThread |
| `P_GCouple_Info_INT_UPD` | 5 | `%d, %d, %d, N\'%s\', N\'%s\', %d` | 0 | Cn/GS GameDBThread |
| `P_QueryStats_INS` | 5 | `%d, N\'%s\', %d ×6` | 0 | Channel/Cn/GS LogDBThread |
| `P_LServerList_Verify_On_SEL` | 5 | `%d, %d, N\'%s\'` | **30** | Channel/Cn/GS LogDBThread |
| `P_LServerSimLayerTickLog_INS` | 5 | `%d, %d, %d, %d, N\'%s\', N\'%s\'` | 7 | Channel/Cn/GS LogDBThread |
| `P_LServer_ErrorLog_INS` | 5 | `%d, N\'%s\', N\'%s\', N\'%s\', %d, N\'%s\'` | 6 | Channel/Cn/GS LogDBThread |
| `mup_update_user_otp` | 5 | `%d, N\'%s\'` | 1 | Channel/Login AccountDBThread |
| `gup_get_unit_info_by_unituid` | 5 | `%d` | **34** | GSGameDBThread, GSGameDBThread2nd |
| `gup_check_nickname` | 5 | `N\'%s\'` | 0 | GSGameDBThread, GSGameDBThread2nd |
| `P_GItemSocket_SET` | 4 | `%d ×8` | 0 | Cn/GS GameDBThread |
| `mup_insert_querystats` | 4 | `N\'%s\', %d ×6` | 0 | Channel/GS/Global AccountDBThread |
| `P_LChannelList_SEL` | 4 | `%d` | 14 | Channel/GS LogDBThread, GSLogDBThread2nd |
| `P_LChannelReward_SEL` | 4 | `%d, %d` | 4 | Channel/GS LogDBThread, GSLogDBThread2nd |
| `gup_update_title_hang` | 4 | `%d, %d, %d` | 5 | GSGameDBThread |
| `gup_get_my_guild_info` | 4 | `%d` | 2 | GSGameDBThread, GSGameDBThread2nd |
| `gup_insert_unsealed_skill` | 4 | `%d, %d` | 0 | GSGameDBThread |
| `gup_update_Attribute` | 4 | `%d, %d, %d, %d` | 0 | GSGameDBThread |
| `gup_get_guild_info` | 4 | `%d` | 15 | GS/Login GameDBThread |

**規模統計（TWHK 活路徑）**：

| 指標 | 數量 |
|---|---|
| 活呼叫記錄 | **703** |
| 相異 SP | **483** |
| 參數個數可反推 | 695 / 703（**98.9%**） |
| 有可觀測輸出欄位 | **226 / 483（46.8%）** |
| 完全無參數 | 106（`DO_QUERY_NO_ARG`） |

### 3.10.6 ⚠️ 型別的致命陷阱：`UidType` 是 `__int64`，但格式字串用 `%d`

```cpp
// KncWX2Server/Common/KncUidType.h:3
typedef __int64 UidType;
```

- **`%I64d` 在整個 `KncWX2Server/` 出現 0 次**
- `%d` 出現 **7,567** 次
- `static_cast<int>` 出現 1,158 次（很多就是為了把 `UidType` 塞進 `%d`）

而 `boost::wformat` 對型別不符**預設不拋 `format_error`**（除非開 `BOOST_FORMAT_...` 檢查），
所以 `__int64` 傳給 `%d` 是 **UB / 截斷**，不是明確錯誤。

⇒ **反推時「`%d` = 32-bit」這個假設不成立**：必須回看變數宣告。
⇒ 尤其 **`m_iUnitUID` / `m_iItemUID` / `m_iUserUID` 都是 `UidType`（64-bit）**，
   寫進 SP 時可能已被截斷成 32-bit。
⇒ **這是重寫時最容易「照抄然後資料壞掉」的一點**（與 §7.2.1 的三個型別陷阱並列）。

### 3.10.7 反推器不可達的部分（重寫時必須另外處理）

| 項目 | 為何不可達 | 對策 |
|---|---|---|
| `P_` 系列 SP 本體 | 無定義檔 | 從執行中 DB 匯出（§3.9.6） |
| `DO_QUERY_NO_ARG( wstrQuerySP )` | 執行期拼接 | 手動逐案讀（`CnGameDBThread.cpp:440-514` 等） |
| 輸出欄位名 | `FETCH_DATA` 只有變數名 | 需執行中 DB 的 `sys.dm_exec_describe_first_result_set` |
| OUTPUT 參數 | 巨集把整句當 query | 從 `BeginFetch()` 後的第 1 欄慣例推測 |
| 參數的 SQL 型別 | 格式字串只有 `d`/`s` | 從 C++ 變數型別反推（見 §3.10.6 陷阱） |

⇒ **結論：反推可以重建「呼叫契約」（誰呼叫、幾個參數、什麼順序、回傳幾欄），
但無法重建「SP 內部邏輯」。DB 層重寫的前置作業仍然是 §3.9.6 的匯出動作。**

### 3.11 交易邊界：**根本不在客戶端**

這一節只有一個結論，但它決定 §4 之後所有設計：

| 檢查項 | 結果 | 位置 |
|---|---|---|
| `BeginTrans` / `CommitTrans` / `RollbackTrans` | **0** | 全 `KncWX2Server/` |
| `SQLEndTran` / `SQLTransact` | **0** | 全 `KncWX2Server/` |
| `SQLSetConnectAttr`（含 `SQL_AUTOCOMMIT_OFF`） | **0** | 全 `KncWX2Server/` |
| `SQLMoreResults` | **0** | 全 `KncWX2Server/` |
| 實際執行方式 | `SQLExecDirectW( m_hStmt, sql, SQL_NTS )` 單次 | `Odbc.cpp:329` |

⇒ **連線永遠是 autocommit。C++ 端從不開交易、從不回滾、從不跨語句。**
⇒ **所有原子性都在 SP 內部的 `BEGIN TRAN` / `COMMIT` / `ROLLBACK` 與 `OUTPUT` 參數。**

**三個由此推出的必然結果**：

1. **`DO_QUERY` 失敗時的 `goto end_proc` 不會回滾任何東西**
   （`SubThread.h:86`）—— 它只是停止客戶端流程。
2. **一個「業務請求」可能只對應 SP 裡的 1 個 UPDATE**，
   而前後的其他 UPDATE 已經各自 commit 完畢。
3. **重寫時若假設「一請求 = 一交易」，會改變語意**（見 `07_server.md` §8.3.5）。

⇒ `DB_Backup/*` 與 §3.9.6 的匯出動作只能拿到 **schema 與 SP 文字**，
   **拿不到「這支 SP 的交易語意是否正確」** —— 那需要逐支人工檢視 `BEGIN TRAN` 的範圍。

## 4. SP 的契約（位置綁定）

### 4.1 `gup_create_unit` 完整契約

```sql
CREATE PROCEDURE [dbo].[gup_create_unit]
    @iUserUID_   bigint,
    @strNickName_ nvarchar(16),
    @iUnitClass_  tinyint,
    @iOK          int = 0 OUTPUT,
    @iUnitUID     bigint = 0 OUTPUT
```

**輸出（`SELECT` 的欄位順序就是回傳契約）**：

```sql
-- 結尾（實際由 GameServer 的 FETCH_DATA 對應）
SELECT @iOK, @iUnitUID, <EnableDate>
```

呼叫端：

```cpp
DO_QUERY( L"exec dbo.gup_create_unit", L"%d, N\'%s\', %d",
          % LAST_SENDER_UID % kPacket_.m_wstrNickName % kPacket_.m_iClass );

if( m_kODBC.BeginFetch() ) {
    FETCH_DATA( kPacket.m_iOK
             >> kPacket.m_kUnitInfo.m_nUnitUID
             >> kPacket.m_wstrEnableDate );
    m_kODBC.EndFetch();
}
```

⚠️ **`DO_QUERY` 是 `boost::wformat` 的字串插值**，不是參數化查詢：

```cpp
#define DO_QUERY(query,argtype,arg) { \
    std::wstring wstrQuery; \
    wstrQuery = boost::str(boost::wformat( query L" " argtype ) arg); \
    if( !m_kODBC.Query( wstrQuery ) ) { ... } \
}
```

⇒ **有 SQL injection 風險**（`N\'%s\'` 只轉義了單引號，沒處理 `\`、`%`、寬字元）。
新架構必須全部參數化。

### 4.2 錯誤碼 → NetError 的映射

**SP 回傳「負數錯誤碼」，由 C++ 轉成 `NetError` 列舉**：

```cpp
switch( kPacket.m_iOK ) {
case -1:   m_iOK = NetError::ERR_CREATE_UNIT_00;  break;   // 帳號已刪除
case -2:   m_iOK = NetError::ERR_CREATE_UNIT_01;  break;   // 暱稱重複
case -3:   m_iOK = NetError::ERR_CREATE_UNIT_05;  break;   // 角色格已滿
case -10:  m_iOK = NetError::ERR_CREATE_UNIT_02;  break;
case -222: m_iOK = NetError::ERR_CREATE_UNIT_06;  break;   // 刪除的暱稱 14 天內不可重用
case -23:  m_iOK = NetError::ERR_CREATE_UNIT_09;  break;   // 今日建立次數上限
case -99 / -900 / -901: NOT_CREATE_CHARACTER_BY_COUNT; break;
default:   // 未定義 → 只寫 log
}
```

**`gup_create_unit` 內的全部錯誤碼（實測）**：
`-1, -2, -3, -12, -13, -14, -15, -16, -17, -18, -19, -20, -21, -23, -222`

⇒ **只有 7 個有 `NetError` 對應**，其餘（`-12` 到 `-21`）是「INSERT 失敗」，
落到 `default:` 只寫 log，**玩家會看到「未知錯誤」**。

**新架構**：建立完整的 `CreateUnitError` 列舉，每個錯誤碼給玩家可讀訊息。

### 4.3 `gup_create_unit` 的業務規則（重要！）

```sql
-- 1) 帳號已刪除 → -1
SELECT @bDeleted = Deleted FROM GUser WHERE UserUID = @iUserUID_
IF @bDeleted = 1 → -1

-- 2) 角色格已滿 → -3
IF (SELECT count(*) FROM gunit WHERE deleted = 0 AND UserUID = @iUserUID_) >= @iUsSize → -3

-- 3) 暱稱重複 → -2
IF EXISTS(SELECT * FROM GUnitNickName WHERE NickName = @strNickName_) → -2

-- 4) 刪除的暱稱 14 天內不可重用 → -222
IF EXISTS(SELECT * FROM GDeletedNickNameHistory WHERE NickName = @strNickName_) {
    SELECT TOP 1 @sdtNickDate = RegDate FROM GDeletedNickNameHistory
      WHERE NickName = @strNickName_ ORDER BY RegDate DESC
    IF (DATEADD(DD, -14, @sdtNow) < @sdtNickDate) → -222
}

BEGIN TRAN
  INSERT INTO GUnit(... LastPosition=20000 ...)   -- 20000 = 村莊
  INSERT INTO GUnitNickName(UnitUID, NickName, RegDate)
  INSERT INTO GDenyOption(UnitUID, QuestionNo=1..4, CodeNo=1)   -- 4 筆社群選項
  ...
COMMIT TRAN
```

⚠️ **`LastPosition = 20000`** 是硬編碼（`VMI_RUBEN` 的村莊 ID，見 `04_assets.md` §7）。

⇒ **新角色一律出生在魯本村莊**，這條規則寫在 SP 裡，不在 C++ 中。

### 4.4 交易的邊界

**`gup_create_unit` 用了 `BEGIN TRAN` / `COMMIT` / `ROLLBACK`**：

```sql
BEGIN TRAN
    INSERT GUnit ...
    IF @@ERROR <> 0 OR @@ROWCOUNT <> 1 → @iOK = -12; GOTO FAIL_TRAN
    SELECT @iUnitUID = @@IDENTITY
    INSERT GUnitNickName ...
    IF ... → @iOK = -13; GOTO FAIL_TRAN
    INSERT GDenyOption × 4 ...
    IF ... → @iOK = -14; GOTO FAIL_TRAN
    ...
COMMIT TRAN
GOTO END_PROC
FAIL_TRAN:
    ROLLBACK TRAN
END_PROC:
    SELECT @iOK, @iUnitUID, ...
```

⇒ **`BEGIN TRAN` 有明確的交易邊界，這是好事**。但 `FETCH_DATA` 是「位置綁定」，
若 SP 增加欄位（在 `@iOK` 前面插入），呼叫端會靜默讀錯。

**新架構**：用 Prisma 的 `$transaction` 或明確的 `BEGIN/COMMIT`，
並把欄位映射寫成**明確的 name-based**（不是位置）。

---

## 5. 資料庫函式（21 個，實測 10 個關鍵）

| 函式 | 內容 |
|---|---|
| **`fnLevelToExp(@iLevel int) → bigint`** | **完整的等級→經驗表**，Lv.0–75（見下） |
| `fnWinRate(@win, @lose) → real` | `win/(win+lose)*100`；0 場回 0 |
| `fnCalcLotto` | 樂透號碼產生 |
| `fnGetItemType` | 由 `ItemID` 取類型 |
| `fnTransformGrade` / `fnTransformGradePoint` | 等級 → 階級 / 點數 |
| `Grade` | 階級判定 |
| `IPn_IPs` / `IPs_IPn` | IP 字串 ↔ 整數互轉 |
| `ufn_ranking_guildday` | 公會日排行 |

### 5.1 `fnLevelToExp` 的完整資料（必須完整保留）

```
Lv.0   2,000        Lv.10     7,500      Lv.20     96,760
Lv.1   2,020        Lv.11     9,400      Lv.21    122,360
Lv.2   2,200        Lv.12    11,700      Lv.22    152,180
Lv.3   2,500        Lv.13    14,940      Lv.23    184,940
Lv.4   2,920        Lv.14    19,280      Lv.24    220,640
Lv.5   3,460        Lv.15    25,580      Lv.25    259,280
Lv.6   4,060        Lv.16    34,160      Lv.26    306,800
Lv.7   4,720        Lv.17    45,600      Lv.27    391,600
Lv.8   5,440        Lv.18    59,320      Lv.28    527,200
Lv.9   6,220        Lv.19    75,520      Lv.29    827,200

Lv.30  1,208,200    Lv.40  29,850,200    Lv.50  177,810,200
Lv.31  1,744,200    Lv.41  37,338,200    Lv.51  203,298,200
Lv.32  2,550,600    Lv.42  46,194,200    Lv.52  231,342,200
Lv.33  3,536,200    Lv.43  56,514,200    Lv.53  262,062,200
Lv.34  4,848,200    Lv.44  68,394,200    Lv.54  295,578,200
Lv.35  7,110,200    Lv.45  81,930,200    Lv.55  332,010,200
Lv.36 10,054,200    Lv.46  97,218,200    Lv.56  371,478,200
Lv.37 13,740,200    Lv.47 114,354,200    Lv.57  414,582,200
Lv.38 18,228,200    Lv.48 133,434,200    Lv.58  461,482,200
Lv.39 23,578,200    Lv.49 154,554,200    Lv.59  512,338,200

Lv.60  567,310,200  Lv.65  912,594,200    Lv.70 1,340,994,200
Lv.61  628,674,200  Lv.66  991,074,200    Lv.71 1,437,474,200
Lv.62  695,154,200  Lv.67 1,073,154,200   Lv.72 1,538,154,200
Lv.63  764,634,200  Lv.68 1,158,834,200   Lv.73 1,643,034,200
Lv.64  837,114,200  Lv.69 1,248,114,200   Lv.74 1,752,114,200
                                          Lv.75 1,865,394,200
ELSE 2,000
```

⚠️ **`ELSE 2000`** ⇒ 超過 Lv.75 回傳 2000（等於 Lv.0！）。這是**必須保留的 bug**，
否則滿級角色的經驗計算會不同。

⚠️ **`fnLevelToExp` 是「該級所需經驗」還是「累計」？**
依 `KExpTable` 有 `nNeedExp` 與 `nTotalExp` 兩欄，且 `Exp int` 只存單一值 ⇒
**DB 存的是 `nNeedExp`（該級內的經驗）**，`nTotalExp` 是執行期累加。

驗證：`gup_create_unit` 插入 `Exp = 0, Level = 1`。若 `Exp` 是累計，Lv.1 需要 2,020 才升級。

### 5.2 `fnWinRate`

```sql
IF (@iWin + @iLose = 0) RETURN 0
RETURN (CAST(@iWin AS REAL) / (@iWin + @iLose)) * 100
```

⇒ 回傳 **0–100 的百分比**，不是 0–1。`REAL` 是 4 byte 浮點（精度 7 位）。

---

## 6. `_Backup` 與 `TAPE`

`DB_Backup/` 內的 `.bak` 是 SQL Server **TAPE 格式**（不是一般備份），**無法還原**。
⇒ **沒有可用的資料快照**，一切以 `Schema Objects/*.sql` 的 DDL 為準。

---

## 7. 遷移策略

### 7.1 目標 schema（PostgreSQL + Prisma）

```prisma
model User {
  uid          BigInt   @id @default(autoincrement()) @map("user_uid")
  login        String   @unique @db.VarChar(20)
  passwordHash String   @map("password_hash")
  name         String   @db.VarChar(16)
  regDate      DateTime @map("reg_date")
  delDate      DateTime @map("del_date")
  deleted      Boolean  @default(false)
  playGuide    Boolean  @default(true) @map("play_guide")
  guestUser    Boolean  @default(false) @map("guest_user")
  age          Int      @default(0)
  authLevel    Int      @default(0) @map("auth_level")

  units        Unit[]
  guildMember  GuildMember?

  @@map("users")
}

model Unit {
  uid          BigInt   @id @default(autoincrement()) @map("unit_uid")
  userUid      BigInt   @map("user_uid")
  class        Int      @map("unit_class")        // tinyint → Int
  exp          BigInt                            // ⚠️ int → BigInt（修 bug）
  level        Int
  gamePoint    Int      @map("game_point")
  vsPoint      Int      @default(0) @map("vs_point")
  vsPointMax   Int?     @map("vs_point_max")
  sPoint       Int      @default(1) @map("s_point")
  win          Int      @default(0)
  lose         Int      @default(0)
  regDate      DateTime @map("reg_date")
  delDate      DateTime @map("del_date")
  deleted      Boolean  @default(false)
  lastDate     DateTime @map("last_date")
  lastPosition Int      @map("last_position")
  playDayCnt   Int      @default(0) @map("play_day_cnt")
  loginCount   Int      @default(0) @map("login_count")

  nickname     UnitNickname?
  items        Item[]
  skills       Skill[]
  quests       Quest[]

  @@index([userUid])
  @@map("units")
}

model Item {
  uid        BigInt   @id @default(autoincrement()) @map("item_uid")
  unitUid    BigInt   @map("unit_uid")
  itemId     Int      @map("item_id")
  category   Int
  slotId     Int      @map("slot_id")
  regDate    DateTime @map("reg_date")
  delDate    DateTime @map("del_date")
  deleted    Boolean  @default(false)

  // 以下原本是 6–8 張表，改成 jsonb
  attribute  Json?
  enchant    Json?
  sockets    Json?
  endurance  Int?
  expireAt   DateTime? @map("expire_at")
  quantity   Int      @default(1)
  serial     BigInt?  @unique

  unit       Unit @relation(fields: [unitUid], references: [uid])

  @@index([unitUid, deleted])
  @@index([itemId])
  @@map("items")
}
```

### 7.2 型別對照

| SQL Server | PostgreSQL | 注意 |
|---|---|---|
| `tinyint` (0–255) | `smallint` | 需要在應用層驗證 ≤255（若要保持相容） |
| `smallint` | `smallint` | 同上 |
| `int` | `integer` | `Exp` 例外 → `bigint` |
| `bigint` | `bigint` | |
| `smalldatetime` | `timestamp` 或 `date` | ⚠️ `smalldatetime` 精度只到**分鐘** |
| `datetime` | `timestamptz` | 注意時區（SQL Server 無時區） |
| `nvarchar(n)` | `varchar(n)` | 都是 UTF-16 長度，語意相同 |
| `varbinary(n)` | `bytea` | |
| `bit` | `boolean` | |
| `real` | `real` | |
| `IDENTITY(1,1)` | `GENERATED BY DEFAULT AS IDENTITY` | ⚠️ 要用 `BY DEFAULT` 才能手動插入舊 ID |
| `NULL` 語意 | 相同 | ⚠️ 但**舊程式碼在 C++ 端的 NULL 處理是「不清值」**，見 `07_server.md` §8.2.1 第 2 點 |

### 7.2.1 ⛔ 三個會讓「看起來成功、其實壞掉」的型別陷阱

這三個都是**改了型別但沒改 C++ 端語意**就會靜默出錯的地方：

1. **`int` → `integer` 對 `Exp` 不夠**：`KODBC` 讀整數一律用 `SQL_C_SLONG`
   （有號 32 位，`Common/ODBC/Odbc.cpp:728-750`），所以舊系統**本來就存不進 > 2^31-1**。
   遷移時把 `Exp` 改成 `bigint` 是**行為變更**（上限變大），
   不是「單純的型別升級」—— 舊客戶端若把經驗值放進 `int`，會在 2^31 處截斷。
   ⇒ 建議：PG 用 `bigint`，但**在 API 邊界仍驗證 ≤ 2^31-1**，並在 `10_roadmap.md` 標記為階段性放寬。
2. **字串長度上限是 1,023 bytes / 511 wchar，不是資料庫的 `nvarchar(n)`**
   （`07_server.md` §8.2.2）。遷移時若把 `nvarchar(50)` 放寬成 `text`，
   舊版客戶端的 1,024 byte 堆疊緩衝仍在，**超過的部分不會報錯，只會消失**。
3. **`time_t` 是本地時區**（`Odbc.cpp:1046-1080` 走 `mktime`，非 `_mkgmtime`）。
   ⇒ 遷移到 `timestamptz` 時必須假設舊資料是「伺服器本地時間」，
   若伺服器在 `UTC+9`、新系統假設 UTC，**所有時間會偏移 9 小時**。
   驗證方法：取 `CreateDate` 與檔案 `mtime` 比對，差值應為固定常數；不為 0 就是時區沒對齊。

### 7.3 遷移順序

```
1. 建 schema（Prisma migrate）
2. 從舊 DB dump 出資料（bcp / mssql-tools / CSV）
3. 匯入（保留 UID！）
4. 重設 IDENTITY 序列（setval）
5. 加 password_hash（背景任務：明文 → bcrypt）
6. 校驗：抽樣比對 1000 個角色的全部欄位
7. 切讀（新系統讀 PG，寫仍寫 MSSQL → 雙寫）
8. 切寫
```

⚠️ **第 3 步保留 UID 是硬需求**：`UnitUID` 出現在封包、快取、日誌、排行榜。
若重編號，整個系統會錯亂。

### 7.4 雙寫期的一致性

```
寫入請求 → writer
              ├─► PostgreSQL（主）
              └─► MSSQL（副，best-effort + 重試佇列）

讀取請求 → reader
              └─► PostgreSQL（若缺，fallback 到 MSSQL）
```

**衝突解決**：以「**寫入時間戳 + 來源**」為準（後寫勝，但記錄衝突）。

**退出條件**：
- 連續 72 小時無衝突。
- `SELECT count(*)` 差異 = 0。
- 所有 SP 的路徑都已在新系統實作且有測試覆蓋。

---

## 8. SP 的 TS 重寫對照

### 8.1 三種 SP 型態

| 型態 | 例子 | TS 對應 |
|---|---|---|
| **單純 CRUD** | `gup_insert_item`、`gup_update_item_position` | Prisma `create` / `update` |
| **帶業務邏輯** | `gup_create_unit`（暱稱檢查、欄位上限、14 天規則） | service 函式 + transaction |
| **批次 / 統計** | `DQST_db_queue_merge`、`StatsRankUpdate_Nexon` | 定期 job（cron） |

### 8.2 `gup_create_unit` → TS

```ts
export class CreateUnitError extends Error {
  constructor(public readonly code: number, message: string) { super(message); }
}

export interface CreateUnitInput {
  userUid: bigint;
  nickname: string;
  unitClass: number;      // 1..122
}

export interface CreateUnitResult {
  unitUid: bigint;
  enableDate: Date;
}

const NICKNAME_REUSE_COOLDOWN_DAYS = 14;
const DEFAULT_LAST_POSITION = 20000;   // VMI_RUBEN 村莊

export async function createUnit(
  db: PrismaClient, input: CreateUnitInput,
): Promise<CreateUnitResult> {
  return await db.$transaction(async (tx) => {
    // 1) 帳號存在且未刪除
    const user = await tx.user.findUnique({ where: { uid: input.userUid } });
    if (!user || user.deleted)       throw new CreateUnitError(-1, '帳號已刪除或不存在');

    // 2) 角色格
    const used = await tx.unit.count({ where: { userUid: input.userUid, deleted: false } });
    const slots = await tx.userSlot.findUnique({ where: { userUid: input.userUid } });
    if (used >= (slots?.usSize ?? 0))
      throw new CreateUnitError(-3, '角色欄位已滿');

    // 3) 暱稱重複
    const taken = await tx.unitNickname.findUnique({ where: { nickname: input.nickname } });
    if (taken) throw new CreateUnitError(-2, '暱稱已被使用');

    // 4) 刪除暱稱 14 天冷卻
    const history = await tx.deletedNickname.findFirst({
      where: { nickname: input.nickname },
      orderBy: { regDate: 'desc' },
    });
    if (history) {
      const readyAt = addDays(history.regDate, NICKNAME_REUSE_COOLDOWN_DAYS);
      if (readyAt > new Date())
        throw new CreateUnitError(-222, `暱稱將於 ${readyAt.toISOString()} 後可用`);
    }

    // 5) 建立
    const now = new Date();
    const unit = await tx.unit.create({
      data: {
        userUid: input.userUid,
        class: input.unitClass,
        exp: 0n, level: 1,
        gamePoint: 0, vsPoint: 0, vsPointMax: 0,
        sPoint: 1, win: 0, lose: 0,
        regDate: now, delDate: now,          // delDate == regDate ⇒ deleted = false
        lastDate: now, lastPosition: DEFAULT_LAST_POSITION,
        playDayCnt: 0, loginCount: 0,
      },
    });
    await tx.unitNickname.create({ data: { unitUid: unit.uid, nickname: input.nickname, regDate: now } });

    // 6) 4 筆預設社群選項
    await tx.denyOption.createMany({
      data: [1, 2, 3, 4].map(q => ({ unitUid: unit.uid, questionNo: q, codeNo: 1 })),
    });

    return { unitUid: unit.uid, enableDate: now };
  });
}
```

⚠️ **`deleted` 的計算語意**：Prisma 無法做「generated column 依賴另一欄」的自動判斷。
選項：
1. 在 DB 加 `GENERATED ALWAYS AS (reg_date <> del_date) STORED`（PostgreSQL 支援）。
2. 在應用層維護 `deleted` 欄位（每次寫 `delDate` 時同步）。

**建議用 (1)**，保持單一真相。

```sql
ALTER TABLE units
  ADD COLUMN deleted boolean GENERATED ALWAYS AS (reg_date <> del_date) STORED;
```

### 8.3 錯誤碼映射

```ts
export const CreateUnitNetError: Record<number, NetErrorCode> = {
  [-1]:   'ERR_CREATE_UNIT_00',
  [-2]:   'ERR_CREATE_UNIT_01',
  [-3]:   'ERR_CREATE_UNIT_05',
  [-10]:  'ERR_CREATE_UNIT_02',
  [-222]: 'ERR_CREATE_UNIT_06',
  [-23]:  'ERR_CREATE_UNIT_09',
  [-99]:  'NOT_CREATE_CHARACTER_BY_COUNT',
  [-900]: 'NOT_CREATE_CHARACTER_BY_COUNT',
  [-901]: 'NOT_CREATE_CHARACTER_BY_COUNT',
};
```

⚠️ **`-12` 到 `-21` 沒有對應**（歷史遺留）⇒ 新架構應補上（給玩家可讀訊息）。

---

## 9. 跨版本相容（最難的部分）

### 9.1 問題

遷移期間可能有三種組合：

```
A. 舊 client + 舊 server + 舊 DB      （現況）
B. 新 client + 新 server + 新 DB      （目標）
C. 舊 client + 新 server(via compat) + 新 DB   （過渡）
```

**C 的難點**：舊 client 的行為假設「DB 的某些欄位就是這樣」。
例如舊 client 的 `EGS_*_ACK` 可能直接帶 `BaseHP smallint` 的值（不是計算值）。

### 9.2 必須保持的相容點

| 項目 | 必須相同的原因 |
|---|---|
| `UnitUID` / `ItemUID` 數值 | 封包、快取、日誌 |
| `Deleted` 的計算語意 | 舊程式的 `WHERE Deleted = 0` |
| `Exp` 的單位（該級內，非累計） | 升級判定 |
| `LastPosition = 20000` | 新角出生地 |
| 錯誤碼（負數） | 舊 client 已硬編碼顯示 |
| `fnLevelToExp` 的 `ELSE 2000` | 滿級表現 |

### 9.3 可以改的

| 項目 | 理由 |
|---|---|
| `Exp` 型別 `int → bigint` | 修正溢位；舊值（正數）語意不變 |
| 明碼密碼 → hash | 安全性；舊 client 仍送明文（由 compat 層 hash 後比對） |
| 道具子表 → `jsonb` | 只要讀寫 API 語意相同 |
| 新增索引 | 純效能 |

---

## 10. 實作檢查清單

- [ ] 匯出 21 個資料庫的 DDL
- [ ] 產生 `schema.prisma`（用 `prisma db pull` 對舊 DB 生成初版，再人工整理）
- [ ] 建立 21 個「屬性測試」：`gup_create_unit` / `gup_insert_item` / … 每個 SP 一組
- [ ] 從**整個 `KncWX2Server/`（31 個 `.cpp`，主體是 `*DBThread.cpp`）** 抽出全部 **1,194 個不同的 `exec dbo.*`** 呼叫，逐一標記：
      - 對應到哪個 SP
      - 位置綁定的欄位順序（從 `FETCH_DATA` 讀）
      - 使用它的 C++ 函式
- [ ] 建立「SP 契約測試」：
      ```sql
      -- 每個 SP 的輸出欄位順序，用資訊架構查詢驗證
      SELECT p.name, c.column_ordinal, c.name, t.name
      FROM sys.dm_exec_describe_first_result_set_for_object(OBJECT_ID('dbo.gup_create_unit'), 0) c
      ```
- [ ] `fnLevelToExp` 的 76 個值寫成 TS 常數 + 測試
- [ ] `fnWinRate` / `fnGetItemType` / `fnTransformGrade*` 逐一實作
- [ ] `password_hash` 背景遷移（漸進式）
- [ ] 雙寫期的一致性監控
- [ ] 回滾演練（新 → 舊）

---

## 11. 已知的資料品質問題

| 問題 | 位置 | 影響 |
|---|---|---|
| `Exp int` 溢位 | `GUnit.Exp` | Lv.76 + 會變負數 |
| 明文密碼 | `MUser.Password` | 安全性 |
| `BaseHP smallint` / `Atk* tinyint` 過小 | `GUnit` | 欄位可能早已廢棄（見 §3.2） |
| 大量 `_Old` 表 | `GRank_*`, `IndigoRank_old` | 資料重複 |
| `test_` 前綴的 SP 在正式環境 | `Database2`（`test_gup_*`, `test_item_list`） | 可能被誤用 |
| `gunit_test` 表 | `Database2` | 同上 |
| `-12` 到 `-21` 錯誤碼無 `NetError` | `gup_create_unit` | 玩家看到「未知錯誤」 |
| `fnLevelToExp` 的 `ELSE 2000` | 函式 | 滿級經驗計算錯誤 |
| `DELETED` 計算欄位無法在部分 ORM 表達 | 所有主表 | 需 generated column |
| 519 個 DSN 的密碼 | config/ | 安全性 |
| SP 新舊並存（`gup_*` vs `P_G*`） | Database2 | 不確定哪個在線 |

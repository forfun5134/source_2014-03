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

> ✅ **輪次 58 獨立重算（三重口徑）**
>
> | 檢驗 | 命令 | 結果 |
> |---|---|---|
> | `.dsn` 檔數 | `find . -iname "*.dsn"` | **519** ✅ |
> | 含 `PWD=` 的檔數 | `grep -rl "PWD=" --include=*.dsn` | **519** ✅ |
> | `DATABASE=` **原始字面值**種類 | 不去空白、不分大小寫 | **23**（不是 22） |
> | 去尾隨空白、分大小寫 | `sed 's/[[:space:]]*$//'` | **22** ✅ |
> | 去尾隨空白、**不分**大小寫 | 再 `tr A-Z a-z` | **21** ✅ |
>
> ⇒ **文件印的 22 / 21 是對的**，但它的推導少一層：
> `Game01` 有 **3 筆帶尾隨空格**（寫成 `Game01␣`）——
> 全是 `config/US/game02_US_INTERNAL.dsn`（Center / Game / Login 三份）。
> 所以「原始字面值」其實是 **23 種**，要**先 trim 才得 22**。
>
> 📌 這種「看不到的空白造成計數差 1」與 R56 的旗標計數是同一類問題：
> **計數前必須先正規化，並在文件裡寫明正規化做了什麼。**

> 🆕 **輪次 58 新增：`檔名` ≠ `DATABASE=` —— 303 / 519（58%）不符**
>
> 本卷以下全部按 `DATABASE=` 統計，但**只看檔名會得到完全錯的結論**：
>
> | 檔名 | 實際 `DATABASE=` |
> |---|---|
> | `Game01_CN_TJ01_SERVICE.dsn` | **`Game101`** |
> | `Game01_CN_TJ02_SERVICE.dsn` | **`Game102`** |
> | `Game01_CN_WH01_SERVICE.dsn` | **`Game10002`** |
> | `Game01_CN_WH02_SERVICE.dsn` | **`Game05`** |
> | `Game01_CN_ZR03_SERVICE.dsn` | **`Game03`** |
> | `Game01_CN_ZR06_SERVICE.dsn` | **`Game06`** |
> | `Game02_CN_INTERNAL.dsn` | **`Game06`** |
> | `Game01_CN_SERVICE_TEST.dsn` | **`Game`** |
>
> **303 / 519（58.4%）** 的檔名前綴與 `DATABASE=` 不一致。
> ⇒ 遷移或排查時**必須讀 `DATABASE=` 行**，不可用檔名推斷連到哪個世界。
> 上表也是「`Game01`/`Game02`… 是**同 schema 的不同世界實例**」的直接證據：
> 同一個 `Game01_*_SERVICE.dsn` 家族裡散落著 6 種不同的世界庫名。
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

> 🚨 **輪次 58 更正：「31 個 `*DBThread.cpp`」是錯的。**
>
> 31 是**「含 `exec dbo.` 的 `.cpp` 檔」**總數，不是 `*DBThread.cpp` 的數量：
>
> | 口徑 | 檔數 |
> |---|---|
> | 含 `exec dbo.` 的 `.cpp` | **31** |
> | 其中符合 `*DBThread.cpp` | **25** |
> | 其中符合 `*DBThread[0-9]*.cpp`（含 `DBThread2nd`） | **27** |
>
> 4 個不符 `*DBThread*` 命名但含 `exec dbo`：
> `DBConnectionManager.cpp`、`StoredProcedure.cpp`、
> `GSGASHBillingThread.cpp`、`GameForgeBilling.cpp`。
>
> ⇒ 把 31 誤稱為「31 個 DBThread」會讓人以為差異在 DBThread 內部，
> 實際上多出的 6 個檔是 `*DBThread2nd` 與 4 個非 DBThread 命名檔。
>
> ⚠️ **輪次 58 自我更正（一度寫錯）**：我最初寫「那 4 個檔是手寫 `SQLExecDirect`，
> 所以口徑 A 比口徑 B 多」。**這個解釋是錯的，已撤回。** 實測：
>
> | 檔 | `DO_QUERY` 次數 | `SQLExecDirect` |
> |---|---|---|
> | `StoredProcedure.cpp` | **12** | 0 |
> | `DBConnectionManager.cpp` | **1** | 0 |
> | `GSGASHBillingThread.cpp` | **7** | 0 |
> | `GameForgeBilling.cpp` | **4** | 0 |
>
> 而且 **31 個含 `exec dbo` 的檔，沒有一個是「0 巨集」**；
> 全 repo `SQLExecDirect` 只出現在 3 個與 DBThread 無關的地方
> （`KncTools/…/KQuery.cpp`、`Common/ODBC/Odbc.cpp`、`X2ServerProtocol/Odbc.cpp`），
> `SQLPrepare` 出現 **0** 次。
>
> ⇒ **本 repo 的 DB 呼叫幾乎 100% 走巨集**，所以「A 比 B 多 15 點」**不可能**來自手寫查詢。
> 最可能的原因是**巨集名稱家族不只 `DO_QUERY` 三個**（例如某些包裝巨集內部才展開成 `DO_QUERY`），
> 或 A 的字串 grep 抓到被 `#ifdef` 包住的**同一巨集的另一份字串**。
> **本輪不宣稱已定案** —— 這正是 §3.9.1 把口徑 A 標成 **B 級**的理由，
> 而現在有了更強的理由：**原本的解釋機制已被證偽**。

### 3.9.1 三個層級的數字（先分清楚，別混用）

> ⚠️ **輪次 27 重要警告：本卷存在三套「活呼叫」口徑，彼此不可混用。**
> 這是本卷最容易被誤引的地方 —— 同一個概念在三個章節有三組數字，因為**量測方法不同**：
>
> | 口徑 | 方法 | 活呼叫點 | 相異 SP 名 | 出處 |
> |---|---|---|---|---|
> | **A. `exec dbo` 字串法** | 直接 grep `exec dbo.*` 並以 TWHK `#ifdef` 過濾 | **715** | **489** | §3.9.1（本節）⚠️ **B 級：`#ifdef` 過濾步驟無工具可重跑** |
> | **B. `DO_QUERY` 巨集解析** | 解析 `DO_QUERY` / `NO_ARG` / `NO_PROFILE` 三種巨集的實際引數 | **700** | **482** | §3.10.8、`tools/audit_sp_contracts.py` |
> | **C. `extract_sp_contracts.py`** | 同上，但對「SP 名在變數／`+=` 迴圈」的處理不同 | **703** | **483** | §3.10.5、`tools/extract_sp_contracts.py` ✅ **A 級可重跑** |
>
> **A 與 B 差 15 個呼叫點／7 個名**，原因：`exec dbo` 字串法會抓到
> **巨集以外的手寫查詢**（如 `StoredProcedure.cpp`、`DBConnectionManager.cpp` 的直接 `exec`），
> 而 `DO_QUERY` 法只認巨集。**兩者都不錯，但必須標明口徑。**
>
> **未過濾 `#ifdef` 的基線**（`tools/audit_sp_callers.py`，可重跑）：
> ```text
> 口徑 A（exec dbo 字串）：2,007 呼叫點 / 1,194 名 / 其中 P_ 778 / 31 個有呼叫的檔案
> 口徑 B/C（DO_QUERY 巨集）：1,987 呼叫點 / 1,188 名 / 其中 P_ 773
> 集合關係：巨集名集合 ⊆ exec 名集合（只在 exec 出現 6 個、只在巨集出現 0 個）
> ```
> ⇒ **A 的基線（2,007 / 1,194）與本節表頭完全吻合**，所以 715/489 只是「基線經 `#ifdef` 過濾」
> 的結果，不是錯的。但**那個過濾步驟沒有留下可重跑的工具**，所以本節標 B 級。
> 若要升級回 A 級，需要把 TWHK profile 的判定邏輯寫成工具（目前只有 `audit_sp_contracts.py`
> 的巨集法有做這件事）。
>
> **B 與 C 差 3 個呼叫點／1 個名**，兩支工具都能重跑，差異在邊界處理：
> ```text
> $ python3 tools/audit_sp_contracts.py
>   DO_QUERY 解析出的呼叫 : 700    相異 SP 名 : 482
> $ python3 tools/extract_sp_contracts.py
>   records 1977 alive 703 distinct alive sp 483
> ```
> ⇒ **兩者並存，不是誰取代誰**。`extract_sp_contracts.py` 的 703 會把「名稱存在變數、
> 參數用 `+=` 逐個追加」的迴圈式查詢算成多次；`audit_sp_contracts.py` 算成一次。
> 引用時必須連**工具名**一起寫。
>
> ⚠️ **本輪先前的誤判已撤回**：我一度寫「703/483 是早期版本、無法重現」，
> 實際重跑 `tools/extract_sp_contracts.py` 得到完全相同的 703/483/695/98.9%。
> 該工具存在且可執行 ⇒ 703 組不是作廢值，是**另一個有效口徑**。
>
> ---
>
> ### 口徑 A 的部分重現（輪次 28，`tools/audit_sp_exec_profile.py`）
>
> R27 說「口徑 A 的 `#ifdef` 過濾無工具可重跑」，本輪把它補上了。
> 結果**接近但不等於文件值**：
>
> | 指標 | 文件 §3.9.1 | 本工具重跑 | 差 |
> |---|---|---|---|
> | 活呼叫點 | 715 | **705** | −10 |
> | 活相異 SP 名 | 489 | **485** | −4 |
> | 其中 `P_` 呼叫點 | 346 | **346** | **0 ✅** |
> | 其中 `P_` 相異名 | 249 | **250** | +1 |
>
> **`P_` 呼叫點 346 完全吻合**，`P_` 名差 1。整體差 10 點 / 4 名。
>
> 已排除的假設（逐一實測，全部不成立）：
>
> | 假設 | 實測 | 結論 |
> |---|---|---|
> | 字串拼接 `L"exec " L"dbo.X"` | 全 repo **0 處** | ✗ 不是原因 |
> | `#elif`/`#else` 求值順序有 bug | 修正後數字**完全不變** | ✗ 不是原因 |
> | 漏收 `exec SP`（無 `dbo` 前綴） | 加入後 702 → **705** | 部分原因（+3） |
> | 漏收 `exec SMS.dbo.SP` | 相異名僅 1 個 | ✗ 微不足道 |
> | `#if 0` 等非常規條件被誤判 | 求值器對 `1`/`0`/`&&`/`!defined()` 皆正確 | ✗ 不是原因 |
> | 把 `#else` 分支全算活 | 970 點 / 635 名 | ✗ 差距過大 |
> | 只算 `exec dbo`（不含 bare） | 702 / 483 | ✗ 更遠 |
>
> 另一個線索：**活呼叫依 guard 深度分佈**為
> 深度 0: 43、深度 1: 237、深度 2: 323、深度 3: 90、深度 4: 16。
> 只有 43 個呼叫完全無條件，其餘全在 `#ifdef` 內 ⇒
> 結果對 guard 判定極度敏感，10 點差額對應的只是極少數邊界情況。
>
> ⇒ **本輪明確不宣稱「已重現 715」**。正確結論是：
> 口徑 A 現在**部分可重跑**（`P_` 346 完全對上、總量差 1.4%），
> 但仍有 10 點未解釋差額，且已窮舉常見成因仍無法歸因。
> **§3.9.1 那組維持 B 級**；本工具列為「可重跑的近似基線」。
> 若日後要結案，需要的是當年那支工具的原始碼，而不是繼續猜。
>
> #### ⚠️ 過程中發現的兩個機制性事實（比數字本身重要）
>
> **1. `SERV_COUNTRY_TWHK` 不是直接設定的，而是從 `SERV_COUNTRY_TW`/`HK` 派生：**
> ```cpp
> // ServerDefine.h:4601-4604
> #if defined(SERV_COUNTRY_TW) && !defined(SERV_COUNTRY_TWHK)
>     #define SERV_COUNTRY_TWHK
> #elif defined(SERV_COUNTRY_HK) && !defined(SERV_COUNTRY_TWHK)
>     #define SERV_COUNTRY_TWHK
> #endif
> ```
> 而 `SERV_COUNTRY_TW` / `SERV_COUNTRY_HK` **在 repo 內都沒有生效的 `#define`**
> （`ServerDefine.h:4571-4580` 全部是註解，只有 `SERV_COUNTRY_JP` 在
> `#ifdef SERV_INT_INTERNAL` 區塊內被定義）。
>
> ⇒ **`SERV_COUNTRY_*` 只能由建置參數（`/D`）傳入**。
> 伺服器專案的 `.vcxproj` 的 `PreprocessorDefinitions` 只有
> `_WIN32;_DEBUG;_WINDOWS;_USE_32BIT_TIME_T`，**完全沒有國別巨集**（實測 0 處）。
>
> ⇒ 這是全篇「以 TWHK 服務版為基準」的**根本前提**：
> TWHK profile **無法從 repo 唯一決定**，必須假設建置時傳入了 `SERV_COUNTRY_TW` 或 `_HK`。
> 任何「TWHK 下生效／不生效」的斷言都建立在這條外部假設上，應在方法論章節明講。

> **2. `SERV_COUNTRY_JP` 會被無條件帶進 TWHK profile（若不處理）：**
> 它在 `ServerDefine.h:4575` 位於 `#ifdef SERV_INT_INTERNAL` 區塊（:4569-4596），
> 而 `SERV_INT_INTERNAL` 同樣只能由建置參數傳入。若工具只做「掃 `#define` 不看區塊」，
> 會同時把 JP 與 TWHK 判成活 ⇒ 兩個國別分支一起生效，判斷失真。
> 正確做法是判定 `SERV_INT_INTERNAL` 未定義後再排除 JP。

| 指標 | 數量 |
|---|---|
| `exec dbo.*` **呼叫點**（原始碼，含所有 `#ifdef` 分支） | **2,007** |
| `exec dbo.*` **相異 SP 名**（原始碼） | **1,194** |
| ⬆ 以 **TWHK profile 過濾後**的活呼叫點（`exec dbo` 字串法） | **715** |
| ⬆ 以 **TWHK profile 過濾後**的活 SP 名（`exec dbo` 字串法） | **489** |
| **SP 定義檔**（`.proc.sql`） | **527**（Database1 395 + Database2 132） |
| 表定義檔 | **284**（Database1 **216** + Database2 **68**） |
| 有呼叫的檔案 | **31 個 `.cpp`**（`*DBThread.cpp` 32 個中 25 個非零，另 6 個不在該命名模式） |

⚠️ **輪次 27 更正與撤回**：

1. **表定義檔 291 → 284**（確認）。原寫 `Database1 220 + Database2 71`，
   實測 `find -name "*.table.sql"` 為 **216 + 68**；逐檔解析 `CREATE TABLE` 表名亦為
   216 個相異名、無重複。
2. **「31 個 `*DBThread.cpp`」→ 檔數 31 是對的，錯的是命名描述**（⚠️ 我先前的判斷已撤回）。
   實測：全 `KncWX2Server/` 含 `exec dbo` 的 `.cpp` 恰為 **31 個**；
   但其中只有 **25 個**符合 `*DBThread.cpp`。另 6 個是
   `GSGameDBThread2nd.cpp`(37)、`StoredProcedure.cpp`(12)、`GSGASHBillingThread.cpp`(7)、
   `GSLogDBThread2nd.cpp`(5)、`GameForgeBilling.cpp`(4)、`DBConnectionManager.cpp`(1)。
   ⇒ 正確說法是「**31 個檔案**」，而不是「31 個 `*DBThread.cpp`」。
   （驗算：25 個 DBThread 檔合計 1,941 + 66 = 2,007 ✅）
   **我上一輪曾誤判為「38 個」，那是把「含 0 次的檔案」也計入所導致的重複計數，已撤回。**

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

**依前綴看（TWHK 活路徑，口徑 A：`exec dbo` 字串法）**：

> ⚠️ **本表的 `P_` 是 249，§3.10.8 的 `P_` 是 251 —— 口徑差異，不是矛盾，但方向與直覺相反。**
> 本表用口徑 A（`exec dbo` 字串 + `#ifdef` 過濾）；§3.10.8 用口徑 B（`DO_QUERY` 巨集解析）。
>
> 實測（未過濾 `#ifdef`，[`P_` 名數]）：**`exec` 法 778、`DO_QUERY` 法 773**，
> 且 `DO_QUERY` 集合是 `exec` 集合的**真子集**（`DO_QUERY − exec = ∅`，
> `exec − DO_QUERY = 5`）。⇒ 若過濾後反而是巨集法較多（251 > 249），
> **只可能來自 `#ifdef` 過濾的判定不同**，不是「巨集多抓到名字」。
> ⚠️ 目前**沒有工具能重跑口徑 A 的 `#ifdef` 過濾**（715/489/249 這組是 B 級歷史量測），
> 所以 249 與 251 的 2 個差額**無法判定誰對**。引用時務必連口徑一起寫，
> 且優先採口徑 B（唯一可重跑者）。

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
| `GSGameDBThread.cpp` | **185** | ❌ |
| `GSLogDBThread.cpp` | **78** | ❌ |
| `GSAccountDBThread.cpp` | 58 | ✅ |
| `CnLogDBThread.cpp` | **48** | ✅ |
| `LoginLogDBThread.cpp` | **44** | ❌ |
| `LoginGameDBThread.cpp` | **32** | ❌ |
| `GlobalLogDBThread.cpp` | **28** | ❌ |
| `ChannelAccountDBThread.cpp` | 26 | ✅ |
| `LoginAccountDBThread.cpp` | **24** | ❌ |
| `ChannelLogDBThread.cpp` | **18** | ❌ |
| 其餘 25 檔 | 82 | 混合 |
| **合計** | **623** | 有 **132** / **無 491（78.8%）** |

⚠️ **輪次 27 全面更正**：原表 10 列的數值**全部偏低**，合計 507 應為 **623**。
原表的 507 內部自洽（各列相加 = 507），但與原始碼不符 —— 這是「自我一致但整體錯誤」的典型，
最不容易被察覺。落差最大的是 `CnLogDBThread.cpp`（26 → **48**，近一倍）。
原表「其餘 ~10 檔 / ~25」也低估為 25 檔 / 82 個。

「有消毒／無消毒」的拆分同步重算：原寫「有 107 / 無 400（79%）」，
實測為 **有 132 / 無 491（78.8%）** —— **比例幾乎不變**（79% → 78.8%），
所以「約八成 `%s` 呼叫點來自沒有消毒函式的檔案」這個結論仍然成立。
（消毒判定：該檔是否出現 `RemoveInvalidMark` / `IsInvalidMarkIn`。
全 repo 共 21 個檔含此二者，其中屬於 `*DBThread.cpp` 的只有
`GSAccountDBThread.cpp`、`CnLogDBThread.cpp`、`ChannelAccountDBThread.cpp` 三個。）

量測口徑：`DO_QUERY` 與 `DO_QUERY_NO_PROFILE` 的**第二個引數**（`argtype`，格式字串）
含 `%s` 的呼叫點數；`DO_QUERY_NO_ARG` 無 argtype，不計。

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
// Common/ODBC/Odbc.cpp:1132-1168（輪次 58 逐行核對，生效 22 個）
static const wchar_t* g_szInvalidMark[] = {
    L"'",  L"\"",  L";",  L"--",
    L" ",        // ← 一般空格
    L"　",       // U+3000 全形空格
    L"\t",  L",",  L"`",
    L"^",  L"&",  L"*",  L"+",  L"=",  L"|",  L"{",  L"}",  L":",  L"?",  L"<",  L">",
    L"♪"        // ★ U+266A 音符，不是 U+00B7
};
```

> 🚨 **輪次 58 更正：最後一個元素是 `♪`（U+266A），不是 `·`（U+00B7）。**
>
> | 項目 | 文件原文 | 實測（`:1167`） |
> |---|---|---|
> | 最後一個元素 | `L"\u00B7"` = `·` | **`L"♪"` = U+266A** |
> | 個數 | 22 | **22** ✅（數量對、內容錯） |
>
> 逐行核對方法：`:1132`–`:1168` 共 27 行含 `L"…"`，其中 **5 行被 `//` 註解**
> （`~` `:1142`、`@` `:1146`、`-` `:1152`、`[` `:1158`、`]` `:1159`、`.` `:1165` —— 共 **6** 行），
> 生效 **22** 個。
>
> ⚠️ **另外兩個文件漏掉的細節**：
> 1. **`[` 與 `]` 是被 `//#ifdef SERV_INT_ONLY` 註解掉的**（`:1157-1159`）——
>    又一次「`//#ifdef` 是註解」的實例（R57 同族第 6 次）。
>    註解寫的是 `SERV_INT_ONLY`，但方括號在 SQL 字串裡本來就常見，移除它有實際風險。
> 2. **`♪` 這個元素的存在本身就是個設計訊號**：玩家的名字／訊息若含音符字元，
>    會被 `RemoveInvalidMark` 換成 `*`。這不是「防注入」，是**韓文環境的字集假設**。
>
> 📌 使用處（確認不是死碼）：`CnLogDBThread.cpp:232` 與 `ChannelAccountDBThread.cpp:351,668`
> 等處確實呼叫 `RemoveInvalidMark` / `IsInvalidMarkIn`。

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

### 3.10.2 五種呼叫巨集（不是只有 `DO_QUERY`）

> 🚨 **輪次 58 更正：標題的「三種」是錯的 —— 實際有 5 個巨集。**
> 且 `DO_QUERY_NO_ARG` 的位置寫成 `:105`，**實際在 `:109`**（`:105` 是前一個巨集的 `}`）。

| 巨集 | 位置 | 用途 | 呼叫點 |
|---|---|---|---|
| `DO_QUERY(query, argtype, arg)` | `SubThread.h:86` | 有參數、有 profiler | **1,793** |
| `DO_QUERY_NO_ARG(query)` | **`SubThread.h:109`** | **無參數**或已拼好的字串 | **106** |
| `DO_QUERY_NO_PROFILE(query, argtype, arg)` | `SubThread.h:124` | 有參數、不計 profiler | **88** |
| `DO_QUERY_DB_THREAD(dbID, query)` | **`SubThread.h:145`** | 以 dbID 指定連線 | **0** ⚠️ 死巨集 |
| `DO_QUERY_ODBC(odbc, x)` | **`X2ServerProtocol/Odbc.h:17`** | 指定 ODBC 物件 | **0** ⚠️ 死巨集 |

> 🆕 **兩個死巨集**（`DO_QUERY_DB_THREAD` / `DO_QUERY_ODBC`）
> 在整個 `.cpp` 裡**使用 0 次**（`grep -rhoE "\bDO_QUERY_DB_THREAD[[:space:]]*\("`）。
> 它們是**其他分支或外掛留下的**：`DO_QUERY_ODBC` 屬於 `X2ServerProtocol`（另一個專案目錄），
> 定義了但沒有任何 `KncWX2Server` 的程式碼引用。
> ⇒ 重寫時**不必實作這兩個**。
>
> 📌 這也修正了一個可能的誤解：本 repo **幾乎 100% 走巨集**，
> `SQLExecDirect` 全 repo 只出現在 3 個與 DBThread 無關的檔案，
> `SQLPrepare` **0** 次。

> ⚠️ **輪次 27 更正 `NO_PROFILE` 90 → 88**，並補上三種口徑（差異全部來自「query 是不是 `exec dbo.*`」）：
>
> | 口徑 | 條件 | 數量 |
> |---|---|---|
> | 嚴格 | `DO_QUERY_NO_PROFILE( L"exec dbo.X", L"fmt" )` | **88** ← 本表採用 |
> | 寬鬆 | 任何 `DO_QUERY_NO_PROFILE( L"...", L"fmt" )` | 108 |
> | 文件原值 | 未載明 | 90 |
>
> ✅ **輪次 58 重測並補上「88 是怎麼來的」**
>
> 用「字面 `L"exec dbo`」口徑重跑，得 **90**，比文件的 88 多 2。
> 逐筆追查後 **90 − 2 = 88，文件正確**：
>
> | 位置 | 為什麼不算 |
> |---|---|
> | `GameForgeBilling.cpp:902` | 前面有 `//` —— 直接註解 |
> | `GameForgeBilling.cpp:905` | 在 `:904` 起的 `/* … */` 區塊內；且它前面有 `// 임시` + `return iRet;`，**執行期根本不可達** |
>
> ⇒ 這兩筆都**不是 `#ifdef` 死分支，是真正的死碼**。
> 文件只寫「輪次 27 更正 90 → 88」而沒說這 2 筆在哪，這正是「**數字對但推導不可重現**」的典型。
> 現在補上了，88 從 **B 級升為 A 級可重現**。
>
> 📌 本輪親自踩到的教訓（值得記在方法論）：
> **我兩次用粗略計數懷疑文件（見 §3.9 開頭 `NO_ARG` 位置、本節 90 vs 88），兩次都是我的工具較差。**
> 依「先懷疑工具」原則，這才是常態 —— 文件被稽核過 20+ 輪，而我的 grep 每次都是新的。

> 寬鬆減嚴格 = 20，就是那些**直接寫 SQL 而非呼叫 SP** 的用法
> （例如 `DO_QUERY_NO_PROFILE( L"SELECT ProxyID FROM dbo.LCenterProxy(NOLOCK)", L"WHERE ServerUID = %d", ... )`）。
> 這 20 個不是 SP 呼叫，本來就不該算進來，但原值的 90 也不等於任何一種口徑 ⇒ 應為早期版本殘留。
> 另註：`DO_QUERY` **1,793** 與 `NO_ARG` **106** 兩個數字用同一口徑重測後**完全正確**。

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
| 有可觀測輸出欄位 | 226 / 483（**46.8%**） |
| 完全無參數 | 106（`DO_QUERY_NO_ARG`） |

> ✅ **輪次 27 覆核：本表全部正確，不需修正。**
> 來源是 `tools/extract_sp_contracts.py`，重跑輸出逐字吻合：
> ```text
> $ python3 tools/extract_sp_contracts.py
> records 1977 alive 703 distinct alive sp 483
> fmt/arg MATCH: 695 / 703 = 98.9%
> ```
> ⚠️ **但必須標註工具名**：同一個問題用 `tools/audit_sp_contracts.py` 得到的是
> **700 / 482**（見 §3.9.1 口徑表）。兩支工具都能重跑、都有效，差異在
> 「名稱存變數 + `+=` 迴圈」的邊界處理。**只寫數字不寫工具名就會變成矛盾。**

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

### 3.10.8 `P_*` 家族：0 支定義，卻有 251 個名字、349 個呼叫點

§3.9.2 說「`P_` 系列在 repo 內完全沒有定義檔」，`§3.10.7` 說「對策是從執行中 DB 匯出」。
本節把**在那之前能做的事**做完：把 430 個「無定義但有呼叫」的 SP 契約全部反推出來。

工具：`python3 tools/audit_sp_contracts.py`（`--detail P_`、`--conflict`）

#### 三個層級的數字（都要連度量名一起引用）

| 度量 | 值 |
|---|---|
| `DO_QUERY` 系列解析出的**活**呼叫點（TWHK profile） | **700** |
| 相異 SP 名 | **482** |
| 其中**沒有定義檔**的呼叫點 | **607** |
| 其中**沒有定義檔**的相異 SP 名 | **430** |

家族分佈：

| 家族 | SP 名 | 呼叫點 | 無定義名 |
|---|---|---|---|
| **`P_`** | **251** | **349** | **251** |
| `gup_` | 155 | 251 | 103 |
| `mup_` | 41 | 60 | 41 |
| `EBP_` | 20 | 25 | 20 |
| `other` | 9 | 9 | 9 |
| `lup_` | 6 | 6 | 6 |

⚠️ **與 §3.9.1 的 715 點 / 489 名不同，不是矛盾，是度量不同**：
§3.9.1 是「`exec dbo.` 全文 grep 後以 profile 過濾」，
本節是「`DO_QUERY` 巨集解析後以 profile 過濾」。
兩者差在：本節**排除了已註解掉的呼叫**（舊工具有 13 處誤收），
且**把 `+=` 逐個追加的迴圈式查詢算成一次**而不是 36 次。

#### 反推出的 arity 分佈（597 個非動態呼叫點）

| arity | 呼叫點 |
|---|---|
| 0 | 24 |
| 1 | 174 |
| 2 | 126 |
| 3 | 79 |
| 4 | 35 |
| 5 | 37 |
| 6 | 31 |
| 7 | 29 |
| 8 | 20 |
| 9 | 11 |
| 10 | 6 |
| 11 | 4 |
| 12 | 2 |
| 13 | 1 |
| 14 | 1 |
| 15 | 1 |
| 16 | 5 |
| 17 | 2 |
| 18 | 1 |
| 22 | 1 |
| 23 | 1 |
| 27 | 1 |
| 28 | 1 |
| 34 | 1 |
| 41 | 1 |
| 51 | 1 |
| 67 | 1 |

⇒ **arity 1 與 2 合計 300 個（300/597 = 50.3%）**，是最常見的形狀。
⇒ 最長的是 **67 個參數**（批次插入型 SP）。
⇒ 有 **5 支參數數量由迴圈決定**（見下），不能當成固定 arity。

#### ⚠️ 5 支「動態 arity」的 SP：參數是迴圈拼出來的

這 5 支不能只看格式字串 —— 它們的名稱存進變數，參數用 `+=` 一個一個追加：

```cpp
// CnGameDBThread.cpp:447-514
std::wstring wstrQuerySP = L"exec dbo.P_GItem_Total_Trade ";   // 名稱
wstrQuerySP += boost::str( boost::wformat( L"%d" ) % iTemp_Type );
for( ... ) wstrQuerySP += boost::str( boost::wformat( L", %d" ) % vitDBUpdate->m_iUnitUID );
for( ... ) wstrQuerySP += boost::str( boost::wformat( L", %d" ) % vitDBUpdate->m_iChangedED );
for( ... ) { ... 每個 item 追加 2 個 ... }
for( ; index < 10 ; ++index )     // ← 不足 10 組時**補零到固定長度**
{
    wstrQuerySP += boost::str( boost::wformat( L", %d" ) % iTemp_Zero );
    wstrQuerySP += boost::str( boost::wformat( L", %d" ) % iTemp_Zero );
}
DO_QUERY_NO_ARG( wstrQuerySP.c_str() );
```

| SP | 追加次數 | 位置 |
|---|---|---|
| `P_GItem_Total_Trade` / `_New` | 36 | `CenterServer/CnGameDBThread.cpp` |
| `P_GItem_Total_Pshop` / `_New` / `P_GPShopInfo_INS_TradeNew` | 126 | `LoginServer/LoginGameDBThread.cpp` |

⇒ **這些 SP 收的是「可變長度的陣列」**，用補零撐到固定上限（每角色 10 組、最多 20 組）。
⇒ 重寫時**不能把它們當成固定 arity**；這是 §3.9.4「參數是 printf 拼接」的最極端案例。

#### 順帶修掉舊反推器的 3 個誤判

| 問題 | 後果 | 修正 |
|---|---|---|
| 只去 `//` 與 `/* */`，沒判斷「這一行是否在塊註解內」 | 把 `ChannelAccountDBThread.cpp` 一個數十行長 `/* */` 區塊內的 **3 個死呼叫**當成活的 | 標記塊註解覆蓋行 |
| `split_top` 不追蹤字串引號 | 格式字串 `L"%d, %d, %d"` 內部的逗號被當成引數分隔 ⇒ **597 個非動態呼叫點中有 574 個被誤算成 arity 1** | 加上引號狀態機 |
| 用 `fmt.count('%')` 算參數數 | `%%` 被當一個參數 | 改用完整轉換規格正則 |

⚠️ 第二項的代價最大：修正前統計出的 arity 分佈是「arity 1 佔 96%」，
看起來像「所有 SP 都只收一個參數」，**與事實完全相反**。

#### 完整契約表（430 支，依名稱排序）

| SP 名 | arity | 呼叫點 | 首次出現位置 |
|---|---|---|---|
| `EBP_BillEvent_SEL` | 0 | 1 | `GameServer/GSBillingDBThread.cpp:319` |
| `EBP_BillOrder_GameServer_SET` | 9 | 1 | `LoginServer/LoginBillingDBThread.cpp:793` |
| `EBP_BillOrder_Result` | 2 | 1 | `LoginServer/LoginBillingDBThread.cpp:877` |
| `EBP_BuyCashItemLockerCount_CHK` | 4 | 2 | `GameServer/GSBillingDBThread.cpp:1360` |
| `EBP_BuyCashItemLocker_Package_SEL` | 2 | 1 | `GameServer/GSBillingDBThread.cpp:889` |
| `EBP_BuyCashItemLocker_SEL` | 2 | 1 | `GameServer/GSBillingDBThread.cpp:414` |
| `EBP_BuyCashItemTake_SET` | ? | 2 | `GameServer/GSBillingDBThread.cpp:790` |
| `EBP_BuyItem` | 16 | 1 | `GameServer/GSBillingDBThread.cpp:692` |
| `EBP_BuyItemLog_INS` | 16 | 1 | `GameServer/GSBillingDBThread.cpp:606` |
| `EBP_Cash_Total_USERUID_SEL` | 1 | 1 | `GameServer/GSBillingDBThread.cpp:359` |
| `EBP_CouponOrder_Result` | 5 | 2 | `GameServer/GSBillingDBThread.cpp:1119` |
| `EBP_CouponOrder_SET` | 9 | 2 | `GameServer/GSBillingDBThread.cpp:1063` |
| `EBP_CouponOrder_USE` | 8 | 1 | `GameServer/GSBillingDBThread.cpp:920` |
| `EBP_Prepare_Buy_Product_CHK` | 16 | 1 | `GameServer/GSBillingDBThread.cpp:463` |
| `EBP_Prepare_Gift_Product_CHK` | 16 | 1 | `GameServer/GSBillingDBThread.cpp:534` |
| `EBP_ProductAttribute_SEL` | 0 | 1 | `GameServer/GSBillingDBThread.cpp:197` |
| `EBP_ProductPackage_SEL` | 0 | 1 | `GameServer/GSBillingDBThread.cpp:235` |
| `EBP_Product_SEL` | 0 | 1 | `GameServer/GSBillingDBThread.cpp:153` |
| `EBP_ReleaseTick_SEL` | 0 | 1 | `GameServer/GSBillingDBThread.cpp:104` |
| `EBP_TranNumberServer_INT` | 0 | 2 | `GameServer/GSBillingDBThread.cpp:999` |
| `ELSAddGpoint` | 7 | 1 | `Common/OnlyGlobal/AuthAndBilling/TW/GSGASHBillingThread.cpp:679` |
| `ELSLessGPoint` | 9 | 1 | `Common/OnlyGlobal/AuthAndBilling/TW/GSGASHBillingThread.cpp:226` |
| `ELSLessGashTransLog` | 13 | 1 | `Common/OnlyGlobal/AuthAndBilling/TW/GSGASHBillingThread.cpp:534` |
| `GetGamePoint` | 1 | 1 | `Common/OnlyGlobal/AuthAndBilling/TW/GSGASHBillingThread.cpp:74` |
| `P_AbuserList_INS` | 3 | 1 | `GameServer/GSLogDBThread.cpp:4337` |
| `P_AbuserList_SEL` | 2 | 2 | `CenterServer/CnLogDBThread.cpp:1067` |
| `P_ChatLog_INS` | 6 | 1 | `CenterServer/CnLogDBThread.cpp:235` |
| `P_CheatLog_INS` | 6 | 1 | `GameServer/GSLogDBThread.cpp:2484` |
| `P_DropEvent_SEL` | 1 | 1 | `CenterServer/CnLogDBThread.cpp:1108` |
| `P_DropEvent_UPD` | 3 | 1 | `CenterServer/CnLogDBThread.cpp:1153` |
| `P_ESRewardList_SET` | 1 | 1 | `GameServer/GSRelayDBThread.cpp:168` |
| `P_ESReward_SEL` | 1 | 1 | `GameServer/GSRelayDBThread.cpp:136` |
| `P_ESUnitInfo_SET` | 10 | 1 | `GameServer/GSRelayDBThread.cpp:91` |
| `P_EventInfo_SEL` | 1 | 3 | `CenterServer/CnLogDBThread.cpp:852` |
| `P_FrameRate_SET` | 11 | 1 | `GameServer/GSLogDBThread.cpp:791` |
| `P_GAdvertisementEvent_INT` | 2 | 1 | `GameServer/GSGameDBThread.cpp:20171` |
| `P_GAdvertisementEvent_SEL` | 1 | 1 | `GameServer/GSGameDBThread.cpp:2570` |
| `P_GBankShare_CHK` | 1 | 1 | `GameServer/GSGameDBThread.cpp:9450` |
| `P_GBankShare_INS` | 3 | 1 | `GameServer/GSGameDBThread.cpp:20130` |
| `P_GBuffeffect_UPD` | 3 | 1 | `GameServer/GSGameDBThread.cpp:7116` |
| `P_GCoolTime_INS` | 4 | 1 | `GameServer/GSGameDBThread.cpp:7071` |
| `P_GCoolTime_INS_New` | 18 | 1 | `GameServer/GSGameDBThread.cpp:6779` |
| `P_GCoolTime_INS_Quick` | 22 | 1 | `GameServer/GSGameDBThread.cpp:6950` |
| `P_GCoolTime_SEL` | 1 | 1 | `GameServer/GSGameDBThread.cpp:1024` |
| `P_GCouple_Info_INT_UPD` | 6 | 5 | `CenterServer/CnGameDBThread.cpp:782` |
| `P_GCouple_Info_SEL` | 1 | 1 | `GameServer/GSGameDBThread.cpp:3455` |
| `P_GCouple_Info_SEL_Check` | 1 | 1 | `GameServer/GSGameDBThread.cpp:22558` |
| `P_GCouple_Info_SEL_PartnerInfo` | 1 | 1 | `LoginServer/LoginGameDBThread.cpp:3196` |
| `P_GCouple_Info_UPD_LastLogOffDate` | 2 | 1 | `GameServer/GSGameDBThread.cpp:23103` |
| `P_GCouple_Info_UPD_RegDate` | 3 | 1 | `GameServer/GSGameDBThread.cpp:23330` |
| `P_GCouple_WeddingInfo_INT` | 7 | 1 | `GameServer/GSGameDBThread.cpp:22702` |
| `P_GCouple_WeddingInfo_SEL` | 0 | 1 | `LoginServer/LoginGameDBThread.cpp:3111` |
| `P_GCouple_WeddingInfo_UPD` | 1 | 2 | `CenterServer/CnGameDBThread.cpp:799` |
| `P_GCouple_WeddingInvitation_SEL` | 1 | 1 | `GameServer/GSGameDBThread.cpp:23225` |
| `P_GCouple_WeddingInvitation_Wedding_INT` | 2 | 1 | `GameServer/GSGameDBThread.cpp:14525` |
| `P_GDenyOption_SEL` | 1 | 2 | `GameServer/GSGameDBThread.cpp:2426` |
| `P_GDenyOption_UPD` | 7 | 1 | `GameServer/GSGameDBThread.cpp:6048` |
| `P_GEventDungeonData_GET` | 1 | 1 | `GameServer/GSGameDBThread.cpp:1238` |
| `P_GEventDungeonData_SET` | 4 | 1 | `GameServer/GSGameDBThread.cpp:4600` |
| `P_GEventElesisClassChange_GET` | 1 | 1 | `GameServer/GSGameDBThread.cpp:1682` |
| `P_GEventElesisClassChange_SET` | 4 | 2 | `GameServer/GSGameDBThread.cpp:24777` |
| `P_GEventEndYear_GET` | 2 | 1 | `GameServer/GSGameDBThread.cpp:1655` |
| `P_GEventEndYear_UPD` | 2 | 1 | `GameServer/GSGameDBThread.cpp:24634` |
| `P_GEventNewYear_GET` | 2 | 1 | `GameServer/GSGameDBThread.cpp:1665` |
| `P_GEventNewYear_SET` | 3 | 1 | `GameServer/GSGameDBThread.cpp:24652` |
| `P_GEventTradeCount_GET` | 1 | 1 | `GameServer/GSGameDBThread.cpp:3509` |
| `P_GEventTradeCount_UPD` | 1 | 1 | `GameServer/GSGameDBThread.cpp:15883` |
| `P_GEvent_GlobalMission_INS` | 2 | 1 | `GameServer/GSGameDBThread.cpp:24748` |
| `P_GEvent_Spirit_SEL` | 1 | 1 | `GameServer/GSGameDBThread.cpp:905` |
| `P_GEvent_Spirit_SET` | 2 | 1 | `GameServer/GSGameDBThread.cpp:7222` |
| `P_GGuild_Name_CHK` | 1 | 1 | `LoginServer/LoginGameDBThread.cpp:2768` |
| `P_GGuild_Name_UPT` | 2 | 1 | `LoginServer/LoginGameDBThread.cpp:2806` |
| `P_GItemAttribute_SEL_BankItem` | 1 | 1 | `GameServer/GSGameDBThread.cpp:19852` |
| `P_GItemInventorySize_INS` | 3 | 1 | `GameServer/GSGameDBThread.cpp:24935` |
| `P_GItemInventorySize_SEL_Bank` | 1 | 1 | `GameServer/GSGameDBThread.cpp:19682` |
| `P_GItemSeal_SEL_BankItem` | 1 | 1 | `GameServer/GSGameDBThread.cpp:19908` |
| `P_GItemSocket_Random_INT_UPD` | 7 | 3 | `GameServer/GSGameDBThread.cpp:4281` |
| `P_GItemSocket_Random_SEL` | 1 | 2 | `GameServer/GSGameDBThread.cpp:3734` |
| `P_GItemSocket_SET` | 8 | 4 | `CenterServer/CnGameDBThread.cpp:230` |
| `P_GItem_Check` | 2 | 1 | `GameServer/GSGameDBThread.cpp:13409` |
| `P_GItem_Equipped_Item_SEL` | 1 | 3 | `Common/ODBC/StoredProcedure.cpp:118` |
| `P_GItem_GET_BankItem_New` | 1 | 1 | `GameServer/GSGameDBThread.cpp:19704` |
| `P_GItem_ItemList_SEL` | 1 | 1 | `GameServer/GSGameDBThread.cpp:3775` |
| `P_GItem_Total_Pshop` | 動態 | 3 | `LoginServer/LoginGameDBThread.cpp:1883` |
| `P_GItem_Total_Pshop_New` | 動態 | 3 | `LoginServer/LoginGameDBThread.cpp:1880` |
| `P_GItem_Total_Trade` | 動態 | 2 | `CenterServer/CnGameDBThread.cpp:449` |
| `P_GItem_Total_Trade_New` | 動態 | 2 | `CenterServer/CnGameDBThread.cpp:447` |
| `P_GItem_Trade_BankItem_New` | 7 | 2 | `GameServer/GSGameDBThread.cpp:7475` |
| `P_GItem_UPT_UnitClassChange` | 3 | 1 | `GameServer/GSGameDBThread.cpp:20720` |
| `P_GNote_UPT_UnitClassChange` | 3 | 1 | `GameServer/GSGameDBThread.cpp:20669` |
| `P_GPShopInfo_SEL_ShopCheck` | 1 | 1 | `GameServer/GSGameDBThread.cpp:3086` |
| `P_GPShopItem_SEL` | 1 | 3 | `GameServer/GSGameDBThread.cpp:3111` |
| `P_GPet_Info_DEL` | 1 | 1 | `GameServer/GSGameDBThread.cpp:24324` |
| `P_GPet_Info_PickUP_UPT` | 1 | 2 | `GameServer/GSGameDBThread.cpp:18974` |
| `P_GPet_Info_UPD_ChangePet` | 2 | 1 | `GameServer/GSGameDBThread.cpp:21773` |
| `P_GPet_Info_UPT` | 2 | 1 | `GameServer/GSGameDBThread.cpp:19154` |
| `P_GPost_DEL_System` | 2 | 1 | `GameServer/GSGameDBThread.cpp:14476` |
| `P_GPost_DEL_Wedding` | 3 | 2 | `GameServer/GSGameDBThread.cpp:14417` |
| `P_GPost_INS` | 23 | 1 | `GameServer/GSGameDBThread.cpp:13796` |
| `P_GPshopInfo_INT` | 4 | 1 | `GameServer/GSGameDBThread.cpp:19415` |
| `P_GQuests_Complete_DEL_UnitClassChange` | 2 | 1 | `GameServer/GSGameDBThread.cpp:20766` |
| `P_GQuests_Complete_UPT_UnitClassChange` | 3 | 1 | `GameServer/GSGameDBThread.cpp:20855` |
| `P_GQuests_DEL_UnitClassChange` | 2 | 1 | `GameServer/GSGameDBThread.cpp:20809` |
| `P_GQuests_UPT_UnitClassChange` | 3 | 1 | `GameServer/GSGameDBThread.cpp:20907` |
| `P_GRiding_INT` | 3 | 1 | `GameServer/GSGameDBThread.cpp:22414` |
| `P_GRiding_SEL` | 1 | 1 | `GameServer/GSGameDBThread.cpp:22351` |
| `P_GRiding_UPD` | 4 | 1 | `GameServer/GSGameDBThread.cpp:7188` |
| `P_GRiding_UPD_Deleted` | 2 | 1 | `GameServer/GSGameDBThread.cpp:22453` |
| `P_GSkillSlot2_New_BUY` | 3 | 1 | `GameServer/GSGameDBThread.cpp:15101` |
| `P_GSkillSlot2_New_INS` | 7 | 1 | `GameServer/GSGameDBThread.cpp:5882` |
| `P_GSkillSlot2_New_SEL` | 1 | 1 | `GameServer/GSGameDBThread.cpp:2214` |
| `P_GSkillSlot_New_INS` | 6 | 2 | `GameServer/GSGameDBThread.cpp:2180` |
| `P_GSkillSlot_New_SEL` | 1 | 1 | `GameServer/GSGameDBThread.cpp:2118` |
| `P_GSkill_BeforeList_INS` | 1 | 1 | `GameServer/GSGameDBThread.cpp:16113` |
| `P_GSkill_Cash_UPD_C` | 2 | 1 | `GameServer/GSGameDBThread.cpp:21300` |
| `P_GSkill_Expand_INS` | 2 | 1 | `GameServer/GSGameDBThread.cpp:25191` |
| `P_GSkill_Expand_SEL` | 1 | 1 | `GameServer/GSGameDBThread.cpp:859` |
| `P_GSkill_Expand_UPD` | 2 | 1 | `GameServer/GSGameDBThread.cpp:25296` |
| `P_GSkill_New_All_DEL_20131212` | 9 | 2 | `GameServer/GSGameDBThread.cpp:11229` |
| `P_GSkill_New_All_DEL_UnitClassChange_20131212` | 10 | 1 | `GameServer/GSGameDBThread.cpp:20376` |
| `P_GSkill_New_SEL` | 1 | 1 | `GameServer/GSGameDBThread.cpp:2043` |
| `P_GSkill_New_UPD` | 5 | 7 | `GameServer/GSGameDBThread.cpp:11108` |
| `P_GSkill_Unsealed_UPT_UnitClassChange` | 3 | 1 | `GameServer/GSGameDBThread.cpp:20618` |
| `P_GUnitLastPosition_GET` | 1 | 2 | `Common/ODBC/StoredProcedure.cpp:362` |
| `P_GUnitLastPosition_UPT` | 4 | 1 | `GameServer/GSGameDBThread.cpp:6647` |
| `P_GUnitNickName_SEL_UnitUID` | 1 | 2 | `LoginServer/LoginGameDBThread.cpp:3348` |
| `P_GUnitPVP_Season2_GET` | 1 | 3 | `GameServer/GSGameDBThread.cpp:1081` |
| `P_GUnitPVP_Season2_UPT` | 11 | 2 | `GameServer/GSGameDBThread.cpp:5283` |
| `P_GUnitPlayInfo_INS` | 7 | 1 | `GameServer/GSGameDBThread.cpp:6694` |
| `P_GUnitPlayInfo_SEL` | 1 | 1 | `GameServer/GSGameDBThread.cpp:961` |
| `P_GUnit_CreateCNT_GET` | 1 | 2 | `GameServer/GSGameDBThread.cpp:25158` |
| `P_GUnit_UPD_UI` | 7 | 1 | `GameServer/GSGameDBThread.cpp:5130` |
| `P_GUnit_UPD_UnitClass_Admin` | 8 | 2 | `GameServer/GSGameDBThread.cpp:11431` |
| `P_GUnit_UPT_POST_GP` | 2 | 1 | `GameServer/GSGameDBThread.cpp:21340` |
| `P_GUnit_UPT_UnitClassChange` | 2 | 1 | `GameServer/GSGameDBThread.cpp:20318` |
| `P_GUnit_Userinfo_GET` | 1 | 1 | `GameServer/GSGameDBThread.cpp:9011` |
| `P_GUnit_Userinfo_GET_20131212` | 1 | 1 | `Common/ODBC/StoredProcedure.cpp:23` |
| `P_GVIPTicket_SEL` | 1 | 1 | `GameServer/GSGameDBThread.cpp:3416` |
| `P_GVIPTicket_SET` | 2 | 1 | `GameServer/GSGameDBThread.cpp:21808` |
| `P_Gpost_SEL` | 1 | 1 | `GameServer/GSGameDBThread.cpp:13933` |
| `P_Gpost_Wedding_INT` | 2 | 3 | `GameServer/GSGameDBThread.cpp:22807` |
| `P_LAccusationLog_INT` | 5 | 1 | `CenterServer/CnLogDBThread.cpp:2556` |
| `P_LApointLog_INS` | 7 | 1 | `GameServer/GSLogDBThread.cpp:6503` |
| `P_LArenaUIDCreate_SEL` | 1 | 1 | `CenterServer/CnLogDBThread.cpp:1947` |
| `P_LBossFieldLog_INS` | 6 | 1 | `CenterServer/CnLogDBThread.cpp:2743` |
| `P_LBossFieldLog_Unit_INS` | 12 | 1 | `CenterServer/CnLogDBThread.cpp:2779` |
| `P_LCenterProxy_By_ServerUID_SEL` | 2 | 1 | `CenterServer/CnLogDBThread.cpp:369` |
| `P_LCenterProxy_SEL` | 1 | 1 | `GameServer/GSLogDBThread.cpp:975` |
| `P_LChangePetLog_INS` | 4 | 1 | `GameServer/GSLogDBThread.cpp:7778` |
| `P_LChannelList_By_ServerUID_SEL` | 2 | 1 | `GameServer/GSLogDBThread.cpp:1080` |
| `P_LChannelList_SEL` | 1 | 4 | `ChannelServer/ChannelLogDBThread.cpp:321` |
| `P_LChannelReward_SEL` | 2 | 4 | `ChannelServer/ChannelLogDBThread.cpp:356` |
| `P_LCharLvUp_SET` | 4 | 1 | `GameServer/GSLogDBThread.cpp:1402` |
| `P_LCharacterLog_INS` | 17 | 1 | `GameServer/GSLogDBThread.cpp:5146` |
| `P_LChargeCashITem_INS` | 7 | 1 | `GameServer/GSLogDBThread.cpp:6258` |
| `P_LComebackUserLog_INS` | 9 | 1 | `GameServer/GSLogDBThread.cpp:6294` |
| `P_LConnectLog_INS` | 16 | 1 | `GameServer/GSLogDBThread.cpp:595` |
| `P_LCoupleSystemLog_INT` | 6 | 2 | `CenterServer/CnLogDBThread.cpp:2597` |
| `P_LDefense_Crystal_SEL` | 2 | 1 | `GlobalServer/GlobalLogDBThread.cpp:470` |
| `P_LDefense_Crystal_SET` | 4 | 1 | `GlobalServer/GlobalLogDBThread.cpp:434` |
| `P_LDisconnectReason_INS` | 41 | 1 | `GameServer/GSLogDBThread.cpp:3130` |
| `P_LDisconnectReason_New_INS` | 5 | 1 | `GameServer/GSLogDBThread.cpp:3335` |
| `P_LDisconnectUserFSM_INS` | 12 | 1 | `GameServer/GSLogDBThread.cpp:3031` |
| `P_LDungeonLeaveLog_INS` | 5 | 1 | `CenterServer/CnLogDBThread.cpp:2392` |
| `P_LDungeonLog_INS` | 51 | 1 | `CenterServer/CnLogDBThread.cpp:1243` |
| `P_LDungeonTimeHackUser_INS` | 3 | 1 | `CenterServer/CnLogDBThread.cpp:1715` |
| `P_LEnchantLog_INS` | 9 | 1 | `GameServer/GSLogDBThread.cpp:6392` |
| `P_LEvent_GlobalMission_SEL` | 0 | 1 | `GlobalServer/GlobalLogDBThread.cpp:1052` |
| `P_LEvent_GlobalMission_UPD` | 2 | 1 | `GlobalServer/GlobalLogDBThread.cpp:1020` |
| `P_LEvent_RandomEnchant_SEL` | 0 | 1 | `GlobalServer/GlobalLogDBThread.cpp:733` |
| `P_LEvent_RandomEnchant_UPD` | 3 | 1 | `GlobalServer/GlobalLogDBThread.cpp:793` |
| `P_LExchangeLimitInfo_GET` | 0 | 1 | `GlobalServer/GlobalLogDBThread.cpp:841` |
| `P_LExchangeLimitItem_GET` | 1 | 1 | `GlobalServer/GlobalLogDBThread.cpp:887` |
| `P_LExchangeLimitLog_DEL` | 1 | 1 | `GlobalServer/GlobalLogDBThread.cpp:988` |
| `P_LExchangeLimitLog_INT` | 4 | 1 | `GlobalServer/GlobalLogDBThread.cpp:947` |
| `P_LExchangeLog_INS` | 8 | 1 | `GameServer/GSLogDBThread.cpp:7208` |
| `P_LExitLog_INS` | 11 | 1 | `GameServer/GSLogDBThread.cpp:6985` |
| `P_LFieldLog_INS` | 15 | 1 | `CenterServer/CnLogDBThread.cpp:2239` |
| `P_LGlobalProxy_SEL` | 1 | 1 | `GameServer/GSLogDBThread.cpp:1174` |
| `P_LHackProcessList_SEL` | 1 | 2 | `ChannelServer/ChannelLogDBThread.cpp:546` |
| `P_LHenirHackUserLog_INS` | 5 | 1 | `CenterServer/CnLogDBThread.cpp:2669` |
| `P_LItemLog_INS` | 28 | 1 | `GameServer/GSLogDBThread.cpp:5475` |
| `P_LItemTradeError_INT` | 3 | 1 | `GameServer/GSLogDBThread.cpp:6220` |
| `P_LKomFileLog_INT` | 2 | 1 | `GameServer/GSLogDBThread.cpp:7660` |
| `P_LLoginProxy_By_ServerUID_SEL` | 2 | 1 | `LoginServer/LoginLogDBThread.cpp:247` |
| `P_LLoginProxy_SEL` | 1 | 1 | `GameServer/GSLogDBThread.cpp:1032` |
| `P_LModuleTable_INS` | 5 | 1 | `LoginServer/LoginLogDBThread.cpp:1323` |
| `P_LModuleTable_SEL` | 1 | 1 | `LoginServer/LoginLogDBThread.cpp:1231` |
| `P_LModuleTable_UPD` | 3 | 1 | `LoginServer/LoginLogDBThread.cpp:1379` |
| `P_LP2P_RelayLog_INS` | 7 | 1 | `CenterServer/CnLogDBThread.cpp:2131` |
| `P_LPost_TradeMonitor_INS` | 4 | 1 | `GameServer/GSLogDBThread.cpp:5376` |
| `P_LProductList_INS` | 6 | 1 | `GameServer/GSLogDBThread.cpp:5319` |
| `P_LSecurityTypeLog_INS` | 5 | 1 | `GameServer/GSLogDBThread.cpp:6125` |
| `P_LServerList_By_ServerSetID_SEL` | 1 | 1 | `ChannelServer/ChannelLogDBThread.cpp:856` |
| `P_LServerList_CCU_SEL` | 1 | 1 | `GameServer/GSLogDBThread.cpp:1231` |
| `P_LServerList_CCU_UPD` | 6 | 2 | `GameServer/GSLogDBThread.cpp:470` |
| `P_LServerList_SEL` | 1 | 1 | `GameServer/GSLogDBThread.cpp:505` |
| `P_LServerList_UPD` | 2 | 11 | `CenterServer/CnLogDBThread.cpp:438` |
| `P_LServerList_Verify_Connect_SEL` | 5 | 3 | `CenterServer/CnLogDBThread.cpp:497` |
| `P_LServerList_Verify_On_SEL` | 3 | 5 | `CenterServer/CnLogDBThread.cpp:291` |
| `P_LServerSimLayerTickLog_INS` | 6 | 5 | `CenterServer/CnLogDBThread.cpp:2438` |
| `P_LServer_CnProxy_Packet_Count_INS` | 5 | 1 | `GameServer/GSLogDBThread.cpp:6638` |
| `P_LServer_ErrorLog_INS` | 6 | 5 | `CenterServer/CnLogDBThread.cpp:2489` |
| `P_LServer_GSUser_Packet_Latency_INS` | 7 | 1 | `GameServer/GSLogDBThread.cpp:6559` |
| `P_LSkillPageExpandLog_INT` | 6 | 1 | `GameServer/GSLogDBThread.cpp:7749` |
| `P_LSquareTable_SEL` | 2 | 1 | `CenterServer/CnLogDBThread.cpp:411` |
| `P_LToolServerList_SEL` | 1 | 1 | `ChannelServer/ChannelLogDBThread.cpp:579` |
| `P_LTradeBank_INT` | 7 | 1 | `GameServer/GSLogDBThread.cpp:6177` |
| `P_LTrade_INS` | 8 | 1 | `CenterServer/CnLogDBThread.cpp:664` |
| `P_LUnitPVPLog_INS` | 27 | 1 | `CenterServer/CnLogDBThread.cpp:1976` |
| `P_LUnitStatistics_SET` | 67 | 1 | `GameServer/GSLogDBThread.cpp:1674` |
| `P_LUnlimitUnitClassChangeLog_INS` | 3 | 1 | `GameServer/GSLogDBThread.cpp:7897` |
| `P_MChatOption_GET` | 1 | 1 | `GameServer/GSAccountDBThread.cpp:2738` |
| `P_MChatOption_INT` | 3 | 1 | `GameServer/GSAccountDBThread.cpp:2707` |
| `P_MEvent_ExchangeQuantity_UPT` | 3 | 1 | `GameServer/GSAccountDBThread.cpp:3446` |
| `P_MPenalty_GET` | 0 | 1 | `GlobalServer/GlobalAccountDBThread.cpp:136` |
| `P_MQuests_Complete_GET` | 1 | 2 | `GameServer/GSAccountDBThread.cpp:821` |
| `P_MQuests_Complete_INT` | 4 | 1 | `GameServer/GSAccountDBThread.cpp:3280` |
| `P_MQuests_GET` | 1 | 2 | `GameServer/GSAccountDBThread.cpp:866` |
| `P_MQuests_INS_UPT` | 8 | 2 | `GameServer/GSAccountDBThread.cpp:3208` |
| `P_MQuests_Repeat_GET` | 1 | 2 | `GameServer/GSAccountDBThread.cpp:842` |
| `P_MQuests_Repeat_INT` | 4 | 1 | `GameServer/GSAccountDBThread.cpp:3264` |
| `P_MUserKeyBoard_GET` | 1 | 1 | `GameServer/GSAccountDBThread.cpp:2647` |
| `P_MUserKeyBoard_INT` | 3 | 1 | `GameServer/GSAccountDBThread.cpp:2606` |
| `P_QueryStats_INS` | 8 | 5 | `CenterServer/CnLogDBThread.cpp:26` |
| `P_Rank_SpaceTime_Day_DEL` | 1 | 2 | `LoginServer/LoginLogDBThread.cpp:707` |
| `P_Rank_SpaceTime_Day_INS` | 10 | 1 | `LoginServer/LoginLogDBThread.cpp:892` |
| `P_Rank_SpaceTime_Day_SEL` | 1 | 1 | `LoginServer/LoginLogDBThread.cpp:519` |
| `P_Rank_SpaceTime_Month_DEL` | 1 | 2 | `LoginServer/LoginLogDBThread.cpp:743` |
| `P_Rank_SpaceTime_Month_INS` | 10 | 1 | `LoginServer/LoginLogDBThread.cpp:984` |
| `P_Rank_SpaceTime_Month_SEL` | 1 | 1 | `LoginServer/LoginLogDBThread.cpp:607` |
| `P_Rank_SpaceTime_Week_DEL` | 1 | 2 | `LoginServer/LoginLogDBThread.cpp:725` |
| `P_Rank_SpaceTime_Week_INS` | 10 | 1 | `LoginServer/LoginLogDBThread.cpp:938` |
| `P_Rank_SpaceTime_Week_SEL` | 1 | 1 | `LoginServer/LoginLogDBThread.cpp:563` |
| `P_ReleaseTick_SEL` | 1 | 8 | `CenterServer/CnLogDBThread.cpp:1032` |
| `P_ResurrectionStoneLog_INS` | 4 | 1 | `GameServer/GSLogDBThread.cpp:3444` |
| `P_STrade_INS` | 9 | 1 | `CenterServer/CnLogDBThread.cpp:710` |
| `P_StatCCUMinuteGuestUser_INS` | 4 | 2 | `LoginServer/LoginLogDBThread.cpp:450` |
| `P_StatCCUMinute_INS` | 4 | 1 | `LoginServer/LoginLogDBThread.cpp:1109` |
| `P_StatCCUMinute_Nowtime_SEL` | 3 | 1 | `ChannelServer/ChannelLogDBThread.cpp:445` |
| `P_StatCCUMinute_SEL` | 3 | 1 | `ChannelServer/ChannelLogDBThread.cpp:433` |
| `P_StatCCUMinute_Today_SEL` | 2 | 1 | `ChannelServer/ChannelLogDBThread.cpp:411` |
| `P_StatCCUMinute_Yesterday_SEL` | 2 | 1 | `ChannelServer/ChannelLogDBThread.cpp:422` |
| `P_StatsAbnormalReason_SEL` | 4 | 1 | `GameServer/GSLogDBThread.cpp:4767` |
| `P_StatsAbusingLog_INS` | 14 | 1 | `CenterServer/CnLogDBThread.cpp:929` |
| `P_StatsAllSkillDelete_INS` | 5 | 1 | `GameServer/GSLogDBThread.cpp:4648` |
| `P_StatsAttrib_AttachLog_INS` | 10 | 1 | `GameServer/GSLogDBThread.cpp:5086` |
| `P_StatsCSPLog_INS` | 6 | 1 | `GameServer/GSLogDBThread.cpp:4688` |
| `P_StatsCashLog_INS` | 7 | 1 | `GameServer/GSLogDBThread.cpp:3515` |
| `P_StatsCharmItemLog_Direct_INS` | 6 | 1 | `GameServer/GSLogDBThread.cpp:4492` |
| `P_StatsCharmItemLog_INS` | 5 | 1 | `GameServer/GSLogDBThread.cpp:4538` |
| `P_StatsDecomposition_INS` | 4 | 1 | `GameServer/GSLogDBThread.cpp:4144` |
| `P_StatsEnchantLog_INS` | 7 | 1 | `GameServer/GSLogDBThread.cpp:4045` |
| `P_StatsFieldBossKill_INS` | 3 | 1 | `CenterServer/CnLogDBThread.cpp:2716` |
| `P_StatsFieldBossSpawn_INS` | 2 | 1 | `CenterServer/CnLogDBThread.cpp:2692` |
| `P_StatsGetItemLog_INS` | 5 | 1 | `GameServer/GSLogDBThread.cpp:4001` |
| `P_StatsItemBreak_INS` | 5 | 1 | `GameServer/GSLogDBThread.cpp:4186` |
| `P_StatsItemResurrection_INS` | 5 | 1 | `GameServer/GSLogDBThread.cpp:4449` |
| `P_StatsJackPot_INS` | 5 | 1 | `GameServer/GSLogDBThread.cpp:3478` |
| `P_StatsLoginLOG_INS` | 4 | 1 | `ChannelServer/ChannelLogDBThread.cpp:890` |
| `P_StatsMegaphone_INS` | 3 | 1 | `GameServer/GSLogDBThread.cpp:4731` |
| `P_StatsMoneyLog_INS` | 6 | 1 | `GameServer/GSLogDBThread.cpp:4094` |
| `P_StatsMoneySupply_INS` | 34 | 1 | `GameServer/GSLogDBThread.cpp:2619` |
| `P_StatsNickNameChange_INS` | 3 | 1 | `GameServer/GSLogDBThread.cpp:4581` |
| `P_StatsNickNameRestore_INS` | 3 | 1 | `GameServer/GSLogDBThread.cpp:4614` |
| `P_StatsQuestInfo_SET` | 8 | 1 | `GameServer/GSLogDBThread.cpp:2864` |
| `P_StatsSealLog_INS` | 5 | 1 | `GameServer/GSLogDBThread.cpp:4792` |
| `P_StatsSpiritLog_INS` | 5 | 1 | `GameServer/GSLogDBThread.cpp:4927` |
| `P_StatsStoneCnt_SET` | 3 | 1 | `CenterServer/CnLogDBThread.cpp:815` |
| `P_StatsTimeSpaceTop100_INS` | 4 | 1 | `CenterServer/CnLogDBThread.cpp:1204` |
| `P_StatsVsMap_SET` | 3 | 1 | `GameServer/GSLogDBThread.cpp:706` |
| `P_UnitStatistics_Delete_SET` | 2 | 1 | `GameServer/GSLogDBThread.cpp:3382` |
| `P_UnitStatistics_UnitClass_UPD` | 3 | 1 | `GameServer/GSLogDBThread.cpp:3414` |
| `P_statsEnchantAid_INS` | 7 | 1 | `GameServer/GSLogDBThread.cpp:4371` |
| `P_statsHackUser_INS` | 3 | 1 | `GameServer/GSLogDBThread.cpp:4834` |
| `get_useruid_by_userid` | 1 | 1 | `Common/ODBC/StoredProcedure.cpp:298` |
| `gup_change_nickname` | 2 | 1 | `GameServer/GSGameDBThread.cpp:15969` |
| `gup_check_nickname` | 1 | 4 | `GameServer/GSGameDBThread.cpp:12554` |
| `gup_create_guild` | 4 | 1 | `LoginServer/LoginGameDBThread.cpp:2655` |
| `gup_create_guild_check` | 2 | 1 | `LoginServer/LoginGameDBThread.cpp:2592` |
| `gup_create_guild_member` | 3 | 2 | `GameServer/GSGameDBThread.cpp:17256` |
| `gup_create_pet` | 9 | 1 | `GameServer/GSGameDBThread.cpp:18842` |
| `gup_create_unit_set_promotion` | 1 | 2 | `GameServer/GSGameDBThread.cpp:9706` |
| `gup_delete_all_guild_skill` | 3 | 1 | `GameServer/GSGameDBThread.cpp:18366` |
| `gup_delete_guild` | 2 | 1 | `GameServer/GSGameDBThread.cpp:17829` |
| `gup_delete_guild_bbs` | 1 | 3 | `LoginServer/LoginGameDBThread.cpp:1138` |
| `gup_delete_guild_bbs_join` | 2 | 1 | `LoginServer/LoginGameDBThread.cpp:192` |
| `gup_delete_guild_member` | 2 | 3 | `GameServer/GSGameDBThread.cpp:10053` |
| `gup_friend_accept` | 5 | 1 | `GameServer/GSGameDBThread.cpp:16558` |
| `gup_friend_block_unblock` | 4 | 2 | `GameServer/GSGameDBThread.cpp:16633` |
| `gup_friend_delete` | 2 | 2 | `GameServer/GSGameDBThread.cpp:16596` |
| `gup_friend_get_group_list` | 1 | 1 | `GameServer/GSGameDBThread.cpp:2768` |
| `gup_friend_get_list` | 1 | 1 | `GameServer/GSGameDBThread.cpp:2749` |
| `gup_friend_get_message` | 1 | 1 | `GameServer/GSGameDBThread.cpp:2785` |
| `gup_friend_group_delete` | 2 | 1 | `GameServer/GSGameDBThread.cpp:16846` |
| `gup_friend_group_make` | 3 | 1 | `GameServer/GSGameDBThread.cpp:16779` |
| `gup_friend_group_rename` | 3 | 1 | `GameServer/GSGameDBThread.cpp:16813` |
| `gup_friend_move` | 3 | 1 | `GameServer/GSGameDBThread.cpp:16745` |
| `gup_friend_request` | 5 | 1 | `GameServer/GSGameDBThread.cpp:16488` |
| `gup_friend_send_message` | 4 | 1 | `GameServer/GSGameDBThread.cpp:16876` |
| `gup_get_Character_Count` | 1 | 1 | `GameServer/GSGameDBThread.cpp:3066` |
| `gup_get_PShop_info` | 0 | 1 | `LoginServer/LoginGameDBThread.cpp:1574` |
| `gup_get_cash_skill_point_info` | 1 | 1 | `GameServer/GSGameDBThread.cpp:1999` |
| `gup_get_guild_bbs_join_list` | 0 | 1 | `LoginServer/LoginGameDBThread.cpp:1035` |
| `gup_get_guild_bbs_list` | 0 | 1 | `LoginServer/LoginGameDBThread.cpp:1010` |
| `gup_get_guild_info` | 1 | 4 | `GameServer/GSGameDBThread.cpp:17908` |
| `gup_get_guild_member_grade` | 1 | 3 | `Common/ODBC/StoredProcedure.cpp:327` |
| `gup_get_guild_member_info` | 1 | 1 | `LoginServer/LoginGameDBThread.cpp:417` |
| `gup_get_guild_skill_list_new` | 1 | 2 | `LoginServer/LoginGameDBThread.cpp:477` |
| `gup_get_guild_skill_point_info` | 1 | 2 | `LoginServer/LoginGameDBThread.cpp:450` |
| `gup_get_henir_reward_cnt` | 2 | 1 | `GameServer/GSGameDBThread.cpp:3267` |
| `gup_get_item_list_pet` | 1 | 1 | `GameServer/GSGameDBThread.cpp:3652` |
| `gup_get_item_list_seal` | 1 | 1 | `GameServer/GSGameDBThread.cpp:3717` |
| `gup_get_my_guild_info` | 1 | 4 | `GameServer/GSGameDBThread.cpp:2864` |
| `gup_get_nickname` | 1 | 1 | `GameServer/GSGameDBThread.cpp:18599` |
| `gup_get_note` | 1 | 1 | `GameServer/GSGameDBThread.cpp:2406` |
| `gup_get_notecnt` | 1 | 1 | `GameServer/GSGameDBThread.cpp:2386` |
| `gup_get_pet_list` | 1 | 1 | `GameServer/GSGameDBThread.cpp:2916` |
| `gup_get_rank_exp` | 0 | 1 | `LoginServer/LoginGameDBThread.cpp:249` |
| `gup_get_rank_myrecord` | 1 | 1 | `GameServer/GSGameDBThread.cpp:2806` |
| `gup_get_rank_vs` | 0 | 1 | `LoginServer/LoginGameDBThread.cpp:272` |
| `gup_get_recommend_list_me` | 1 | 1 | `GameServer/GSGameDBThread.cpp:18632` |
| `gup_get_remaintime` | 1 | 1 | `GameServer/GSGameDBThread.cpp:2700` |
| `gup_get_resurrection_stone_autopay` | 1 | 1 | `GameServer/GSGameDBThread.cpp:1624` |
| `gup_get_select_unit` | 1 | 1 | `GameServer/GSGameDBThread.cpp:19626` |
| `gup_get_unit_lastpoint` | 1 | 1 | `GameServer/GSGameDBThread.cpp:1172` |
| `gup_get_unit_name` | 1 | 1 | `GameServer/GSGameDBThread.cpp:23194` |
| `gup_get_unitclass_by_unituid` | 1 | 2 | `GameServer/GSGameDBThread.cpp:10499` |
| `gup_get_unitclass_level` | 1 | 1 | `GameServer/GSGameDBThread.cpp:15470` |
| `gup_get_unsealed_skill_info` | 1 | 1 | `GameServer/GSGameDBThread.cpp:2030` |
| `gup_insert_Title` | 3 | 2 | `GameServer/GSGameDBThread.cpp:15722` |
| `gup_insert_cash_skill_point_info` | 3 | 1 | `GameServer/GSGameDBThread.cpp:16055` |
| `gup_insert_guild_bbs` | 3 | 2 | `LoginServer/LoginGameDBThread.cpp:1162` |
| `gup_insert_guild_bbs_join` | 3 | 1 | `LoginServer/LoginGameDBThread.cpp:1289` |
| `gup_insert_guild_cash_skill_point_info` | 3 | 1 | `LoginServer/LoginGameDBThread.cpp:791` |
| `gup_insert_note` | 3 | 1 | `GameServer/GSGameDBThread.cpp:18770` |
| `gup_insert_notecnt` | 2 | 1 | `GameServer/GSGameDBThread.cpp:18735` |
| `gup_insert_patchitem` | 1 | 1 | `GameServer/GSGameDBThread.cpp:16904` |
| `gup_insert_querystats` | 7 | 5 | `CenterServer/CnGameDBThread.cpp:26` |
| `gup_insert_rank_myrecord` | 6 | 1 | `GameServer/GSGameDBThread.cpp:6271` |
| `gup_insert_unsealed_skill` | 2 | 4 | `GameServer/GSGameDBThread.cpp:11606` |
| `gup_insert_xmas_event` | 2 | 1 | `GameServer/GSGameDBThread.cpp:18477` |
| `gup_restore_nickname` | 2 | 2 | `GameServer/GSGameDBThread.cpp:12599` |
| `gup_select_event_account_acc` | 1 | 1 | `GameServer/GSGameDBThread.cpp:2722` |
| `gup_select_event_account_nor` | 1 | 1 | `GameServer/GSGameDBThread.cpp:2676` |
| `gup_select_unit_new` | 2 | 1 | `GameServer/GSGameDBThread.cpp:678` |
| `gup_update_Character_Count` | 3 | 1 | `GameServer/GSGameDBThread.cpp:6543` |
| `gup_update_PShop_info_IsPShopOpen` | 2 | 2 | `LoginServer/LoginGameDBThread.cpp:1762` |
| `gup_update_PShop_info_On_Off` | 2 | 1 | `LoginServer/LoginGameDBThread.cpp:2304` |
| `gup_update_PShop_info_PShopName` | 2 | 1 | `LoginServer/LoginGameDBThread.cpp:1896` |
| `gup_update_PShopinfo` | 5 | 1 | `LoginServer/LoginGameDBThread.cpp:1802` |
| `gup_update_cash_skill_period` | 2 | 1 | `GameServer/GSGameDBThread.cpp:16040` |
| `gup_update_cash_skill_point_info` | 2 | 3 | `GameServer/GSGameDBThread.cpp:11067` |
| `gup_update_event_account_nor` | 3 | 2 | `GameServer/GSGameDBThread.cpp:15236` |
| `gup_update_guild_cash_skill_period` | 2 | 1 | `LoginServer/LoginGameDBThread.cpp:750` |
| `gup_update_guild_cash_skill_point_info` | 3 | 3 | `GameServer/GSGameDBThread.cpp:18238` |
| `gup_update_guild_exp` | 3 | 1 | `GameServer/GSGameDBThread.cpp:18099` |
| `gup_update_guild_lastdate` | 2 | 1 | `GameServer/GSGameDBThread.cpp:6328` |
| `gup_update_guild_level` | 2 | 1 | `LoginServer/LoginGameDBThread.cpp:524` |
| `gup_update_guild_master` | 5 | 1 | `GameServer/GSGameDBThread.cpp:17325` |
| `gup_update_guild_maxno` | 2 | 1 | `GameServer/GSGameDBThread.cpp:17959` |
| `gup_update_guild_member_exp` | 3 | 3 | `GameServer/GSGameDBThread.cpp:6360` |
| `gup_update_guild_member_grade` | 3 | 1 | `GameServer/GSGameDBThread.cpp:17367` |
| `gup_update_guild_member_message` | 3 | 1 | `GameServer/GSGameDBThread.cpp:17748` |
| `gup_update_guild_message` | 3 | 1 | `GameServer/GSGameDBThread.cpp:17446` |
| `gup_update_guild_skill_info_new` | 4 | 3 | `GameServer/GSGameDBThread.cpp:18194` |
| `gup_update_guild_skill_point` | 2 | 6 | `GameServer/GSGameDBThread.cpp:18279` |
| `gup_update_henir_reward_cnt` | 4 | 1 | `GameServer/GSGameDBThread.cpp:6596` |
| `gup_update_item_period` | 3 | 1 | `GameServer/GSGameDBThread.cpp:19211` |
| `gup_update_item_position_pet` | 5 | 1 | `GameServer/GSGameDBThread.cpp:4905` |
| `gup_update_item_seal` | 2 | 6 | `CenterServer/CnGameDBThread.cpp:172` |
| `gup_update_pet_call` | 2 | 2 | `GameServer/GSGameDBThread.cpp:19037` |
| `gup_update_pet_info` | 9 | 1 | `GameServer/GSGameDBThread.cpp:6487` |
| `gup_update_remaintime` | 3 | 2 | `GameServer/GSGameDBThread.cpp:6436` |
| `gup_update_remaintime_account` | 3 | 1 | `GameServer/GSGameDBThread.cpp:6410` |
| `gup_update_resurrection_stone_autopay` | 2 | 1 | `GameServer/GSGameDBThread.cpp:5531` |
| `gup_update_title` | 3 | 2 | `GameServer/GSGameDBThread.cpp:15704` |
| `gup_update_unit_lastpoint` | 2 | 1 | `GameServer/GSGameDBThread.cpp:5466` |
| `gup_update_ussize` | 3 | 1 | `GameServer/GSGameDBThread.cpp:15162` |
| `lup_get_LGlobalProxy` | 1 | 1 | `GlobalServer/GlobalLogDBThread.cpp:256` |
| `lup_insert_catch_hackuser_info` | 3 | 1 | `GameServer/GSLogDBThread.cpp:7182` |
| `lup_insert_inventory_ED_log` | 7 | 1 | `GameServer/GSLogDBThread.cpp:7708` |
| `lup_insert_pirate_EventInfo` | 5 | 1 | `GlobalServer/GlobalLogDBThread.cpp:1107` |
| `lup_insert_store_log` | 8 | 1 | `LoginServer/LoginLogDBThread.cpp:1530` |
| `lup_update_stone_cnt` | 2 | 1 | `GameServer/GSLogDBThread.cpp:7113` |
| `mup_auth_global_user` | 1 | 2 | `ChannelServer/ChannelAccountDBThread.cpp:141` |
| `mup_auth_user` | 5 | 2 | `LoginServer/LoginAccountDBThread.cpp:288` |
| `mup_create_Comebackuser_info` | 4 | 1 | `GameServer/GSAccountDBThread.cpp:2024` |
| `mup_create_global_user` | 8 | 1 | `ChannelServer/ChannelAccountDBThread.cpp:196` |
| `mup_create_nx_user` | 8 | 1 | `LoginServer/LoginAccountDBThread.cpp:397` |
| `mup_create_second_pw` | 2 | 1 | `GameServer/GSAccountDBThread.cpp:1801` |
| `mup_create_user` | 4 | 1 | `LoginServer/LoginAccountDBThread.cpp:144` |
| `mup_delete_second_pw` | 2 | 1 | `GameServer/GSAccountDBThread.cpp:1830` |
| `mup_get_Comebackuser_info` | 1 | 1 | `GameServer/GSAccountDBThread.cpp:1377` |
| `mup_get_MessengerSN` | 2 | 1 | `GameServer/GSAccountDBThread.cpp:279` |
| `mup_get_TradeBlock_user` | 0 | 1 | `LoginServer/LoginAccountDBThread.cpp:1243` |
| `mup_get_UserUID_Count` | 1 | 2 | `LoginServer/LoginAccountDBThread.cpp:632` |
| `mup_get_add` | 0 | 2 | `ChannelServer/ChannelAccountDBThread.cpp:756` |
| `mup_get_authority_list` | 1 | 1 | `GameServer/GSAccountDBThread.cpp:586` |
| `mup_get_comeback_logout` | 1 | 2 | `GameServer/GSAccountDBThread.cpp:1417` |
| `mup_get_rejected_user` | 0 | 1 | `LoginServer/LoginAccountDBThread.cpp:1221` |
| `mup_get_release_tick` | 0 | 2 | `ChannelServer/ChannelAccountDBThread.cpp:714` |
| `mup_get_second_pw_Info` | 1 | 3 | `GameServer/GSAccountDBThread.cpp:1297` |
| `mup_insert_MessengerSN` | 3 | 3 | `GameServer/GSAccountDBThread.cpp:636` |
| `mup_insert_TradeBlock_user` | 2 | 1 | `LoginServer/LoginAccountDBThread.cpp:1363` |
| `mup_insert_comeback_logout` | 2 | 1 | `GameServer/GSAccountDBThread.cpp:2083` |
| `mup_insert_hackerlist` | 1 | 1 | `GameServer/GSAccountDBThread.cpp:1196` |
| `mup_insert_hacking_user` | 2 | 1 | `GameServer/GSAccountDBThread.cpp:1254` |
| `mup_insert_querystats` | 7 | 4 | `ChannelServer/ChannelAccountDBThread.cpp:32` |
| `mup_insert_rejected_user` | 2 | 1 | `LoginServer/LoginAccountDBThread.cpp:1326` |
| `mup_insert_user_play_time_all` | 17 | 1 | `GameServer/GSAccountDBThread.cpp:341` |
| `mup_login_mornitor_user` | 2 | 1 | `ChannelServer/ChannelAccountDBThread.cpp:644` |
| `mup_set_play_guide` | 2 | 1 | `GameServer/GSAccountDBThread.cpp:511` |
| `mup_set_user_authority` | 2 | 1 | `GameServer/GSAccountDBThread.cpp:548` |
| `mup_update_Comebackuser_finish` | 1 | 2 | `GameServer/GSAccountDBThread.cpp:1456` |
| `mup_update_UserUID_Count` | 3 | 1 | `LoginServer/LoginAccountDBThread.cpp:1146` |
| `mup_update_hackerlist` | 2 | 1 | `GameServer/GSAccountDBThread.cpp:1166` |
| `mup_update_islogin` | 2 | 1 | `LoginServer/LoginAccountDBThread.cpp:1123` |
| `mup_update_isrecommend` | 1 | 1 | `GameServer/GSAccountDBThread.cpp:1139` |
| `mup_update_login_time` | 1 | 1 | `GameServer/GSAccountDBThread.cpp:483` |
| `mup_update_second_pw` | 3 | 1 | `GameServer/GSAccountDBThread.cpp:1858` |
| `mup_update_second_pw_authfailed` | 1 | 1 | `GameServer/GSAccountDBThread.cpp:1761` |
| `mup_update_second_pw_authsuccess` | 2 | 1 | `GameServer/GSAccountDBThread.cpp:1733` |
| `mup_update_securitytype` | 2 | 1 | `GameServer/GSAccountDBThread.cpp:1888` |
| `mup_update_user_otp` | 2 | 4 | `ChannelServer/ChannelAccountDBThread.cpp:254` |
| `mup_verify_user_otp` | 2 | 3 | `ChannelServer/ChannelAccountDBThread.cpp:416` |
| `spCoupenItemList` | 0 | 1 | `Common/OnlyGlobal/AuthAndBilling/TW/GSGASHBillingThread.cpp:191` |
| `sp_ConvertCenter_Exchange` | 5 | 1 | `Common/OnlyGlobal/AuthAndBilling/TW/GSGASHBillingThread.cpp:117` |
| `sp_KOG_AddSuspend` | 6 | 1 | `Common/OnlyGlobal/AuthAndBilling/TW/GSGASHBillingThread.cpp:281` |
| `temp_get_info` | 1 | 1 | `Common/DBConnectionManager.cpp:302` |

⇒ **這張表就是「要從資料庫匯出哪些 SP」的清單**（§3.9.6 的前置作業）。
⇒ arity 可以直接對照匯出結果驗證：若匯出的 SP 參數個數與本表不符，
  表示匯出的版本與這份原始碼不是同一版。

#### 仍然無法回答的部分（維持 §3.10.7 的結論）

| 項目 | 狀態 |
|---|---|
| SP 的**內部邏輯**（SELECT/INSERT/UPDATE 敘述） | ❌ 原始碼內完全沒有 |
| 輸出欄位**名稱** | ❌ |
| OUTPUT 參數的**資料型別** | ❌ |
| 上面 3 項的取得方式 | 只能從執行中的 SQL Server 匯出（`§3.9.6`、`11_audit.md` §4） |

⇒ **(f) 能做的到此為止。** 反推得到的是「呼叫契約」，不是「SP 本體」。
差別在於：知道契約可以**驗證匯出是否正確**、可以**先寫出呼叫端的新實作**，
但不能**取代**匯出這個動作。


### 3.11 交易邊界：**根本不在客戶端**

這一節只有一個結論，但它決定 §4 之後所有設計：

| 檢查項 | 結果 | 位置 |
|---|---|---|
| `BeginTrans` / `CommitTrans` / `RollbackTrans` | **0** | 全 `KncWX2Server/` |
| `SQLEndTran` / `SQLTransact` | **0** | 全 `KncWX2Server/` |
| `SQLSetConnectAttr`（含 `SQL_AUTOCOMMIT_OFF`） | **0** | 全 `KncWX2Server/` |
| `SQLMoreResults` | **0** | 全 `KncWX2Server/` |
| 實際執行方式 | `SQLExecDirectW( m_hStmt, sql, SQL_NTS )` 單次 | `Odbc.cpp:329`（重連重試路徑另有 `:377`，見下） |

> ⚠️ **輪次 27 補註**：`SQLExecDirectW` 全檔有 **2 個呼叫點**，不是 1 個：
> `Odbc.cpp:329`（正常路徑）與 `Odbc.cpp:377`（**連線失敗後重連，再執行同一句**）。
> 兩者都是「同一句 SQL 執行一次」的語意，所以上表「單次」的結論不變；
> 但若把「單次」理解成「全檔只有一個呼叫點」就會誤判
> —— 重試路徑會讓同一句 SQL 在斷線重連後**再送一次**，
> 這是 idempotency 設計時必須考慮的（見 `11` §3 的 `08S01` 重送條目）。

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

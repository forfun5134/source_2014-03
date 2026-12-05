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

### 1.2 數值（**以 preprocessor 實際展開**，非人工計數）

> 本節數字是以「`ServerDefine.h` 真正展開 + 遞迴走訪 `#include`」得到的，
> 而不是數 `_ENUM(` 出現次數。兩者差很多，原因見 §1.2.1。

> 🔴 **輪次 40 重大更正：槽位數是 3,386，不是 3,384。**
>
> `tools/expand_eventid.py` 的正則原本寫 `_ENUM\(`，
> **不容許 `_ENUM ( EGS_XTRAP_REQ )` 這種中間有空格的寫法**。
> `EventID_Client_Global.h:137-138` 正好有 2 個這樣寫的，
> 於是工具漏算 2 個槽位，並讓 `EGS_CLIENT_EVENT_ID_END` 少 2：
>
> | | 修正前（錯） | **修正後（正確）** |
> |---|---|---|
> | 槽位 | 3,384 | **3,386** |
> | 真實訊息 ID | 3,381 | **3,383** |
> | `EGS_CLIENT_EVENT_ID_END` | 1,322 | **1,324** |
> | 伺服器段起點 | 1,323 | **1,325** |
> | `EVENT_EVENTID_SENTINEL` | 3,383 | **3,385** |
> | `ERM_JOIN_ROOM_REQ` | 1,381 | **1,383** |
> | `DBE_GAME_SELECT_UNIT_REQ` | 1,717 | **1,719** |
>
> ⚠️ **這個 bug 活了很久，因為它「自洽」**：`21 + 1302 + 2061 = 3,384` 這個算式
> 是用同一個壞掉的正則算出來的，所以加得起來。**自洽不等於正確。**
> 真正該做的是拿一個**外部約束**去撞它 —— 這次是「`_ENUM (` 有空白」這個語法事實。

#### 1.2.1 為什麼「數 `_ENUM(` 行數」會算錯

`EventID_*.h` 的條件編譯**全部都是 `//#ifdef`（被註解掉的）**，
只有最外層 `#ifdef __NEVER_DEFINED_MACRO__` 是真的在用。
用簡易 preprocessor（`ServerDefine.h` 完整展開 + 走訪 `#include`）實測：

| 檔案 | `_ENUM` 生效<br>（含 include 展開） | `//_ENUM` 行數 | 被 `#ifdef` 關掉 |
|---|---|---|---|
| `EventID_System.h` | 21 | 1 | **0** |
| `EventID_Client.h` | **1,304** | 75 | **0** |
| `OnlyGlobal/EventID_Client_Global.h` | **151** | 1 | **0** |
| `EventID_Server.h` | **2,061** | 90 | **0** |
| `OnlyGlobal/EventID_Server_Global.h` | **326** | 5 | **0** |
| **合計（三根檔，不含重複計 Global）** | **3,386** | **172** | **0** |

> ⚠️ **這張表的「合計」不能直接把五行相加**：
> 兩個 `OnlyGlobal/` 檔是被 `#include` 進 `EventID_Client.h` / `EventID_Server.h` 的，
> 它們的 `_ENUM` 已經含在 1,304 / 2,061 裡。
> 正確算式：`21（System）+ 1,304（Client）+ 2,061（Server）= 3,386`。
>
> 舊版本的 1,153 / 1,735 是**修正正則前**的數字（漏了有空格的形式）。
> 修正後 Client 是 1,304、Server 是 2,061 —— 兩者都已包含各自的 Global。

> 🔴 **輪次 40：這裡原本有一段「輪次 31 覆核：本表正確」的結論，那是錯的，已撤銷。**
>
> 輪次 31 當時的推論是：
> 「純文字計數得到 `Client_Global` 151 生效行，工具給 149，差 2；
> 但工具的 3,384 與 `EGS_CLIENT_EVENT_ID_END = 1,322` 自洽 ⇒ 以工具為準。」
>
> **這個推論的兩個前提都垮了**：
>
> 1. **工具給的 149 是錯的，151 才是對的。** 差的那 2 個正是
>    `EGS_XTRAP_REQ` / `EGS_XTRAP_ACK` —— 它們寫成 `_ENUM ( X )`（括號前有空格），
>    工具的正則 `_ENUM\(` 吃不到。**「純文字計數」比工具更準，這次。**
> 2. **「自洽」是假的。** `EGS_CLIENT_EVENT_ID_END = 1,322` 也是用同一個壞正則算的，
>    所以「工具的值」和「工具的邊界值」當然互相吻合。**用壞掉的工具驗證壞掉的工具，必然自洽。**
>
> 正確的結果：`Client_Global` = **151**、`EventID_Client.h` = **1,304**、
> `EGS_CLIENT_EVENT_ID_END` = **1,324**、槽位 = **3,386**。
>
> ✅ **本輪（40）的教訓，比數字本身重要**：
> * 兩份量測衝突時，「能與第三方自洽」**不是**充分理由 ——
>   要看那個「第三方」是不是**同一個工具**產生的。
> * 真正的第三方約束應該是**與工具無關的語法事實**
>   （例如「原始碼裡確實有人把 `_ENUM` 和 `(` 之間加了空格」）。
> * 我當時寫下「以工具為準，純文字計數判定為統計方式未對齊」，
>   等於**把唯一的正確訊號當成雜訊壓掉**。這是這輪最該記住的事。

⇒ **結論一：ID 表與國別／功能旗標完全無關。**
以 `SERV_COUNTRY_TW`、`SERV_COUNTRY_JP`、`SERV_COUNTRY_US`、完全不定義
四種 profile 各自展開，`E_SYSTEM_EVENT_ID_END`、`EVENT_EVENTID_SENTINEL`
與全部列舉子**完全相同**。
`SERV_SELECT_UNIT_PACKET_DIVISION`（`ServerDefine.h:3401` 有真的 `#define`）
在 `EventID_Client.h:45`／`EventID_Server.h:77` 也是 `//#ifdef` ⇒ **不影響 ID**。

⇒ **結論二：`#ifdef` 不是風險，`//` 才是。**
真正的風險是「有人把 `//#ifdef` 的 `//` 拿掉」或「把某行 `_ENUM` 註解掉」——
這兩種動作都會**位移之後全部 ID**。所以 `03` 卷 §8.3 的建議要改寫成：
**以「原始檔逐行雜湊」凍結，而不是以「旗標組合」凍結。**

#### 1.2.2 精確 ID 邊界（TWHK 2014-03 profile 實測）

| 邊界 | 值 | 說明 |
|---|---|---|
| `E_HEART_BEAT` | 0 | 系統第 1 個 |
| `E_SYSTEM_EVENT_ID_END` | **20** | 系統 `_ENUM` 共 **21** 行；真實訊息 ID 0 … 19（**20 個**） |
| `E_CLIENT_EVENT_ID_BEGIN` | 20 | `Event.h:18` 的**純別名**（不佔新槽） |
| 客戶端第一行 `EGS_GOOD_JOB_1_REQ` | 21 | |
| `EGS_CLIENT_EVENT_ID_END` | **1,324** | 客戶端 `_ENUM` 共 **1,304** 行；真實訊息 ID 21 … 1,323（**1,303 個**，含哨兵本身） |
| `E_SERVER_EVENT_ID_BEGIN` | 1,324 | `Event.h:22` 的**純別名**（不佔新槽） |
| 伺服器第一行 `DBE_SERVER_ON_REQ` | 1,325 | |
| `EVENT_EVENTID_SENTINEL` | **3,385** | 伺服器 `_ENUM` 共 **2,061** 行；真實訊息 ID 1,325 … 3,384（**2,060 個**） |

**正確的算式**（`tools/expand_eventid.py` 可重跑複驗）：

| 段 | 值域 | `_ENUM` 行數 | 訊息 ID 數 |
|---|---|---|---|
| system | 0 … 20 | 21（含 `E_SYSTEM_EVENT_ID_END`） | **21** |
| client | 21 … 1,324 | 1,304（含 `EGS_CLIENT_EVENT_ID_END`） | **1,304** |
| server | 1,325 … 3,385 | 2,061（含 `EVENT_EVENTID_SENTINEL`） | **2,061** |
| **合計** | 0 … 3,385 | **3,386 個槽位** | **3,386** |

⇒ **3,386（槽位）− 3 個哨兵 = 3,383（真實訊息 ID）。**
⇒ 另有 **2 個 `Event.h` 的純別名**（`E_CLIENT_EVENT_ID_BEGIN` / `E_SERVER_EVENT_ID_BEGIN`）
   與前一段哨兵同值，**不佔新槽**，不計入任何一方。

⚠️ **輪次 15／40 的兩次更正**：
   輪次 15 把「段的長度」寫成 1,301 / 2,060（那是**扣掉哨兵的區間長度**），
   卻又在合計式裡當成 `_ENUM` 行數相加；
   輪次 40 又發現工具本身漏算 2 個。
   **現在統一：槽位 = 3,386、真實訊息 ID = 3,383。**
   任何引用舊值 3,384 / 3,381 的地方都應改掉。

**抽查驗證值**（可用來驗證任何重新展開是否正確）：

| EventID | 值 |
|---|---|
| `EGS_NEW_USER_JOIN_REQ` | 28 |
| `EGS_SELECT_UNIT_ACK` | 41 |
| `EGS_END_GAME_REQ` | 199 |
| `ERM_JOIN_ROOM_REQ` | **1,383** |
| `DBE_GAME_SELECT_UNIT_REQ` | **1,719** |
| `EVENT_EVENTID_SENTINEL` | **3,385** |

> 🔧 **輪次 40**：上表四個值已按修正後的工具更新
> （`ERM_JOIN_ROOM_REQ` 1,381→1,383、`DBE_GAME_SELECT_UNIT_REQ` 1,717→1,719、
> `EVENT_EVENTID_SENTINEL` 3,383→3,385）。
> `EGS_NEW_USER_JOIN_REQ = 28`、`EGS_SELECT_UNIT_ACK = 41`、`EGS_END_GAME_REQ = 199`
> 這三個在客戶端段前部，不受漏算的 2 個影響，**未變**。

⇒ **`EventID` 用 `unsigned short` 綽綽有餘（上限 65,535）。**
migration 對照表必須是 **3,383 筆的完整映射**，不能用「連續位移差」近似。

### 1.3 依前綴分組（實測）

> 📐 **口徑宣告（輪次 38 補，輪次 40 更新數字）**：下面兩張表的「N 個」=
> 該檔 `_ENUM(...)` 的**條目總數，含邊界哨兵**。
> 客戶端的 **1,304** **包含** `EGS_CLIENT_EVENT_ID_END`（值 **1,324**）；
> 伺服器的 **2,061** **包含** `EVENT_EVENTID_SENTINEL`（值 **3,385**）。
> 因此「客戶端前綴總和 **1,278**+20+2+2+1+1 = **1,304**」自洽，
> 但**這 1,304 不是 1,304 個訊息** —— 扣掉 `_END` 哨兵後是 **1,303 個**，
> 再扣掉 §1.2 說的 2 個別名才是真實 ID 數。
> （`tools/expand_eventid.py` 給的權威值：槽位 **3,386** / 真實 ID **3,383** / 哨兵 3 / 別名 2。）
>
> **為什麼要寫這段**：`EGS_` 的數量只有在「含 `_END`」時才成立，
> 我一度以為文件多算 1，實測後確認**文件對、我的口徑錯**。
> 但讀者從原文看不出 1,304 含哨兵，會以為前綴總和 = 訊息數。

**客戶端（`EventID_Client.h` + `_Global.h`，1,304 個條目／1,303 個訊息）**

| 前綴 | 數量 | 意義 |
|---|---|---|
| `EGS_` | **1,278** | Elm → GameServer（客戶端 ↔ 伺服器主通道） |
| `ECH_` | 20 | Elm → CHannel（頻道/登入相關） |
| `ELG_` | 2 | Elm → LoGin |
| `ETR_` | 2 | Elm → TRade（交易） |
| `ENX_` | 1 | Elm → NeXon（平台） |
| `ESG_` | 1 | Elm → Global |

**伺服器（`EventID_Server.h` + `_Global.h`，2061 個條目／2060 個訊息）**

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
| `EGS_` | 4 | 伺服器端少數殘留的 `EGS_`（非客戶端通道） |
| `DMP_` / `NAVER_` / `DLG_` | 2 / 2 / 1 | 除錯轉儲 / Naver 頻道 / 下載 |
| `E_`（單底線 15 個） | 15 | **伺服器端**系統通知：`E_KICK_USER_NOT`、`E_STATISTICS_INFO_NOT`、`E_HENIR_RANKING_LOG_NOT`、`E_LOCAL_LOG_*`（9 個）、`E_DISCONNECT_SERVER_REPORT_NOT`、`E_LOCAL_LOG_UNDEFINED_QUEST_TEMPLET_NOT` |
| `EMAIL_` / `DCHATLOG_` / `EVENT_` | 各 1 | 信件 / 聊天紀錄 / 活動 |

**伺服器表總和驗算**（輪次 38 全量重算，`expand_eventid.enum_body()`）：

```
744 DBE_  + 509 ERM_  + 240 ELG_  + 108 EGB_  + 98 EPM_  + 76 ENX_
+62 ELOG_ + 49 EBILL_+ 33 EGIANT_+ 23 ECN_  + 15 E_    + 15 SOAP_
+14 ETR_  + 14 EPUBLISHER_ + 14 EPL_  + 11 EGASH_+  7 ESR_  +  6 EAS_
+ 6 EJSON_+  5 ENAUN_+  4 EGS_  +  2 DMP_  +  2 NAVER_+  1 DLG_
+ 1 EMAIL_+  1 DCHATLOG_ + 1 EVENT_  = 2,061 條目
```

`2,061` 條目 **包含** `EVENT_EVENTID_SENTINEL`（值 **3,385**），
扣掉後是 **2,060 個訊息**。✅ 與工具吻合。

> 🚨 **輪次 53 更正：本句原本寫「值 3383」，是錯的。** 正確是 **3,385**。
>
> **為什麼會寫錯（值得記下來）**：`EventID_Server.h` 是一個**獨立的 enum 檔**，
> 若把它單獨展開，`EVENT_EVENTID_SENTINEL` 是第 2,061 條 ⇒ **區域值 2,060**。
> 加上前端 client 段（`EGS_CLIENT_EVENT_ID_END` = 1,324）才是全域值。
>
> 三個檔是**三個獨立 enum**，靠 `Event.h:14-24` 的「接續賦值」串起來：
>
> ```cpp
> enum ENUM_SYSTEM_EVENT_ID {                       //  0 …  20
> #   include "EventID_System.h"
> };
> enum ENUM_CLIENT_EVENT_ID {
>     E_CLIENT_EVENT_ID_BEGIN = E_SYSTEM_EVENT_ID_END,   // ← 接續 System 的結尾
> #   include "EventID_Client.h"                          // 21 … 1324
> };
> enum ENUM_SERVER_EVENT_ID {
>     E_SERVER_EVENT_ID_BEGIN = EGS_CLIENT_EVENT_ID_END, // ← 接續 Client 的結尾
> #   include "EventID_Server.h"                         // 1325 … 3385
> };
> ```
>
> ⇒ **算 server 段的絕對值時，必須加上 1,325 這個前置偏移。**
> 我在輪次 53 實測時也**一度算出 2,060 並懷疑工具**，
> 直到發現 `EventID_Server.h` **本身沒有任何 `#include`**
> —— 「單檔展開」與「在 `Event.h` 內展開」是兩件事。
>
> 🔑 **新規則：`EventID_*.h` 的數值只能在 `Event.h` 的組合下解讀；
> 單檔展開只給出具相對值，兩者相差 1,325。**

> ⚠️ 這張表**有** `EVENT_` 這一列（`EVENT_EVENTID_SENTINEL`），
> 只是原文寫在 `EMAIL_ / DCHATLOG_ / EVENT_` 的合併格裡，
> 很容易被讀成「只有 2 個前綴」而少算 1。現已展開。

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

`KncWX2Server/Common/KncSend.h:93-101`，全部 7 個值 + 1 個遮罩：

| 值 | 名稱 |
|---|---|
| 0x100 | `SC_CLIENT` |
| 0x200 | `SC_GAME` |
| 0x300 | `SC_CENTER` |
| 0x400 | `SC_CHANNEL` |
| 0x500 | `SC_LOGIN` |
| 0x600 | `SC_SIMULATION` |
| 0x700 | `SC_GLOBAL` |
| **0x0F00** | **`SC_MASK_BIT`** |

**第 4 層 `ST_*`（send type，位元 15..12）— 輪次 36 補**

| 值 | 名稱 |
|---|---|
| 0x1000 | `ST_SAME_SERV_GROUP` |
| **0xF000** | **`ST_MASK_BIT`** |

> 🔧 **輪次 36 覆核**（`tools/expand_performer_id.py` + `KncSend.h` 逐值核對）：
>
> 1. **上表的 `0xF00` 要寫成 `0x0F00`**。原始碼是 `#define SC_MASK_BIT 0X00000F00`
>    （大寫 `0X`、四位 `0F00`）。數值相同，但 §2.1 的位元圖已是 `0x0F00`，
>    兩處寫法不一致會讓人以為是不同東西。
> 2. **原文標題寫「完整」卻漏了整個 `ST_*` 層**。§2.1 的位元圖有 `[ ST_ ][ SC_ ][ PC_ ]`
>    三層，§2.2 有 `PC_`、§2.3 有 `SC_`，`ST_` 卻沒有對應的表 ——
>    而 `PI_GS_SERVER_SAME`（`0x001204`）就是靠 `ST_SAME_SERV_GROUP` 才存在的。
>    現在補上。
> 3. `PC_MASK_BIT` 是 `0x000000FF`、`SC_MASK_BIT` 是 `0X00000F00`、
>    `ST_MASK_BIT` 是 `0x0000F000` —— 三個遮罩**互不重疊**，
>    所以 `dwPI & MASK` 的取法正確。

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

**三個層級的語意**（`KncSend.cpp:37-180`，輪次 38 逐行核對原始碼重寫）：

| 比較結果 | 語意 | 實際處理（原始碼在說什麼） |
|---|---|---|
| `iEval == 0` | 同層 | 進 `switch (GetPerformerClass(dest))`，依 `PC_*` 分派（見下） |
| `iEval > 0` | 目標層級**更高**（Game → Center） | `SiKProxyManager()->SendPacket()`，走 socket 出去 |
| `iEval < 0` | 目標層級**更低**（Center → Game） | **不是**直接交給 `KActorManager` 佇列 —— 見下方「下行的真相」 |

#### 同層分派（`iEval == 0` 或 `GetServerClass(dest) == 0`）

| `PC_*` 分支 | 行為 |
|---|---|
| `PC_SERVER` | 若 dest 的 UID 集合含本伺服器 UID ⇒ `KBaseServer::QueueingEvent()`；否則 `ProxyManager::SendPacket()` |
| **13 個 DB 類**（`PC_ACCOUNT_DB`、`PC_GAME_DB`、`PC_GAME_DB_2ND`、`PC_LOG_DB`、`PC_LOG_DB_2ND`、`PC_SMS_DB`、`PC_NX_WEB_DB`、`PC_CHAT_LOG_DB`、`PC_KOG_BILLING_DB`、`PC_PUBLISHER_BILLING_DB`、`PC_ID_PCBANG_AUTH_DB`、`PC_JP_RELAY_DB`、`PC_EVENT_DB`、`PC_PUBLISHER_AUTH_DB`、`PC_SCRIPT_DB`） | 全部 fall-through 到同一行 `SiKDBLayer()->QueueingEvent()` |
| `PC_USER` | 對 UID 集合逐一 `KActorManager::Get(uid)` 找本地 actor；找到 ⇒ `QueueingEvent(Clone())`；找不到但 trace 非空 ⇒ `ProxyManager::SendPacket()` 轉送 |
| `PC_CHARACTER` | 同上但用 `FindCID(cid)` + `QueueingByCID()` |
| `PC_ROOM` | **僅當 `GetServerClass(dest) == SC_GAME`** 才 `KRoomManager::QueueingEventToRoom()`，否則靜默丟棄 |
| `default` | 印 `"글쎄 누구한테 보내는 거냐."`（「誰知道你要發給誰」）錯誤日誌 |

> ⚠️ 上表 DB 分支實際有 **15 個** `case`（含 `PC_PUBLISHER_AUTH_DB`、`PC_SCRIPT_DB`）。
> 本文原寫「13 個」是我第一次數錯，已更正。注意 `PC_JP_RELAY_DB` 的
> `#ifdef SERV_RELAY_DB_CONNECTION` 是**被註解掉的**（`//#ifdef`）——
> 所以這個 case **無條件編譯**，即使 TWHK 沒有日本中繼 DB。

#### 下行的真相（`iEval < 0`）—— 🔴 本文原本寫錯了

原本寫「交給 `KActorManager` 佇列，下一 tick」。實際原始碼是：

```
if (iEval < 0) {
    if (GetPerformerClass(dwPIFrom_) == PC_USER) {
        // "SendPacket을 써라."（你該用 SendPacket）→ return，什麼都不做
        return;
    }
    if (spEvent_->IsEmptyTrace()) {
        // "어디로 보내야 하나.."（該往哪送..）→ return
        return;
    }
    UidType nTo = spEvent_->GetLastSenderUID();
    if (nTo == 0)  KActorManager::QueueingToAll(spEvent_);   // 廣播
    else           KActorManager::QueueingTo(nTo, spEvent_); // 沿 trace 回上一跳
}
```

也就是說，下行**不是單純排進佇列**，而是：

1. **呼叫端是使用者（`PC_USER`）時直接拒絕** —— 使用者端不得直接往下級伺服器發事件；
2. **沒有 trace 時直接丟棄**（只記錯誤日誌）；
3. 有 trace 時**沿 `GetLastSenderUID()` 回上一跳**；`nTo == 0` 才退化成廣播。

> **為什麼這件事重要**：這是整個事件路由的**迴圈防護**。
> 「往下級送」實際語意是「**沿原路退回**」，不是「送到某個下級伺服器」。
> 重寫時若照原文做成「丟進佇列下一 tick 處理」，就少了這個防護，
> 事件會在伺服器之間來回彈。

`GetServerClass(dest) == 0`（純 DB 目標，如 `PI_ACCOUNT_DB = PC_ACCOUNT_DB`，
其 `SC_` 位為 0）**不等於**「同層」，而是 `iEval == 0 || 這個條件` 的**或**關係
—— 即 DB 目標**無論層級比較結果為何**都進同層分派。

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
| `m_nActiveSkillPagesNumber` | unsigned char | `SERV_SKILL_PAGE_SYSTEM`（開） |
| **`m_nTheNumberOfSkillPagesAvailable`** | **unsigned char** | **`SERV_SKILL_PAGE_SYSTEM`（開）← 輪次 37 補** |

固定部分是 `4×3 + 4×3 = 24 bytes + 2 bytes（兩個 `unsigned char`）`，其餘為變長。

> 🔧 **輪次 37 覆核**：`tools/audit_struct_layout.py KUnitSkillData` 顯示
> 原始碼在 TWHK 下有 **9 個成員**，上表原本只有 8 列、且漏的是
> **`m_nTheNumberOfSkillPagesAvailable`**（緊接在 `m_nActiveSkillPagesNumber` 之後，
> 兩者都在 `SERV_SKILL_PAGE_SYSTEM` 內、該巨集 TWHK 開啟）。
> 少這 1 個 `unsigned char` ⇒ 後面的 `m_vecPassiveSkill` 起全部錯位。
> 修正後 9/9 全列、順序與原始碼一致。

### 3.6 `KBuffFactor` / `KBuffInfo` / `KUnitBuffInfo`

> 📌 **本節三張表已於輪次 37 用 `tools/audit_struct_layout.py` 逐欄位核對，
> `KBuffFactor` 8/8、`KBuffInfo` 3/3、`KUnitBuffInfo` 2/2 全部吻合、順序一致。**
> （工具在「同一節含多個 struct」時會把鄰居的表格一起吃進來，
> 這時它報的 `doc=` 數字只作參考；本節的 8/3/2 是人工再核過的。）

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

#### 3.7.1 🔴 輪次 37：上表漏了 10 個在 TWHK **全部開啟**的欄位

`tools/audit_struct_layout.py KUnitInfo` 逐欄位比對後發現，
`KUnitInfo` 在 TWHK profile 下**實際有 57 個成員**，上表只列了 47 個。
漏掉的 10 個，它們的 `#ifdef` **在 TWHK 全部是開啟的**（逐一驗證）：

| 遺漏欄位 | 型別 | guard 巨集 | TWHK |
|---|---|---|---|
| `m_trWarpVipEndData` | `__int64` | `SERV_ADD_WARP_BUTTON` | ✅ 開 |
| `m_iEventQuestClearCount` | `int` | `SERV_GROW_UP_SOCKET` | ✅ 開 |
| `m_iExchangeCount` | `int` | `SERV_GROW_UP_SOCKET` | ✅ 開 |
| `m_iAccumulationSpirit` | `int` | `SERV_ACCUMULATION_SPIRIT_SYSTEM` | ✅ 開 |
| `m_ucOldYearMissionRewardedLevel` | `u_char` | `SERV_NEW_YEAR_EVENT_2014` | ✅ 開 |
| `m_iNewYearMissionStepID` | `int` | `SERV_NEW_YEAR_EVENT_2014` | ✅ 開 |
| `m_ucCheckPowerCount` | `unsigned char` | `SERV_EVENT_CHECK_POWER` | ✅ 開 |
| `m_iCheckPowerTime` | `__int64` | `SERV_EVENT_CHECK_POWER` | ✅ 開 |
| `m_bCheckPowerShowPopUp` | `bool` | `SERV_EVENT_CHECK_POWER` | ✅ 開 |
| `m_ucCheckPowerScore` | `unsigned char` | `SERV_EVENT_CHECK_POWER` | ✅ 開 |

⚠️ **為什麼這比「少列一行」嚴重**：`KUnitInfo` 是**按欄位順序序列化**的
（`SERIALIZE_DEFINE_PUT` → `PutInto` / `GetFrom`）。少 10 個欄位 =
重寫出來的解碼器會在 `m_trRestoreAbleDate` 之後就停止，
**整包的尾端全部錯位**，而且因為最後幾個欄位多半是可選資料，**不會當場崩**，
只會出現「數值莫名其妙」的症狀。

**驗證方式**：`python3 tools/audit_struct_layout.py KUnitInfo`
（工具會把兩邊的欄位集合、**順序**、型別三方都比對；
本次結果：**47 個共同欄位的順序完全一致、型別標示一致**
⇒ 上表本身沒排錯，只是**不完整**。
工具另外報「文件有、原始碼沒有」7 個（`m_nMapID`、`m_ucLastTouchLineIndex`、
`m_usLastPosValue`、`m_wstrLastDate`、`m_bDeleted`、`m_trDelAbleDate`、
`m_trRestoreAbleDate`）—— 這 7 個是**上表刻意並列的 `#else` 分支**，
在 TWHK 確實不存在，**不是錯誤**。這正是工具說明裡寫的「判讀邊界 1」。）

**另一個口徑提醒**：上表第 31 列與 31' 是 `#ifdef` 二選一
（`SERV_BATTLE_FIELD_SYSTEM` 開 ⇒ `m_kLastPos`；關 ⇒ 3 個純量）。
TWHK 是**開啟**，所以 `m_nMapID` / `m_ucLastTouchLineIndex` / `m_usLastPosValue`
這三個在 TWHK **不存在**。同理第 46–49 列（`SERV_UNIT_WAIT_DELETE`）也是二選一。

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

> 🔴 **輪次 37 重大勘誤：`SERV_PRIVATE_IP_SERVER_NETWORKING` 在 TWHK 是「關」的。**
>
> 本文原本在這一行寫「（開）」。實際情況是：
>
> * `ServerDefine.h:2504` —— `#define SERV_PRIVATE_IP_SERVER_NETWORKING`
> * `ServerDefine.h:4592` —— `#undef SERV_PRIVATE_IP_SERVER_NETWORKING`  ← **在後面又關掉**
> * `ServerDefine_TWHK.h` —— **完全沒提這個巨集**（既不 define 也不 undef）
>
> ⇒ 最終狀態是 **關閉**。所以 `KServerInfo` 在 TWHK 用的是
> **單一 `m_wstrIP`**，而不是 `m_wstrPublicIP` + `m_wstrPrivateIP`。
>
> **這不是孤例**：`ServerDefine.h` 裡「前面 `#define`、後面 `#undef`」的巨集共
> **38 個**（`tools/audit_struct_layout.py --traps` 可重現）。
>
> | | |
> |---|---|
> | 曾被 `#define` 過的巨集 | **778** |
> | TWHK 最終仍生效 | **737** |
> | **先 define 後 undef（陷阱）** | **38** |
>
> 也就是說，光看「`ServerDefine.h` 裡有沒有 `#define 某巨集`」會錯 **38 次**。
> 必須把整個 include 鏈讀完、算出最終狀態。我把 38 個全部列出來供查核：
>
> `SERV_BILLING_SCRIPT_MANAGER`、`SERV_BILLING_TCP_PACKET_MAX_OVER_USER_CHECK`、
> `SERV_BUBBLE_FIGHTER_TOGETHER_EVENT`、`SERV_BUY_CASH_ITEM_LOG`、`SERV_CASH_ITEM_LIST_ADD`、
> `SERV_CHAR_CONNECT_LOG`、`SERV_CHAR_CREATE_DEL_STAT`、`SERV_CHECK_DROP_CCU`、
> `SERV_CHECK_X2_EXE_MODULE`、`SERV_CRITERION_DATE_EVENT`、`SERV_DLL_LIST_CHECK_BEFOR_LOADING`、
> `SERV_DUNGEON_STAGE_LOG`、`SERV_DUNGEON_TEMP_LOG_DB`、`SERV_GAIA_QUEST_ITEM_DROP_EVENT`、
> `SERV_HACKING_DLL_CHECK`、`SERV_LOCAL_RANKING_SYSTEM`、`SERV_MONITORING_LETTER_AND_TRADE_SMS`、
> `SERV_MORNITORING`、`SERV_NEXON_AUTH_SERVER_DISCONNECT_SMS`、`SERV_NEXON_AUTH_SOAP`、
> `SERV_NEXON_PEACE_OF_MIND_LOGIN`、`SERV_NEXON_SESSION_PROTOCOL`、`SERV_PCBANG_INCORRECT_BILLING`、
> `SERV_PRIVATE_IP_SERVER_NETWORKING`、`SERV_REFORM_SKILL_NOTE`、`SERV_ROOM_TICK_DUMP`、
> `SERV_RUNTIME_SCRIPT_FOR_SMS`、`SERV_SELECTIVE_SHUTDOWN_SYSTEM`、
> `SERV_SERIAL_NUMBER_AVAILABILITY_CHECK`、`SERV_SERIAL_NUMBER_AVAILABILITY_CHECK_IN_GAMESERVER`、
> `SERV_SERIAL_NUMBER_MORNITORING`、`SERV_SESSION_SYSTEM_ERROR`、`SERV_SHUTDOWN_SYSTEM`、
> `SERV_SHUTDOWN_SYSTEM_AUTO_CHECK`、`SERV_SMS_TEST`、`SERV_SMS_TOTAL_MANAGER`、
> `SERV_TIME_DROP_MONSTER_EVENT`、`SERV_TIME_OPEN_RANDOM_ITEM_EVENT`
>
> 好消息：把這 38 個拿去掃全 12 卷文件，**只有上面這一處**被誤標成「開」。
> 其餘 37 個文件從未聲稱它們是開的（大多根本沒提）。

```cpp
DECL_DATA( KServerInfo ) {
    int        m_iUID;
    std::wstring m_wstrName;
    int        m_iServerGroupID;
    int        m_iServerClass;
    // 以下是 #ifdef SERV_PRIVATE_IP_SERVER_NETWORKING 的二選一
    //   （TH/US 等國別走上面那條 → 兩個欄位）
    // TWHK 走這條 ↓
    std::wstring m_wstrIP;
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

以下為 **3,386** 個 EventID 槽中「最常用於重寫」的分類骨架。完整清單以 `EventID_*.h` 為準。
⚠️ 輪次 31 更正：輪次 26 曾改為 3,448，那是**六檔去重相異名**（含 165 行被 `//` 註解者），
不是槽位數。槽位的正確定義是「生效行數 + `#include` 展開」，權威值 **3,386**
（`tools/expand_eventid.py`），真實訊息 ID **3,383**。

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

### 4.4 DB 事件（`DBE_*`，**744 個**）

> 🚨 **輪次 53 更正：本節原寫「751 個」，是錯的口徑。正確是 744。**
>
> `tools/audit_event_scale.py` 會印出兩個數字，很容易抓錯：
>
> | 集合 | `DBE_` | 說明 |
> |---|---|---|
> | **集合 1**：`_ENUM` **相異名**（`re.findall`） | **751** | ⚠️ 含 **`//` 註解掉的行**與**巨集定義行** ⇒ **不是槽位數** |
> | **權威**：`expand_eventid.py` 的實際展開 | **744** | ✅ 生效條目 |
>
> 工具**自己的輸出**就寫了警告：
>
> ```
> 【集合 1】_ENUM 相異名 ⚠️ 這不是「槽位數」！
>     本集合用 re.findall 抓，會包含 (a) 被 // 註解掉的行 (b) 巨集定義行。
> ```
>
> ⇒ 751 與 §1.3 的 744 差 7，就是「被註解掉但仍在檔案裡的 `DBE_` 名字」。
> **本節應與 §1.3 用同一個口徑（744）。**

依動作分類（`tools/audit_event_scale.py` 實測，輪次 26 全面更正）：

| 前綴 | 數量 |
|---|---|
| `DBE_GET_*` | 91 |
| `DBE_INSERT_*` | 43 |
| `DBE_UPDATE_*` | 40 |
| `DBE_CHECK_*` | 31 |
| `DBE_ADMIN_*` | 27 |
| `DBE_CHANGE_*` | 25 |
| `DBE_ACCOUNT_*` | 23 |
| `DBE_DELETE_*` | 16 |
| **以上小計** | **296** |
| 其餘 455 個（其餘前綴與無前綴） | 455 |
| **合計** | **751** |

⚠️ **輪次 26 更正**：原表寫「744 個」且各分項全數偏低
（67/36/27/27/27/23/21/20/16 相加僅 264，與表頭 744 相差 480 —— 內部即已矛盾）。
另外原表把 `DBE_UPDATE_*` 列了**兩次**（27 + 27），是分類表本身的錯誤。
「744」的真身是 `EGS_` 在 `ClientPacket.h` 的 `DECL_PACKET` 相異數（見 `00` §8）。

**重要觀察**：`DBE_*` 是**訊息層**的訊息，不是 SQL。實際 SQL 呼叫在 `KStoredProcedure`（`Common/ODBC/StoredProcedure.cpp`），
以 `DO_QUERY(L"exec dbo.XXX", ...)` 巨集執行，共 **1194 個不同的 stored procedure 名稱**被呼叫
（`grep -rho "exec dbo\.[A-Za-z0-9_]*" KncWX2Server/` 去重）。

### 4.5 房間事件（`ERM_*`，**509 個**）

> 🚨 **輪次 53 更正：本節原寫「514 個」，是同一類口徑錯誤。正確是 509。**
> 514 是「集合 1（含註解行）」的數字，509 是 `expand_eventid.py` 的生效條目數。
> 兩者差 **5** = 被 `//` 註解掉的 `ERM_` 名字。
> 與 §1.3 的 509 對齊。

`ERM_` = Event Room。這些是 CenterServer 房間 FSM 的輸入/輸出：

| 動作 | 數量 |
|---|---|
| `ERM_CHANGE_*` | 62 |
| `ERM_LEAVE_*` | 38 |
| `ERM_DUNGEON_*` | 30 |
| `ERM_UPDATE_*` | 28 |
| `ERM_JOIN_*` | 23 |
| `ERM_CHECK_*` | 23 |
| `ERM_OPEN_*` | 20 |
| **以上小計** | **224** |
| 其餘 290 個 | 290 |
| **合計** | **514** |

⚠️ 輪次 26 更正：`ERM_CHANGE_*` 56→62、`ERM_UPDATE_*` 27→28，
表頭 509→514。原本分項相加僅 217，與表頭 509 相差 292。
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

| 檔案 | `enum NetErrorEnum` 條目<br>（**已扣哨兵**） | 說明 |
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

> 🚨🚨 **輪次 53 重大發現：TWHK 根本不載入上表的任何一份，它載入 `Common/NetError_def.h`（1,406 → 應為 1,367）。**
>
> 上表的 16 個檔案**全部在 `KncWX2Server/Common/Neterror/` 子目錄內**，
> 而 `KncWX2Server/Common/NetError_def.h`（上層目錄）是**另一個不同的檔**：
>
> | 檔案 | 全部條目 | 扣哨兵 | 大小 |
> |---|---|---|---|
> | `Common/NetError_def.h` ← **TWHK 實際用這個** | **1,367** | **1,366** | 287,913 B |
> | `Common/Neterror/NetError_def.h`（EU 用） | 1,407 | 1,406 | 213,654 B |
>
> **判定依據** —— `KncWX2Server/Common/NetError.h:15-41`：
>
> ```cpp
> #ifdef SERV_SEPARATE_NET_ERROR
>   #if defined( SERV_COUNTRY_TWHK )
>     #include "NetError/NetError_def_TW.h"      // ← 只有開了這個旗標才走這
>   #elif defined( SERV_COUNTRY_JP ) …
> #else //SERV_SEPARATE_NET_ERROR
>   #include "NetError_def.h"                     // ← TWHK 走這裡（上層目錄那份）
> #endif
> ```
>
> 而 **`SERV_SEPARATE_NET_ERROR` 只在 5 個檔案定義**：
> `ServerDefine_BR.h:856`、`_CN.h:347`、`_EU.h:235`、`_ID.h:276`、`_IN.h:174`
> ⚠️ **輪次 56 更正**：本段原寫「3 個檔案」（漏了 `_ID.h` 與 `_IN.h`）。TWHK 仍不在其中，**結論不變**。
> **`ServerDefine_TWHK` 相關的定義處完全沒有它。**
>
> ⇒ **TWHK 服務的 `NetError` 是 1,366 個錯誤碼，不是 1,406。**
> 上表 16 個檔（含 `NetError_def_TW.h` 的 1,406）**全部是死路徑**。
>
> ⚠️ **這也解釋了為什麼有兩份檔**：`Neterror/`（小寫 r，子目錄）是
> 「分國別」模式的檔案集，只給 EU/CN/BR 用；`Common/NetError_def.h` 是
> 「單一檔案」模式的舊路徑。**兩者檔名相同、內容不同、大小差 74 KB。**
>
> 🔑 **重寫時的必查項**：`NetError` 的條數取決於 `SERV_SEPARATE_NET_ERROR` 與
> `SERV_COUNTRY_*` 兩個旗標的組合。**只數 `Neterror/` 目錄會得到錯的答案。**

**結論**：歐盟統合伺服器（`SERV_UNITED_SERVER_EU`）的模式是「**一份列舉 + 六份在地化字串表**」，
`DE/EN/ES/FR/IT/PL` 六個檔案各提供 **1,406 條**字串，索引對齊 `NetError_def.h` 的列舉順序。

> 🔧 **輪次 38 勘誤**：本句原寫「各提供 **1407** 條」。實測是 **1,406**。
> 原因：`NetError_def.h` 有 **1,407** 條，其中 1 條是哨兵 `ERR_SENTINEL`，
> 哨兵**不對應字串** ⇒ 字串表是 `1,407 − 1 = 1,406` 條。
> `tools/audit_net_errors.py` 的「在地化字串表是否與列舉對齊」六項全部是
> `字串 1406 條 vs 主檔扣哨兵 1406 → OK`。
>
> ⚠️ **兩個「1406/1407」不是矛盾，是兩個不同口徑**，但原文沒區分，容易讀錯：
>
> | 口徑 | `NetError_def.h` | 意義 |
> |---|---|---|
> | **全部條目**（工具印的、`grep -c` 不加修飾） | **1,407** | 含哨兵 `ERR_SENTINEL` |
> | **扣哨兵**（上表用的、文件值） | **1,406** | 真實錯誤碼個數 |
> | **在地化字串條數** | **1,406** | = 扣哨兵值 ⇒ 哨兵沒有字串 |
>
> 上表的「條目」欄**一律是扣哨兵值**；下方工具原始輸出那張表
> 「全部條目」欄**一律是含哨兵值**。兩張表並存是刻意的
> （一張給讀者看語意，一張給驗算用），但必須標清楚。

這是一個乾淨的 i18n 設計，新架構應直接採用（列舉穩定、字串可插拔）。

> 📋 **`tools/audit_net_errors.py` 原始輸出（16 檔，0 項不符）**
>
> | 檔案 | 全部條目 | 扣哨兵 | 字串 |
> |---|---|---|---|
> | `NetError_def.h` | 1,407 | 1,406 | 1,407 |
> | `_TW` | 1,407 | 1,406 | 2,814 |
> | `_BR` | 1,408 | 1,407 | 2,816 |
> | `_CN` | 1,424 | 1,423 | 2,848 |
> | `_ID` | 1,408 | 1,407 | 2,816 |
> | `_IN` | 1,403 | 1,402 | 2,806 |
> | `_JP` | 1,412 | 1,411 | 2,824 |
> | `_PH` | 1,408 | 1,407 | 2,816 |
> | `_TH` | 1,408 | 1,407 | 2,816 |
> | `_US` | 1,427 | 1,426 | 2,854 |
> | `_DE/_EN/_ES/_FR/_IT/_PL` | 0 | 0 | 1,406 |
>
> （「字串」欄對國別檔是「列舉 + 字串」兩段合計，故約為條目的 2 倍；
> 對歐盟六檔是純字串表。）
>
> 🔴 **兩套副本警告**：`NetError_def*.h` 在本 repo 有**兩份內容不同的副本**：
> `Common/`（7 檔，`NetError_def.h` 1,367 條）與
> `Common/Neterror/`（16 檔完整，`NetError_def.h` 1,407 條），md5 不同。
> **本節所有數字用的是 `Common/Neterror/` 那一套**（`NetError.h` 的
> `#include "NetError/NetError_def_TW.h"` 指的也是它）。
> 引用時請一併註明，否則重跑會對不上。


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

> 重要陷阱：`ERR_ACCOUNT_BLOCK_00..04` 在檔案中的順序是
> **`00, 03, 02, 04, 01`**（輪次 38 `tools/audit_net_errors.py` 逐檔實測）。
> 因此**不能假設 ID 遞增對應語意**，必須逐條匯出。
>
> | 檔案 | 檔案中的順序 |
> |---|---|
> | `NetError_def.h`、`_TW`、`_BR`、`_CN`、`_ID`、`_PH`、`_TH`、`_US` | `00, 03, 02, 04, 01` |
> | `_IN`、`_JP` | 只有 `00` |
>
> 🔧 **輪次 38 勘誤**：原句寫「排列為 `03, 02, 04, 01`」，**漏了 `00`**，
> 而且沒說哪些國別只有 `00`。9 個國別檔的一致性是實測的，不是推論。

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

**（本節數字全部以 §8.4 的全 repo 交叉比對為準，不再用單檔估算。）**

| 項目 | 舊系統 | 新系統 |
|---|---|---|
| EventID 槽位 | **3,386**（3 哨兵 + 2 別名；真實訊息 ID 3,383） | 3,386 個常數，須凍結 |
| 其中「幽靈包」（有 ID 無 struct） | **245** | 保留空槽 + 標記「已知無效」 |
| 序列化 schema 總量 | **1,947**（1,688 `DECL_PACKET` + 259 `DECL_DATA`；見 §8.1.5） | 1,947 個 schema |
| `typedef` 別名訊息 | **417**（指向 192 種型別，`KPacketOK` 佔 142） | 共用 schema + 別名表 |
| `DECL_DATA` 純巢狀結構 | **286**（輪次 34 覆核：全 repo **369**、6 標頭 313、活 259；286 是哪個口徑**無法重現**，降為 B 級） | 共用 schema |
| `SERIALIZE_DEFINE_PUT` 實作 | **2,403** 支（全 repo `.cpp` 未註解；≈ 4,806 個 Put/Get 函式）<br>其中 6 個封包 `.cpp` 佔 **2,400**；另 3 支在 `Event.cpp`/`CSPacket.cpp`/`KncBitStream.cpp` | 由 schema 自動產生 |
| Stored procedure 呼叫點 | 1,194 | 對應 repository 方法 |
| 錯誤碼 | 1,406（TW） | 1,406 + 6 語系字串 |

**樂觀估計**：schema 化後，2,403 支手寫序列化函式變成**零手寫**，
是整個重寫最大的效率來源。

**但「自動產生」有個陷阱**：那 **15 組**「同檔兩份 `DECL_PACKET`」
＋ **1 組跨檔互補**（`EGS_GET_ITEM_FROM_LETTER_ACK`，見 §8.4.4）
＋ 245 個幽靈包 **必須先人工判定**，否則產生器會挑錯那一份。

> 🔧 原寫「17 組」，實測是 15 組；且原文漏了那 1 組**跨檔**的
> —— 跨檔的比同檔的更難發現（單檔掃描看不到）。建議的自動化流程：

1. 用真正的 preprocessor（clang `-E` 或本卷附的模擬器）展開 `ServerDefine.h`
2. 展開三個 `EventID_*.h` → 得到 3,386 筆 `(name, id, 來源行號)`
3. 展開六個 `*Packet*.h` → 得到 `(struct, 欄位, 來源行號, guard 狀態)`
4. 對撞 `.cpp` 的 `SERIALIZE_DEFINE_PUT` → 驗證「每支 `PutInto` 都吃的到對的 struct」
5. **人工複核**：15 組同檔分歧 + 1 組跨檔互補 + 245 個幽靈 + 417 個 `typedef`

⇒ **第 2 步與第 3 步務必輸出「來源行號」**，這樣 upstream 改一行就能 diff 出位移。

---

## 7. 公會 / 隊伍 / 房間的成員階級

### 7.1 公會階級：`SEnum::GUILD_USER_GRADE`（`Common/Enum/Enum.h:74-84`）

> 🔴 **輪次 39 重大勘誤：原本這張表是錯的。**
> 原文寫「0=會員、1=副會長、2=會長」，且說「從 `KUserGuildInfo` 與 `Common/Room/*` 推得」。
> 實際上原始碼有一個**明確的 enum**，不需要推：

```cpp
enum GUILD_USER_GRADE {
    GUG_INVALID     = 0,   // 무효（無效）
    GUG_MASTER,            // 마스터（會長）
    GUG_SYSOP,             // 관리자（管理者／營運）
    GUG_OLD_USER,          // 원로 길드원（資深會員）
    GUG_VIP_USER,          // 우수 길드원（優秀會員）
    GUG_NORMAL_USER,       // 일반 길드원（一般會員）
    GUG_NEW_USER,          // 신입 길드원（新進會員）
};
```

| 值 | 常數 | 意義 |
|---|---|---|
| **0** | `GUG_INVALID` | **無效值**（不是「會員」） |
| **1** | `GUG_MASTER` | 會長 |
| **2** | `GUG_SYSOP` | 管理者（營運方） |
| 3 | `GUG_OLD_USER` | 資深會員（元老） |
| 4 | `GUG_VIP_USER` | 優秀會員 |
| 5 | `GUG_NORMAL_USER` | 一般會員 |
| 6 | `GUG_NEW_USER` | 新進會員 |

**共 7 個值，不是 3 個**，而且**沒有「副會長」**。
原文的 0/1/2 = 會員/副會長/會長 **三個全錯**：
把 `GUG_INVALID`(0) 當成會員、把 `GUG_MASTER`(1) 當成副會長。

**使用處**（`LoginServer/Guild.cpp`，實測）：
* `Guild.cpp:235`、`507`：`if (grade == SEnum::GUG_MASTER)` —— 會長權限判斷
* `Guild.cpp:568-569`：`if (grade == GUG_MASTER || grade == GUG_SYSOP)` —— 會長**或**營運
  ⇒ **`GUG_SYSOP` 與 `GUG_MASTER` 是平級的特殊權限**，不是「會員」
* `Guild.cpp:856`：`GetGuildGradeMemberCount(u_char grade)` —— 按階級計數
* `Guild.cpp:640`：`switch (grade)` 分派

> ⚠️ 重寫時若照原文做成 3 級（會員/副會長/會長），
> `GUG_SYSOP`（營運帳號）會被降級成一般會員 ⇒ **權限提升漏洞**；
> 而 `GUG_INVALID` 會被誤認為合法值。

### 7.2 隊伍（Party）

`EPM_*` 事件共 **98** 個，其中 **`EPM_PARTY_` 前綴開頭 28 個**、
**名稱含 `PARTY` 字樣 85 個**。

> 📐 口徑（輪次 39 補）：原文「`EPM_PARTY_*` 28 個」用的是**前綴開頭**的算法，**正確**。
> 但容易誤讀成「所有跟 party 有關的 EPM 事件只有 28 個」——
> 實際上 85 個事件名稱裡都有 `PARTY`（例如 `EPM_INVITE_PARTY_REQ`、
> `EPM_CHANGE_PARTY_TYPE_REQ`、`EPM_GET_PARTY_INFO_FOR_MATCH_MAKING_REQ`）。
> 要估算 party 模組的工作量，**應該用 85，不是 28**。

**28 個 `EPM_PARTY_*`（前綴）清單**：
`EPM_PARTY_CHANGE_READY_{REQ,ACK,NOT}`、`EPM_PARTY_CHANGE_DUNGEON_{REQ,ACK,NOT}`、
`EPM_PARTY_GAME_START_{REQ,ACK}`、`EPM_PARTY_GAME_START_OPINION_CHECK_NOT`、
`EPM_PARTY_GAME_START_OPINION_CHECK_REPLY_NOT`、`EPM_PARTY_GAME_START_FAILED_NOT`、
`EPM_PARTY_OPEN_DUNGEON_ROOM_NOT`、`EPM_PARTY_CHANGE_HOST_{REQ,ACK,NOT}`、
`EPM_PARTY_CHANGE_NUM_OF_PER_{REQ,ACK,NOT}`、`EPM_PARTY_CHANGE_GET_ITEM_TYPE_{REQ,ACK,NOT}`、
`EPM_PARTY_BAN_USER_{REQ,ACK,NOT}`、`EPM_PARTY_FEVER_POINT_NOT`、
`EPM_PARTY_CHANGE_CHECK_MIN_LEVEL_{REQ,ACK,NOT}`、`EPM_PVP_PARTY_CHANGE_MATCH_INFO_{REQ,ACK,NOT}`

**其他常用的 party 相關事件**（不在 28 之內，但都含 PARTY）：
`EPM_INVITE_PARTY_*`(5)、`EPM_CREATE_PARTY_BY_INVITE_*`(2)、`EPM_JOIN_PARTY_NOT`、
`EPM_CLOSE_PARTY_NOT`、`EPM_LEAVE_PARTY_{REQ,ACK,NOT}`、`EPM_UPDATE_PARTY_*`(4)、
`EPM_CHANGE_PARTY_*`(4)、`EPM_CHECK_FOR_PARTY_GAME_START_*`(2)、
`EPM_GET_PARTY_INFO_FOR_*`(6)、`EPM_REGROUP_PARTY_*`(3)、自動配對系列等。

**驗證指令**：`python3 tools/expand_eventid.py` 後以
`EPM_PARTY_` 前綴 / 含 `PARTY` 兩種口徑分別過濾。

---

## 8. 訊息設計的四個「雷區」（重寫必看）

> **本節的每個數字都是用 preprocessor 展開 + 全 repo 交叉比對得到的**，
> 不是人工數 `grep`。重寫團隊可以直接信任。

### 8.1 ⚠️ 同一 EventID 有**兩份 `DECL_PACKET`**（`#ifdef` 佈局分歧）

`EGS_SELECT_UNIT_ACK` 在 `CommonPacket.h` **被宣告兩次**：

```cpp
// CommonPacket.h:8456 —— SERV_SELECT_UNIT_PACKET_DIVISION 開啟
DECL_PACKET( EGS_SELECT_UNIT_ACK ) { int m_iOK; };

// CommonPacket.h:8466 —— #else（關閉）
DECL_PACKET( EGS_SELECT_UNIT_ACK )
{
    int                 m_iOK;
    KUnitInfo           m_kUnitInfo;
    std::wstring        m_wstrUnitCreateDate;   // #ifdef SERV_CHAR_LOG
    int                 m_iRealDataED;          // #ifdef SERV_LOGOUT_ED_CHECK
    …（十餘個 #ifdef 欄位）…
};
```

但 **`ServerDefine.h:3401` 有真正的 `#define SERV_SELECT_UNIT_PACKET_DIVISION`**，
所以實際編進去的永遠是**第一個（`int m_iOK` 單欄位）**版本，
第二份（含 `KUnitInfo` 的肥版本）**永遠是死碼**。

**這不只是這一個包。** 用 preprocessor 掃描 6 個封包標頭，
`DECL_PACKET` 共出現 **2,102** 次（⚠️ 輪次 15 重測為 **2,090**，見 §8.1.5），其中：

| 分類 | 數量 | 說明 |
|---|---|---|
| 在有 `#define` 的條件下會編進去 | **1,688** | 真正存在的 `DECL_PACKET` 結構（§8.1.5 修正） |
| **幽靈（guard 巨集全 repo 從未 `#define`）** | **245** | **struct 永遠不存在**（§8.1.5 修正） |

幽靈包的成因幾乎都是「`//#define XXX` 被留在 `ServerDefine*.h` 裡」——
但 guard 是**活的 `#ifdef`**，所以 struct 消失，而 `EventID` 那一行**也是 `//#ifdef` ⇒ ID 還在**。
⇒ **出現「有 EventID、沒有 struct」的包。** 前 10 名：

| 幽靈 guard 巨集 | 幽靈包數 |
|---|---|
| `SERV_GUILD_FIND_AD` | 35 |
| `SERV_NEXON_COUPON_SYSTEM` | 20 |
| `SERV_COUNTRY_PH` | 18 |
| `SERV_RECRUIT_EVENT_BASE` | 12 |
| `SERV_CHANGE_EVENT_INFO_SCRIPT_TO_DB` | 9 |
| `SERV_EVENT_COBO_DUNGEON_AND_FIELD` | 9 |
| `SERV_COUNTRY_TH` / `_US` / `_BR` | 8 / 8 / 8 |
| `SERV_COUPON_EVENT` | 7 |

完整清單（10 個從未定義 + 75 個只以 `//#define` 存在）：

| 類別 | 巨集 |
|---|---|
| **全 repo 從未定義**（10） | `ADD_RENA_SYSTEM`、`EFFECT_TOOL`、`SERV_COUNTRY_IN`、`SERV_DUNGEON_ROOM_USER_CHECK`、`SERV_EVENT_CHUNG_GIVE_ITEM`、`SERV_EVENT_PET_INVENTORY`、`SERV_EVENT_QUEST_CHUNG_PVP_KILL`、`SERV_EVENT_VC`、`SERV_INTEGRATE_THE_CHANNEL_INFO`、`SERV_SOUTH_AMERICA` |
| **只有 `//#define`**（75） | `SERV_GUILD_FIND_AD`、`SERV_NEXON_COUPON_SYSTEM`、`SERV_COUNTRY_PH/TH/US/BR/CN`、`SERV_RECRUIT_EVENT_BASE`、`SERV_CHANGE_EVENT_INFO_SCRIPT_TO_DB`、`SERV_EVENT_COBO_DUNGEON_AND_FIELD`、`SERV_COUPON_EVENT`、`SERV_EVENT_BINGO`、`SERV_ITEM_ACTION_BY_DBTIME_SETTING`、`SERV_JUMPING_CHARACTER`… 等 |

⇒ **重寫時的 schema 數量分母是 1,947，不是 2,090，也不是 3,386。（§8.1.5 修正）**

#### 8.1.8 🔴 輪次 36 全量重測：同檔重複的真值，以及文件漏掉的「跨檔」問題

上面 §8.1 的「17 組」只算**同一個檔案內**的重複，而且只抽驗了一個。
`tools/audit_dup_decl.py` + `tools/audit_packet_shadow.py` 做全量之後，
發現三件事：

**(1) 同檔重複：兩個口徑都不是 17**

| 口徑 | 定義 | 組數 |
|---|---|---|
| A（活） | 排除 `/* */` 塊註解 | **15** |
| B（含塊註解） | 把 `/* */` 內留作參考的舊版宣告也算 | **19** |

差額 4 組全部是 `ClientPacket.h` 的 `EGS_GET_SKILL_REQ/ACK` 與
`ServerPacket.h` 的 `DBE_RESET_SKILL_REQ/ACK`
—— 它們在 `#else` 分支裡被 `/* */` 整段包住（`SERV_UPGRADE_SKILL_SYSTEM_2013` 的舊版佈局）。
**文件的 17 對不上任何一個口徑**，應以 15（活）為準。

**(2) 15 組裡有 1 組的 guard 文字上不互斥**

`DBE_UDP_CHECK_KICK_USER_NOT` 出現在 `ServerPacket.h:10616` 與 `:10966`：

| 位置 | guard | TWHK 狀態 |
|---|---|---|
| `:10616` | `UDP_CAN_NOT_SEND_USER_KICK_LOG` | `ServerDefine.h:2360` 是 **`//#define`** ⇒ 關閉 |
| `:10966` | `SERV_FIX_SYNC_PACKET_USING_RELAY` | `ServerDefine.h:2366` 是 **活 `#define`** ⇒ 開啟 |

⇒ 兩個 guard **不是** `X` / `!X` 的關係，只是「恰好」在 TWHK 下一活一死。
若哪天有人把 `UDP_CAN_NOT_SEND_USER_KICK_LOG` 打開，這裡就會**重複定義**。
（已經用 `--profile` 驗證：TWHK 下 0 組真衝突。）

**(3) 🔴 文件完全沒提的「跨檔互補宣告」：1 個，而且是活的**

```
ClientPacket.h:4593    #ifdef SERV_TRADE_LOGIC_CHANGE_LETTER
                       #else
                       DECL_PACKET( EGS_GET_ITEM_FROM_LETTER_ACK ) { 8 個欄位 };
                       #endif

CommonPacket.h:9157    #ifdef SERV_TRADE_LOGIC_CHANGE_LETTER
                       DECL_PACKET( EGS_GET_ITEM_FROM_LETTER_ACK ) { 10 個欄位 };
                       #endif
```

`SERV_TRADE_LOGIC_CHANGE_LETTER` 在 `ServerDefine.h:3053` 是 `//#define`（關閉），
所以 **TWHK 用的是 `ClientPacket.h` 那份 8 欄位版本**，`CommonPacket.h` 的
10 欄位版本是死碼。

⇒ **為什麼單檔掃描看不到**：兩份在不同檔案、互斥的 `#ifdef` 分支裡。
   §8.1 的方法是「同一檔案內數兩次」，這一份在每個檔案裡都只出現一次。
⇒ **為什麼更不能只看 `grep`**：`grep EGS_GET_ITEM_FROM_LETTER_ACK` 會看到兩份，
   但無法判斷哪一份活。`tools/audit_packet_shadow.py --detail` 才有答案。

**另外 2 組跨檔同名（`EVENT_DATA` / `KRewardData`）—— 已驗證是安全的**

`CommonPacket.h:8663/8726` 與 `CommonPacket_Global.h:458/638` 同名，
而 `CommonPacket.h:9940` **會 include** `CommonPacket_Global.h`
⇒ 兩者在**同一個翻譯單元**。原文註解（作者自述）寫得很清楚：

> `// ... 국내에서 예전에 CommonPacket.h 에 만들어 놓은거에 최신화 안하고
> // 따로 여기 만들고, 국내 들어가면 여기꺼 그대로들어가면됨`
> （國內版那時在 CommonPacket.h 做過一份、沒同步更新，這裡另做一份；
>  韓國版進來的話用這裡這份就好）

**實際驗證兩份的 guard 是互斥的**：
`CommonPacket.h` 用 `SERV_CHANGE_EVENT_INFO_SCRIPT_TO_DB`、
`*_Global.h` 用 `SERV_EVENT_DB_CONTROL_SYSTEM`，
兩者在**任何國別**都不會同時定義（實測：只開前者 ⇒ 只有 `.h` 活；
只開後者 ⇒ 只有 `_Global.h` 活；兩者都關 ⇒ 都不存在）。
⇒ **這是作者刻意設計的「各國一份」，不是 bug**。但重寫時要選**哪一份**，
不能兩份都抄。

**(4) 順帶修正一個先前的 profile 錯誤**

我一開始把 `KTDXLIB/Always.h` 也算進 TWHK profile，得到「活 1,822」。
但伺服器專案的 include 路徑是
`../Common;./;../CenterServer;./X2Data;../../X2/dat/Script;./nProtect`
（`KncWX2Server/GameServer/GameServer_2010.vcxproj` 實查）——
**沒有 `KTDXLIB`**，且 `KncWX2Server/` 內沒有任何檔案 include `Always.h`。
⇒ `Always.h` 是**客戶端**的巨集檔，不能算進伺服器 profile。
移掉之後得到 **活 1,688 / 死 402**，與 `tools/count_packets.py` 完全吻合。

> ⚠️ **這個坑值得記住**：`Always.h` 裡有 `#define SERV_FIX_SYNC_PACKET_USING_RELAY`
> 這類「名字很像伺服器巨集」的東西。把它算錯一次，
> 就會有 48 個 `#ifdef` 的判斷全部翻轉，而且**每個數字看起來都還是合理的**。
⇒ **但 migration 期間仍必須保留那 245 個 EventID 的「空槽」**（否則 ID 位移）。

### 8.1.5 🔴 輪次 15 稽核：本節先前的「幽靈包 / 1,856」論述**不成立**

本節 §8.1 先前用「`DECL_PACKET` 出現次數 − guard 巨集未定義者 = 246 幽靈」推導出
「真實 struct 1,856」。**輪次 15 用可重跑的工具（`tools/count_packets.py`、
`tools/audit_event_coverage.py`）重新驗證，發現四個錯誤**：

#### 錯誤 1：幽靈數是 245，不是 246（次要）

用「全 repo（含 `X2Lib/`）是否曾 `#define`」判定，實測 **245**（59 個 guard 巨集）。
`SERV_GUILD_FIND_AD` 35 / `SERV_NEXON_COUPON_SYSTEM` 20 / `SERV_COUNTRY_PH` 18 這三名不變。

#### 錯誤 2：`DECL_PACKET` 總數是 2,090，不是 2,102（次要）

只算 6 個封包標頭、剝掉註解後：**2,090**（活 1,688 / 死 402）。
`DECL_DATA` 另有 **313**（活 259 / 死 54）。合計 **2,403**。

#### 錯誤 3：**「1,856」不是「真實封包 struct 數」**（嚴重）

「1,856」只是「活著的 `DECL_PACKET` 行數」。它**不是「有 EventID 的封包數」**，
因為 **`_CASE` 會把事件改綁到另一個型別**：

```cpp
// Event.h:140 —— _CASE 的第二個參數就是「要反序列化成哪個型別」
#define _CASE( id, packet ) \
case id: { KSerializer ks; ks.BeginReading( &spEvent_->m_kbuff ); \
           packet kPacket; if( ks.Get( kPacket ) ) ON_##id( ..., kPacket ); } break
#define CASE( id )  _CASE( id, K##id )      // ← 只有不帶第二參數時才用同名型別
```

**實測（輪次 22 重新量測，修正了先前 422/405 的誤差）：**

| 度量 | 值 |
|---|---|
| `_CASE` 分派點 | **427** |
| 相異（事件, 型別） | **352** |
| ↳ 其中型別改綁 | **335** |
| 相異事件 | 344 |
| ↳ 其中有改綁 | **327** |

⚠️ **先前的「422 次 / 405 次（96.0%）」少算了 5 處**，原因是舊正則用
`[A-Za-z_]\w*` 抓第二引數，**抓不到含 `::` 或 `<>` 的型別**。漏掉的正是：

| 事件 | 型別 | 位置 |
|---|---|---|
| `DBE_MY_UNIT_AND_INVENTORY_INFO_LIST_REQ` | `std::wstring` | `GSGameDBThread.cpp:87` |
| `DBE_SEARCH_UNIT_REQ` | `std::wstring` | `GSGameDBThread.cpp:124` |
| `DBE_KNM_REQUEST_NEW_FRIEND_INFO_REQ` | `std::wstring` | `GSGameDBThread.cpp:125` |
| `DBE_CHARACTER_LIST_REQ` | `std::wstring` | `GSGameDBThread.cpp:594` |
| `ELOG_UPDATE_SHARE_ITEM_NOT` | `std::vector< KTradeShareItemInfo >` | `GSLogDBThread.cpp:251` |

⇒ **而這 5 處恰好是最重要的一類**：「改綁」原本被理解成「換一顆封包 struct」，
但這裡綁的是 **STL 型別**，序列化邏輯完全不同（見下方分類）。

**410 個改綁站點，按目標型別分三類**：

| 種類 | 站點 | 意思 | 重寫工作量 |
|---|---|---|---|
| `struct`（`K*`） | **374** | 換成另一顆封包 struct | 中：schema 已在別處定義，照抄即可 |
| `prim`（`UidType`/`int`/`bool`） | **31** | **完全沒有 struct**，只收一個純量 | 低，但**極易漏**（見下） |
| `STL`（`std::wstring`/`vector`） | **5** | 型別不是封包，走另一套序列化 | 高：要自己定二進位格式 |

⚠️ **31 個 `prim` 是最危險的一類**。它們的 `_CASE` 寫成
`_CASE( X, UidType )`，展開後是 `UidType kPacket; ks.Get(kPacket);`，
**整個 event 的 payload 就是一個 `UidType`**。
`Common/KncUidType.h:3` 定義 `typedef __int64 UidType;` ⇒ **8 bytes，且不是 struct**，
所以 `ks.Get()` 直接讀一個整數，沒有欄位標籤也沒有長度前綴。

其中 `ERM_CHECK_INVALID_USER_NOT` 一個事件就出現在 **8 處、7 個類別**：

| 檔案 | 伺服器 |
|---|---|
| `CenterServer/BattleFieldRoom.cpp` | Center |
| `CenterServer/DungeonRoom.cpp` | Center |
| `CenterServer/PersonalShop.cpp` | Center |
| `CenterServer/PvPRoom.cpp` | Center |
| `CenterServer/Square.cpp` | Center |
| `CenterServer/Trade.cpp` | Center |
| `CenterServer/WeddingHall.cpp` | Center |
| `LoginServer/PersonalShopAgency.cpp` | **Login** |

這是「房間踢掉無效使用者」的通用通知 —— 但注意**它跨到了 LoginServer**。
⇒ 重寫時這一個只有 8-byte payload 的通知，要在 **Center 與 Login 兩個伺服器各實作一次**。

**31 個 `prim` 的完整清單**（`UidType` 25、`int` 5、`bool` 1）：

| 事件 | 型別 | 位置 |
|---|---|---|
| `ERM_CHECK_INVALID_USER_NOT` | `UidType` | `CenterServer/BattleFieldRoom.cpp:353` |
| `ECN_CHECK_INVALID_PVP_USER_NOT` | `UidType` | `CenterServer/CnServer.cpp:411` |
| `ERM_CHECK_INVALID_USER_NOT` | `UidType` | `CenterServer/DungeonRoom.cpp:618` |
| `EPM_CHECK_INVALID_USER_NOT` | `UidType` | `CenterServer/NewCnParty.cpp:1036` |
| `EPM_CHECK_INVALID_USER_NOT` | `UidType` | `CenterServer/NewCnPartyManager.cpp:214` |
| `ERM_CHECK_INVALID_USER_NOT` | `UidType` | `CenterServer/PersonalShop.cpp:149` |
| `ERM_CHECK_INVALID_USER_NOT` | `UidType` | `CenterServer/PvPRoom.cpp:2152` |
| `ERM_FIELD_USER_FRAME_INFO_NOT` | `int` | `CenterServer/Room.cpp:484` |
| `ERM_ADD_UDP_CHECK_KICK_USER_NOT` | `UidType` | `CenterServer/Room.cpp:514` |
| `ERM_REMOVE_LANBUG_CHECK_USER_NOT` | `UidType` | `CenterServer/Room.cpp:515` |
| `ERM_REMOVE_LANBUG_VERIFY_USER_NOT` | `UidType` | `CenterServer/Room.cpp:516` |
| `ERM_CHECK_INVALID_USER_NOT` | `UidType` | `CenterServer/Square.cpp:86` |
| `ERM_SQUARE_LIST_INFO_NOT` | `UidType` | `CenterServer/Square.cpp:92` |
| `ERM_CHECK_INVALID_USER_NOT` | `UidType` | `CenterServer/Trade.cpp:130` |
| `ERM_CHECK_INVALID_USER_NOT` | `UidType` | `CenterServer/WeddingHall.cpp:159` |
| `DBE_AGREE_HACK_USER_REQ` | `UidType` | `GameServer/GSAccountDBThread.cpp:112` |
| `DBE_REPORT_HACK_USER_NOT` | `UidType` | `GameServer/GSAccountDBThread.cpp:113` |
| `DBE_FAILED_SECOND_SECURITY_REQ` | `UidType` | `GameServer/GSAccountDBThread.cpp:127` |
| `DBE_KEYBOARD_MAPPING_INFO_READ_REQ` | `UidType` | `GameServer/GSAccountDBThread.cpp:162` |
| `DBE_CHAT_OPTION_INFO_READ_REQ` | `UidType` | `GameServer/GSAccountDBThread.cpp:169` |
| `DBE_GET_PUNISHMENT_REQ` | `UidType` | `GameServer/GSAccountDBThread.cpp:212` |
| `DBE_GET_ANTI_ADDICTION_INFO_REQ` | `UidType` | `GameServer/GSAccountDBThread.cpp:217` |
| `DBE_ADMIN_INIT_SKILL_TREE_REQ` | `UidType` | `GameServer/GSGameDBThread.cpp:120` |
| `ECN_CHECK_INVALID_PVP_USER_NOT` | `UidType` | `GameServer/GameServer.cpp:1360` |
| `EGB_INCREASE_THE_PROTECTED_CRYSTAL_COUNT_NOT` | `int` | `GlobalServer/GlobalServer.cpp:552` |
| `EGB_TODAY_RANDOM_QUEST_REQ` | `UidType` | `GlobalServer/GlobalUser.cpp:124` |
| `DBE_LOCAL_RANKING_RESET_REQ` | `int` | `LoginServer/LoginGameDBThread.cpp:144` |
| `ELG_LOCAL_RANKING_SYSTEM_INFO_CHECK_NOT` | `int` | `LoginServer/LoginLocalRankingManager.cpp:162` |
| `DBE_LOCAL_RANKING_RESET_CHECK_ACK` | `int` | `LoginServer/LoginLocalRankingManager.cpp:163` |
| `ELG_CLEAR_RANKING_NOT` | `bool` | `LoginServer/LoginServer.cpp:679` |
| `ERM_CHECK_INVALID_USER_NOT` | `UidType` | `LoginServer/PersonalShopAgency.cpp:378` |

⇒ 觀察：`UidType` 那 25 個幾乎全是「對某個角色做事」的輕量指令
（踢人、懲罰查詢、鍵盤設定讀取、防沉迷資訊、技能頁重置…），
payload 就是目標角色的 UID。**這類事件最容易在重寫時被誤判成「需要完整 struct」。**

⇒ **所以「EventID ↔ struct」是一對多、多對一的關係，不是 1:1。**
⇒ **任何「用 EventID 數量估 struct 數量」或反之的推算都會錯。**

#### 8.1.5.1 同一事件在不同伺服器綁不同型別（6 個）

這是靜態分析最容易誤判的地方：一個 EventID 全域只有一個號碼，
但**不同伺服器收到它時，反序列化的型別不一樣**。

| 事件 | 型別分歧 |
|---|---|
| `DBE_SERVER_ON_ACK` | `KDBE_CENTER_*` / `KDBE_CHANNEL_*` / `KDBE_GAME_*` / `KDBE_LOGIN_SERVER_ON_ACK`（**四種**） |
| `DBE_VERIFY_SERVER_CONNECT_REQ` | `KECN_VERIFY_SERVER_CONNECT_REQ` 或 **`KNetAddress`** |
| `ELG_VERIFY_SERVER_CONNECT_REQ` | `KECN_VERIFY_SERVER_CONNECT_REQ` 或 **`KNetAddress`** |
| `DBE_ACCOUNT_SELECT_UNIT_REQ` | `KDBE_SELECT_UNIT_ACK` 或 `KEGS_SELECT_UNIT_ACK` |
| `DBE_ACCOUNT_DELETE_UNIT_REQ` | `KEGS_DELETE_UNIT_ACK` 或 `KEGS_FINAL_DELETE_UNIT_ACK` |
| `DBE_ADMIN_INIT_SKILL_TREE_REQ` | `KDBE_INIT_SKILL_TREE_REQ` 或 **`UidType`** |

⇒ 重寫時**同一個 EventID 可能需要兩套 schema**，不能建全域 1:1 對照表。

**改綁站點按伺服器分佈**：`CenterServer` **164**、`GameServer` 111、
`LoginServer` 93、`GlobalServer` 28、`ChannelServer` 7、`Common` 4、`GameClient` 3。

⇒ **`CenterServer` 佔 40%**：房間／廣場／PvP／交易全在這裡，
它們收到的事件多數來自 `GameServer`（`ERM_` 前綴），但反序列化成 `KEGS_*`（客戶端封包）。
這是「同一個封包在 Center 與 GS 之間原樣轉發」的設計。

#### 8.1.5.2 完整對照表（410 個站點）

工具：`python3 tools/audit_case_rebinding.py`（`--kind STL|prim|struct`、`--check`）

| `DBE_CHARACTER_LIST_REQ` | `std::wstring` | STL | `KncWX2Server/GameServer/GSGameDBThread.cpp:594` |
| `DBE_KNM_REQUEST_NEW_FRIEND_INFO_REQ` | `std::wstring` | STL | `KncWX2Server/GameServer/GSGameDBThread.cpp:125` |
| `DBE_MY_UNIT_AND_INVENTORY_INFO_LIST_REQ` | `std::wstring` | STL | `KncWX2Server/GameServer/GSGameDBThread.cpp:87` |
| `DBE_SEARCH_UNIT_REQ` | `std::wstring` | STL | `KncWX2Server/GameServer/GSGameDBThread.cpp:124` |
| `ELOG_UPDATE_SHARE_ITEM_NOT` | `std::vector< KTradeShareItemInfo >` | STL | `KncWX2Server/GameServer/GSLogDBThread.cpp:251` |
| `DBE_ADMIN_INIT_SKILL_TREE_REQ` | `UidType` | prim | `KncWX2Server/GameServer/GSGameDBThread.cpp:120` |
| `DBE_AGREE_HACK_USER_REQ` | `UidType` | prim | `KncWX2Server/GameServer/GSAccountDBThread.cpp:112` |
| `DBE_CHAT_OPTION_INFO_READ_REQ` | `UidType` | prim | `KncWX2Server/GameServer/GSAccountDBThread.cpp:169` |
| `DBE_FAILED_SECOND_SECURITY_REQ` | `UidType` | prim | `KncWX2Server/GameServer/GSAccountDBThread.cpp:127` |
| `DBE_GET_ANTI_ADDICTION_INFO_REQ` | `UidType` | prim | `KncWX2Server/GameServer/GSAccountDBThread.cpp:217` |
| `DBE_GET_PUNISHMENT_REQ` | `UidType` | prim | `KncWX2Server/GameServer/GSAccountDBThread.cpp:212` |
| `DBE_KEYBOARD_MAPPING_INFO_READ_REQ` | `UidType` | prim | `KncWX2Server/GameServer/GSAccountDBThread.cpp:162` |
| `DBE_LOCAL_RANKING_RESET_CHECK_ACK` | `int` | prim | `KncWX2Server/LoginServer/LoginLocalRankingManager.cpp:163` |
| `DBE_LOCAL_RANKING_RESET_REQ` | `int` | prim | `KncWX2Server/LoginServer/LoginGameDBThread.cpp:144` |
| `DBE_REPORT_HACK_USER_NOT` | `UidType` | prim | `KncWX2Server/GameServer/GSAccountDBThread.cpp:113` |
| `ECN_CHECK_INVALID_PVP_USER_NOT` | `UidType` | prim | `KncWX2Server/CenterServer/CnServer.cpp:411` |
| `ECN_CHECK_INVALID_PVP_USER_NOT` | `UidType` | prim | `KncWX2Server/GameServer/GameServer.cpp:1360` |
| `EGB_INCREASE_THE_PROTECTED_CRYSTAL_COUNT_NOT` | `int` | prim | `KncWX2Server/GlobalServer/GlobalServer.cpp:552` |
| `EGB_TODAY_RANDOM_QUEST_REQ` | `UidType` | prim | `KncWX2Server/GlobalServer/GlobalUser.cpp:124` |
| `ELG_CLEAR_RANKING_NOT` | `bool` | prim | `KncWX2Server/LoginServer/LoginServer.cpp:679` |
| `ELG_LOCAL_RANKING_SYSTEM_INFO_CHECK_NOT` | `int` | prim | `KncWX2Server/LoginServer/LoginLocalRankingManager.cpp:162` |
| `EPM_CHECK_INVALID_USER_NOT` | `UidType` | prim | `KncWX2Server/CenterServer/NewCnParty.cpp:1036` |
| `EPM_CHECK_INVALID_USER_NOT` | `UidType` | prim | `KncWX2Server/CenterServer/NewCnPartyManager.cpp:214` |
| `ERM_ADD_UDP_CHECK_KICK_USER_NOT` | `UidType` | prim | `KncWX2Server/CenterServer/Room.cpp:514` |
| `ERM_CHECK_INVALID_USER_NOT` | `UidType` | prim | `KncWX2Server/CenterServer/BattleFieldRoom.cpp:353` |
| `ERM_CHECK_INVALID_USER_NOT` | `UidType` | prim | `KncWX2Server/CenterServer/DungeonRoom.cpp:618` |
| `ERM_CHECK_INVALID_USER_NOT` | `UidType` | prim | `KncWX2Server/CenterServer/PersonalShop.cpp:149` |
| `ERM_CHECK_INVALID_USER_NOT` | `UidType` | prim | `KncWX2Server/CenterServer/PvPRoom.cpp:2152` |
| `ERM_CHECK_INVALID_USER_NOT` | `UidType` | prim | `KncWX2Server/CenterServer/Square.cpp:86` |
| `ERM_CHECK_INVALID_USER_NOT` | `UidType` | prim | `KncWX2Server/CenterServer/Trade.cpp:130` |
| `ERM_CHECK_INVALID_USER_NOT` | `UidType` | prim | `KncWX2Server/CenterServer/WeddingHall.cpp:159` |
| `ERM_CHECK_INVALID_USER_NOT` | `UidType` | prim | `KncWX2Server/LoginServer/PersonalShopAgency.cpp:378` |
| `ERM_FIELD_USER_FRAME_INFO_NOT` | `int` | prim | `KncWX2Server/CenterServer/Room.cpp:484` |
| `ERM_REMOVE_LANBUG_CHECK_USER_NOT` | `UidType` | prim | `KncWX2Server/CenterServer/Room.cpp:515` |
| `ERM_REMOVE_LANBUG_VERIFY_USER_NOT` | `UidType` | prim | `KncWX2Server/CenterServer/Room.cpp:516` |
| `ERM_SQUARE_LIST_INFO_NOT` | `UidType` | prim | `KncWX2Server/CenterServer/Square.cpp:92` |
| `DBE_ACCOUNT_CREATE_UNIT_REQ` | `KEGS_CREATE_UNIT_ACK` | struct | `KncWX2Server/GameServer/GSAccountDBThread.cpp:91` |
| `DBE_ACCOUNT_DELETE_UNIT_REQ` | `KEGS_FINAL_DELETE_UNIT_ACK` | struct | `KncWX2Server/GameServer/GSAccountDBThread.cpp:103` |
| `DBE_ACCOUNT_DELETE_UNIT_REQ` | `KEGS_DELETE_UNIT_ACK` | struct | `KncWX2Server/GameServer/GSAccountDBThread.cpp:105` |
| `DBE_ACCOUNT_QUEST_COMPLETE_GAME_DB_REQ` | `KDBE_ACCOUNT_QUEST_COMPLETE_ACK` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:443` |
| `DBE_ACCOUNT_QUEST_COMPLETE_REQ` | `KDBE_QUEST_COMPLETE_REQ` | struct | `KncWX2Server/GameServer/GSAccountDBThread.cpp:196` |
| `DBE_ACCOUNT_SELECT_UNIT_REQ` | `KDBE_SELECT_UNIT_ACK` | struct | `KncWX2Server/GameServer/GSAccountDBThread.cpp:94` |
| `DBE_ACCOUNT_SELECT_UNIT_REQ` | `KEGS_SELECT_UNIT_ACK` | struct | `KncWX2Server/GameServer/GSAccountDBThread.cpp:96` |
| `DBE_ADMIN_CHANGE_AUTH_LEVEL_REQ` | `KEGS_ADMIN_CHANGE_AUTH_LEVEL_REQ` | struct | `KncWX2Server/GameServer/GSAccountDBThread.cpp:88` |
| `DBE_ADMIN_CHANGE_ED_REQ` | `KEGS_ADMIN_CHANGE_ED_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:108` |
| `DBE_ADMIN_GET_AUTH_LEVEL_LIST_REQ` | `KEGS_ADMIN_GET_AUTH_LEVEL_LIST_REQ` | struct | `KncWX2Server/GameServer/GSAccountDBThread.cpp:89` |
| `DBE_ADMIN_GET_GUILD_SKILL_POINT_ACK` | `KELG_ADMIN_GET_GUILD_SKILL_POINT_ACK` | struct | `KncWX2Server/LoginServer/LoginServer.cpp:700` |
| `DBE_ADMIN_GET_GUILD_SKILL_POINT_REQ` | `KELG_ADMIN_GET_GUILD_SKILL_POINT_REQ` | struct | `KncWX2Server/LoginServer/LoginGameDBThread.cpp:81` |
| `DBE_ADMIN_INIT_SKILL_TREE_REQ` | `KDBE_INIT_SKILL_TREE_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:118` |
| `DBE_ADMIN_MODIFY_UNIT_LEVEL_REQ` | `KEGS_ADMIN_MODIFY_UNIT_LEVEL_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:107` |
| `DBE_BAD_ATTITUDE_USER_LOG_NOT` | `KERM_BAD_ATTITUDE_USER_LOG_NOT` | struct | `KncWX2Server/GameServer/GSLogDBThread.cpp:311` |
| `DBE_BREAK_PSHOP_AGENCY_ACK` | `KERM_BREAK_PSHOP_AGENCY_NOT` | struct | `KncWX2Server/LoginServer/LoginServer.cpp:750` |
| `DBE_BREAK_PSHOP_AGENCY_REQ` | `KERM_BREAK_PSHOP_AGENCY_NOT` | struct | `KncWX2Server/LoginServer/LoginGameDBThread.cpp:116` |
| `DBE_BUY_PSHOP_AGENCY_ITEM_ACK` | `KDBE_BUY_PSHOP_AGENCY_ITEM_REQ` | struct | `KncWX2Server/LoginServer/PersonalShopAgency.cpp:405` |
| `DBE_CATCH_HACKUSER_INTO_NOT` | `KEGS_CATCH_HACKUSER_INFO_NOT` | struct | `KncWX2Server/GameServer/GSLogDBThread.cpp:345` |
| `DBE_CHANGE_NICK_NAME_REQ` | `KEGS_CHANGE_NICK_NAME_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:136` |
| `DBE_CHANGE_NICK_NAME_REQ` | `KEGS_CHANGE_NICK_NAME_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread2nd.cpp:36` |
| `DBE_CHANNEL_CHANGE_ACCOUNT_SELECT_UNIT_REQ` | `KDBE_CHANNEL_CHANGE_GAME_SELECT_UNIT_ACK` | struct | `KncWX2Server/GameServer/GSAccountDBThread.cpp:100` |
| `DBE_CHANNEL_LIST_2ND_ACK` | `KDBE_CHANNEL_LIST_ACK` | struct | `KncWX2Server/GameServer/GameServer.cpp:1576` |
| `DBE_CHARACTER_LIST_2ND_REQ` | `KEGS_CHARACTER_LIST_1ST_ACK` | struct | `KncWX2Server/GameServer/GSGameDBThread2nd.cpp:29` |
| `DBE_CHECK_NICKNAME_FOR_INVITE_PARTY_ACK` | `KELG_INVITE_PARTY_FIND_RECEIVER_ACK` | struct | `KncWX2Server/GlobalServer/GlobalUser.cpp:140` |
| `DBE_CHECK_NICKNAME_FOR_INVITE_PARTY_ACK` | `KELG_INVITE_PARTY_FIND_RECEIVER_ACK` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:394` |
| `DBE_CHECK_NICKNAME_FOR_INVITE_PARTY_REQ` | `KELG_INVITE_PARTY_FIND_RECEIVER_REQ` | struct | `KncWX2Server/GlobalServer/GlobalGameDBThread.cpp:73` |
| `DBE_CHECK_NICKNAME_FOR_INVITE_PARTY_REQ` | `KELG_INVITE_PARTY_FIND_RECEIVER_REQ` | struct | `KncWX2Server/LoginServer/LoginGameDBThread.cpp:138` |
| `DBE_CHECK_NICK_NAME_REQ` | `KEGS_CHECK_NICK_NAME_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:481` |
| `DBE_COUPLE_PROPOSE_USER_FIND_REQ` | `KEGS_COUPLE_PROPOSE_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:478` |
| `DBE_DB_LOG_DUNGEON_NOT` | `KE_LOCAL_LOG_DUNGEON_NOT` | struct | `KncWX2Server/CenterServer/CnLogDBThread.cpp:105` |
| `DBE_DELETE_APLLY_FOR_ACCEPT_JOIN_GUILD_REQ` | `KELG_ACCEPT_JOIN_GUILD_REQ` | struct | `KncWX2Server/LoginServer/LoginGameDBThread.cpp:95` |
| `DBE_DELETE_APPLY_JOIN_GUILD_REQ` | `KELG_DELETE_APPLY_JOIN_GUILD_REQ` | struct | `KncWX2Server/LoginServer/LoginGameDBThread.cpp:97` |
| `DBE_DELETE_UNIT_STAT_NOT` | `KEGS_DELETE_UNIT_REQ` | struct | `KncWX2Server/GameServer/GSLogDBThread.cpp:108` |
| `DBE_ENTRY_POINT_CHECK_NICK_NAME_REQ` | `KEGS_ENTRY_POINT_CHECK_NICK_NAME_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:595` |
| `DBE_ENTRY_POINT_CHECK_NICK_NAME_REQ` | `KEGS_ENTRY_POINT_CHECK_NICK_NAME_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread2nd.cpp:33` |
| `DBE_EVENT_PROPOSE_USER_FIND_REQ` | `KEGS_USE_PROPOSE_ITEM_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:540` |
| `DBE_GAME_CREATE_UNIT_REQ` | `KEGS_CREATE_UNIT_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:92` |
| `DBE_GAME_DELETE_UNIT_REQ` | `KEGS_DELETE_UNIT_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:95` |
| `DBE_GAME_DELETE_UNIT_REQ` | `KEGS_DELETE_UNIT_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread2nd.cpp:35` |
| `DBE_GAME_FINAL_DELETE_UNIT_REQ` | `KEGS_FINAL_DELETE_UNIT_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:98` |
| `DBE_GAME_LOCAL_RANKING_WATCH_UNIT_REQ` | `KELG_LOCAL_RANKING_WATCH_UNIT_REQ` | struct | `KncWX2Server/LoginServer/LoginGameDBThread.cpp:147` |
| `DBE_GAME_RESTORE_UNIT_REQ` | `KEGS_RESTORE_UNIT_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:99` |
| `DBE_GAME_SELECT_UNIT_REQ` | `KEGS_SELECT_UNIT_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:102` |
| `DBE_GET_CREATE_UNIT_TODAY_COUNT_REQ` | `KEGS_GET_CREATE_UNIT_TODAY_COUNT_ACK` | struct | `KncWX2Server/GameServer/GSGameDBThread2nd.cpp:32` |
| `DBE_GET_GUILD_SKILL_IN_BOARD_REQ` | `KELG_GET_GUILD_SKILL_IN_BOARD_REQ` | struct | `KncWX2Server/LoginServer/LoginGameDBThread.cpp:91` |
| `DBE_GET_MY_MESSENGER_SN_REQ` | `KEGS_GET_MY_MESSENGER_SN_REQ` | struct | `KncWX2Server/GameServer/GSAccountDBThread.cpp:115` |
| `DBE_GET_SHARE_BANK_REQ` | `KEGS_GET_SHARE_BANK_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:356` |
| `DBE_GET_WEB_POINT_REWARD_CHECK_NICKNAME_ACK` | `KDBE_GET_WEB_POINT_REWARD_ACK` | struct | `KncWX2Server/LoginServer/LoginServer.cpp:714` |
| `DBE_GET_WEB_POINT_REWARD_CHECK_NICKNAME_REQ` | `KDBE_GET_WEB_POINT_REWARD_ACK` | struct | `KncWX2Server/LoginServer/LoginGameDBThread.cpp:106` |
| `DBE_INCREASE_WEB_POINT_LOG_NOT` | `KDBE_INCREASE_WEB_POINT_ACK` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:307` |
| `DBE_INSERT_PURCHASED_CASH_ITEM_REQ` | `KDBE_INSERT_ITEM_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:130` |
| `DBE_INVITE_GUILD_NICKNAME_CHECK_REQ` | `KELG_INVITE_GUILD_ACK` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:257` |
| `DBE_JACKPOT_EVENT_UPDATE_REQ` | `KJackPotEventWinInfo` | struct | `KncWX2Server/GlobalServer/GlobalLogDBThread.cpp:87` |
| `DBE_MODIFY_REG_GUILD_AD_REQ` | `KELG_MODIFY_REG_GUILD_AD_REQ` | struct | `KncWX2Server/LoginServer/LoginGameDBThread.cpp:93` |
| `DBE_NEW_ACCOUNT_QUEST_GAME_DB_REQ` | `KDBE_NEW_QUEST_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:442` |
| `DBE_NEW_ACCOUNT_QUEST_REQ` | `KDBE_NEW_QUEST_REQ` | struct | `KncWX2Server/GameServer/GSAccountDBThread.cpp:195` |
| `DBE_NEW_USER_JOIN_REQ` | `KEGS_NEW_USER_JOIN_REQ` | struct | `KncWX2Server/LoginServer/LoginAccountDBThread.cpp:78` |
| `DBE_OPEN_PSHOP_AGENCY_ACK` | `KERM_OPEN_PERSONAL_SHOP_ACK` | struct | `KncWX2Server/LoginServer/PersonalShopAgency.cpp:383` |
| `DBE_OPEN_PSHOP_AGENCY_REQ` | `KERM_OPEN_PERSONAL_SHOP_ACK` | struct | `KncWX2Server/LoginServer/LoginGameDBThread.cpp:115` |
| `DBE_PAYLETTER_BILLING_ERROR_BUY_PACKET_NOT` | `KEBILL_BUY_PRODUCT_REQ` | struct | `KncWX2Server/GameServer/GSLogDBThread.cpp:399` |
| `DBE_PAYLETTER_BILLING_ERROR_COUPON_PACKET_NOT` | `KEBILL_USE_COUPON_REQ` | struct | `KncWX2Server/GameServer/GSLogDBThread.cpp:401` |
| `DBE_PAYLETTER_BILLING_ERROR_GIFT_PACKET_NOT` | `KEBILL_GIFT_ITEM_REQ` | struct | `KncWX2Server/GameServer/GSLogDBThread.cpp:400` |
| `DBE_PCBANG_IP_AND_MAC_INFO_NOT` | `KECH_PCBANG_IP_AND_MAC_INFO_NOT` | struct | `KncWX2Server/ChannelServer/ChannelLogDBThread.cpp:129` |
| `DBE_REG_PSHOP_AGENCY_ITEM_ACK` | `KERM_REG_PERSONAL_SHOP_ITEM_ACK` | struct | `KncWX2Server/LoginServer/PersonalShopAgency.cpp:396` |
| `DBE_REG_PSHOP_AGENCY_ITEM_REQ` | `KERM_REG_PERSONAL_SHOP_ITEM_ACK` | struct | `KncWX2Server/LoginServer/LoginGameDBThread.cpp:117` |
| `DBE_REG_REJECTED_USER_NOT` | `KELG_REG_REJECTED_USER_NOT` | struct | `KncWX2Server/LoginServer/LoginAccountDBThread.cpp:91` |
| `DBE_REG_TRADE_BLOCK_USER_NOT` | `KELG_REG_REJECTED_USER_NOT` | struct | `KncWX2Server/LoginServer/LoginAccountDBThread.cpp:96` |
| `DBE_RELATIONSHIP_INFO_GAME_DB_ACK` | `KEGS_RELATIONSHIP_INFO_ACK` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:448` |
| `DBE_RELATIONSHIP_INFO_GAME_DB_REQ` | `KELG_RELATIONSHIP_INFO_REQ` | struct | `KncWX2Server/LoginServer/LoginGameDBThread.cpp:155` |
| `DBE_RESULT_WEB_POINT_REWARD_NOT` | `KDBE_GET_WEB_POINT_REWARD_ACK` | struct | `KncWX2Server/LoginServer/LoginNXWebDBThread.cpp:71` |
| `DBE_SEND_PHONE_MSG_FOR_MORNITORING_ACK` | `KDBE_SEND_PHONE_MSG_NOT` | struct | `KncWX2Server/GameServer/GameServer.cpp:1454` |
| `DBE_SEND_PHONE_MSG_FOR_MORNITORING_ACK` | `KDBE_SEND_PHONE_MSG_NOT` | struct | `KncWX2Server/GlobalServer/GlobalServer.cpp:540` |
| `DBE_SEND_PHONE_MSG_FOR_MORNITORING_ACK` | `KDBE_SEND_PHONE_MSG_NOT` | struct | `KncWX2Server/LoginServer/LoginServer.cpp:738` |
| `DBE_SEND_PHONE_MSG_FOR_MORNITORING_REQ` | `KDBE_SEND_PHONE_MSG_NOT` | struct | `KncWX2Server/CenterServer/CnSMSDBThread.cpp:27` |
| `DBE_SEND_PHONE_MSG_FOR_MORNITORING_REQ` | `KDBE_SEND_PHONE_MSG_NOT` | struct | `KncWX2Server/GameServer/GSSMSDBThread.cpp:27` |
| `DBE_SEND_PHONE_MSG_FOR_MORNITORING_REQ` | `KDBE_SEND_PHONE_MSG_NOT` | struct | `KncWX2Server/GlobalServer/GlobalSMSDBThread.cpp:27` |
| `DBE_SEND_PHONE_MSG_FOR_MORNITORING_REQ` | `KDBE_SEND_PHONE_MSG_NOT` | struct | `KncWX2Server/LoginServer/LoginSMSDBThread.cpp:27` |
| `DBE_SERVER_ON_ACK` | `KDBE_CENTER_SERVER_ON_ACK` | struct | `KncWX2Server/CenterServer/CnServer.cpp:405` |
| `DBE_SERVER_ON_ACK` | `KDBE_CHANNEL_SERVER_ON_ACK` | struct | `KncWX2Server/ChannelServer/ChannelServer.cpp:584` |
| `DBE_SERVER_ON_ACK` | `KDBE_GAME_SERVER_ON_ACK` | struct | `KncWX2Server/GameServer/GameServer.cpp:1312` |
| `DBE_SERVER_ON_ACK` | `KDBE_LOGIN_SERVER_ON_ACK` | struct | `KncWX2Server/GlobalServer/GlobalServer.cpp:528` |
| `DBE_SERVER_ON_ACK` | `KDBE_LOGIN_SERVER_ON_ACK` | struct | `KncWX2Server/LoginServer/LoginServer.cpp:652` |
| `DBE_SERVER_ON_REQ` | `KNetAddress` | struct | `KncWX2Server/CenterServer/CnLogDBThread.cpp:71` |
| `DBE_SERVER_ON_REQ` | `KNetAddress` | struct | `KncWX2Server/ChannelServer/ChannelLogDBThread.cpp:80` |
| `DBE_SERVER_ON_REQ` | `KNetAddress` | struct | `KncWX2Server/GameServer/GSLogDBThread.cpp:86` |
| `DBE_SERVER_ON_REQ` | `KNetAddress` | struct | `KncWX2Server/GlobalServer/GlobalLogDBThread.cpp:69` |
| `DBE_SERVER_ON_REQ` | `KNetAddress` | struct | `KncWX2Server/LoginServer/LoginLogDBThread.cpp:69` |
| `DBE_UPDATE_CHANNEL_RANDOMKEY_NOT` | `KDBE_UPDATE_CHANNEL_RANDOMKEY_ACK` | struct | `KncWX2Server/GameServer/GSAccountDBThread.cpp:150` |
| `DBE_UPDATE_CHECK_POWER_REQ` | `KDBE_START_CHECK_POWER_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:572` |
| `DBE_UPDATE_EVENT_TIME_NOT` | `KDBE_UPDATE_EVENT_TIME_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:398` |
| `DBE_UPDATE_MODULE_INFO_LIST_ACK` | `KDBE_GET_MODULE_INFO_LIST_ACK` | struct | `KncWX2Server/LoginServer/LoginServer.cpp:733` |
| `DBE_UPDATE_MODULE_INFO_LIST_REQ` | `KDBE_GET_MODULE_INFO_LIST_ACK` | struct | `KncWX2Server/LoginServer/LoginLogDBThread.cpp:97` |
| `DBE_UPDATE_SEAL_DATA_NOT` | `KDBE_SEAL_ITEM_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:359` |
| `DBE_UPDATE_SERVER_INFO_ACK` | `KServerList` | struct | `KncWX2Server/CenterServer/CnServer.cpp:406` |
| `DBE_UPDATE_SERVER_INFO_ACK` | `KServerList` | struct | `KncWX2Server/ChannelServer/ChannelServer.cpp:585` |
| `DBE_UPDATE_SERVER_INFO_ACK` | `KServerList` | struct | `KncWX2Server/GameServer/GameServer.cpp:1313` |
| `DBE_UPDATE_SHARE_ITEM_FOR_MOVE_SLOT_REQ` | `KDBE_UPDATE_SHARE_ITEM_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:358` |
| `DBE_UPDATE_UNIT_CONNECT_TIME_EVENT_INFO_NOT` | `KDBE_UPDATE_UNIT_INFO_REQ` | struct | `KncWX2Server/GameServer/GSEventDBThread.cpp:78` |
| `DBE_VERIFY_SERVER_CONNECT_ACK` | `KECN_VERIFY_SERVER_CONNECT_ACK` | struct | `KncWX2Server/CenterServer/CnUser.cpp:63` |
| `DBE_VERIFY_SERVER_CONNECT_ACK` | `KECN_VERIFY_SERVER_CONNECT_ACK` | struct | `KncWX2Server/GlobalServer/GlobalUser.cpp:104` |
| `DBE_VERIFY_SERVER_CONNECT_ACK` | `KECN_VERIFY_SERVER_CONNECT_ACK` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:134` |
| `DBE_VERIFY_SERVER_CONNECT_REQ` | `KECN_VERIFY_SERVER_CONNECT_REQ` | struct | `KncWX2Server/CenterServer/CnLogDBThread.cpp:74` |
| `DBE_VERIFY_SERVER_CONNECT_REQ` | `KNetAddress` | struct | `KncWX2Server/CenterServer/CnLogDBThread.cpp:76` |
| `DBE_VERIFY_SERVER_CONNECT_REQ` | `KECN_VERIFY_SERVER_CONNECT_REQ` | struct | `KncWX2Server/GlobalServer/GlobalLogDBThread.cpp:72` |
| `DBE_VERIFY_SERVER_CONNECT_REQ` | `KECN_VERIFY_SERVER_CONNECT_REQ` | struct | `KncWX2Server/LoginServer/LoginLogDBThread.cpp:74` |
| `DBE_VERIFY_SERVER_CONNECT_REQ` | `KNetAddress` | struct | `KncWX2Server/LoginServer/LoginLogDBThread.cpp:76` |
| `DBE_WEDDING_ITEM_FIND_INFO_ACK` | `KELG_WEDDING_ITEM_FIND_INFO_REQ` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:451` |
| `DBE_WEDDING_ITEM_FIND_INFO_REQ` | `KELG_WEDDING_ITEM_FIND_INFO_REQ` | struct | `KncWX2Server/LoginServer/LoginGameDBThread.cpp:156` |
| `DBE_WEDDING_ITEM_INFO_REQ` | `KEGS_WEDDING_ITEM_INFO_REQ` | struct | `KncWX2Server/GameServer/GSGameDBThread.cpp:482` |
| `DLG_UPDATE_EXPAND_GUILD_MAX_MEMBER_NOT` | `KDBE_EXPAND_GUILD_MAX_MEMBER_ACK` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:264` |
| `EBILL_GN_CHANGE_GAME_CURRENCY_FAIL_NOT` | `KEJSON_GN_CHANGE_GAME_CURRENCY_ACK` | struct | `KncWX2Server/LoginServer/LoginBillingDBThread.cpp:52` |
| `EBILL_GN_TRANSACTION_CHECK_REQ` | `KEJSON_GN_TRANSACTION_REQ` | struct | `KncWX2Server/LoginServer/LoginBillingDBThread.cpp:53` |
| `EBILL_INVENTORY_INQUIRY_REQ` | `KEGS_BILL_INVENTORY_INQUIRY_REQ` | struct | `KncWX2Server/GameServer/GSBillingDBThread.cpp:35` |
| `EBILL_PREPARE_BUY_PRODUCT_REQ` | `KEBILL_BUY_PRODUCT_REQ` | struct | `KncWX2Server/GameServer/GSBillingDBThread.cpp:38` |
| `EBILL_PREPARE_GIFT_ITEM_REQ` | `KEBILL_GIFT_ITEM_REQ` | struct | `KncWX2Server/GameServer/GSBillingDBThread.cpp:43` |
| `EBILL_USE_COUPON_RESERVE_REQ` | `KEBILL_USE_COUPON_REQ` | struct | `KncWX2Server/GameServer/GSBillingDBThread.cpp:50` |
| `EBILL_USE_COUPON_RESERVE_REQ` | `KEBILL_USE_COUPON_REQ` | struct | `KncWX2Server/LoginServer/LoginBillingDBThread.cpp:43` |
| `ECN_MEGAPHONE_MESSAGE_NOT` | `KEGS_MEGAPHONE_MESSAGE_NOT` | struct | `KncWX2Server/CenterServer/CnServer.cpp:421` |
| `ECN_MEGAPHONE_MESSAGE_NOT` | `KEGS_MEGAPHONE_MESSAGE_NOT` | struct | `KncWX2Server/GameServer/GameServer.cpp:1367` |
| `ECN_NOTIFY_MSG_NOT` | `KEGS_NOTIFY_MSG_NOT` | struct | `KncWX2Server/CenterServer/CnServer.cpp:407` |
| `ECN_NOTIFY_MSG_NOT` | `KEGS_NOTIFY_MSG_NOT` | struct | `KncWX2Server/GameServer/GameServer.cpp:1320` |
| `ECN_UDP_KICK_GAMEEDIT_NOT` | `KEGS_UDP_KICK_GAMEEDIT_NOT` | struct | `KncWX2Server/CenterServer/CnServer.cpp:444` |
| `ECN_UDP_KICK_GAMEEDIT_NOT` | `KEGS_UDP_KICK_GAMEEDIT_NOT` | struct | `KncWX2Server/GameServer/GameServer.cpp:1501` |
| `ECN_UPDATE_SERVER_INFO_ACK` | `KServerList` | struct | `KncWX2Server/CenterServer/CnUser.cpp:64` |
| `ECN_UPDATE_SERVER_INFO_REQ` | `KServerInfo` | struct | `KncWX2Server/CenterServer/CnUser.cpp:66` |
| `ECN_VERIFY_SERVER_CONNECT_REQ` | `KNetAddress` | struct | `KncWX2Server/CenterServer/CnUser.cpp:60` |
| `ECN_WORLD_TRIGGER_RELOCATION_REQ` | `KEGS_WORLD_TRIGGER_RELOCATION_REQ` | struct | `KncWX2Server/CenterServer/BattleFieldRoom.cpp:362` |
| `ECN_WORLD_TRIGGER_RELOCATION_REQ` | `KEGS_WORLD_TRIGGER_RELOCATION_REQ` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:642` |
| `ECN_WORLD_TRIGGER_RELOCATION_REQ` | `KEGS_WORLD_TRIGGER_RELOCATION_REQ` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2188` |
| `EGB_ADMIN_HERO_PVP_USER_ADD_REQ` | `KEGS_ADMIN_HERO_PVP_USER_ADD_REQ` | struct | `KncWX2Server/GlobalServer/GlobalUser.cpp:147` |
| `EGB_ADMIN_HERO_PVP_USER_REMOVE_REQ` | `KEGS_ADMIN_HERO_PVP_USER_REMOVE_REQ` | struct | `KncWX2Server/GlobalServer/GlobalUser.cpp:148` |
| `EGB_ADMIN_NOTIFY_HERO_PVP_USER_REQ` | `KEGS_ADMIN_NOTIFY_HERO_PVP_USER_REQ` | struct | `KncWX2Server/GlobalServer/GlobalUser.cpp:149` |
| `EGB_AUTO_PARTY_MAKING_SUCCESS_REPLY_NOT` | `KEGS_AUTO_PARTY_MAKING_SUCCESS_REPLY_NOT` | struct | `KncWX2Server/GlobalServer/AutoParty.cpp:481` |
| `EGB_INVITE_PARTY_FIND_RECEIVER_REQ` | `KELG_INVITE_PARTY_FIND_RECEIVER_REQ` | struct | `KncWX2Server/GlobalServer/GlobalUser.cpp:139` |
| `EGB_INVITE_PARTY_GET_RECEIVER_USER_INFO_ACK` | `KELG_INVITE_PARTY_FIND_RECEIVER_ACK` | struct | `KncWX2Server/GlobalServer/GlobalUser.cpp:141` |
| `EGB_JACKPOT_EVENT_NOTIFY_NOT` | `KEGS_NOTIFY_MSG_NOT` | struct | `KncWX2Server/GameServer/GameServer.cpp:1516` |
| `EGB_JACKPOT_EVENT_POST_NOT` | `KDBE_INSERT_REWARD_TO_POST_REQ` | struct | `KncWX2Server/GameServer/GameServer.cpp:1517` |
| `EGB_MATCH_MAKING_SUCCESS_REPLY_NOT` | `KEGS_MATCH_MAKING_SUCCESS_REPLY_NOT` | struct | `KncWX2Server/GlobalServer/Match.cpp:604` |
| `EGB_MODULE_INFO_UPDATE_NOT` | `KEGS_MODULE_INFO_UPDATE_NOT` | struct | `KncWX2Server/GlobalServer/GlobalUser.cpp:157` |
| `EGB_REGROUP_PARTY_FOR_AUTO_PARTY_DUNGEON_GAME_ACK` | `KEPM_REGROUP_PARTY_FOR_AUTO_PARTY_DUNGEON_GAME_ACK` | struct | `KncWX2Server/GlobalServer/AutoParty.cpp:483` |
| `EGB_SHUT_DOWN_NOTIFY_NOT` | `KEGS_NOTIFY_MSG_NOT` | struct | `KncWX2Server/GameServer/GameServer.cpp:1474` |
| `EGB_UPDATE_CCU_INFO_NOT` | `KELG_UPDATE_CCU_INFO_NOT` | struct | `KncWX2Server/GlobalServer/GlobalUser.cpp:118` |
| `EGB_UPDATE_GLOBAL_MISSION_INFO_NOT` | `KEGB_GET_GLOBAL_MISSION_INFO_ACK` | struct | `KncWX2Server/GameServer/GameServer.cpp:1562` |
| `EGB_UPDATE_MISSION_INFO_NOT` | `KEGB_GET_MISSION_INFO_ACK` | struct | `KncWX2Server/GameServer/GameServer.cpp:1460` |
| `EGB_VERIFY_SERVER_CONNECT_ACK` | `KECN_VERIFY_SERVER_CONNECT_ACK` | struct | `KncWX2Server/GameServer/GlobalProxy.cpp:58` |
| `EGB_VERIFY_SERVER_CONNECT_REQ` | `KECN_VERIFY_SERVER_CONNECT_REQ` | struct | `KncWX2Server/GlobalServer/GlobalUser.cpp:103` |
| `EGIANT_ROLEREG_CREATE_GUILD_ACK` | `KEGIANT_ROLEREG` | struct | `KncWX2Server/Common/OnlyGlobal/AuthAndBilling/CN/GiantRoleReg.cpp:39` |
| `EGIANT_ROLEREG_CREATE_UNIT_ACK` | `KEGIANT_ROLEREG` | struct | `KncWX2Server/Common/OnlyGlobal/AuthAndBilling/CN/GiantRoleReg.cpp:34` |
| `EGIANT_ROLEREG_DELETE_GUILD_ACK` | `KEGIANT_ROLEREG` | struct | `KncWX2Server/Common/OnlyGlobal/AuthAndBilling/CN/GiantRoleReg.cpp:41` |
| `EGIANT_ROLEREG_DELETE_UNIT_ACK` | `KEGIANT_ROLEREG` | struct | `KncWX2Server/Common/OnlyGlobal/AuthAndBilling/CN/GiantRoleReg.cpp:36` |
| `EGS_APPLY_COUPON_REQ` | `KPurchaseCoupon` | struct | `KncWX2Server/GameServer/NexonBilling.cpp:99` |
| `EGS_CHAT_ACK` | `KPacketOK` | struct | `KncWX2Server/GameClient/KncRobot.cpp:279` |
| `EGS_ENTER_NPC_HOUSE_ACK` | `KPacketOK` | struct | `KncWX2Server/GameClient/KncRobot.cpp:262` |
| `EGS_LEAVE_ROOM_ACK` | `KPacketOK` | struct | `KncWX2Server/GameClient/KncRobot.cpp:278` |
| `EGS_LOCAL_RANKING_INQUIRY_REQ` | `KLocalRankingInquiryData` | struct | `KncWX2Server/GameServer/GSLocalRankingManager.cpp:117` |
| `EGS_LOCAL_RANKING_INQUIRY_REQ` | `KLocalRankingInquiryData` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:422` |
| `ELG_ADD_WEDDING_HALL_INFO_NOT` | `KDBE_LOAD_WEDDING_HALL_INFO_ACK` | struct | `KncWX2Server/LoginServer/LoginServer.cpp:780` |
| `ELG_ADMIN_KICK_USER_REQ` | `KEGS_ADMIN_KICK_USER_REQ` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:173` |
| `ELG_ADMIN_SHOW_ED_CHEAT_REQ` | `KEGS_ADMIN_SHOW_ED_CHEAT_REQ` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:351` |
| `ELG_CHECK_MACHINE_ID_REQ` | `KEGS_CHECK_MACHINE_ID_REQ` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:382` |
| `ELG_COUPLE_PROPOSE_AGREE_CHECK_NOT` | `KEGS_COUPLE_PROPOSE_AGREE_NOT` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:445` |
| `ELG_COUPLE_PROPOSE_RESULT_FAIL_NOT` | `KERM_COUPLE_PROPOSE_RESULT_FAIL_NOT` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:446` |
| `ELG_COUPLE_PROPOSE_RESULT_SUCCESS_NOT` | `KERM_COUPLE_PROPOSE_RESULT_SUCCESS_NOT` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:444` |
| `ELG_DISCONNECT_SERVER_REPORT_NOT` | `KE_DISCONNECT_SERVER_REPORT_NOT` | struct | `KncWX2Server/GlobalServer/GlobalUser.cpp:110` |
| `ELG_DISCONNECT_SERVER_REPORT_NOT` | `KE_DISCONNECT_SERVER_REPORT_NOT` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:367` |
| `ELG_EVENT_PROPOSE_AGREE_CHECK_NOT` | `KEGS_EVENT_PROPOSE_AGREE_NOT` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:466` |
| `ELG_EVENT_PROPOSE_RESULT_SUCCESS_NOT` | `KERM_EVENT_PROPOSE_RESULT_SUCCESS_NOT` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:467` |
| `ELG_FIND_FRIEND_UNIT_INFO_REQ` | `KEGS_UPDATE_FRIEND_INFO_REQ` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:211` |
| `ELG_GET_RECOMMEND_USER_LIST_REQ` | `KDBE_GET_RECOMMEND_USER_LIST_ACK` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:340` |
| `ELG_GET_RECRUIT_RECRUITER_LIST_REQ` | `KEGS_GET_RECRUIT_RECRUITER_LIST_ACK` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:477` |
| `ELG_GN_CHANGE_GAME_CURRENCY_NOT` | `KEBILL_GN_CHANGE_GAME_CURRENCY_REQ` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:472` |
| `ELG_GUILD_LEVEL_UP_NOTIFY_NOT` | `KEGS_NOTIFY_MSG_NOT` | struct | `KncWX2Server/GameServer/GameServer.cpp:1395` |
| `ELG_INIT_GUILD_SKILL_DEL_ITEM_ACK` | `KDBE_INIT_GUILD_SKILL_ACK` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:302` |
| `ELG_INSERT_TITLE_NOT` | `KDBE_INSERT_TITLE_ACK` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:203` |
| `ELG_INVITE_PARTY_GET_RECEIVER_USER_INFO_ACK` | `KELG_INVITE_PARTY_FIND_RECEIVER_ACK` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:395` |
| `ELG_KNM_REQUEST_NEW_FRIEND_INFO_REQ` | `KEGS_KNM_REQUEST_NEW_FRIEND_INFO_REQ` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:167` |
| `ELG_KNM_TOGETHER_REQ` | `KEGS_KNM_TOGETHER_REQ` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:169` |
| `ELG_MODULE_INFO_UPDATE_NOT` | `KEGS_MODULE_INFO_UPDATE_NOT` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:372` |
| `ELG_PRESENT_MESSAGE_TO_RECEIVER_NOT` | `KEGS_PRESENT_MESSAGE_TO_RECEIVER_NOT` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:189` |
| `ELG_RECOMMEND_USER_RESULT_NOT` | `KEGS_RECOMMEND_USER_RESULT_NOT` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:179` |
| `ELG_REGISTER_RECRUITER_NOT` | `KEGS_REGISTER_RECRUITER_NOT` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:476` |
| `ELG_REG_TRADE_BLOCK_USER_NOT` | `KELG_REG_REJECTED_USER_NOT` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:362` |
| `ELG_RELATIONSHIP_INFO_GAME_SERVER_ACK` | `KEGS_RELATIONSHIP_INFO_ACK` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:449` |
| `ELG_REQUEST_TUTORIAL_REPLY_NOT` | `KEGS_REQUEST_TUTORIAL_REPLY_NOT` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:185` |
| `ELG_RESET_GUILD_SKILL_DEL_ITEM_ACK` | `KDBE_RESET_GUILD_SKILL_ACK` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:299` |
| `ELG_SECURITY_AUTH_REQ` | `KEPUBLISHER_SECURITY_AUTH_REQ` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:153` |
| `ELG_SEND_LETTER_JOIN_GUILD_NOT` | `KDBE_ACCEPT_JOIN_GUILD_ACK` | struct | `KncWX2Server/GameServer/GameServer.cpp:1401` |
| `ELG_TUTORIAL_UPDATE_UNIT_INFO_NOT` | `KEGS_TUTORIAL_UPDATE_UNIT_INFO_NOT` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:182` |
| `ELG_UPDATE_CHANGE_GUILD_MEMBER_GRADE_NOT` | `KDBE_CHANGE_GUILD_MEMBER_GRADE_ACK` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:255` |
| `ELG_UPDATE_CHANGE_GUILD_MEMBER_MESSAGE_NOT` | `KDBE_CHANGE_GUILD_MEMBER_MESSAGE_ACK` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:258` |
| `ELG_UPDATE_CHANGE_GUILD_MESSAGE_NOT` | `KDBE_CHANGE_GUILD_MESSAGE_ACK` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:256` |
| `ELG_UPDATE_DISBAND_GUILD_NOT` | `KDBE_DISBAND_GUILD_ACK` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:259` |
| `ELG_UPDATE_GUILD_EXP_NOT` | `KDBE_UPDATE_GUILD_EXP_ACK` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:267` |
| `ELG_UPDATE_KICK_GUILD_MEMBER_NOT` | `KDBE_KICK_GUILD_MEMBER_ACK` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:257` |
| `ELG_USE_COUPON_REQ` | `KEBILL_USE_COUPON_REQ` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:434` |
| `ELG_VERIFY_ACCOUNT_REQ` | `KEPUBLISHER_AUTHENTICATION_REQ` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:152` |
| `ELG_VERIFY_SERVER_CONNECT_ACK` | `KECN_VERIFY_SERVER_CONNECT_ACK` | struct | `KncWX2Server/ChannelServer/ChannelLoginProxy.cpp:50` |
| `ELG_VERIFY_SERVER_CONNECT_ACK` | `KECN_VERIFY_SERVER_CONNECT_ACK` | struct | `KncWX2Server/GameServer/LoginProxy.cpp:62` |
| `ELG_VERIFY_SERVER_CONNECT_REQ` | `KECN_VERIFY_SERVER_CONNECT_REQ` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:129` |
| `ELG_VERIFY_SERVER_CONNECT_REQ` | `KNetAddress` | struct | `KncWX2Server/LoginServer/LoginUser.cpp:131` |
| `ELG_WEB_POINT_REWARD_INSERT_TO_POST_NOT` | `KDBE_GET_WEB_POINT_REWARD_ACK` | struct | `KncWX2Server/GameServer/GameServer.cpp:1432` |
| `ELG_WEDDING_HALL_INFO_UPDATE_NOT` | `KDBE_LOAD_WEDDING_HALL_INFO_ACK` | struct | `KncWX2Server/GameServer/GameServer.cpp:1537` |
| `ELOG_GEN_FIELD_MIDDLE_BOSS_STAT_NOT` | `KFieldBossGenKillStat` | struct | `KncWX2Server/CenterServer/CnLogDBThread.cpp:196` |
| `ELOG_KILL_FIELD_MIDDLE_BOSS_STAT_NOT` | `KFieldBossGenKillStat` | struct | `KncWX2Server/CenterServer/CnLogDBThread.cpp:197` |
| `ELOG_STAT_CHARACTER` | `KStatisticsData` | struct | `KncWX2Server/GameServer/GSLogDBThread.cpp:101` |
| `ELOG_STAT_DISCONNECT_REASON` | `KStatisticsData` | struct | `KncWX2Server/GameServer/GSLogDBThread.cpp:107` |
| `ELOG_STAT_DISCONNECT_USERFSM` | `KStatisticsData` | struct | `KncWX2Server/GameServer/GSLogDBThread.cpp:106` |
| `ELOG_STAT_ED` | `KStatisticsData` | struct | `KncWX2Server/GameServer/GSLogDBThread.cpp:97` |
| `ELOG_STAT_FPS` | `KStatisticsData` | struct | `KncWX2Server/GameServer/GSLogDBThread.cpp:96` |
| `ELOG_STAT_ITEM_DB` | `KStatisticsData` | struct | `KncWX2Server/GameServer/GSLogDBThread.cpp:232` |
| `ELOG_STAT_KOG_GAME_PERFORMANCE_DUNGEON` | `KEGS_KOG_GAME_PERFORMANCE_DUNGEON_LOG` | struct | `KncWX2Server/GameServer/GSLogDBThread.cpp:240` |
| `ELOG_STAT_KOG_GAME_PERFORMANCE_FIELD` | `KEGS_KOG_GAME_PERFORMANCE_FIELD_LOG` | struct | `KncWX2Server/GameServer/GSLogDBThread.cpp:239` |
| `ELOG_STAT_KOG_GAME_PERFORMANCE_PVP` | `KEGS_KOG_GAME_PERFORMANCE_PVP_LOG` | struct | `KncWX2Server/GameServer/GSLogDBThread.cpp:241` |
| `ELOG_STAT_KOG_GAME_PERFORMANCE_VILLAGE` | `KEGS_KOG_GAME_PERFORMANCE_VILLAGE_LOG` | struct | `KncWX2Server/GameServer/GSLogDBThread.cpp:238` |
| `ELOG_STAT_PVP_MAP` | `KStatisticsData` | struct | `KncWX2Server/GameServer/GSLogDBThread.cpp:95` |
| `ELOG_STAT_QUEST` | `KStatisticsData` | struct | `KncWX2Server/GameServer/GSLogDBThread.cpp:98` |
| `ELOG_STAT_RES_STONE` | `KStatisticsData` | struct | `KncWX2Server/CenterServer/CnLogDBThread.cpp:84` |
| `ELOG_STAT_SYSTEM_INFO` | `KEGS_SYSTEM_INFO` | struct | `KncWX2Server/GameServer/GSLogDBThread.cpp:237` |
| `EPM_CHANGE_PARTY_TYPE_REQ` | `KEGS_CHANGE_PARTY_TYPE_REQ` | struct | `KncWX2Server/CenterServer/NewCnParty.cpp:1044` |
| `EPM_INCREASE_PARTY_FEVER_NOT` | `KERM_INCREASE_PARTY_FEVER_NOT` | struct | `KncWX2Server/CenterServer/NewCnParty.cpp:1029` |
| `EPM_MAX_PARTY_FEVER_NOT` | `KERM_MAX_PARTY_FEVER_NOT` | struct | `KncWX2Server/CenterServer/NewCnParty.cpp:1032` |
| `EPM_PARTY_GAME_START_OPINION_CHECK_REPLY_NOT` | `KEGS_PARTY_GAME_START_OPINION_CHECK_REPLY_NOT` | struct | `KncWX2Server/CenterServer/NewCnParty.cpp:1017` |
| `EPM_PVP_PARTY_CHANGE_MATCH_INFO_REQ` | `KEGS_PVP_PARTY_CHANGE_MATCH_INFO_REQ` | struct | `KncWX2Server/CenterServer/NewCnParty.cpp:1046` |
| `EPM_UPDATE_GAME_PLAY_STATUS_NOT` | `KPartyMemberStatus` | struct | `KncWX2Server/CenterServer/NewCnParty.cpp:1060` |
| `ERM_ADD_ON_STAT_REQ` | `KEGS_ADD_ON_STAT_REQ` | struct | `KncWX2Server/CenterServer/Room.cpp:394` |
| `ERM_ADMIN_BATTLE_FIELD_INCREASE_DANGER_REQ` | `KEGS_ADMIN_BATTLE_FIELD_INCREASE_DANGER_REQ` | struct | `KncWX2Server/CenterServer/BattleFieldRoom.cpp:405` |
| `ERM_ADMIN_NPC_UNIT_CREATE_REQ` | `KEGS_ADMIN_NPC_UNIT_CREATE_REQ` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:646` |
| `ERM_BAD_ATTITUDE_USER_CHECK_INFO_NOT` | `KEGS_BAD_ATTITUDE_USER_CHECK_INFO_NOT` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:661` |
| `ERM_BAN_USER_REQ` | `KEGS_BAN_USER_REQ` | struct | `KncWX2Server/CenterServer/Room.cpp:370` |
| `ERM_BATTLE_FIELD_GAME_LOADING_REQ` | `KEGS_GAME_LOADING_REQ` | struct | `KncWX2Server/CenterServer/BattleFieldRoom.cpp:334` |
| `ERM_BATTLE_FIELD_JOIN_USER_LOAD_COMPLETE_NOT` | `KEGS_BATTLE_FIELD_JOIN_USER_LOAD_COMPLETE_NOT` | struct | `KncWX2Server/CenterServer/BattleFieldRoom.cpp:332` |
| `ERM_BATTLE_FIELD_NPC_DAMAGED_MAP_REQ` | `KEGS_BATTLE_FIELD_NPC_DAMAGED_MAP_REQ` | struct | `KncWX2Server/CenterServer/BattleFieldRoom.cpp:406` |
| `ERM_BREAK_PERSONAL_SHOP_REQ` | `KEGS_BREAK_PERSONAL_SHOP_REQ` | struct | `KncWX2Server/CenterServer/PersonalShop.cpp:153` |
| `ERM_BREAK_TRADE_REQ` | `KEGS_BREAK_TRADE_REQ` | struct | `KncWX2Server/CenterServer/Trade.cpp:127` |
| `ERM_BUFF_SKILL_INFO_CONVEY_REQ` | `KEGS_BUFF_SKILL_INFO_CONVEY_REQ` | struct | `KncWX2Server/CenterServer/Room.cpp:447` |
| `ERM_CHANGED_PET_INTIMACY_NOT` | `KEGS_CHANGED_PET_INTIMACY_NOT` | struct | `KncWX2Server/CenterServer/Room.cpp:439` |
| `ERM_CHANGED_PET_SATIETY_INTIMACY_NOT` | `KEGS_CHANGED_PET_SATIETY_INTIMACY_NOT` | struct | `KncWX2Server/CenterServer/Room.cpp:440` |
| `ERM_CHANGED_PET_SATIETY_NOT` | `KEGS_CHANGED_PET_SATIETY_NOT` | struct | `KncWX2Server/CenterServer/Room.cpp:438` |
| `ERM_CHANGE_GAME_STAT_INFO_IN_ROOM_NOT` | `KRoomUserInfo` | struct | `KncWX2Server/CenterServer/Room.cpp:490` |
| `ERM_CHANGE_MAP_REQ` | `KEGS_CHANGE_MAP_REQ` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2143` |
| `ERM_CHANGE_MOTION_REQ` | `KEGS_CHANGE_MOTION_REQ` | struct | `KncWX2Server/CenterServer/Room.cpp:377` |
| `ERM_CHANGE_PITIN_REQ` | `KEGS_CHANGE_PITIN_REQ` | struct | `KncWX2Server/CenterServer/Room.cpp:372` |
| `ERM_CHANGE_PLAY_TIME_LIMIT_REQ` | `KEGS_CHANGE_PLAY_TIME_LIMIT_REQ` | struct | `KncWX2Server/CenterServer/Room.cpp:378` |
| `ERM_CHANGE_PVP_GAME_OPTION_REQ` | `KEGS_CHANGE_PVP_GAME_OPTION_REQ` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2147` |
| `ERM_CHANGE_PVP_ITEM_POS_REQ` | `KEGS_CHANGE_PVP_ITEM_POS_REQ` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2169` |
| `ERM_CHANGE_PVP_ROOM_NAME_REQ` | `KEGS_CHANGE_PVP_ROOM_NAME_REQ` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2183` |
| `ERM_CHANGE_PVP_ROOM_PUBLIC_REQ` | `KEGS_CHANGE_PVP_ROOM_PUBLIC_REQ` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2182` |
| `ERM_CHANGE_READY_REQ` | `KEGS_CHANGE_READY_REQ` | struct | `KncWX2Server/CenterServer/Room.cpp:371` |
| `ERM_CHANGE_ROOM_USER_INFO_NOT` | `KRoomUserInfo` | struct | `KncWX2Server/CenterServer/Room.cpp:414` |
| `ERM_CHANGE_SLOT_OPEN_REQ` | `KEGS_CHANGE_SLOT_OPEN_REQ` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2132` |
| `ERM_CHANGE_SLOT_OPEN_REQ` | `KEGS_CHANGE_SLOT_OPEN_REQ` | struct | `KncWX2Server/CenterServer/Room.cpp:373` |
| `ERM_CHANGE_SQUARE_USER_INFO_NOT` | `KSquareUserInfo` | struct | `KncWX2Server/CenterServer/Square.cpp:102` |
| `ERM_CHANGE_TEAM_REQ` | `KEGS_CHANGE_TEAM_REQ` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2142` |
| `ERM_CHANGE_WINNING_NUM_KILL_REQ` | `KEGS_CHANGE_WINNING_NUM_KILL_REQ` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2144` |
| `ERM_CHAT_REQ` | `KEGS_CHAT_REQ` | struct | `KncWX2Server/CenterServer/Room.cpp:376` |
| `ERM_CHAT_REQ` | `KEGS_CHAT_REQ` | struct | `KncWX2Server/CenterServer/Square.cpp:85` |
| `ERM_CHAT_REQ` | `KEGS_CHAT_REQ` | struct | `KncWX2Server/GameServer/Field.cpp:201` |
| `ERM_CHECK_EXIST_MONSTER_UID_REQ` | `KEGS_CHECK_EXIST_MONSTER_UID_REQ` | struct | `KncWX2Server/CenterServer/BattleFieldRoom.cpp:400` |
| `ERM_CHECK_FOR_REG_PSHOP_AGENCY_ITEM_REQ` | `KDBE_PREPARE_REG_PSHOP_AGENCY_ITEM_REQ` | struct | `KncWX2Server/LoginServer/PersonalShopAgency.cpp:391` |
| `ERM_CHECK_JOIN_PERSONAL_SHOP_REQ` | `KEGS_JOIN_PERSONAL_SHOP_REQ` | struct | `KncWX2Server/CenterServer/Square.cpp:96` |
| `ERM_CHECK_SELL_ED_ITEM_REQ` | `KEGS_SELL_ED_ITEM_REQ` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:636` |
| `ERM_COMMUNITY_IN_BATTLE_FIELD_REQ` | `KEGS_COMMUNITY_USER_LIST_REQ` | struct | `KncWX2Server/CenterServer/BattleFieldRoom.cpp:390` |
| `ERM_CREATE_PVP_ITEM_REQ` | `KEGS_CREATE_PVP_ITEM_REQ` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2155` |
| `ERM_DEFENCE_DUNGEON_WAVE_ID_NOT` | `KEGS_DEFENCE_DUNGEON_WAVE_ID_NOT` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:662` |
| `ERM_DUNGEON_PLAY_INFO_TO_SERVER_NOT` | `KEGS_DUNGEON_PLAY_INFO_TO_SERVER_NOT` | struct | `KncWX2Server/CenterServer/BattleFieldRoom.cpp:350` |
| `ERM_DUNGEON_PLAY_INFO_TO_SERVER_NOT` | `KEGS_DUNGEON_PLAY_INFO_TO_SERVER_NOT` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:614` |
| `ERM_DUNGEON_SECRET_STAGE_ENTER_SELECT_NOT` | `KEGS_DUNGEON_SECRET_STAGE_ENTER_SELECT_NOT` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:601` |
| `ERM_DUNGEON_STAGE_LOAD_COMPLETE_REQ` | `KEGS_DUNGEON_STAGE_LOAD_COMPLETE_REQ` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:593` |
| `ERM_DUNGEON_STAGE_LOAD_REQ` | `KEGS_DUNGEON_STAGE_LOAD_REQ` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:592` |
| `ERM_DUNGEON_SUB_STAGE_CLEAR_REQ` | `KEGS_DUNGEON_SUB_STAGE_CLEAR_REQ` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:687` |
| `ERM_DUNGEON_SUB_STAGE_GO_NEXT_REQ` | `KEGS_DUNGEON_SUB_STAGE_GO_NEXT_REQ` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:596` |
| `ERM_DUNGEON_SUB_STAGE_LOAD_COMPLETE_REQ` | `KEGS_DUNGEON_SUB_STAGE_LOAD_COMPLETE_REQ` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:597` |
| `ERM_DUNGEON_SUB_STAGE_OPEN_REQ` | `KEGS_DUNGEON_SUB_STAGE_OPEN_REQ` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:595` |
| `ERM_END_GAME_REQ` | `KEGS_END_GAME_REQ` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:615` |
| `ERM_END_TC_GAME_REQ` | `KEGS_END_TC_GAME_REQ` | struct | `KncWX2Server/CenterServer/TrainingCenterRoom.cpp:51` |
| `ERM_ENTER_DEFENCE_DUNGEON_POPUP_REPLY_NOT` | `KEGS_ENTER_DEFENCE_DUNGEON_POPUP_REPLY_NOT` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:678` |
| `ERM_FIELD_UNIT_SYNC_DATA_NOT` | `KEGS_FIELD_UNIT_SYNC_DATA_NOT` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:627` |
| `ERM_FIELD_UNIT_SYNC_DATA_NOT` | `KEGS_FIELD_UNIT_SYNC_DATA_NOT` | struct | `KncWX2Server/GameServer/Field.cpp:195` |
| `ERM_FIELD_USER_LIST_REQ` | `KEGS_COMMUNITY_USER_LIST_REQ` | struct | `KncWX2Server/GameServer/Field.cpp:212` |
| `ERM_FORCED_EXIT_VOTE_REQ` | `KEGS_FORCED_EXIT_VOTE_REQ` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:663` |
| `ERM_FORCE_RELAY_NOT` | `KEGS_FORCE_RELAY_NOT` | struct | `KncWX2Server/CenterServer/Room.cpp:513` |
| `ERM_GAME_LOADING_REQ` | `KEGS_GAME_LOADING_REQ` | struct | `KncWX2Server/CenterServer/Room.cpp:374` |
| `ERM_GET_ITEM_REQ` | `KEGS_GET_ITEM_REQ` | struct | `KncWX2Server/CenterServer/BattleFieldRoom.cpp:346` |
| `ERM_GET_ITEM_REQ` | `KEGS_GET_ITEM_REQ` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:609` |
| `ERM_GET_ITEM_REQ` | `KEGS_GET_ITEM_REQ` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2156` |
| `ERM_GET_UNIT_INFO_ACK` | `KELG_GET_UNIT_INFO_ACK` | struct | `KncWX2Server/CenterServer/Room.cpp:430` |
| `ERM_INTRUDE_START_REQ` | `KEGS_INTRUDE_START_REQ` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2141` |
| `ERM_JOIN_FIELD_CHANNEL_CHANGE_REQ` | `KERM_JOIN_FIELD_REQ` | struct | `KncWX2Server/GameServer/Field.cpp:191` |
| `ERM_JOIN_MY_PSHOP_AGENCY_REQ` | `KERM_JOIN_PERSONAL_SHOP_REQ` | struct | `KncWX2Server/LoginServer/PersonalShopAgency.cpp:398` |
| `ERM_LEAVE_BATTLE_FIELD_FOR_CALL_MY_LOVER_REQ` | `KERM_CALL_MY_LOVER_JOIN_BATTLE_FIELD_REQ` | struct | `KncWX2Server/CenterServer/BattleFieldRoom.cpp:413` |
| `ERM_LEAVE_BATTLE_FIELD_FOR_DUNGEON_GAME_START_REQ` | `KERM_LEAVE_ROOM_REQ` | struct | `KncWX2Server/CenterServer/BattleFieldRoom.cpp:338` |
| `ERM_LEAVE_BATTLE_FIELD_FOR_JOIN_BATTLE_FIELD_REQ` | `KERM_LEAVE_ROOM_REQ` | struct | `KncWX2Server/CenterServer/BattleFieldRoom.cpp:337` |
| `ERM_LEAVE_BATTLE_FIELD_FOR_PVP_GAME_START_REQ` | `KERM_LEAVE_ROOM_REQ` | struct | `KncWX2Server/CenterServer/BattleFieldRoom.cpp:339` |
| `ERM_LEAVE_PSHOP_AGENCY_REQ` | `KERM_LEAVE_PERSONAL_SHOP_REQ` | struct | `KncWX2Server/LoginServer/PersonalShopAgency.cpp:401` |
| `ERM_LEAVE_ROOM_FOR_ENTER_THE_VILLAGE_REQ` | `KERM_LEAVE_ROOM_REQ` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:589` |
| `ERM_LEAVE_ROOM_FOR_ENTER_THE_VILLAGE_REQ` | `KERM_LEAVE_ROOM_REQ` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2122` |
| `ERM_LEAVE_ROOM_FOR_JOIN_BATTLE_FIELD_REQ` | `KERM_LEAVE_ROOM_REQ` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:588` |
| `ERM_LEAVE_ROOM_FOR_JOIN_BATTLE_FIELD_REQ` | `KERM_LEAVE_ROOM_REQ` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2121` |
| `ERM_LEAVE_ROOM_FOR_WORKINGS_BLOCK_REQ` | `KERM_LEAVE_ROOM_REQ` | struct | `KncWX2Server/CenterServer/BattleFieldRoom.cpp:420` |
| `ERM_LEAVE_SQUARE_REQ` | `KEGS_LEAVE_SQUARE_REQ` | struct | `KncWX2Server/CenterServer/Square.cpp:84` |
| `ERM_LEAVE_TC_ROOM_REQ` | `KERM_LEAVE_ROOM_REQ` | struct | `KncWX2Server/CenterServer/TrainingCenterRoom.cpp:54` |
| `ERM_LEAVE_WEDDING_HALL_REQ` | `KEGS_LEAVE_WEDDING_HALL_REQ` | struct | `KncWX2Server/CenterServer/WeddingHall.cpp:154` |
| `ERM_NEXT_RETURN_TO_FIELD_NOT` | `KERM_COMPLETE_RETURN_TO_FIELD_NOT` | struct | `KncWX2Server/CenterServer/Room.cpp:458` |
| `ERM_NPC_UNIT_CREATE_REQ` | `KEGS_NPC_UNIT_CREATE_REQ` | struct | `KncWX2Server/CenterServer/BattleFieldRoom.cpp:341` |
| `ERM_NPC_UNIT_CREATE_REQ` | `KEGS_NPC_UNIT_CREATE_REQ` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:604` |
| `ERM_NPC_UNIT_CREATE_REQ` | `KEGS_NPC_UNIT_CREATE_REQ` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2127` |
| `ERM_NPC_UNIT_DIE_REQ` | `KEGS_NPC_UNIT_DIE_REQ` | struct | `KncWX2Server/CenterServer/BattleFieldRoom.cpp:342` |
| `ERM_NPC_UNIT_DIE_REQ` | `KEGS_NPC_UNIT_DIE_REQ` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:605` |
| `ERM_NPC_UNIT_DIE_REQ` | `KEGS_NPC_UNIT_DIE_REQ` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2128` |
| `ERM_OPEN_DUNGEON_ROOM_REQ` | `KERM_OPEN_ROOM_REQ` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:569` |
| `ERM_OPEN_PVP_ROOM_FOR_MATCH_REQ` | `KEGB_OPEN_PVP_ROOM_FOR_MATCH_REQ` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2114` |
| `ERM_OPEN_PVP_ROOM_REQ` | `KERM_OPEN_ROOM_REQ` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2111` |
| `ERM_PICK_UP_FROM_PSHOP_AGENCY_REQ` | `KEGS_PICK_UP_FROM_PSHOP_AGENCY_REQ` | struct | `KncWX2Server/LoginServer/PersonalShopAgency.cpp:412` |
| `ERM_PSHOP_AGENCY_MESSAGE_NOT` | `KEGS_PSHOP_AGENCY_MESSAGE_NOT` | struct | `KncWX2Server/LoginServer/LoginServer.cpp:751` |
| `ERM_PVP_NPC_UNIT_INFO_TO_SERVER_REQ` | `KEGS_PVP_NPC_UNIT_INFO_TO_SERVER_REQ` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2163` |
| `ERM_PVP_NPC_UNIT_RE_BIRTH_POS_REQ` | `KEGS_PVP_NPC_UNIT_RE_BIRTH_POS_REQ` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2162` |
| `ERM_PVP_REMATCH_REQ` | `KEGS_PVP_REMATCH_REQ` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2178` |
| `ERM_REG_PSHOP_AGENCY_ITEM_REQ` | `KERM_REG_PERSONAL_SHOP_ITEM_REQ` | struct | `KncWX2Server/LoginServer/PersonalShopAgency.cpp:395` |
| `ERM_RELATIONSHIP_EFFECT_NOT` | `KEGS_RELATIONSHIP_EFFECT_NOT` | struct | `KncWX2Server/CenterServer/Room.cpp:502` |
| `ERM_RELATIONSHIP_EFFECT_NOT` | `KEGS_RELATIONSHIP_EFFECT_NOT` | struct | `KncWX2Server/GameServer/Field.cpp:241` |
| `ERM_REPAIR_ITEM_NOT` | `KEGS_REPAIR_ITEM_NOT` | struct | `KncWX2Server/CenterServer/Room.cpp:396` |
| `ERM_RESTORE_SPIRIT_NOT` | `KEGS_RESTORE_SPIRIT_NOT` | struct | `KncWX2Server/CenterServer/Room.cpp:407` |
| `ERM_RESULT_SUCCESS_REQ` | `KEGS_RESULT_SUCCESS_REQ` | struct | `KncWX2Server/CenterServer/Room.cpp:388` |
| `ERM_RESURRECT_TO_CONTINUE_DUNGEON_REQ` | `KEGS_RESURRECT_TO_CONTINUE_DUNGEON_REQ` | struct | `KncWX2Server/CenterServer/BattleFieldRoom.cpp:355` |
| `ERM_RESURRECT_TO_CONTINUE_DUNGEON_REQ` | `KEGS_RESURRECT_TO_CONTINUE_DUNGEON_REQ` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:620` |
| `ERM_SEARCH_UNIT_REQ` | `KELG_SEARCH_UNIT_REQ` | struct | `KncWX2Server/CenterServer/Room.cpp:429` |
| `ERM_SECRET_STAGE_LOAD_REQ` | `KEGS_SECRET_STAGE_LOAD_REQ` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:688` |
| `ERM_SET_TC_REMAINING_TIME_REQ` | `KEGS_SET_TC_REMAINING_TIME_REQ` | struct | `KncWX2Server/CenterServer/TrainingCenterRoom.cpp:52` |
| `ERM_SET_UNIT_INFO_NOT` | `KRoomUserInfo` | struct | `KncWX2Server/CenterServer/Room.cpp:380` |
| `ERM_SINGLE_OPEN_DUNGEON_ROOM_REQ` | `KERM_OPEN_ROOM_REQ` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:577` |
| `ERM_SQUARE_UNIT_SYNC_DATA_REQ` | `KEGS_SQUARE_UNIT_SYNC_DATA_REQ` | struct | `KncWX2Server/CenterServer/Square.cpp:83` |
| `ERM_SQUARE_UNIT_SYNC_DATA_REQ` | `KEGS_SQUARE_UNIT_SYNC_DATA_REQ` | struct | `KncWX2Server/CenterServer/WeddingHall.cpp:158` |
| `ERM_START_WEDDING_ASK_NOT` | `KEGS_START_WEDDING_ASK_ACK` | struct | `KncWX2Server/CenterServer/WeddingHall.cpp:156` |
| `ERM_STATE_CHANGE_RESULT_REQ` | `KEGS_STATE_CHANGE_RESULT_REQ` | struct | `KncWX2Server/CenterServer/Room.cpp:375` |
| `ERM_STOP_DUNGEON_CONTINUE_TIME_REQ` | `KEGS_STOP_DUNGEON_CONTINUE_TIME_REQ` | struct | `KncWX2Server/CenterServer/BattleFieldRoom.cpp:358` |
| `ERM_STOP_DUNGEON_CONTINUE_TIME_REQ` | `KEGS_STOP_DUNGEON_CONTINUE_TIME_REQ` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:625` |
| `ERM_SUMMON_RIDING_PET_NOT` | `KEGS_SUMMON_RIDING_PET_NOT` | struct | `KncWX2Server/CenterServer/Room.cpp:507` |
| `ERM_SUMMON_RIDING_PET_NOT` | `KEGS_SUMMON_RIDING_PET_NOT` | struct | `KncWX2Server/GameServer/Field.cpp:247` |
| `ERM_SYNC_BATTLE_FIELD_DAMAGED_MAP_NOT` | `KEGS_SYNC_BATTLE_FIELD_DAMAGED_MAP_NOT` | struct | `KncWX2Server/CenterServer/BattleFieldRoom.cpp:407` |
| `ERM_UDP_CHECK_KICK_USER_NOT` | `KEGS_UDP_CHECK_KICK_USER_NOT` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:651` |
| `ERM_UDP_CHECK_KICK_USER_NOT` | `KEGS_UDP_CHECK_KICK_USER_NOT` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2174` |
| `ERM_UDP_PING_SCORE_NOT` | `KEGS_UDP_PING_SCORE_NOT` | struct | `KncWX2Server/CenterServer/Room.cpp:479` |
| `ERM_UNSUMMON_RIDING_PET_NOT` | `KEGS_UNSUMMON_RIDING_PET_NOT` | struct | `KncWX2Server/CenterServer/Room.cpp:508` |
| `ERM_UNSUMMON_RIDING_PET_NOT` | `KEGS_UNSUMMON_RIDING_PET_NOT` | struct | `KncWX2Server/GameServer/Field.cpp:248` |
| `ERM_UPDATE_BUFF_INFO_IN_ROOM_NOT` | `KEGS_UPDATE_BUFF_INFO_IN_ROOM_NOT` | struct | `KncWX2Server/CenterServer/Room.cpp:452` |
| `ERM_UPDATE_NPC_UNIT_BUFF_INFO_NOT` | `KEGS_UPDATE_NPC_UNIT_BUFF_INFO_NOT` | struct | `KncWX2Server/CenterServer/Room.cpp:464` |
| `ERM_UPDATE_SQUARE_PERSONAL_SHOP_INFO_NOT` | `KSquarePersonalShopInfo` | struct | `KncWX2Server/CenterServer/Square.cpp:95` |
| `ERM_UPDATE_USER_UNIT_BUFF_INFO_NOT` | `KEGS_UPDATE_USER_UNIT_BUFF_INFO_NOT` | struct | `KncWX2Server/CenterServer/Room.cpp:463` |
| `ERM_USER_UNIT_DIE_REQ` | `KEGS_USER_UNIT_DIE_REQ` | struct | `KncWX2Server/CenterServer/BattleFieldRoom.cpp:343` |
| `ERM_USER_UNIT_DIE_REQ` | `KEGS_USER_UNIT_DIE_REQ` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:606` |
| `ERM_USER_UNIT_DIE_REQ` | `KEGS_USER_UNIT_DIE_REQ` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2135` |
| `ERM_USER_UNIT_RE_BIRTH_POS_REQ` | `KEGS_USER_UNIT_RE_BIRTH_POS_REQ` | struct | `KncWX2Server/CenterServer/PvPRoom.cpp:2137` |
| `ERM_USE_QUICK_SLOT_NOT` | `KEGS_USE_QUICK_SLOT_NOT` | struct | `KncWX2Server/CenterServer/BattleFieldRoom.cpp:351` |
| `ERM_USE_QUICK_SLOT_NOT` | `KEGS_USE_QUICK_SLOT_NOT` | struct | `KncWX2Server/CenterServer/DungeonRoom.cpp:616` |
| `ERM_USE_SKILL_BUFF_IN_PLAY_NOT` | `KEGS_USE_SKILL_BUFF_IN_PLAY_NOT` | struct | `KncWX2Server/CenterServer/Room.cpp:457` |
| `ERM_VISIT_CASH_SHOP_NOT` | `KEGS_VISIT_CASH_SHOP_NOT` | struct | `KncWX2Server/CenterServer/Room.cpp:474` |
| `ESR_ORDER_TO_CENTER_SERVER_NOT` | `KESR_SCRIPT_REFRESH_ORDER_NOT` | struct | `KncWX2Server/CenterServer/CnServer.cpp:425` |
| `ESR_ORDER_TO_GAME_SERVER_NOT` | `KESR_SCRIPT_REFRESH_ORDER_NOT` | struct | `KncWX2Server/GameServer/GameServer.cpp:1442` |
| `ESR_ORDER_TO_GLOBAL_SERVER_NOT` | `KESR_SCRIPT_REFRESH_ORDER_NOT` | struct | `KncWX2Server/GlobalServer/GlobalServer.cpp:533` |
| `ESR_ORDER_TO_REFRESH_MANAGER_ACK` | `KESR_SCRIPT_REFRESH_ORDER_NOT` | struct | `KncWX2Server/CenterServer/CnRMEventProcess.cpp:127` |
| `ESR_ORDER_TO_REFRESH_MANAGER_ACK` | `KESR_SCRIPT_REFRESH_ORDER_NOT` | struct | `KncWX2Server/CenterServer/CnServer.cpp:430` |
| `ESR_ORDER_TO_REFRESH_MANAGER_ACK` | `KESR_SCRIPT_REFRESH_ORDER_NOT` | struct | `KncWX2Server/ChannelServer/ChannelServer.cpp:606` |
| `ESR_ORDER_TO_REFRESH_MANAGER_ACK` | `KESR_SCRIPT_REFRESH_ORDER_NOT` | struct | `KncWX2Server/GameServer/GameServer.cpp:1443` |
| `ESR_ORDER_TO_REFRESH_MANAGER_ACK` | `KESR_SCRIPT_REFRESH_ORDER_NOT` | struct | `KncWX2Server/GlobalServer/GlobalServer.cpp:534` |
| `ESR_ORDER_TO_REFRESH_MANAGER_ACK` | `KESR_SCRIPT_REFRESH_ORDER_NOT` | struct | `KncWX2Server/LoginServer/LoginServer.cpp:727` |
| `ESR_ORDER_TO_REFRESH_MANAGER_REQ` | `KESR_SCRIPT_REFRESH_ORDER_NOT` | struct | `KncWX2Server/CenterServer/CnScriptRefreshThread.cpp:111` |
| `ESR_ORDER_TO_REFRESH_MANAGER_REQ` | `KESR_SCRIPT_REFRESH_ORDER_NOT` | struct | `KncWX2Server/ChannelServer/ChannelScriptRefreshThread.cpp:58` |
| `ESR_ORDER_TO_REFRESH_MANAGER_REQ` | `KESR_SCRIPT_REFRESH_ORDER_NOT` | struct | `KncWX2Server/GameServer/GSScriptRefreshThread.cpp:161` |
| `ESR_ORDER_TO_REFRESH_MANAGER_REQ` | `KESR_SCRIPT_REFRESH_ORDER_NOT` | struct | `KncWX2Server/GlobalServer/AutoPartyMakingManager.cpp:439` |
| `ESR_ORDER_TO_REFRESH_MANAGER_REQ` | `KESR_SCRIPT_REFRESH_ORDER_NOT` | struct | `KncWX2Server/GlobalServer/GlobalScriptRefreshThread.cpp:88` |
| `ESR_ORDER_TO_REFRESH_MANAGER_REQ` | `KESR_SCRIPT_REFRESH_ORDER_NOT` | struct | `KncWX2Server/GlobalServer/MatchMakingManager.cpp:1386` |
| `ESR_ORDER_TO_REFRESH_MANAGER_REQ` | `KESR_SCRIPT_REFRESH_ORDER_NOT` | struct | `KncWX2Server/LoginServer/LoginScriptRefreshThread.cpp:77` |
| `ESR_ORDER_TO_REFRESH_MANAGER_REQ` | `KESR_SCRIPT_REFRESH_ORDER_NOT` | struct | `KncWX2Server/LoginServer/LoginServer.cpp:726` |

⇒ 這張表可以直接當成「序列化層」的工單：374 個照抄既有 struct、
31 個手寫純量、5 個自訂格式。

⚠️ **重複分派 vs 改綁是兩件事**，不要混淆：
- **改綁**（本節）：同一個 `_CASE` 站點，換型別 ⇒ 序列化問題。
- **互斥分支**（§7 輪次 21）：同一事件在 `#ifdef/#else` 兩側 ⇒ 編譯期問題。

#### 錯誤 4：**554 個 struct 沒有任何 handler 用到**（嚴重）

用**完整的 handler 巨集集合**（見下方清單）對 3,386 個 EventID 逐一比對：

| `_IMPL_ON_FUNC` / `IMPL_ON_FUNC` / `IMPL_ON_FUNC_NOPARAM` | 實作 |
| `_DECL_ON_FUNC` / `DECL_ON_FUNC` / `DECL_ON_FUNC_NOPARAM` | 宣告 |
| `_EVENT_HANDLER` / `EVENT_HANDLER` / `EVENT_HANDLER_NOPARAM` | 宣告（`GSUser*.h` 用） |
| `_CASE` / `CASE` / `CASE_NOPARAM` | 分派 |

| 結果 | 數量 |
|---|---|
| struct + handler 都有 | **1,467** |
| **有 struct、無 handler**（宣告了但沒有任何分派／實作） | **554**｜⚠️ 此數字只看「handler」一條路徑，**會誤導**，見 §8.1.6 |
| 有 handler、無**同名** struct（改綁或別名） | 1,024 |
| 兩者皆無 | 339 |

⚠️ **陷阱：`EVENT_HANDLER` 在 `GSUserAdminCheat.h:8` 被定義成「空巨集」**
（為了 Visual Assist），而 `GSUser.h:1932` 又 `#undef` 後重定義成真的宣告。
⇒ **同一份標頭在不同 include 順序下語意不同**，任何靜態分析都必須先決定「以哪個翻譯單元為準」。

#### 修正後的「分母」建議

| 用途 | **舊寫法（錯）** | **新寫法（可驗證）** |
|---|---|---|
| 訊息 ID 映射 | 3,383 | **3,386 個槽位**（含 3 哨兵 + 2 別名；真實訊息 ID 3,383） |
| 封包 schema 工作量 | 1,856 | **1,688 個活的 `DECL_PACKET`** + 259 個活 `DECL_DATA` = **1,947** |
| 有 handler 的訊息 | — | **1,467**（兩者皆有） |
| 宣告了但無 handler（僅此路徑） | — | **554**（⚠️ **不代表死訊息**，見 §8.1.6） |
| struct 型別改綁 | 未提 | **410 處 / 327 個事件**（必須逐一建表，不能靠命名推測；見 §8.1.5.2） |

⇒ **正確講法**：`1,947` 是「要寫的序列化 schema 數」；
`1,467` 是「有伺服器 handler 的訊息數」。
⚠️ **但「沒有伺服器 handler」≠「死訊息」** —— 還有發送端與客戶端 handler 兩條路徑，
真正的死訊息數見 §8.1.6（**729 個**）。**本節的 1,467 / 554 都只是單一路徑的切片。**

### 8.1.6 ✅ 訊息路徑分類：729 個「無路徑」的真正原因

§8.1.5 說「554 個 struct 沒有 handler」。**輪次 16 發現這個說法會誤導** ——
因為「handler」不是唯一的路徑。實測這裡一共有**四條路徑**：

| # | 路徑 | 偵測方式 | 說明 |
|---|---|---|---|
| 1 | **伺服器 handler** | `_IMPL_ON_FUNC` / `IMPL_ON_FUNC` / `IMPL_ON_FUNC_NOPARAM` / `EVENT_HANDLER` / `_CASE` / `CASE` … | 伺服器**收到**訊息 |
| 2 | **伺服器發送端** | `SendPacket` / `SendID` / `SendTo*` / `KncSend` / `QueueingEventTo` | 伺服器**送出**訊息（ACK/NOT 不需要自己的 handler） |
| 3 | **客戶端 `Handler_<名>`** | `X2Lib/` 的 `Handler_XXX()`，**前綴會剝掉**（`EGS_` → `Handler_XXX`） | 客戶端處理伺服器送來的訊息 |
| 4 | **客戶端註冊** | `g_pMain->AddServerPacket( EGS_XXX )` | 客戶端封包註冊表 |

⚠️ **路徑 3 先前完全沒被掃到**，這是「554 / 475 個死訊息」假象的主因。
`X2Lib/` 有 **1,179 個 `Handler_*` 函式**、**496 個 `AddServerPacket`** 呼叫。

**修正後的分類（`tools/audit_message_paths.py` 可重跑）**：

| 分類 | 數量 | 說明 |
|---|---|---|
| **A. 多路徑**（≥ 2 條同時活著） | **756** | 正常：送出 + 有自己的 handler，或伺服器/客戶端各一份 |
| **B. 僅伺服器 handler** | **1,451** | 正常：伺服器單向接收 |
| **C. 僅發送端** | **444** | 正常：純 ACK/NOT，只有送出端，不需要 handler |
| **D. 僅客戶端 `Handler_`** | **0** | （實測沒有只出現在客戶端的情形） |
| **E. 僅客戶端註冊** | **4** | 邊界情形 |
| **F/G. 完全無任何路徑** | **729** | ← **真正的「死訊息」** |

**729 個無路徑訊息的前綴分佈**：

| 前綴 | 數量 | 判斷 |
|---|---|---|
| `EGS_` | 234 | 多為 `EGS_GOOD_JOB_1…13_REQ`（保留槽位）與 `#ifdef` 掉的功能 |
| `DBE_` | 223 | 多為 `SERV_LOCAL_RANKING_SYSTEM` 被關（`ServerDefine_Global.h:37` `#undef`） |
| `ERM_` | 43 | 多為 `SERV_BATTLE_FIELD_*` 相關 |
| `ELG_` | 42 | 多為 `SERV_WEB_POINT_EVENT` |
| `EGIANT_` | 33 | `SERV_COUNTRY_CN` 專用（TWHK 不含） |
| `ENX_` | 28 | Nexon（KR）專用 |
| `EBILL_` | 24 | 各地區金流分支 |
| `SOAP_` | 15 | Nexon SOAP（KR） |
| `EPL_` | 14 | Payletter（US） |
| 其他（`E_`/`ELOG_`/`EGB_`/`ECH_`/`EAS_`/`EJSON_`…） | 73 | 工具、事件、JSON 介面 |

⇒ **這 729 個絕大多數不是「程式碼漏寫」，而是「該功能在 TWHK profile 被 `#undef`」。**

**再細分 729 個（實測，非推估）**：

| 子類 | 數量 | 說明 |
|---|---|---|
| 在 EventID 之外**至少被提及一次** | **614** | 有 struct 宣告／序列化／被 `#ifdef` 掉的程式碼 ⇒ **打開巨集就能用** |
| **除了 EventID 宣告外從未出現** | **115** | 真正只有一個名字，連 struct 都沒有 |

⇒ 那 115 個的前綴：`EGS_` 60、`ERM_` 30、`DBE_` 7、`ENX_` 4、`ELG_` 4、`EBILL_` 3、
   `ENAUN_` 3、`ECN_` 2、`E_` 1、`ESR_` 1。其中 `EGS_GOOD_JOB_1…13_REQ`（13 個保留槽位）、
   `EGS_STATE_CHANGE_*` 等 —— **是歷史預留的編號，本來就沒有實作。**

> **⚠️ 本表數字在輪次 17 被訂正。** 輪次 16 寫的 **637 / 92** 是臨時腳本產生的，
> 該腳本沒有進版控，**無法重現**。改用 `python3 tools/audit_server_routing.py --mentions`
> 重算（掃描 8,438 檔、限原始碼副檔名、排除 `EventID_*.h`）得 **614 / 115**。
> 差異原因：舊腳本只掃 `KncWX2Server/`（2,122 檔）且未排除非原始碼檔。

**典型證據（614 那一類）**：`DBE_ACCOUNT_GET_GUILD_INFO_REQ` 明明有
`CASE( ... )` + `IMPL_ON_FUNC( ... )` 兩處呼叫（`LoginAccountDBThread.cpp:107` / `:1496`），
但整段被 `#ifdef SERV_LOCAL_RANKING_SYSTEM` 包住，而該巨集在
`ServerDefine_Global.h:37` 有 **`#undef`**（註解寫「2013年3月28日 政策變更」）。
⇒ **程式碼是完整的，只是被政策關掉。重寫時打開就知道原本怎麼運作。**

**⇒ 對重寫的意義**：

| 舊說法（錯） | 新說法（可驗證） |
|---|---|
| 「554 個 struct 沒 handler，可跳過」 | **2,652 個有活路徑**，必須實作（見 §8.1.6.1 的定義） |
| — | **220 個無任何路徑**：保留 ID 空槽，但**不需要 schema 以外的實作** |
| — | 其中 **614 個**有現成程式碼但被 `#ifdef` 關掉（最有價值的參考，打開就能用）；**115 個**連 struct 都沒有 |

⇒ **614 個「有程式碼但被 `#ifdef` 關掉」比重寫 115 個「從來沒寫過」容易得多** ——
   這是先前完全沒被識別的工作量紅利：**重寫時打開 `#define` 就有現成參考實作。**

> **數字沿革**（三個都出現過，只有最後一個可重現）：
> 輪次 15 的 **1,467**（只算 struct+handler）→ 輪次 16 的 **2,651**（四路徑，但漏加 4）→
> 輪次 17 的 **2,652**（改以「分派點是否存在」為準）。分母一律是**活事件 2,872**。

#### 8.1.6.1 ⚠️ 輪次 17 訂正：「伺服器 handler」這條路徑**本身**有兩個洞

§8.1.6 的 `sh` 路徑是用 `IMPL_ON_FUNC` / `EVENT_HANDLER` **宣告**判定的。
輪次 17 改從「**事件真的會被分派到嗎**」反查，發現 `sh` 既**多算**也**少算**：

| 問題 | 數量 | 說明 |
|---|---|---|
| **多算**（假的活路徑） | **3** | `ERM_PARTY_TO_FIELD_MAP_ACK`、`ERM_PARTY_TO_FIELD_MAP_NOT`、`DBE_CHANNEL_CHECK_NICK_NAME_REQ` 有 `_IMPL_ON_FUNC` 實作，但 `_CASE`/`_EVENT_HANDLER` 分派**被註解掉** ⇒ 封包永遠不會到達，是**真的死碼** |
| **少算**（漏掉的分派函式） | **427** | `ProcessNativeEvent`（6 個實作，`KPvPRoom` 的 33 條 `ERM_*` 在裡面）等 4 個非 `ProcessEvent` 的分派函式，先前完全沒掃 |
| **少算**（漏掉的巨集語法） | **1,266** | `EVENT_HANDLER` / `_EVENT_HANDLER` / `EVENT_HANDLER_NOPARAM`（`KGSUser` 一個人就 1,250 條） |

**修正後的「以分派點為準」分類（`tools/audit_server_routing.py`，活事件 2,872）**：

| 分派/送出/接收路徑數 | 事件數 |
|---|---|
| 0 條（真死訊息） | **220** |
| 1 條 | **1,899** |
| 2 條 | **729** |
| 3 條 | **24** |

⇒ 需實作 = `2,872 − 220` = **2,652**。

與輪次 16 的 **2,655**（`756 + 1,451 + 444 + 4`）相差 **恰好 3**，就是上表那 3 個「假活路徑」——
**完全對帳，不是誤差**：

```
R16 口徑（宣告為準）     2,872 − 217 = 2,655
R17 口徑（分派點為準）   2,872 − 220 = 2,652
                                    差 3 = ERM_PARTY_TO_FIELD_MAP_ACK
                                          ERM_PARTY_TO_FIELD_MAP_NOT
                                          DBE_CHANNEL_CHECK_NICK_NAME_REQ
```

⇒ **採用 2,652**。**量級與 2,651 幾乎相同，但定義換成了「分派點是否存在」。**

⇒ **不要再用「有幾個 handler」來估工作量**。用「有幾條活路徑」和「分派點是否存在」，
並用 `audit_server_routing.py` 一次算出——它同時檢查 4 種出口、5 種分派函式、5 種巨集語法。

#### 8.1.7 「為何被關掉」的完整考古：`ServerDefine_Global.h` 的 37 條 `#undef`

§8.1.6 說 614 個無路徑訊息「打開巨集就能用」，但那句話無法執行 ——
要先知道**是哪個巨集**、**為什麼關**、**什麼時候關**。

權威證據是 `KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_Global.h`：
它的檔頭自己寫著 **「언데프 목록」（undef 清單）**，一被 include 就把下列 37 個巨集
全部取消定義。⚠️ **這不是 TWHK 專屬** —— 它是 `SERV_GLOBAL_COMMON` 路徑下的共同檔，
所以這 37 個功能在**所有海外版**都不存在，不只是台灣。

重跑：`python3 tools/audit_ifdef_shutdowns.py --undef`

**37 條完整清單（27 條附日期，依時間排序）**：

| 年月 | 巨集 | 韓文理由（原文） | 中譯 |
|---|---|---|---|
| 2011-03 | `SERV_CHAR_CREATE_DEL_STAT` | 캐릭터 생성 삭제 통계 | 角色建立/刪除統計 |
| 2011-03 | `SERV_DUNGEON_TEMP_LOG_DB` | 던전 플레이 로그 요청사항 | 副本遊玩 log |
| 2011-03 | `SERV_ROOM_TICK_DUMP` | Room별 Tick정보 수집 | 逐房間 Tick 資訊 |
| 2011-04 | `SERV_MONITORING_LETTER_AND_TRADE_SMS` | 우편 및 거래 감시 실시간 SMS 전송 | 信件/交易監控即時 SMS |
| 2011-06 | `SERV_DUNGEON_STAGE_LOG` | 던전 스테이지 로그 | 副本 stage log |
| 2011-09 | `SERV_PCBANG_INCORRECT_BILLING` | pc방 오과금 방지를 위한 로그추가 | 網咖誤計費防制的 log |
| 2011-11 | `SERV_SHUTDOWN_SYSTEM` | 셧다운제 도입 | **青少年保護（強制下線）制度** |
| 2011-12 | `SERV_BILLING_SCRIPT_MANAGER` | 빌링 스크립트 매니저 구현 | 計費腳本管理器 |
| 2011-12 | `SERV_CHAR_CONNECT_LOG` | 캐릭터 접속 로그（해외팀은 중국것 쓰기로 함） | 角色連線 log（改用中國版） |
| 2012-01 | `SERV_SERIAL_NUMBER_AVAILABILITY_CHECK_IN_GAMESERVER` | 게임 서버에서 SN 발급 및 유효성 검사 | GS 端 SN 發行與驗證 |
| 2012-01 | `SERV_SHUTDOWN_SYSTEM_AUTO_CHECK` | 자정에 셧다운제 자동 유저 검사 | 午夜自動檢查下線制 |
| 2012-02 | `SERV_HACKING_DLL_CHECK` | 한방핵 방어(해킹 프로세스 검사) | 防外掛 DLL 檢查 |
| 2012-02 | `SERV_NEXON_AUTH_SERVER_DISCONNECT_SMS` | 인증서버 연결 끊김 자동 sms | 認證伺服器斷線自動 SMS |
| 2012-02 | `SERV_NEXON_PEACE_OF_MIND_LOGIN` | 넥슨 안심 로그인 - 위치기반 | Nexon 安心登入（位置） |
| 2012-03 | `SERV_SERIAL_NUMBER_MORNITORING` | sn 모니터링 | SN 監控 |
| 2012-03 | `SERV_CHECK_X2_EXE_MODULE` | x2.exe 모듈 유무 검사 | x2.exe 模組檢查 |
| 2012-03 | `SERV_CHECK_DROP_CCU` | 실시간 동접 하락 체크 sms | 即時同時上線數下降 SMS |
| 2012-03 | `SERV_CASH_ITEM_LIST_ADD` | 캐쉬 상품 리스트 서버군 구별없이 DB 기록 | 商城清單不分伺服器群記錄 |
| 2012-04 | `SERV_NEXON_AUTH_SOAP` | 넥슨 soap, 통합 맵버쉽 | Nexon SOAP 整合會員 |
| 2012-06 | `SERV_SELECTIVE_SHUTDOWN_SYSTEM` | 선택적 셧다운제 | **選擇性**下線制 |
| 2012-08 | `SERV_SESSION_SYSTEM_ERROR` | 세션 시스템 오류 수정 | Session 系統錯誤修正 |
| 2012-08 | `SERV_RUNTIME_SCRIPT_FOR_SMS` | SMS 문자 발송 스크립트 | SMS 發送腳本 |
| 2012-10 | `SERV_SMS_TOTAL_MANAGER` | SMS 전화번호 통합 관리 | SMS 電話號碼整合管理 |
| 2013-01 | `SERV_BILLING_TCP_PACKET_MAX_OVER_USER_CHECK` | 빌링 TCP 패킷 최대 크기 넘는 유저 찾기 | 計費 TCP 超長封包使用者偵測 |
| 2013-03 | `SERV_RECOMMEND_LIST_EVENT` | 추천인 시스템 이벤트 | 推薦人系統活動 |
| 2013-03 | `SERV_LOCAL_RANKING_SYSTEM` | 로컬 랭킹 시스템 | **本地排行榜系統** |
| 2013-03 | `SERV_APRIL_FOOLS_DAY` | 만우절 이벤트 - 레인보우 버프 | 愚人節活動（彩虹 buff） |

**無日期的 10 條**（只有理由，沒有時間）：

`SERV_REFORM_SKILL_NOTE`、`SERV_NEXON_SESSION_PROTOCOL`、`SERV_DLL_LIST_CHECK_BEFOR_LOADING`、
`SERV_SERIAL_NUMBER_AVAILABILITY_CHECK`、`SERV_GAIA_QUEST_ITEM_DROP_EVENT`、
`SERV_BUBBLE_FIGHTER_TOGETHER_EVENT`、`SERV_SMS_TEST`、`SERV_MORNITORING`、
`SERV_FIRST_SELECT_UNIT_REWARD_SYSTEM`（註記「미정」＝未定）、`SERV_CRITERION_DATE_EVENT`。

#### 8.1.7.1 時間軸讀出來的三件事

```
2011-03 ███
2011-04 █
2011-06 █
2011-09 █
2011-11 █
2011-12 ██
2012-01 ██
2012-02 ███
2012-03 ████        ← 高峰
2012-04 █
2012-06 █
2012-08 ██
2012-10 █
2013-01 █
2013-03 ███         ← 第二次高峰
```

1. **2012-03 是高峰（4 條）**：`SERV_SERIAL_NUMBER_MORNITORING`、`SERV_CHECK_X2_EXE_MODULE`、
   `SERV_CHECK_DROP_CCU`、`SERV_CASH_ITEM_LIST_ADD`。前三條全是**營運監控/防弊**，
   集中在同一個月 ⇒ 這是一次「把韓國本地的監控機制從海外版剝離」的政策動作。

2. **2013-03 的 3 條同日（3 月 28 日）**：`SERV_RECOMMEND_LIST_EVENT`、
   `SERV_LOCAL_RANKING_SYSTEM`、`SERV_APRIL_FOOLS_DAY`。
   ⇒ 這是**一次 commit 關掉三個功能**，且 `SERV_LOCAL_RANKING_SYSTEM` 影響 47 個 EventID
   （§8.1.6 的 729 個裡面最大的一塊）。**這是整個關閉史裡影響最大的一次。**

3. **`SERV_SHUTDOWN_SYSTEM`（2011-11-17）**：韓國《青少年保護法》的強制下線制度，
   海外版當然不適用。這類「法規差異」佔了相當比例，**不是程式問題**。
   同類還有 `SERV_NEXON_*`（共 5 條）—— Nexon 平台專屬，海外用當地發行商。

#### 8.1.7.2 訊息層：133 個巨集、546 個事件

把 729 個無路徑事件對到「是哪個 guard 擋掉的」，結果：

| 分類 | 事件數 | 說明 |
|---|---|---|
| 有明確 guard 巨集 | **546** | 分屬 **133 個**巨集 |
| 無 guard 但仍無路徑 | **112** | 有 struct／序列化，但沒有任何 CASE／發送端 |
| 連提及都沒有 | **118** | 只有 EventID 一行 |

**影響最大的 10 個巨集**：

| 巨集 | 事件數 | 關閉型態 | 日期 |
|---|---|---|---|
| `SERV_LOCAL_RANKING_SYSTEM` | **47** | `ServerDefine_Global.h:37` `#undef` | **2013-03-28** |
| `SERV_COUNTRY_CN` | 46 | `ServerDefine.h:4576` `//#define` | — |
| `SERV_RELATIONSHIP_EVENT_INT` | 24 | `ServerDefine_JP.h:412` `//#define` | — |
| `SERV_NEXON_COUPON_SYSTEM` | 23 | `ServerDefine.h:4248` `//#define` | — |
| `SERV_COUNTRY_PH` | 21 | `ServerDefine.h:4580` `//#define` | — |
| `SERV_EVENT_BINGO` | 18 | `ServerDefine.h:3119` `//#define` | — |
| `SERV_RECRUIT_EVENT_BASE` | 18 | `ServerDefine_JP.h:504` `//#define` | — |
| `SERV_NEXON_AUTH_SOAP` | 16 | `ServerDefine_Global.h:49` `#undef` | **2012-04-26** |
| `SERV_CHANGE_EVENT_INFO_SCRIPT_TO_DB` | 14 | `ServerDefine.h:3001` `//#define` | — |
| `SERV_WEB_POINT_EVENT` | 14 | `ServerDefine.h:2970` `//#define` | — |

⚠️ **「關閉型態」有三種，意義完全不同**，混在一起談會誤導重寫者：

| 型態 | 意思 | 重寫時該怎麼看 |
|---|---|---|
| `#undef`（Global 檔） | 在「海外共通」層被**明確取消**，通常附政策理由、日期、負責人 | 有完整歷史紀錄；實作在別處完整存在（**37 條中無一同檔內先 `#define`**，代表是在更上游被打開的） |
| `//#define`（註解掉的定義） | 只是保持註解，**無從得知海外版是否開過** | 要比對 KR 版才知道 |
| `#define` 只在**他國檔** | 純國別差異，TWHK 本來就不該有 | **不需要移植** |

**133 個 guard 巨集的型態實測分佈**：

| 型態 | 巨集數 | 涵蓋事件 | 判讀 |
|---|---|---|---|
| `//#define`（註解掉的定義） | **68** | **387** | 無從得知海外版是否開過 |
| `#undef`（Global 檔明確取消） | **25** | **129** | 在海外共通層被政策取消，有紀錄 |
| 只在**他國檔** `#define` | **36** | **95** | 純國別差異 |
| 找不到定義處 | **4** | **12** | 需人工追 |

⇒ 其中 `SERV_COUNTRY_*` 有 **6 個巨集、涵蓋 102 個事件**
（`SERV_COUNTRY_CN` 46、`PH` 21、`US` 12、`TH` 10、`BR` 8、`IN` 4，加 1 處 `#if defined(...)`）。
⚠️ 注意它們全部屬於 **`//#define` 型態** —— `ServerDefine.h:4571-4582` 是一整段
`#ifdef SERV_INT_INTERNAL` 區塊，11 個國別旗標**全部被註解、只有 `SERV_COUNTRY_JP` 是開的**：

```c
#ifdef SERV_INT_INTERNAL
//#define SERV_COUNTRY_EU
//#define SERV_COUNTRY_US
//#define SERV_COUNTRY_TW      ← 注意：連 TW 都被註解
//#define SERV_COUNTRY_HK
#define SERV_COUNTRY_JP          ← 只有這一行是活的
//#define SERV_COUNTRY_CN
...
#endif
```

而 `SERV_COUNTRY_TWHK` 是在 `ServerDefine.h:4600-4604` 由 `TW` **或** `HK` 推導：

```c
#if defined(SERV_COUNTRY_TW) && !defined(SERV_COUNTRY_TWHK)
    #define SERV_COUNTRY_TWHK
#elif defined(SERV_COUNTRY_HK) && !defined(SERV_COUNTRY_TWHK)
    #define SERV_COUNTRY_TWHK
#endif
```

⇒ **`ServerDefine.h` 本身是「JP/內部測試」的預設值**，TWHK 不是靠改這裡得到的，
而是靠**建置時從外部傳入 `SERV_COUNTRY_TW`**（或在 `ServerDefine_TWHK.h` 前的其他入口）。
重寫時若要重現 TWHK 行為，**不能只讀 `ServerDefine.h`**。

⇒ **只有 25 個 `#undef` 型態有完整日期**。「何時關的」對 68 個 `//#define` 型態
**無法從原始碼得知** —— 這是資料本身的限制，不是分析不足。

⚠️ **一個容易誤判的細節**：`ServerDefine_Global.h` 那 37 條 `#undef` **沒有任何一條**
在同檔內先出現 `#define`（實測 37/37 都是「只有 undef」）。這不代表「沒開過」——
這個檔的用途是「**把上游（KR 主線）已定義的東西，在海外共通層再取消**」。
⇒ 判斷「這功能在韓國版是否存在」不能只看這個檔，**必須假設它在 KR 主線是開的**。

#### 8.1.7.3 對重寫的實際建議

| 巨集類型 | 數量級 | 建議 |
|---|---|---|
| `#undef`（有日期） | 25 個 guard 巨集 / 129 個事件（+ `ServerDefine_Global.h` 共 37 條） | **值得打開參考**。這些功能曾上線，程式碼是完整的 |
| `//#define`（無日期） | 68 個巨集 / 387 個事件 | 先確認 KR 版是否啟用；不要盲目打開 |
| 純國別（只在 JP/CN/EU 等國別檔 `#define`） | 36 個巨集 / 95 個事件 | **直接不移植** |
| 其他國別（`SERV_COUNTRY_CN/PH/US/TH/BR/IN`） | 6 個巨集 / 102 個事件 | **直接不移植** |

⇒ **不要把 614 個當成「打開巨集就有 614 個功能」。**
真正有完整歷史、打開就能用的，只有 `ServerDefine_Global.h` 那 37 條所涵蓋的部分。
其餘需要先確認「這個功能在韓國版是否存在」，那已經超出原始碼能回答的範圍。

### 8.2 `typedef` 造成的「隱形結構」—— 417 個

```cpp
typedef KPacketOK KEGS_CHECK_CHANNEL_CHANGE_ACK;   // 最常見
typedef UidType  KEGS_PARTY_CHANGE_HOST_REQ;
typedef u_short  KEGS_EXIST_FIRST_SELECT_UNIT_REWARD_NOT;
typedef float    KEGS_REMAINING_PLAY_TIME_NOT;     // 注意：payload 就是裸 float
```

用 regex 找 `DECL_PACKET` 會**完全漏掉**這些訊息。

**範圍定義**（6 個封包標頭）：`Common/ClientPacket.h`、`ServerPacket.h`、`CommonPacket.h`，
加上 `Common/OnlyGlobal/Packet/` 下的 `ServerPacket_Global.h`、`ClientPacket_Global.h`、
`CommonPacket_Global.h`。

⚠️ **輪次 24 修正**：本節先前寫「**415 個**宣告、指向 **191 種**型別」。
輪次 24 改成 **417 / 410 / 192**。**輪次 39 再核，發現這三個數字的口徑都不是本文需要的。**

#### 8.2.0 🔴 輪次 39：把 417 的口徑查清楚了（而且它不是重寫要用的數字）

`tools/audit_typedefs.py` 用四種口徑全量重算：

| 口徑 | 宣告 | 相異名稱 | 指向型別 |
|---|---|---|---|
| **全部 typedef**（不判 `#ifdef`） | **427** | 422 | 206 |
| 其中「訊息別名」（`K`+大寫開頭） | **419** | **414** | — |
| 其中「基礎設施 typedef」（`uint32`/`string_t`/`dataBuffer_t`…） | 8 | 8 | — |
| **TWHK 活**（`#ifdef` 求值後） | **325** | 322 | 137 |
| **TWHK 活 且 是訊息別名** | **323** | **320** | — |

**417 是怎麼來的？** = `419 − 2`，減掉的 2 個是
`ServerPacket_Global.h:537-538` 那兩個包在 `#ifdef SERV_COUNTRY_TH` 裡的
`KELG_AS_USER_AUTHENTICATE_{REQ,ACK}`（泰國專屬）。
⇒ **417 = 「全部訊息別名，扣掉泰國專屬那 2 個」**。這是一個
**「排除特定國別、但不做完整 profile 求值」**的混合口徑 ——
既不是全量，也不是 TWHK 實際值。**文件從沒說它是這個意思。**

**410 則是錯的。** 417 個宣告的相異名稱是 **412**，不是 410。
差的 2 是 `KEGASH_GET_GASHPOINT_ACK` / `KEGASH_DECREASE_GASHPOINT_ACK`
—— 這兩個名稱在 TWHK 下**真的有兩份活的 `typedef`**：

```cpp
// ServerPacket_Global.h:2047-2048  在 #ifdef SERV_BILLING_ADD_GASH_POINT 內（TWHK 開）
typedef KGashResponseData  KEGASH_GET_GASHPOINT_ACK;
typedef KGashResponseData  KEGASH_DECREASE_GASHPOINT_ACK;

// ServerPacket_Global.h:2360-2361  在 #ifdef SERV_COUNTRY_TWHK 內（TWHK 開）
typedef KGashResponseData  KEGASH_GET_GASHPOINT_ACK;
typedef KGashResponseData  KEGASH_DECREASE_GASHPOINT_ACK;
```

C++ 允許重複 `typedef` 到**同一型別**（不同型別才違法），所以能編譯。
§8.2.1 的「7 組」若把已註解掉的名字也算進去是對的，
但**兩份都在活的程式碼裡的只有 4 組**（詳見該節的三種口徑表）。

#### 8.2.0.1 ⚠️ 對重寫真正重要的數字是 **323**，不是 417

| | 全部 | TWHK 實際 |
|---|---|---|
| `typedef` 宣告 | 427 | **325** |
| 訊息別名宣告 | 419 | **323** |
| 訊息別名相異名稱 | 414 | **320** |
| **被 `#ifdef` 關掉的** | — | **102 個 typedef** |

**102 個 typedef 在 TWHK 是不編譯的**（29 個在 `ServerPacket_Global.h`、
17 個在 `ClientPacket_Global.h`、9 個在 `CommonPacket_Global.h`、
33 個在 `ServerPacket.h`、13 個在 `ClientPacket.h`、1 個在 `CommonPacket.h`）。

⇒ **重寫時要搬的「隱形結構」是 323 個訊息別名，不是 417。**
用 417 會多搬 **94** 個 TWHK 根本不存在的別名
（精確算式：`417 − 323 = 94`；若從 419 起算是 `419 − 323 = 96`），
並且會把 `KEGS_LEAVE_WEDDING_HALL_REQ` 這類「同 EventID 不同佈局」的判斷做錯。

**交叉驗算**：`427（全部 typedef）− 325（TWHK 活）= 102` 個不編譯；
其中訊息別名 `419 − 323 = 96`，剩下 6 個是基礎設施 typedef
（`uint32`/`uint16`/`uint8`/`dataBuffer_t`/`string_t`/`StringFilterVector` 等
也在國別 guard 內）。96 + 6 = 102 ✅ 自洽。

#### 8.2.0.2 分佈（TWHK 活口徑，`tools/audit_typedefs.py`）

| 指向的型別 | 數量 |
|---|---|
| **`KPacketOK`** | **126**（全部口徑是 141） |
| `UidType` | 13 |
| `bool` | 9 |
| `KGashResponseData` | 7 |
| `std::wstring` | 6 |
| `int` | 5 |
| `KQuestAck` | 4 |
| `char` | 4 |
| `KPacketReason` | 3 |
| `KEGS_ADMIN_HERO_PVP_USER_ADD_REQ` | 3 |
| 其餘 | 各 1–2 |

> 📌 下表保留輪次 24 的**全部口徑**數字供對照，但**工作估算請用上表**
> （126 個 `KPacketOK` 別名、總計 323 個）。

分佈（依指向型別）：

| 指向的型別 | 數量 | 說明 |
|---|---|---|
| **`KPacketOK`** | **142** | 只有一個 `int m_iOK`（或完全沒有欄位）⇒ 大量 ACK 共用 |
| `UidType`（`int64`） | 13 | 單一 UID 的訊息 |
| `KGashResponseData` | 10 | TW 的 GASH 金流（`ServerPacket_Global.h`） |
| `bool` | 9 | |
| `std::wstring` | 7 | 單一字串 |
| `int` | 6 | |
| `KDBE_BINGO_EVENT_INFO_WRITE_REQ` | 5 | |
| `KQuestAck` | 4 | |
| `char` | 4 | |
| `KPacketReason` | 3 | |
| 其餘 182 種 | 各 1–3 | 大多是「一個包別名成另一個包」 |

#### 8.2.1 ⚠️ 同名 `typedef` 重複宣告：7 組名單、實際「兩份都活」只有 4 組

> 🔴 **輪次 39 勘誤：這節的「7 組」是對的，但我第一版的說明錯了，以下是更正後的版本。**
>
> `tools/audit_typedefs.py` 的初始版本報「5 組」，原因是
> `ServerPacket.h:4947-5211` 那 265 行**塊註解**裡的 3 個 `KEGASH_*` typedef
> 被正確剝掉了（那 3 個確實是死的，見 §8.2.2）。
> 換句話說：**「7 組」是「含已註解文字」的數字，「4 組」才是「兩份都在活的程式碼裡」。**
>
> | 口徑 | 同名重複 | 說明 |
> |---|---|---|
> | 文中提到的名稱（含塊註解） | **7 組** | 舊文件的數字 |
> | 兩份**都在活的程式碼裡** | **4 組** | 扣掉 3 個塊註解死的 `KEGASH_*` |
> | **TWHK 下兩份都活**（同一 profile） | **3 組** | 再扣掉 `#ifdef/#else` 二選一的那 2 個 |
> | 其中兩份**指向不同型別** | **2 組** | 但這 2 個都是二選一 ⇒ 同一 profile 下不衝突 |
>
> **精確答案（`tools/audit_typedefs.py --live`）**：
>
> | 名稱 | 宣告數 | TWHK 活 | 型別 |
> |---|---|---|---|
> | `KEGASH_GET_GASHPOINT_ACK` | 2 | **2** 🔴 | `KGashResponseData`（同型別） |
> | `KEGASH_DECREASE_GASHPOINT_ACK` | 2 | **2** 🔴 | `KGashResponseData`（同型別） |
> | `KEGS_LEAVE_SQUARE_ACK` | 2 | **2** 🔴 | `KPacketOK`（同型別） |
> | `KEGS_LEAVE_WEDDING_HALL_REQ` | 2 | 1 | `#ifdef/#else` 二選一 |
> | `KItemPositionUpdate` | 2 | 1 | `#ifdef/#else` 二選一 |
> | `KEGASH_AUTHENTICATION_ACK` | 1 | 1 | 另一份在塊註解內 |
> | `KEGASH_AUTHORIZATION_ACK` | 1 | 1 | 同上 |
> | `KEGASH_ACCOUNTING_ACK` | 1 | 1 | 同上 |
>
> ⇒ **只有 3 組是「同一 profile 下真的有兩份 typedef」。**
> 它們都指向**同一型別**，所以 C++ 合法、行為無歧義，
> 但從 schema 產生器的角度是「同一名稱出現兩次」的噪音。
> **真正會讓 payload 佈局有兩種可能的，是那 2 個 `#ifdef/#else` 的** ——
> 而 TWHK 已經幫你選好了（見下方 `KEGS_LEAVE_WEDDING_HALL_REQ` 的說明）。

下表為輪次 24 的原始清單（7 列）。輪次 39 逐筆核對後：
**前 3 列的「位置 A」整段在 `/* */` 塊註解內**（見 §8.2.2），
所以它們**不是重複宣告**，而是「舊版殘留 + 新版在別處」。
真正同時存在兩份的只有 **4 組**；其中 **2 組指向不同型別**（表中標 🔴）。

| 名稱 | 位置 A | 位置 B | 是否合法 |
|---|---|---|---|
| `KEGS_LEAVE_SQUARE_ACK` | `ClientPacket.h:526` `KPacketOK` | `ClientPacket.h:2423` `KPacketOK` | ✅ 同型別重複（合法但冗餘） |
| `KEGASH_AUTHENTICATION_ACK` | `ServerPacket.h:5188`（**塊註解內，死**） | `ServerPacket_Global.h:2357`（活） | ⚠️ 不是重複，是「舊版殘留」 |
| `KEGASH_AUTHORIZATION_ACK` | `ServerPacket.h:5189`（**塊註解內，死**） | `ServerPacket_Global.h:2358`（活） | ⚠️ 同上 |
| `KEGASH_ACCOUNTING_ACK` | `ServerPacket.h:5190`（**塊註解內，死**） | `ServerPacket_Global.h:2359`（活） | ⚠️ 同上 |
| `KEGASH_GET_GASHPOINT_ACK` | `ServerPacket_Global.h:2047` | `ServerPacket_Global.h:2360` | ✅ 同型別 |
| `KEGASH_DECREASE_GASHPOINT_ACK` | `ServerPacket_Global.h:2048` | `ServerPacket_Global.h:2361` | ✅ 同型別 |
| **`KEGS_LEAVE_WEDDING_HALL_REQ`** | `ClientPacket.h:9990` **`KPacketReason`** | `ClientPacket.h:9992` **`KEGS_LEAVE_ROOM_REQ`** | ⚠️ **`#ifdef` 互斥** |

最後一組是**本卷最危險的一筆**：

```cpp
#ifdef  SERV_OPTIMIZE_MOVE_TO_BATTLEFIELD_LOGIC_FIX
typedef KPacketReason      KEGS_LEAVE_WEDDING_HALL_REQ;   // 一個 int 的 reason
#else
typedef KEGS_LEAVE_ROOM_REQ KEGS_LEAVE_WEDDING_HALL_REQ;  // 完整的離房封包
#endif
```

⇒ **同一個 EventID 的 payload 佈局取決於一個「與婚禮無關」的巨集。**
⇒ 這與 §8.1.5.1「同一事件在不同伺服器綁不同型別」是**同類問題的另一個層次**：
   前者是「不同接收端型別不同」，這裡是「同一端的型別由編譯旗標決定」。
⇒ 重寫時**必須先決定這個巨集的值**，否則 `EGS_LEAVE_WEDDING_HALL_REQ` 的 schema 有兩種可能。
⇒ **TWHK 的答案是**：`ServerDefine.h:3860` `#define SERV_OPTIMIZE_MOVE_TO_BATTLEFIELD_LOGIC_FIX`
（未被任何 `#undef` 取消）⇒ **這段走 `typedef KPacketReason`**，
所以 `EGS_LEAVE_WEDDING_HALL_REQ` 的 payload **只有一個 `int` 的理由碼**，
不是整個 `KEGS_LEAVE_ROOM_REQ`。

⇒ **`KPacketOK` 一個型別就吃掉 142 個訊息（佔客戶端 1,301 個的 10.9%）。**
新實作可以用「無 body 的 ACK」單一型別還原，但要保留 EventID 對應。
⇒ **正確的訊息型別總數 ≈ 1,947（schema）+ 417（`typedef`）= 2,364 個名稱，
   但本質上只有 1,947 + 192 ≈ 2,139 種不同佈局。（§8.1.5 修正／輪次 27 更正為 417/192）**

#### 8.2.2 🔴 輪次 39 新發現：`EGASH_*` 整套 8 個宣告被 `/* */` 包住埋在 `ServerPacket.h`

`ServerPacket.h:4947` 開了一個塊註解，一直到 `5211` 才閉合 —— **265 行**。
開頭寫著：`/* 해외용 패킷쪽으로 위치 이동 시킴`（「已移到海外用封包那邊」）。

這 265 行裡有 **5 個 `DECL_PACKET` + 1 個 `DECL_DATA` + 3 個 `typedef`**，全部是死的：

| 種類 | 名稱 |
|---|---|
| `DECL_PACKET` | `EGASH_AUTHENTICATION_REQ`、`EGASH_AUTHORIZATION_REQ`、`EGASH_ACCOUNTING_REQ`、`DBE_GASH_USER_LOGIN_REQ`、`DBE_GASH_USER_LOGIN_ACK` |
| `DECL_DATA` | （1 個 GASH 相關結構） |
| `typedef` | `KEGASH_AUTHENTICATION_ACK`、`KEGASH_AUTHORIZATION_ACK`、`KEGASH_ACCOUNTING_ACK` |

⇒ 這些在 `ServerPacket_Global.h` 有**活的對應版本**（2357–2359 等），
所以整段註解是「搬家後沒刪掉的舊址」。

> ⚠️ **為什麼這件事對重寫很重要**：用「數 `DECL_PACKET` 出現次數」當分母的人，
> 會把這 6 個算進去。本卷 §8.4 的「6 標頭宣告行數」
> （Client 750 / Common 309 / Server 905 / Client_Global 130 / Common_Global 35 / Server_Global 274）
> **是「含註解」的口徑**，正是為了與這個現象對齊；
> 「活」的口徑（667/262/745/49/23/139）才是要搬的數量。
> 兩者的差（83/47/160/81/12/135）有很大一部分就是這種塊註解死碼。

**驗證指令**：
```bash
python3 - <<'EOF'
import re
s=open('KncWX2Server/Common/ServerPacket.h',encoding='latin-1').read()
print('/* 次數',s.count('/*'),'  */ 次數',s.count('*/'))
print('KEGASH_AUTHENTICATION_ACK 在剝註解後還存在嗎:',
      'KEGASH_AUTHENTICATION_ACK' in re.sub(r'/\*.*?\*/','',s,flags=re.S))
EOF
```

### 8.3 註解掉的訊息仍在 EventID 中佔位 —— 但機制和你想的不一樣

原本的猜測是「`#ifdef` 開關會位移 ID」。**實測推翻這個猜測**（見 §1.2.1）：

- `EventID_*.h` 裡 **所有** 功能／國別 `#ifdef` 都是 `//#ifdef`（註解掉的）
- 所以 **`#ifdef` 從來沒有影響過任何一個 EventID**
- 唯一會位移 ID 的動作是：**把 `//` 拿掉**，或**把某行 `_ENUM` 加上 `//`**

現況要用**三個不同口徑**才說得清楚（輪次 40 實測）：

| 口徑 | 值 | 定義 |
|---|---|---|
| **A. `//_ENUM` 的**行數** | **172** | 檔案裡被 `//` 蓋住的 `_ENUM` 行，**含重複** |
| **B. 相異的**被關掉訊息 | **170** | 同一個名字可能被註解兩次 |
| **C. 只出現在「關閉」狀態的相異名** | **61** | 全部相異名 3,447 − 活的 3,386 |

> 🔴 **這三者的關係，以及為什麼原來的「164」無法重現：**
>
> * **A（172）** 是「數 `//_ENUM` 出現幾次」。這是舊文件最接近的東西，但它**含重複**。
> * **B（170）** 是 A 去掉重複（有 2 個名字被註解兩次）。
> * **C（61）** 才是「**歷史上有、現在完全沒有**」的訊息 —— 因為**大部分被 `//` 蓋住的
>   `_ENUM` 其實在檔案別處還有一份活的**。
>
> 例如 `EGS_PARTY_LIST_REQ`：
> ```cpp
> // 行 119（活）
> _ENUM( EGS_PARTY_LIST_REQ )
> // 行 547（死）
> //_ENUM( EGS_PARTY_LIST_REQ )
> ```
> 這種「同檔一活一死」在 `EventID_Client.h` 有 **45 組**（幾乎全是 PARTY 系列），
> 在 `EventID_Server.h` 有 **1 組**。所以 A − C = 111 個「看似死掉、其實還活著」。
>
> **文件原本的 164 既不是 172、也不是 170、也不是 61。** 它對不上任何口徑，
> 應該是更早版本的另一種數法（可能是「`//_ENUM` 行數 − 某些重複」）。
>
> ⇒ **本節此後統一採用 C 口徑：61 個訊息被真正關掉。**
> 完整名單見 §8.3.1。

| 檔案 | A：`//_ENUM` 行數 | B：相異 | 舊文件值 |
|---|---|---|---|
| `EventID_System.h` | 1 | 1 | — |
| `EventID_Client.h` | **75** | 74 | ~~68~~ |
| `OnlyGlobal/EventID_Client_Global.h` | **1** | 1 | ~~2~~ |
| `EventID_Server.h` | **90** | 89 | ~~89~~ ✅ |
| `OnlyGlobal/EventID_Server_Global.h` | **5** | 5 | ~~5~~ ✅ |
| **合計** | **172** | **170** | ~~164~~ |

#### 8.3.1 61 個「真正被關掉」的訊息（C 口徑，完整名單）

```text
DBE_CHANNEL_UNIT_AND_INVENTORY_INFO_LIST_ACK / _REQ
DBE_GET_CREATE_UNIT_TODAY_COUNT_2ND_DB_REQ
DBE_GET_GIANT_DELETED_UNIT_LIST_ACK / _REQ
DBE_INSERT_GIANT_DELETE_UNIT_REQ
DBE_UPDATE_GIANT_DELETE_UNIT_NOT
EGS_BATTLE_FIELD_NPC_P2P_SYNC_COMPLETE_NOT
EGS_CLOSE_BANK_NOT
EGS_CREATE_PARTY_ACK / _REQ
EGS_GET_CREATE_UNIT_TODAY_COUNT_2ND_REQ
EGS_JOIN_PARTY_ACK / _REQ
EGS_JOIN_PARTY_INVITE_DENY_NOT / _INVITE_NOT / _INVITE_REPLY_NOT
EGS_MY_USER_UNIT_INFO_TO_SERVER_NOT
EGS_PARTY_CHANGE_NAME_REQ / _ACK / _NOT
EGS_PARTY_CHANGE_PUBLIC_REQ / _ACK / _NOT
EGS_PARTY_QUICK_JOIN_REQ / _ACK
EGS_PARTY_TO_FIELD_MAP_REQ / _ACK / _NOT
EGS_TCP_RELAY_TEST / _TEST2
EGS_USER_UNIT_RE_BIRTH_REQ / _ACK
EPM_CHECK_JOIN_PARTY_USER_REQ / _ACK
EPM_CREATE_PARTY_REQ / _ACK
EPM_CREATE_PARTY_FOR_JOIN_BATTLE_FIELD_REQ / _ACK
EPM_JOIN_PARTY_REQ / _ACK
EPM_JOIN_PARTY_INVITE_NOT / _INVITE_DENY_NOT / _INVITE_REPLY_NOT
EPM_PARTY_CHANGE_NAME_REQ / _ACK / _NOT
EPM_PARTY_CHANGE_PUBLIC_REQ / _ACK / _NOT
EPM_PARTY_GAME_REPLAY_START_NOT
EPM_PARTY_QUICK_JOIN_REQ / _ACK
EPM_PARTY_TO_FIELD_MAP_REQ / _ACK
ERM_BATTLE_FIELD_NPC_P2P_SYNC_COMPLETE_NOT
ERM_PARTY_GAME_REPLAY_START_REQ / _ACK / _NOT
ERM_UPDATE_UNIT_INFO_NOT
SOAP_REGIST_COUPON_ACK
```

**觀察**（輪次 40 實測）：61 個裡有 **43 個名稱含 `PARTY`**、**18 個不含**。
PARTY 那批是 2008–2010 年 party 系統改版時整批關掉留下的。
按前綴實測分佈：`EPM_*PARTY*` **22 個**、`EGS_PARTY_*` **11 個**、
`ERM_PARTY_*` **3 個**、其他含 PARTY 的（如 `EGS_JOIN_PARTY_*`、`EGS_CREATE_PARTY_*`）
**7 個** ⇒ 合計 **43** ✅（22 + 11 + 3 + 7 = 43）。

**18 個非 PARTY 的**（性質完全不同，要分開判斷）：

| 名稱 | 推測用途 |
|---|---|
| `DBE_GET_GIANT_DELETED_UNIT_LIST_REQ/_ACK`、`DBE_INSERT_GIANT_DELETE_UNIT_REQ`、`DBE_UPDATE_GIANT_DELETE_UNIT_NOT` | 中國巨人網路（`SERV_COUNTRY_CN`） |
| `DBE_CHANNEL_UNIT_AND_INVENTORY_INFO_LIST_REQ/_ACK` | 頻道層的角色/背包快照（大包，可能因效能關閉） |
| `EGS_/DBE_GET_CREATE_UNIT_TODAY_COUNT_2ND_REQ`、`DBE_…_2ND_DB_REQ` | 第二 DB 的每日建角計數 |
| `EGS_BATTLE_FIELD_NPC_P2P_SYNC_COMPLETE_NOT`、`ERM_…` | 戰場 NPC P2P 同步完成通知（成對） |
| `EGS_CLOSE_BANK_NOT` | 註解原文「필요 없는 기능이다」（不需要的功能） |
| `EGS_MY_USER_UNIT_INFO_TO_SERVER_NOT`、`ERM_UPDATE_UNIT_INFO_NOT` | 角色資訊回報 |
| `EGS_TCP_RELAY_TEST` / `_TEST2` | **測試用封包**，從來沒上線 |
| `EGS_USER_UNIT_RE_BIRTH_REQ/_ACK` | 角色重生（被別的機制取代） |
| `SOAP_REGIST_COUPON_ACK` | Nexon SOAP 優惠券 |

**新架構不需要重建這 61 個**，但**必須知道它們的槽位已經釋放**（不佔 ID）。
⚠️ 特別注意 `EGS_TCP_RELAY_TEST` / `_TEST2`：**測試封包留在正式 EventID 表裡**，
這是「歷史殘留」的典型例子。

> 🔧 **輪次 40 勘誤**：原表 164 對不上任何可重現的口徑（詳見 §8.3 開頭的三口徑表）。
>
> **交叉驗算**（`grep` + `expand_eventid.enum_body()`）：
>
> | 檢查 | 值 | 說明 |
> |---|---|---|
> | 槽位數 | `21 + 1304 + 2061` = **3,386** | 三個根檔的 `enum_body`（已 include 展開） ✅ |
> | 槽位數 | `21 + 1,304 + 2,061` = **3,386** | 三個根檔的 `enum_body`（已 include 展開） ✅ |
> | A：`//_ENUM` 的行數 | **172** | 含重複 |
> | B：A 的相異名 | **170** | 有 2 個名字被註解兩次 |
> | C：只出現在關閉狀態的相異名 | **61** | = 全部相異 3,447 − 活 3,386 |
>
> **A 與 C 差了 111**，因為大多數被 `//` 蓋住的 `_ENUM` 在檔案別處**還有一份活的**
> （同檔一活一死：`EventID_Client.h` 45 組、`EventID_Server.h` 1 組）。
> 例：`EGS_PARTY_LIST_REQ` 在行 119 是活的、在行 547 是 `//_ENUM`。
>
> ⚠️ **不能把四個檔的「原始 `_ENUM` 次數」直接相加**：
> `OnlyGlobal/` 兩個 Global 檔是被 `#include` 進 root 的，
> 它們的 `_ENUM` **已經算在** 1,304 / 2,061 裡面。
> 把 1,221 + 152 + 1,824 + 330 加起來會**重複計算 Global**。
>
> ✅ **唯一正確的關係式**：
> `enum_body(System) + enum_body(Client) + enum_body(Server) = 3,386`
> —— 這個數字**已經是「include 展開 + 剝註解 + `#ifdef` 求值」後的結果**，
> 所以 172 行 `//_ENUM` 的**本來就不在裡面**，不需要（也不能）再減一次。

⇒ **重寫時的做法**：
1. **不要**試圖「模擬旗標組合」——沒有意義，因為旗標不影響 ID
2. 直接把 3,383 個 ID 連同「來源檔:行號」dump 成 `eventid.ts`
3. 把 **172 行**被 `//` 註解掉的列為「保留未使用」，**不要重新啟用**
   （其中只有 **61 個**是「歷史上有、現在完全沒有」的相異訊息，見 §8.3.1）
4. 每次 upstream 同步時，diff「來源行號」而不是 diff「旗標」

### 8.3.1 `CASE(id)` 巨集讓「ID 對 ID」的驗證變容易，也變危險

```cpp
// Common/Event.h:140-159
#define _CASE( id, packet )                       \
case id:                                          \
{                                                 \
    KSerializer ks;                               \
    ks.BeginReading( &spEvent_->m_kbuff );        \
    packet kPacket;            /* = K##id */      \
    if( !ks.Get(kPacket) )                        \
    {                                             \
        START_LOG( cerr, L"deserialze failed."    \
                   L#id L" - " L#packet );        \
    }                                             \
    else                                          \
    {                                             \
        ON_##id( spEvent_->m_anTrace, kPacket);   \
        spEvent_->m_kbuff.Reset();                \
    }                                             \
}                                                 \
break
#define  CASE(id)   _CASE(id, K##id)
```

三個必須注意的點：

1. **`_CASE` 內是 `switch` 的 `case`**，所以 `CASE(id)` 只能出現在 `switch(eventID)` 裡。
   EventID 與 struct 名稱**靠 `##` 強制同構** ⇒ 任何 EventID 少了 `K` 同名 struct
   （= §8.1 那 245 個幽靈包）就**編不過**。
   ⇒ 這也是為什麼幽靈包一定要連 `CASE()` 一起被 `#ifdef` 掉 —— 二者必須同步。
2. **反序列化失敗只寫 log，不中斷連線**，而且 `m_kbuff` **不會 `Reset()`**
   （`Reset()` 只在成功分支）。⇒ 失敗後這個 `KEvent` 的 buffer 仍是滿的。
3. **`CASE_NOPARAM(id)`** 是不帶 payload 的版本，直接 `ON_##id( trace )`。
   用它的訊息 = **payload 被完全丟棄**（即使送來有內容也不解析）。

⇒ **重寫時 `CASE` 對應的是「registry lookup + schema bind」，不是 switch。**
但必須保留「失敗只記 log 不斷線」與「`CASE_NOPARAM` 丟棄 payload」兩個既有語意，
否則行為会漂移。

### 8.4 規模分母的三層核算（**這是 `03` 卷最重要的數字**）

前面三個小節各給了一個數字，很容易搞混。這裡一次講清楚「哪個數字回答哪個問題」：

| 問題 | 數字 | 來源 |
|---|---|---|
| 協定上有幾個訊息 ID？ | **3,383**（槽位 3,386） | §1.2.2（preprocessor 展開） |
| 有幾個**序列化 schema**？ | **1,947** | §8.1.5（1,688 + 259） |
| 有幾個**具名訊息型別**？ | **2,364**（相異名 **2,357**） | 1,947 + 417 個 `typedef` 宣告（相異名 410，§8.2） |
| 有幾份**序列化實作**要搬？ | **2,403** | `KncWX2Server/` 的 `SERIALIZE_DEFINE_PUT`（活） |
| 有幾種**不同佈局**？ | **≈ 2,139** | 1,947 + 192 種 `typedef` 目標（§8.1.5 修正） |

#### 8.4.1 `DECL_PACKET` 的展開只有「宣告」

```cpp
// KNCSDK/Include_2010/Serializer/SerializeMacro.h:11-15
#define DECL_DATA(name)  struct name;                                \
                         SERIALIZE_DEFINE_TAG(name, eTAG_USERCLASS);  \
                         SERIALIZE_DECLARE_PUTGET(name);              \
                         struct name
#define DECL_PACKET(id)  DECL_DATA( K##id )
```

`SERIALIZE_DECLARE_PUTGET` 只是宣告兩個自由函式（`SerDefs.h:74-79`）：

```cpp
namespace SerializeHelper {
    bool PutInto(KSerializer& ser, const typ& obj);   // 只有宣告
    bool GetFrom(KSerializer& ser, typ& obj);         // 只有宣告
}
```

**真正的欄位順序寫在 `.cpp` 的 `SERIALIZE_DEFINE_PUT`**，兩者必須成對，
否則連結期 undefined symbol。**這是「看標頭檔估工作量」會嚴重低估的原因。**

#### 8.4.2 實測落差

| 標頭 | `DECL_PACKET`+`DECL_DATA`（含註解行） | 對應 `.cpp` 的 `SERIALIZE_DEFINE_PUT` |
|---|---|---|
| `Common/ClientPacket.h` | 786 | `Common/ClientPacket.cpp` 785 |
| `Common/CommonPacket.h` | 320 | `Common/CommonPacket.cpp` 320 |
| `Common/ServerPacket.h` | 920 | `Common/ServerPacket.cpp` 919 |

> ⚠️ **輪次 34 釐清：上表的兩欄是不同的東西，不是「宣告數 vs 漏掉一個」。**
> 左欄是 `DECL_PACKET`/`DECL_DATA` **宣告行數**，右欄是 `SERIALIZE_DEFINE_PUT`
> **序列化實作支數**。三者（785 + 320 + 919 = **2,024**）才是 `10` 卷速查表
> 那三個數字的正確來源。
>
> | 檔案 | `SERIALIZE_DEFINE_PUT` 支數（實測） |
> |---|---|
> | `KncWX2Server/Common/ClientPacket.cpp` | **785** |
> | `KncWX2Server/Common/CommonPacket.cpp` | **320** |
> | `KncWX2Server/Common/ServerPacket.cpp` | **919** |
> | **合計** | **2,024** |
>
> 全 repo 另有 `X2Lib/X2UDPPacket.cpp`（23）、`X2Lib/CollectPacket.cpp`（5）、
> `KncWX2Server/GameServer/CSPacket.cpp`（1）等零星支數，總計 2,422 行
> —— 與 §8.1.5 的「2,403」差 19，差異來自註解掉的 `SERIALIZE_DEFINE_PUT`。

| `OnlyGlobal/Packet/ClientPacket_Global.h` | 130 | 127 |
| `OnlyGlobal/Packet/CommonPacket_Global.h` | 35 | 34 |
| `OnlyGlobal/Packet/ServerPacket_Global.h` | 279 | 280 |

表面上「−3 / −1 / +1」對不上，原因是**註解行與 `//#ifdef`**。

#### 8.4.3 全 repo 交叉比對結果

把「全 repo 所有 `.h` 的 `DECL_PACKET`/`DECL_DATA`/`typedef`」與
「全 repo 所有 `.cpp` 的**未註解** `SERIALIZE_DEFINE_PUT`」對撞：

| 結果 | 數量 | 說明 |
|---|---|---|
| 活的 `SERIALIZE_DEFINE_PUT` | **2,403** | ← 序列化實作的真實支數（§8.1.5 修正） |
| 宣告名稱（去重） | **2,819** | |
| **有 `PutInto` 但全 repo 找不到宣告** | **2** | `KEGS_PVP_PARTY_SELECT_MY_MAP_REQ`、`KEGS_PVP_PARTY_SELECT_MODE_REQ` —— 兩者的 `SERIALIZE_DEFINE_PUT` 在 `ClientPacket.cpp:10769/10782` **也被 `//` 註解掉了**，是真的死碼 |
| **有宣告但沒有 `PutInto`** | **437** | 其中 **404 是 `typedef`**（別名到別的型別，本來就不需要自己的實作 —— 正常）、**28 是 `DECL_PACKET`**、**5 是 `DECL_DATA`** |

⇒ **那 28 個「有 `DECL_PACKET` 但沒有自己的 `PutInto`」是關鍵**：
它們全都是「`typedef` 到某個 `DECL_PACKET` 名稱」的別名關係（例如
`KEGS_REGISTRATION_GUILD_FIND_AD_REQ` 被 `typedef` 成 `KEGS_MODIFY_REG_GUILD_FIND_AD_REQ`，
兩者共用同一份 `PutInto`）。

#### 8.4.4 重複宣告

| 情況 | 數量（輪次 38 實測） | 舊值 |
|---|---|---|
| 同名 `DECL_PACKET`/`DECL_DATA` 出現在**不同**標頭檔 | **3** | ~~6~~ |
| 同名在**同一**檔案重複（`#ifdef` / `#else` 兩份） | **15**（排除 `/* */`）／19（含塊註解） | ~~17~~ |

🔴 **這兩個數字都錯了**，逐項說明：

**跨檔同名是 3 個，不是 6 個**（`audit_packet_shadow.py`，全 repo `.h`）：

| 名稱 | 檔案 | 狀態 |
|---|---|---|
| `EGS_GET_ITEM_FROM_LETTER_ACK` | `ClientPacket.h` + `CommonPacket.h` | **一活一死**（`ClientPacket.h` 8 欄位活） |
| `EVENT_DATA` | `CommonPacket.h` + `CommonPacket_Global.h` | 兩份 guard **互斥**，任何國別都不撞 |
| `KRewardData` | `CommonPacket.h` + `CommonPacket_Global.h` | 同上 |

**同檔重複是 15 組（不是 17）**，詳見 §8.1.8 的三口徑對照表。
差的 4 組是 `EGS_GET_SKILL_REQ/ACK` 與 `DBE_RESET_SKILL_REQ/ACK` ——
它們被整段 `/* */` 包住當舊版參考，**不是活的程式碼**。

**15 組「同檔兩份」才是 §8.1 講的佈局分歧。** 這 15 組是 schema 產生器
**必須人工標註**的地方，不能自動挑一份就結束。

> ⚠️ 但更危險的是那個**跨檔**的：單檔掃描永遠看不到它。
> 產生器若只按檔案逐一處理，會把 `CommonPacket.h` 那份（死）當成權威，
> 產生出 10 欄位的 schema，而實際在跑的是 `ClientPacket.h` 的 8 欄位版。

#### 8.4.5 結論

> **正確的工作量分母是 1,947 個 schema（其中 15 組同檔 + 1 組跨檔要檢查 `#ifdef` 分歧），
> 對應 2,403 支 `PutInto`/`GetFrom` 實作（約 4,806 個函式，**全 repo 口徑**；
> 若只算 3 個主封包 `.cpp` 是 2,024）。**
>
> **但 migration 必須保留 3,386 個 EventID 槽位，並對 245 個幽靈包留下「已知空槽」標記。**

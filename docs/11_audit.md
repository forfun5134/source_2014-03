# 11 — 稽核記錄：哪些數字被驗證過、哪些沒有

> **這份文件存在的唯一目的**：讓後續接手的人知道**每個數字可以信任到什麼程度**。
> 前面的 11 卷是「規格」，本卷是「規格的證據等級」。
>
> 最後更新：輪次 51。

---

## 0. 三種證據等級（本卷使用）

| 等級 | 定義 | 可否作為重寫依據 |
|---|---|---|
| **A 可重跑** | 有 `tools/` 腳本，任何人都能在 repo 內重跑並得到同一答案 | ✅ 可直接依賴 |
| **B 已抽樣** | 人工抽驗過樣本，未做全量自動化 | ⚠️ 可用，但抽樣外可能有例外 |
| **C 不可驗證** | 資料不在本 repo（外部 repo／執行中的系統／光碟） | ❌ 必須先取得資料才能當依據 |
| **D 已推翻** | 先前寫過，經稽核證明錯誤，已在新版修正 | ❌ 只有歷史價值 |

**核心事實（A 級）**：本 repo `forfun5134/source_2014-03` 是**純原始碼**。
`find -iname "*.kom"` = **0**；無 `.ogg` / `.avi` / `.tga` / `.ttf`。
最大的檔案是 `X2Tool/X2Tool.pdb`（100 MB）、`X2Patcher/directx-apr2007_redist.exe`（51 MB）。
⇒ **所有「資產數量／總量」都是 C 級。**

---

## 1. 可重跑的工具（A 級證據的來源）

| 工具 | 產出 | 對應章節 |
|---|---|---|
| `tools/expand_eventid.py` | **3,386** 個 EventID 的實際數值（含 include 插入位置與別名）。⚠️ 輪次 40 修過 regex bug，舊值 3,384 少 2 | `03` §1.2.2 |
| `tools/count_packets.py` | `DECL_PACKET`/`DECL_DATA` 的活/死分佈 | `03` §8.1.5 |
| `tools/audit_event_coverage.py` | EventID × struct × handler × `_CASE` 改綁的四向對照 | `03` §8.1.5 |
| `tools/audit_message_paths.py` | **4 條路徑**的聯集分類（含客戶端 `Handler_`），判別真死訊息 | `03` §8.1.6 |
| `tools/extract_sp_contracts.py` | 483 支活 SP 的呼叫合約（參數數／順序／輸出欄位） | `08` §3.10 |
| `tools/audit_sp_contracts.py` | 482 支活 SP 的呼叫合約（另一口徑，邊界處理不同） | `08` §3.9.1 口徑表 |
| `tools/audit_sp_callers.py` | SP 呼叫的**未過濾基線**（2,007 點 / 1,194 名 / 31 檔）與三套口徑對照 | `08` §3.9.1（輪次 27 新增） |
| `tools/audit_sp_exec_profile.py` | 口徑 A 的 TWHK `#ifdef` 過濾重跑（705/485，`P_` 346 吻合）+ `load_profile()` 的權威實作 | `08` §3.9.1、`00` §3（輪次 28 新增） |
| `tools/audit_serv_flags.py` | `SERV_*` 巨集的九種計數口徑（證明 742 無口徑支撐） | `00` §3（輪次 26 新增） |
| `tools/audit_event_scale.py` | EventID 槽 vs `DECL_PACKET` 封包實作兩個集合 | `00` §8（輪次 26 新增） |
| `tools/audit_asset_counts.py` | `.lua` / `.kom` 計數與互斥分割斷言 | `04` §7（輪次 25 新增） |
| `tools/_repo_walk.py` | 共用走訪器，統一排除 `.git/.svn/__pycache__/.vs` 等 | §1.1（輪次 29 新增） |
| `tools/audit_excel_dims.py` | `05` §10.1 全部 Excel sheet 維度（**92 項全數相符**） | `05` §10（輪次 30 新增） |
| `tools/audit_vba_unicodeflag.py` | VBA `BeginFile` 的 `UnicodeFlag`（解 `vbaProject.bin`；21 個 0 / 1 個 −1） | `05` §1.1(c)（輪次 30 新增） |
| `tools/expand_performer_id.py` | `ePerformerID` 全部 84+1 個 `PI_*` 的實際值與 `SC_`/`PC_`/`ST_` 拆解 | `07` §5.3 |
| `tools/audit_server_routing.py` | **4 種出口 × 5 種分派函式 × 5 種巨集語法 × include 展開**的完整路由表 | `07` §5A |
| `tools/audit_server_routing.py --mentions` | 「無路徑訊息」在 EventID 之外是否還有殘留程式碼（**約 4.5 分鐘**） | `03` §8.1.6 |
| `tools/audit_gsuser_subsystems.py` | `KGSUser` 的分派量按 22 個子系統拆分，並求值 TWHK 條件編譯 | `07` §5A.4.2 |
| `tools/audit_render_assertions.py` | 載入路徑、technique 落差、`.fx` 清單、render state 陣列 | `09` §3.1.2 |
| `tools/audit_ifdef_shutdowns.py` | 無路徑訊息按 guard 巨集聚合；`--undef` 印出 37 條關閉清單；`--detail` 列事件明細 | `03` §8.1.7 |
| `tools/expand_gsuser_workorders.py` | 把 `KGSUser` 的 7 個優先序組展開成完整 EventID 清單（`--count` 摘要、`--group Pn` 單組） | `07` §5A.4.3 |
| `tools/audit_case_rebinding.py` | `_CASE` 第二引數的型別改綁：逐站點列出，並按 struct／純量／STL 分類（`--kind`、`--check`） | `03` §8.1.5.2 |
| `tools/audit_sp_contracts.py` | 無定義檔 SP 的呼叫契約反推（arity、呼叫點、`--detail`、`--conflict`） | `08` §3.10.8 |
| `tools/audit_simlayer_ticks.py` | `KGSSimLayer::Tick()` 每個呼叫點的 TWHK 編譯判定（`--md` 輸出表格） | `07` §1.2 |
| `tools/audit_damage_enums.py` | `HIT_TYPE`/`REACT_TYPE`/`EXTRA_DAMAGE_TYPE` 的宣告值數 vs TWHK 生效值數 | `06` §3.2 |
| `tools/audit_client_scale.py` | **`06` 全卷 64 項**規模數字的稽核（`06` 的 §0/§1.1/§2.2/§3.2/§3.3/§3.8.4/§7/§8）。含「剝／不剝註解」「區分／不區分大小寫」「遞迴／不遞迴」三軸口徑對照 | `06` 全卷（輪次 32 新增） |
| `tools/audit_dup_decl.py` | 同檔重複 `DECL_PACKET`/`DECL_DATA`，兩種口徑（排除／含 `/* */`）+ guard 互斥性 + **TWHK 真衝突判定** | `03` §8.1.8（輪次 36 新增） |
| `tools/audit_packet_shadow.py` | **跨檔遮蔽／互補宣告**：帶 preprocessor 求值的全量掃描，找出「一活一死分散在不同檔案」的地雷 | `03` §8.1.8（輪次 36 新增） |
| `tools/audit_net_errors.py` | `NetError` 16 檔條數（含哨兵口徑）、**兩套副本比對**、在地化字串對齊 | `03` §5.2（輪次 36 新增） |
| `tools/audit_typedefs.py` | 6 個封包標頭的 `typedef` 別名全量稽核：**全部 / 訊息別名 / 基礎設施 / TWHK 活** 四種口徑；`--live` 只列「同一 profile 下真的有兩份」 | `03` §8.2（輪次 39 新增） |
| `tools/audit_struct_layout.py` | **逐欄位比對文件表格 vs 原始碼 struct**（集合／順序／型別三軸，帶 profile 求值）；`--traps` 列出「先 define 後 undef」的 38 個陷阱巨集 | `03` §3 全節（輪次 37 新增） |

**重跑方式**（在 repo 根目錄）：

```bash
python3 tools/expand_eventid.py
python3 tools/count_packets.py
python3 tools/audit_event_coverage.py      # 約 20 秒
python3 tools/extract_sp_contracts.py
python3 tools/audit_message_paths.py      # 約 17 秒
python3 tools/expand_performer_id.py       # 約 15 秒
python3 tools/audit_server_routing.py      # 約 13 秒
python3 tools/audit_server_routing.py --mentions   # 約 4.5 分鐘（需先跑 audit_message_paths）
python3 tools/audit_gsuser_subsystems.py          # 約 15 秒
python3 tools/audit_render_assertions.py          # 約 5 秒
python3 tools/audit_ifdef_shutdowns.py            # 約 4 秒（--undef / --detail 另有輸出）
python3 tools/expand_gsuser_workorders.py         # 約 1 秒（--count / --group P1）
python3 tools/audit_case_rebinding.py             # 約 3 秒（--kind STL / --check）
python3 tools/audit_sp_contracts.py               # 約 10 秒（--detail P_ / --conflict）
python3 tools/audit_simlayer_ticks.py             # <1 秒（--md）
python3 tools/audit_damage_enums.py               # <1 秒
python3 tools/audit_client_scale.py               # 約 5 秒（--strip / --ci / -v）
python3 tools/audit_dup_decl.py                   # <1 秒（--detail / --profile）
python3 tools/audit_packet_shadow.py              # <1 秒（--detail）
python3 tools/audit_net_errors.py                 # <1 秒（--dir Common）
```

⚠️ 這些工具都**寫死了 TWHK profile**
（`ServerDefine.h` + `ServerDefine_Global.h` + `ServerDefine_TWHK.h`）。
換國別要改工具內的 `files` 清單。

### 1.1 ⚠️ repo 內有 1,780 個版本控制中繼檔（輪次 29 實測）

repo 含 **687 個 `.svn/` 目錄、1,780 個中繼檔**（全部被 git 追蹤）：

| 檔名 | 數量 |
|---|---|
| `entries` | 687 |
| `all-wcprops` | 687 |
| `dir-prop-base` | 406 |
| **合計** | **1,780** |

**目前未污染任何已發表的數字**（已逐一驗證）：

| 檢查 | 結果 |
|---|---|
| `.svn/` 內是否有 `.cpp` / `.h` | **0 個** |
| `.svn/` 內是否有 `.lua` | **0 個** |
| `entries` 內的 `SERV_*` `#define` | **0 筆**（對 `audit_serv_flags.py` 無影響） |
| 排除前後 `.lua` 計數 | 719 = 719（不變） |

**但 `entries` 是舊檔名清單**，其中 177 個檔提到 `.cpp`。任何「掃描所有檔案」的工具
（不按副檔名過濾）都可能誤收，這是**尚未爆的雷**。

⇒ 對策：新增 `tools/_repo_walk.py`，統一排除
`.git / .svn / __pycache__ / .vs / .mypy_cache / .pytest_cache`。
實測 `walk_files()` 與
`find . -type f -not -path './.git/*' -not -path '*/.svn/*'` 完全一致（**12,855**）。
新工具一律用此模組走訪。

另有兩件相關事實：
- 全 repo 檔案數（實測，逐層排除）：

  | 口徑 | 檔案數 |
  |---|---|
  | 含 `.git` 以外全部（含 `.svn`、含 `__pycache__`） | 14,637 |
  | 排除 `.svn/` | 12,857 |
  | 再排除 `__pycache__/`（`_repo_walk.py` 的口徑） | **12,855** |

  **沒有任何章節以檔案總數為分母**，所以這個數字從未進入任何推論。
  （輪次 26 曾寫「14,631」，是未排除 `__pycache__` 前的舊值，已更正。）
- `expand_eventid.pyc` 曾被誤追蹤（已於輪次 28 清出），`.gitignore` 已補
  `__pycache__/` 與 `*.pyc`。

---

## 2. 輪次 15 推翻並修正的斷言（D 級 → 已更新）

| # | 先前寫的 | 實測 | 影響 |
|---|---|---|---|
| 1 | `DECL_PACKET` 共 **2,102** 次 | **2,090**（6 個封包標頭，剝註解） | 低 |
| 2 | 幽靈包 **246** | **245**（59 個 guard 巨集） | 低 |
| 3 | 「真實封包 struct = **1,856**」 | **1,688 個活 `DECL_PACKET`** + 259 個活 `DECL_DATA` = **1,947** | **高：分母錯，工作量估錯** |
| 4 | 「EventID ↔ struct 是 1:1」 | **`_CASE` 427 站點中有 410 站點改綁到非同名型別**（327 個事件） | **高：schema 對照表不能靠命名推** |
| 5 | 未提「宣告了但沒接線」 | **554 個 struct 沒有任何 handler** | **高：可優先跳過，但不可刪 ID** |
| 6 | EventID 槽位 **3,381** / `_ENUM` **3,383** | **槽位 3,386、真實訊息 ID 3,383**（+2 別名不佔槽；輪次 40 修工具 bug 後） | 中：兩者被混用 |
| 7 | `.dsn` 含明文 PWD **518 / 519** | **519 / 519（全部）**，`NXWeb.dsn` 也有 | 中：安全性論述 |
| 8 | 資料庫 **21** 個 | `DATABASE=` 字面值 **22** 種；`ES_BILLING`/`ES_Billing` 同庫 ⇒ 相異 **21** | 低 |
| 9 | `SERIALIZE_DEFINE_PUT` **2,385** | **2,403**（活，`KncWX2Server/`）／2,503（全 repo .cpp 的型別數） | 中：定義不一致 |
| 10 | 資產 **173 個 `.kom` / 3.01 GB**（未標來源） | 本 repo **0 個** | **高：必須標為外部 repo** |

---

## 2.5 輪次 16 修正：把「554 個沒 handler」重新分類

| # | 先前寫的 | 實測 | 影響 |
|---|---|---|---|
| 11 | 「554 個 struct 有宣告但無 handler，可跳過」 | 那只涵蓋**一條**路徑。實際有 **4 條路徑**（伺服器 handler／伺服器發送端／客戶端 `Handler_`／客戶端註冊） | **高：誤判 2,651 個活訊息為可跳過** |
| 12 | 未提客戶端路徑 | `X2Lib/` 有 **1,179 個 `Handler_*`** + **496 個 `AddServerPacket`**，且**前綴會剝除**（`EGS_` → `Handler_XXX`） | **高：整條路徑先前不存在於分析中** |

**修正後的真實工作量**：

| 分類 | 數量 |
|---|---|
| 有活路徑、必須實作 | **2,652**（以「分派點是否存在」為準，`2,872 − 220`） |
| 完全無路徑（保留空槽即可） | **220**（輪次 16 的「729」是含死分支的口徑，見下） |
| ↳ 其中「有現成程式碼被 `#ifdef` 關掉」 | **614 ← 工作量紅利** |
| ↳ 其中「連 struct 都沒有」 | **115** |

> ⚠️ **兩個「無路徑」數字的差別**（都對，但分母不同）：
> **729** = 「四條路徑都沒有」的**全部**事件（含 **512 個整個分支都在死 `#ifdef` 內**的）；
> **220** = 只算**活分支**、且「分派點／送出端／客戶端 handler／客戶端註冊」全都沒有。
> `2,872`（活事件）= `3,384 − 512`（死分支）。

---

## 2.6 輪次 17 修正：輪次 16 自己犯了同一類錯誤

輪次 16 的教訓是「**沒有 handler ≠ 死訊息**」。輪次 17 發現：輪次 16 用來判定
「**有** handler」的方法，同樣只掃了一條路徑。

| # | 輪次 16 寫的 | 實測 | 影響 |
|---|---|---|---|
| 13 | 「637 個無路徑訊息有現成程式碼」 | **無法重現**。該數字由未進版控的臨時腳本產生，且只掃 `KncWX2Server/` 2,122 檔。用 `tools/audit_server_routing.py --mentions`（掃 8,438 檔、限副檔名、排除 `EventID_*.h`）得 **614 / 115** | **中：數字錯了 23 個，且不可稽核** |
| 14 | 「2,651 = 756 + 1,451 + 444」 | 算術漏加「僅客戶端註冊」的 **4**；且 `sh` 路徑本身有 **3 個假活路徑**（`_IMPL_ON_FUNC` 有、`_CASE` 被註解掉） | **低：量級正確，定義不佳** |
| 15 | 分派只看 `ProcessEvent` + `CASE()` | 實際有 **5 種**分派函式（漏 `ProcessNativeEvent` 等）與 **5 種**巨集語法（漏 `EVENT_HANDLER` 系）。`KGSUser` 的 **1,250 條**分派完全沒被計入 | **高：`KGSUser` 是最大單體，先前等於隱形** |
| 16 | 「分派邏輯在 `KNetLayer::Dispatch`」（`07` §5.2 舊文） | **原始碼中不存在該函式**。真實入口是 `KncSend()`（`Common/KncSend.cpp:37`） | **高：重寫時找不到對應的設計起點** |

**⇒ 三個新的「只看 grep 就會錯」陷阱，已寫入 `07_server.md` §5A.3**：

1. `KGSUser` 的分派不是 `CASE()`，是 `EVENT_HANDLER()`（`GSUserFunction.cpp:15240` 在
   `switch` 內重新 `#define`，`GSUser.h:1931` 又 `#undef` 改回宣告）。
2. `switch` body 由 `#include "GSUserXxx.h"` 注入，**不展開 include 就統計不到**。
3. 展開 include 時**去重只能做在當前 include 鏈上**——用全域集合去重會讓
   `GSUser*.h` 在檔案頂端先被吃掉，`KGSUser` 從 1,250 條掉到 27 條。

**⇒ 方法論結論**：任何「某個 EventID 有沒有實作」的判定，都必須**同時**檢查
① 4 種送包出口、② 5 種分派函式、③ 5 種巨集語法、④ include 注入的 body。
只做其中一項的統計，數字一定偏低。

---

## 3. 逐項證據等級

### 3.1 協定與封包（`02` / `03`）

| 斷言 | 值 | 等級 | 備註 |
|---|---|---|---|
| EventID 槽位數 | 3,386 | **A** | `tools/expand_eventid.py`（輪次 40 修 regex 後） |
| 真實訊息 ID | 3,383 | **A** | 同上（扣 3 哨兵） |
| EventID 抽驗值 | `E_HEART_BEAT`=0、`E_SYSTEM_EVENT_ID_END`=20、`EGS_GOOD_JOB_1_REQ`=21、`EGS_CLIENT_EVENT_ID_END`=1,322、`DBE_SERVER_ON_REQ`=1,323、`EVENT_EVENTID_SENTINEL`=3,383 | **A** | 13 個抽驗值全部重現 |
| `DECL_PACKET` 活/死 | 1,688 / 402 | **A** | `tools/count_packets.py` |
| `DECL_DATA` 活/死 | 259 / 54 | **A** | 同上 |
| 幽靈 guard 巨集 | 245（59 個） | **A** | 同上 |
| `_CASE` 型別改綁 | 410 / 427 站點（327 事件） | **A** | `tools/audit_case_rebinding.py` |
| struct + handler 都有 | 1,467 | **A** | 同上 |
| 有 struct 無 handler（**僅 handler 路徑**） | 554 | **A** | 同上｜⚠️ 不等於「死訊息」，見 §2.5 |
| 有活路徑的訊息（4 條路徑聯集） | **2,651** | **A** | `tools/audit_message_paths.py` |
| 完全無路徑的訊息 | **729**（637 有現成碼 / 92 無 struct） | **A** | 同上 |
| `typedef` 別名訊息數 | **417 宣告 / 410 相異名 / 192 種型別** | **A ↑**（輪次 24 全量重跑；原 415/191） |
| 同檔兩份 `DECL_PACKET` | 17 組 | **C** | 只有抽驗 `EGS_SELECT_UNIT_ACK` |
| `MAX_PACKET_SIZE` | 32,768 | **A** | 原始碼常數 |
| DES/AES 金鑰、SPI 佈局 | 見 `02` §3 | **A** | 原始碼常數 |

### 3.1b 協定與封包的輪次 36 全量覆核（`03`）

| 斷言 | 舊值 | **實測** | 等級 | 判定 |
|---|---|---|---|---|
| 同檔重複 `DECL_PACKET` | **17 組**（C） | **15 組**（活，排除 `/* */`）／19 組（含塊註解） | **A ↑** | ❌ 17 對不上任一口徑，已改 15 |
| 15 組中 guard 文字不互斥 | 「都是 `#ifdef` 二選一」 | **1 組**：`DBE_UDP_CHECK_KICK_USER_NOT`（`UDP_CAN_NOT_SEND_USER_KICK_LOG` vs `SERV_FIX_SYNC_PACKET_USING_RELAY`） | **A ↑** | ⚠️ TWHK 下恰好一活一死，但**打開前者就會重複定義** |
| **跨檔互補宣告** | 未提及 | **1 個**：`EGS_GET_ITEM_FROM_LETTER_ACK`（`ClientPacket.h:4595` 活 8 欄位 vs `CommonPacket.h:9158` 死 10 欄位） | **A（新）** | 🔴 單檔掃描完全看不到 |
| 跨檔同名（同 TU） | 未提及 | **2 組**：`EVENT_DATA`、`KRewardData` | **A（新）** | ✅ 兩份 guard **確實互斥**（`SERV_CHANGE_EVENT_INFO_SCRIPT_TO_DB` vs `SERV_EVENT_DB_CONTROL_SYSTEM`），任何國別都不撞；作者有留註解說明 |
| include 展開後的同一 TU | 未提及 | `ClientPacket.h` → `CommonPacket.h` → `CommonPacket_Global.h` | **A（新）** | 三者同 TU ⇒ 跨檔同名就是潛在 ODR |
| `NetError` 16 檔條數 | 1406/1406/1407/1423/1407/1402/1411/1407/1407/1426 + 6 個 0 | **16/16 全符** | **A ↑**（原未列級） | ✅ 文件值是「全部條目 − 哨兵 `ERR_SENTINEL`」，口徑已補 |
| 在地化 6 檔字串對齊 | 「各提供 1407 條字串」 | **1,406 條**（= 主檔扣哨兵） | **A ↑** | ✅ 哨兵不對應字串，合理 |
| `ERR_ACCOUNT_BLOCK` 順序陷阱 | 「排列為 03,02,04,01」 | **`00,03,02,04,01`**（9 個國別一致） | **A ↑** | ✅ 陷阱成立，但文件漏了 `BLOCK_00` |
| `PC_*` 常數數 | **37**（`07` §5.1.1） | **38** | **A ↑** | ❌ 少 1；且 10 個常數名用通配字串代替，無法搜尋 |
| `SC_*` / `ST_*` 完整表 | §2.3 標「完整」但只列 `SC_*` | 少了 **`ST_*` 整層**（`ST_SAME_SERV_GROUP` / `ST_MASK_BIT`） | **A ↑** | ❌ 已補；`SC_MASK_BIT` 寫法改 `0x0F00` |
| `NetError_def*.h` 有兩套副本 | 未提及 | `Common/`（1,367 條）與 `Common/Neterror/`（1,407 條），md5 不同 | **A（新）** | 🔴 只引用一套會對不上 |

### 3.1c 結構佈局的輪次 37 全量覆核（`03` §3）

用 `tools/audit_struct_layout.py` 把 `03` §3 列出的 **17 個 `DECL_DATA`** 逐一比對
（集合／順序／型別；求值對象 = TWHK profile，737 個生效巨集）：

| struct | 原始碼成員 | 文件欄位 | 共同欄位順序 | 判定 |
|---|---|---|---|---|
| `KUnitInfo` | **57** | 54（含 7 個 `#else`） | 47 ✅ | ❌ **文件漏 10 個活欄位** |
| `KUnitSkillData` | **9** | 8 → **已補** | 9 ✅ | ❌ 漏 `m_nTheNumberOfSkillPagesAvailable` |
| `KServerInfo` | 11 | 11（`m_wstrIP` 誤標） | 11 ✅ | ❌ `SERV_PRIVATE_IP_SERVER_NETWORKING` 標成「開」，實為「關」 |
| `KChannelInfo` | 11 | 11 | 11 ✅ | ✅ |
| `KRoomInfo` | 29 | 29 | 29 ✅ | ✅ |
| `KStat` | 5 | 5 | 5 ✅ | ✅ |
| `KBuffFactor` | 8 | 8 | 8 ✅ | ✅ |
| `KBuffInfo` | 3 | 3 | 3 ✅ | ✅ |
| `KUnitBuffInfo` | 2 | 2 | 2 ✅ | ✅ |
| `KDungeonClearInfo` | 5 | 5 | 5 ✅ | ✅ |
| `KDungeonPlayInfo` | 4 | 4 | 4 ✅ | ✅ |
| `KTCClearInfo` | 3 | 3 | 3 ✅ | ✅ |
| `KLastPositionInfo` | 4 | 4 | 4 ✅ | ✅ |
| `KUserGuildInfo` | 4 | 4 | 4 ✅ | ✅ |
| `KItemAttributeEnchantInfo` | 3 | 3 | 3 ✅ | ✅ |
| `KInventoryItemInfo` | 4 | 4 | 3 ✅ | ⚠️ `m_kItemInfo` 巢狀未展開（合理） |
| `KSkillData` | 2 | 2 | 2 ✅ | ✅ |

**14/17 完全吻合。18 個共同欄位的「順序」全部正確**（唯一 0 的是 `KSkillData`
被文件寫成一行 `short m_iSkillID; UCHAR m_cSkillLevel;`，工具抓不到 —— 人工確認正確）。

#### 🔴 最重要的發現：`ServerDefine.h` 有 38 個「先 `#define` 後 `#undef`」

| | |
|---|---|
| 曾被 `#define` 過的巨集 | **778** |
| TWHK 最終仍生效 | **737** |
| **陷阱（被 define 過但最終關閉）** | **38** |

即「`ServerDefine.h` 裡出現 `#define X`」**不等於 X 生效**。
`SERV_PRIVATE_IP_SERVER_NETWORKING` 就是這樣被誤判成「開」的
（`ServerDefine.h:2504` define、`4592` undef、`ServerDefine_TWHK.h` 完全不提）。

好消息：拿 38 個去掃全 12 卷，**只有 `03` §3.11 一處**被寫成「開」。

### 3.1d 路由與 ID 空間的輪次 38 覆核（`03` §1.3 / §2.4 / §2.5）

| 斷言 | 舊值 | **實測** | 等級 | 判定 |
|---|---|---|---|---|
| `03` §2.4 `iEval < 0`（下行）處理 | 「交給 `KActorManager` 佇列，下一 tick」 | **沿 `GetLastSenderUID()` 回退上一跳**；`PC_USER` 發起直接拒絕；無 trace 直接丟棄 | **A ↑** | ❌ 原文語意完全錯，漏掉迴圈防護 |
| `03` §2.4 同層 DB 分支數 | 「13 個」 | **15 個 `case`** | **A ↑** | ❌ 少算 2（`PC_PUBLISHER_AUTH_DB`、`PC_SCRIPT_DB`） |
| `03` §2.5 具名 `PI_*` 值 | 11 個值 | **11/11 全對** | — | ✅ |
| `03` §1.3 客戶端 `EGS_` | 1276 | **1276**（含 `EGS_CLIENT_EVENT_ID_END` 哨兵） | — | ✅ 文件對，是我第一次口徑錯 |
| `03` §1.3 客戶端合計 | 1302 | **1302 條目 / 1301 訊息** | **B** | ⚠️ 數字對但沒說含哨兵，已補口徑 |
| `03` §1.3 伺服器合計 | 2061 | **2061 條目 / 2060 訊息** | **B** | ⚠️ 同上；另 `EVENT_` 用合併格寫，易少算 1 |
| `03` §2.4 `PC_ROOM` 分支 | 「房間」 | **僅 `SC_GAME` 才轉交**，否則靜默丟棄 | **A（新）** | 原文未提這個條件 |
| `PC_JP_RELAY_DB` 的 `#ifdef` | 未提 | `//#ifdef SERV_RELAY_DB_CONNECTION` — **被註解掉，case 無條件編譯** | **A（新）** | TWHK 沒有日本中繼 DB 但 case 仍在 |

### 3.1e 規模數字的輪次 38（第二波）覆核（`03` §5.2 / §8.4）

| 斷言 | 舊值 | **實測** | 等級 | 判定 |
|---|---|---|---|---|
| `03` §5.2 在地化字串數 | 「各 **1407** 條」 | **1,406** | **A ↑** | ❌ 哨兵無字串 ⇒ 應為 `1,407−1` |
| `03` §5.2 條目表口徑 | 未標 | 表 = **扣哨兵**；工具輸出 = **含哨兵** | **B** | ⚠️ 兩表並存但沒標口徑，易讀成矛盾 |
| `03` §5.3 `ERR_ACCOUNT_BLOCK` | 「`03,02,04,01`」 | **`00,03,02,04,01`**；`_IN`/`_JP` 僅 `00` | **A ↑** | ❌ 漏 `00`，且未區分國別 |
| `03` §8.4.4 跨檔同名 | **6** | **3** | **A ↑** | ❌ 差 3；且 6 裡沒有任何口徑能重現 |
| `03` §8.4.4 同檔重複 | **17** | **15**／19 | **A ↑** | ❌ 已在 §8.1.8 詳細說明 |
| `03` §6 `SERIALIZE_DEFINE_PUT` | 2,403 | **2,403**（全 repo） | — | ✅ 正確；但旁邊的「17 組」已改 15 |
| `03` §6 幽靈包 245 | 245 | 見 §8.1.5（已覆核） | — | ✅ |

#### 一個值得單獨講的口徑教訓：「2,403 vs 2,024」

| 口徑 | 數字 |
|---|---|
| **6 個封包 `.cpp`** | **2,400**（依序 906 / 748 / 309 / 276 / 127 / 34） |
| **`03` §8.4.2 的「2,024」** | 785 + 320 + 919 = `ClientPacket.cpp` + `CommonPacket.cpp` + `ServerPacket.cpp` |
| **全 repo `.cpp`** | **2,403** |

三個都「正確」，但只有 2,403 是**全 repo 的活支數**。
2,024 漏了三個 `*_Global.cpp`（276 + 127 + 34 = 437）。
437 + 2,024 = 2,461 ≠ 2,400 —— 因為 `*_Global.cpp` 的 437 支裡有些是
`ClientPacket.cpp` **已 include** 進來重複計算的。詳見 §8.4.2 的表格。
⇒ **引用時必須寫明範圍**（「全 repo」／「6 個封包 cpp」／「3 個主 cpp」）。

### 3.1f `typedef` 別名的輪次 39 覆核（`03` §8.2）

| 斷言 | 舊值 | **實測** | 等級 | 判定 |
|---|---|---|---|---|
| `03` §8.2 typedef 宣告數 | **417** | **427**（全部）／**325**（TWHK 活） | **A ↑** | ❌ 417 是「全部 419 訊息別名 − 泰國專屬 2 個」的混合口徑，文件從未說明 |
| `03` §8.2 相異名稱 | **410** | **422**（全部）／**322**（活） | **A ↑** | ❌ 410 重現不出來 |
| `03` §8.2 指向型別 | **192** | **206**（全部）／**137**（活） | **A ↑** | ❌ |
| `03` §8.2「要搬的是 417」 | 417 | **323**（TWHK 活的訊息別名） | **A ↑** | 🔴 **會多搬 94 個** |
| `03` §8.2.1 同名重複 | **7 組** | 文中提到 7 組｜兩份都活 **4 組**｜同一 profile 兩份都活 **3 組** | **A ↑** | 7 是「含塊註解」的數字，重寫只需處理 3 組 |
| `03` §8.2.1「1 組指向不同型別」 | 1 | **2**（`KEGS_LEAVE_WEDDING_HALL_REQ`、`KItemPositionUpdate`） | **A ↑** | 但兩者都是 `#ifdef/#else` 二選一 ⇒ 同 profile 不衝突 |
| `KPacketOK` 別名數 | **142** | **141**（全部）／**126**（TWHK 活） | **A ↑** | 142 不是任何口徑 |

#### 🔴 新發現：`ServerPacket.h:4947-5211` 有 265 行被 `/* */` 包住

這是本輪最重要的**方法論**發現。那段塊註解裡有
**5 個 `DECL_PACKET` + 1 個 `DECL_DATA` + 3 個 `typedef`**，
全部是「搬家後沒刪掉的舊址」（韓文註解：`해외용 패킷쪽으로 위치 이동 시킴`）。
`EGASH_*` 那套在 `ServerPacket_Global.h` 有活的版本。

⇒ **任何「數 `DECL_PACKET` 出現次數」的口徑都會把這 6 個算進去。**
本卷 §8.4 的「6 標頭宣告行數」（750/309/905/130/35/274）就是**含註解**的口徑，
而「活」的口徑（667/262/745/49/23/139）才是要搬的數量。
兩者差（83/47/160/81/12/135）有很大一部分是這種塊註解死碼。

### 3.1g EventID 槽位數的輪次 40 覆核 —— **工具本身的 bug，全卷最核心數字錯了 2**

#### 🔴 這是本次稽核最重要的一個發現：`tools/expand_eventid.py` 有 bug

工具的 `enum_body()` 用 `_ENUM\(` 比對成員，**不容許 `_ENUM ( X )` 這種括號前有空格的寫法**。
`OnlyGlobal/EventID_Client_Global.h:137-138` 正好有兩個這樣寫的：

```cpp
    //#ifdef SERV_USE_XTRAP
    _ENUM ( EGS_XTRAP_REQ )      // ← 這裡有空格
    _ENUM ( EGS_XTRAP_ACK )
    //#endif SERV_USE_XTRAP
```

⇒ 工具漏算 2 個槽位，並讓**所有在它之後的 ID 全部少 2**。

| | 舊值（錯） | **新值（正確）** | 影響 |
|---|---|---|---|
| EventID 槽位 | 3,384 | **3,386** | 全卷 5 處引用 |
| 真實訊息 ID | 3,381 | **3,383** | |
| `EGS_CLIENT_EVENT_ID_END` | 1,322 | **1,324** | |
| 伺服器段起點 | 1,323 | **1,325** | |
| `EVENT_EVENTID_SENTINEL` | 3,383 | **3,385** | |
| `ERM_JOIN_ROOM_REQ` | 1,381 | **1,383** | |
| `DBE_GAME_SELECT_UNIT_REQ` | 1,717 | **1,719** | |
| `EventID_Client.h` 條目 | 1,153 | **1,304** | 舊值同時也漏了 Global 展開 |
| `EventID_Server.h` 條目 | 1,735 | **2,061** | 同上 |

**已更新**：`00_overview`、`02_protocol`、`03_packets`（5 處）、`07_server`、`10_roadmap`（6 處）、
`tools/audit_event_scale.py` 的說明文字。

#### ⚠️ 為什麼這個 bug 能活這麼久？因為它「自洽」

輪次 31 我曾經**拒絕**把它改成 3,386，理由是：

> 「工具給 149、純文字給 151，差 2。但工具的 3,384 與
> `EGS_CLIENT_EVENT_ID_END = 1,322` 自洽 ⇒ 以工具為準。」

**兩個前提都垮了**：
1. 那個「純文字計數的 151」**才是對的**（就是多了 `EGS_XTRAP_*` 這 2 個）。
2. 那個「自洽」是假的 —— `1,322` 也是同一個壞工具算出來的。
   **用壞掉的工具驗證壞掉的工具，必然自洽。**

⇒ **方法論教訓（已寫進 `03` §1.2.1）**：
* 「能與第三方自洽」**不是**充分理由，要先確認那個第三方**不是同一個工具產生的**。
* 真正的第三方約束應該是**與工具無關的語法事實**。
* 我當時寫下「以工具為準，純文字計數判定為統計方式未對齊」，
  等於**把唯一的正確訊號當成雜訊壓掉**。

#### 第二個發現：`//_ENUM` 的「164」對不上任何口徑

| 口徑 | 值 | 定義 |
|---|---|---|
| A | **172** | `//_ENUM` 的**行數**（含重複） |
| B | **170** | 相異名 |
| C | **61** | 只出現在關閉狀態的相異名（= 全部相異 3,447 − 活 3,386） |

**A − C = 111**，因為大部分被 `//` 蓋住的 `_ENUM` 在檔案別處還有一份活的
（同檔一活一死：`EventID_Client.h` **45 組**、`EventID_Server.h` **1 組**）。
例：`EGS_PARTY_LIST_REQ` 行 119 活、行 547 `//_ENUM`。

⇒ **C（61）才是「歷史上有、現在完全沒有」的訊息數**，完整名單已寫進 `03` §8.3.1。
其中 **43 個含 `PARTY`**、18 個不含（含 2 個測試封包 `EGS_TCP_RELAY_TEST` / `_TEST2`）。

#### 交叉驗算（三條獨立路徑全部吻合）

| 檢查 | 算式 | 結果 |
|---|---|---|
| Client 段 | `21 + 1,304 + 2,061` | **3,386** ✅ |
| 前綴分佈 | `EGS_ 1,278 + ECH_ 20 + ELG_ 2 + ETR_ 2 + ENX_ 1 + ESG_ 1` | **1,304** ✅ |
| 伺服器表 27 項 | `DBE 744 + ERM 509 + … + EVENT_ 1` | **2,061** ✅ |

⇒ 三條路徑互不依賴，都指向同一組數字。

### 3.1h `05` 資料表清單的輪次 42 覆核

| 斷言 | 舊值 | **實測** | 等級 | 判定 |
|---|---|---|---|---|
| `05` §2 `RegScriptName` 去重 | 100 | **100** | — | ✅ |
| `05` §2 `ServerResource/*.lua` | 75 | **75** | — | ✅ |
| 其中兩者都有 | 64 | **64** | — | ✅ |
| **「從客戶端載入」的清單長度** | **49**（表格寫「36 個」） | **36** | **A ↑** | ❌ **清單多列 13 個** |
| 「非 `RegScriptName` 路徑」11 個 | 11 | **11**（逐項比對） | — | ✅ 一個不差 |
| `75 + 36 = 111` 個載入資料檔 | 111 | **111** | — | ✅ 且 `A ∪ B = 100+75−64 = 111` 交叉吻合 |
| `05` §9 `DropTable.lua` 行數 | 34,123 | **34,123** | — | ✅ |
| `05` §10 Excel 維度 | 92 項 | **92/92 全符** | — | ✅ |

#### 被誤列的 13 個（不在 `RegScriptName`，走 `LoadingTimer` 路徑）

`CharacterStatTable.lua`、`DLG_Map_Enum.lua`、`DungeonEnum.lua`、`Enum.lua`、
`MapVillage.lua`、`NPCStat.lua`、`NPCTemplet.lua`、`NewSkillTemplet.lua`、
`PVPResultTable.lua`、`PackageItemData.lua`、`SpiritTable.lua`、
`TrainingCenterTemplet.lua`、`UnitTemplet.lua`

它們確實也不在 `ServerResource/` 頂層，但**不是 `RegScriptName` 註冊的**
—— 例如 `UnitTemplet.lua` 在 `GameServer/GSSimLayer.cpp:538-540`、
`NPCStat.lua` / `NPCTemplet.lua` 在 `CenterServer/CnSimLayer.cpp:380-403`，
都是 `LoadingTimer lt(L"X.lua")` + `strFile = "X.lua"` + `kAutoPath.GetPullPath()`。

⇒ **「36 個」的嚴格定義是「`RegScriptName` 有、`ServerResource/` 頂層沒有」。**
把「檔案不在 repo 的」全部混進來就會得到 49。

### 3.1i `05` §5.3 / `06` §3.8 `SKILL_ID` 的輪次 43 覆核 —— **兩次手動全錯，`gcc -E` 才是裁決者**

本輪同時覆核 Excel 端與列舉端。**Excel 端全部正確**，**列舉端有三個數字錯**。

#### (a) Excel 端：`NewSkillTreeTable.xlsm` —— 全部吻合，無誤

| 斷言（`05` §5.3） | 文件值 | **實測** | 等級 | 判定 |
|---|---|---|---|---|
| sheet 數 | 18 | **18** | — | ✅ |
| `SkillTable` 維度 | 1,412×31 | **1,412×31** | — | ✅ |
| 有效欄位 | 27 | **27**（A–AA；AB–AE 為 `None`×4） | — | ✅ |
| 有 ID 資料列 | 1,410 | **1,410** | — | ✅ |
| 唯一技能 | 141 | **141** | — | ✅ |
| 每技能級數 | 10 | **10**（`Counter({10:141})`，無例外） | — | ✅ |
| `ID` 範圍 | 1…3,403 | **1…3,403** | — | ✅ |
| `TYPE × CONDITION` 交叉表 | 見 §5.3.1 | **逐格吻合**，總和 **1,410** | — | ✅ |

交叉表實測：`ST_SPECIAL_ACTIVE` 600/90/10（cond 1/2/4）、`ST_PASSIVE` 300（cond 0）、
`ST_ACTIVE` 180/50/10、`ST_BUFF` 90（cond 1）、四個 `ST_PASSIVE_*` 各 20（cond 0）。

⇒ **`05` §5.3 完全不用改。**

#### (b) 列舉端：`SKILL_ID` 的名稱數 —— 舊值 490 / 557 **錯**

| 口徑 | 舊值 | **`gcc -E` 實測** | 判定 |
|---|---|---|---|
| NEW（客戶端） | 490 | **521** | ❌ 少 31 |
| NEW（伺服器） | — | **576** | — |
| OLD（客戶端） | 557 | **356** | ❌ 多 201 |
| OLD（伺服器） | — | **417** | — |
| ID 值域 | `-1`…`7,601` | **`-1`…`9,600`** | ❌ |
| 同平台 NEW/OLD 值不同 | 309 | 客戶端 **204** / 伺服器 **202** | ❌ |

#### (c) **三個獨立陷阱**（每個都能單獨造成錯誤答案）

1. **`#else` 後有共用尾段。** `enum SKILL_ID` 從行 81 到行 1,542 的 `};` 才結束；
   `#endif //UPGRADE_SKILL_SYSTEM_2013` 在行 **1,405**，之後行 **1,406–1,541**
   （엘리시스 / 애드）是**兩分支共用**，共 **86 個**名稱。
   ⇒ 舊的 490 = 只數行 85–676（`#ifdef` 主分支），漏掉共用尾段。
   實測：行 **85–676** 逐行計數 = **490** ✓（舊值可複現，就是漏尾段）。
2. **旗標有兩份、交集為零。** `enum` 涉及 22 個旗標：
   * `KTDXLIB/Always.h` 定義 **9 個**（`ADDED_RELATIONSHIP_SYSTEM`、`ARA_CHANGE_CLASS_FIRST`、
     `ARA_CHARACTER_BASE`、`ELSWORD_SHEATH_KNIGHT`、`EVE_ELECTRA`、`GUILD_SKILL`、
     `NEW_SKILL_2010_11`、`RAVEN_WEAPON_TAKER`、`UPGRADE_SKILL_SYSTEM_2013`）
   * `KncWX2Server/Common/ServerDefine.h` 定義 **13 個**（全部 `SERV_*` 前綴）
   * **交集 = 0。** 兩邊一起開 ⇒ 得到 **576 / 474** 的假 profile（兩邊都不是）。
3. **伺服器不編譯 `X2SkillTree.h`。** 伺服器用
   `KncWX2Server/Common/X2Data/XSLSkillTree.h`（`enum SKILL_ID` 行 51，
   切換旗標 `SERV_UPGRADE_SKILL_SYSTEM_2013`，`ServerDefine.h:3693` 已定義）。
   `X2SkillTree.h:79` 檔頭原註：「note: 수정되면 xslskilltree.h에도 update」。

#### (d) 交叉驗證（兩份獨立檔案互證）

| 比較 | 結果 |
|---|---|
| `XSLSkillTree.h`（伺服器） vs `X2SkillTree.h` 全旗標 | 各 **576** 名；共有 **573**；值不同 **0**；各 3 個獨有名 |

⇒ 兩份列舉**同步**，**576 可信**。客戶端 521 是伺服器 576 的**真子集**
（共有 521、值不同 0、只客戶端 0、只伺服器 55）—— 一致，無矛盾。

#### (e) 為什麼「309」重現得了卻不能用

若**忽略所有內層 `#ifdef`**（把主分支與 `#else` 分支的所有名字都算進去），
會得到 **574 / 557、共有 396、值不同 309、只新 178 / 只舊 161**。
⇒ 這是**舊值的來源**，但**不對應任何可實際編譯的組態**（沒有任何 `#define` 組合
會同時打開那 22 個互斥旗標）。**列為 D 級：可重現但無意義。**

#### (f) 本輪方法論失誤（記錄下來避免重犯）

我**手寫了兩次 `#ifdef` 求值器，兩次都錯**：

1. 第一次：只把頂層 `#else` 之前的當 NEW、之後的當 OLD，忽略嵌套 ⇒ 得 488 / 471（並漏行 82–84 的 `SI_INVALID`）。
2. 第二次：加了一行 `#endif` 卻未配對就 `pop()`，把 stack 打亂 ⇒ 得 521 / 299（巧合地 NEW 對、OLD 錯）。

⇒ **教訓：條件編譯的唯一可信裁決者是真正的 preprocessor（`gcc -E`），不是自寫的狀態機。**
本輪所有數字都改用 `gcc -E -P` 輸出後再求值，並用「兩份獨立標頭互相對照」
與「Excel 端 141 技能」兩個外部約束檢驗。

#### (g) 復現指令

```bash
# 抽出 enum（行 81 → 配對的 '};' 行 1542），移除 #pragma 後存成 enum.c
# 客戶端（Always.h 的 8 旗標 + UPGRADE_SKILL_SYSTEM_2013）
gcc -E -P -x c -DADDED_RELATIONSHIP_SYSTEM -DARA_CHANGE_CLASS_FIRST \
  -DARA_CHARACTER_BASE -DELSWORD_SHEATH_KNIGHT -DEVE_ELECTRA -DGUILD_SKILL \
  -DNEW_SKILL_2010_11 -DRAVEN_WEAPON_TAKER -DUPGRADE_SKILL_SYSTEM_2013 \
  enum.c -o cl_new.i          # → 521
# 客戶端 OLD：同上但不帶 -DUPGRADE_SKILL_SYSTEM_2013   → 356
# 伺服器：改帶 ServerDefine.h 的 13 個 SERV_*（含 SERV_UPGRADE_SKILL_SYSTEM_2013）→ 576 / 417
# 求值：逐行配 'SI_名 = 值,' 或 'SI_名,'（後者 = 前值+1）
```

### 3.1j `05` §6 `ItemTemplet` / §7 `QuestTable` 的輪次 44 覆核

兩個小節的**維度全部正確**，但**欄位名與規格化描述有 6 處錯**，另外發現一個
**版本錯置**問題（§6 整節引用的是最舊的 `.xls`）。

#### (a) 維度：全部吻合（`xlrd` / `openpyxl` 實測）

| 斷言 | 文件值 | 實測 | 判定 |
|---|---|---|---|
| `ItemTemplet.xls` sheet 數 | 15 | **15** | ✅ |
| `ItemConfig` | 92×15 | **92×15** | ✅ |
| `Item` | 3,984×103 | **3,984×103** | ✅ |
| `SpecialAbility` | 1,564×16 | **1,564×16** | ✅ |
| `SetItem` | 57×13 | **57×13** | ✅ |
| `SocketItem` | 443×55 | **443×55** | ✅ |
| `AttribEnchantItem` | 25×15 | **25×15**（24 資料列 + 表頭） | ✅ |
| `QuestTable.xls` | `Quest` 546×80 / `SubQuest` 730×22 | **546×80 / 730×22** | ✅ |
| `QuestTable2.xlsx` | `Quest` 694×105 / `SubQuest` 815×22 | **694×105 / 815×22** | ✅ |

#### (b) 欄位名錯誤（6 處，已全部修正）

| 位置 | 舊寫法 | **實測** |
|---|---|---|
| `05` §6 `Item` 欄位 | `ITEMTYPE_CODE` | **`ITEMTYPE_C`** |
| `05` §6 `Item` 欄位 | `EQIPTYPE_CODE` | **`EQIPTYPE_C`** |
| `05` §6 `AttribEnchantItem` | `..._CODE` | **`ExtraDamageType_C`** |
| `05` §6 `FO_` 說明 | 「Elsword、Lena、Aisha、Raven…」（暗示更多） | **恰好 4 角色 12 欄，`.xls` 沒有 Eve** |
| `05` §7 `Quest` 欄位 | `Condition Item Quant` | **`Condition Item Quantity`** |
| `05` §7 `SubQuest` 欄位 | `Kill NPC ID Number` 之後縮寫成 `Clear Condition Kill` 等 | 實為 `Clear Condition Kill NPC Quantity` 等全名（22 欄已逐字列出） |

⇒ 規律：本檔「產生 Lua 字面值」的欄位**一律 `_C` 結尾**（9 個），
`Item` sheet 103 欄中**沒有任何欄名含 `CODE`**。

> ⚠️ **一個容易反向誤判的陷阱**：`ItemConfig` sheet 的第 2 列**確實**是
> `ID, Des, CODE`（重複 5 次）—— 但那是**儲存格內容（子表頭）不是欄名**，
> 而且**是正確的**。若只 grep `CODE` 就說「全檔沒有 CODE」會誤刪這個事實。
> 兩者要分開陳述：**`ItemConfig` 用 `CODE`、`Item` 用 `_C`。**

#### (c) `Clear Type` 值域：舊文列的 `DUNGEON_CLEAR` **不存在**

`QuestTable2.xlsx` `SubQuest` 全 815 列統計（含表頭 ⇒ 814 資料列，其中 7 列全空），
807 列有內容且 `Clear Type` 全非空，實際只有 **11 種**：

| 值 | 列數 | 列舉 |
|---|---|---|
| `QUEST_ITEM_COLLECTION` | 210 | `SQT_QUEST_ITEM_COLLECTION = 4` |
| `ITEM_COLLECTION` | 208 | `SQT_ITEM_COLLECTION = 3` |
| `NPC_HUNT` | 188 | `SQT_NPC_HUNT = 2` |
| `DUNGEON_RANK` | 54 | `SQT_DUNGEON_RANK = 6` |
| `NPC_TALK` | 51 | `SQT_NPC_TALK = 1` |
| `DUNGEON_CLEAR_COUNT` | 44 | `SQT_DUNGEON_CLEAR_COUNT = 8` |
| `DUNGEON_TIME` | 24 | `SQT_DUNGEON_TIME = 5` |
| `DUNGEON_DAMAGE` | 13 | `SQT_DUNGEON_DAMAGE = 7` |
| `PVP_PLAY` | 12 | `SQT_PVP_PLAY = 9` |
| `PVP_WIN` | 2 | `SQT_PVP_WIN = 10` |
| `PVP_KILL` | 1 | `SQT_PVP_KILL = 11` |

* 舊文的 `DUNGEON_CLEAR` **在 `SUB_QUEST_TYPE` 裡不存在**（最接近者為 `SQT_DUNGEON_CLEAR_COUNT`）。
* 舊文的 `ITEM_COLLECT` 實為 **`ITEM_COLLECTION`**。
* **11 個值全部能在列舉找到同名 `SQT_` 成員 ⇒ Excel 與程式碼無拼字漂移。**

#### (d) `SUB_QUEST_TYPE` 有 38 個名稱，Excel 只用 11 個

`KncWX2Server/Common/X2Data/XSLQuestManager.h:78` 的 `enum SUB_QUEST_TYPE`：

* **37 個實際條件（`SQT_NONE = 0` … `SQT_LEARN_NEW_SKILL = 36`，連續無跳號）+ `SQT_END` 哨兵 = 38 個名稱**
* Excel 只用到其中 **11 個** ⇒ **26 個（含 `SQT_NONE`）在資料中 0 列**

⇒ **重寫含意**：這 26 個是「**有程式碼、無資料**」。不可以因為「沒有資料」就刪 enum 值
（會讓他國資料集或舊存檔無法載入）。這是本輪**新發現的資料缺口**，舊文完全沒提。

#### (e) `Rate = 0.05` / `Time = 10` 是「看起來像常數的巧合值」

`05` §6 舊文：「`Rate = 0.05`（5% 觸發率）、`Time = 10`（10 秒）」—— 讀起來像全表統一值。實測 25 列：

| `Rate` | 列數 | | `Time` | 列數 |
|---|---|---|---|---|
| 0.05 | **5** | | 10.0 | **10** |
| 0.08 | 4 | | 0.0 | **12** |
| 0.30 | 4 | | 13.0 | 2 |
| 0.60 | 4 | | | |
| 0.25 | 2 | | | |
| 0.50 | 2 | | | |
| 0.06 / 0.10 / 0.12 | 各 1 | | | |

⇒ **「5% / 10 秒」只涵蓋 5 列**，且 **12 列是 `Time = 0`**。若重寫時把 `Time` 預設成 10，
會直接改變這 12 列的行為 ⇒ 這是**會造成行為回歸的誤讀**，不只是數字不精確。

#### (f) 版本錯置：§6 整節引用的是**最舊**的 `ItemTemplet.xls`

依 `05` §10.2，權威版本是 **`ItemTemplet.xlsm`（19 sheets、`Item` 14,928×118）**，
但 §6 的欄位契約全部來自 **`.xls`（15 sheets、3,984×103）**。兩者差異**遠大於「少 15 欄」**：

| 面向 | `.xls`(103) | `.xlsm`(118, 權威) |
|---|---|---|
| 共有欄位 | **79** | **79** |
| 獨有欄位 | **24** | **39**（含 1 個空欄名 `None`） |
| 裝備分類欄 | `Eqip Type` / `EQIPTYPE_C` / `EQIPCONDITION_C` / `Eqip Level` | **`Use Type` / `USETYPE_C` / `USECONDITION_C` / `Use Level`**（語意從「裝備」泛化為「使用」） |
| 屬性抗性 | **有** `ATK_FIRE/ICE/LIGHTNING/EARTH/LIGHT/DARK/UNIVERSAL` + `DEF_*`（14 欄） | **沒有** |
| 各角色模型 | 無 | `ELSWORD_MODEL_NAME` / `AISHA_…` / `RENA_…` / `RAVEN_…` / `EVE_…` + `_XET_NAME` |
| `FO_` 手持偏移 | **4 角色 12 欄**（無 Eve） | **5 角色 15 欄**（含 `FO_Eve_X/Y/Z`） |
| 附加部件 | 無 | `ATTACHED_MESH_NAME`、`ATTACHED_PARTICLE_NAME1/2`、`SO_01..SO_09`、`Model Name1`、`Attach FrameName1` |

⇒ 已在 `05` §6 開頭加上「版本警告」方塊，明示**重寫時以 `.xlsm` 118 欄為準**。
這不是數字錯誤，是**引用來源選錯**（舊文沒說它用的是哪一版）⇒ 列為 A 級。

> ✅ **口徑 D 更正（輪次 58）**：`NO_PROFILE` 的 88 一度被我誤判。
> 用「字面 `L"exec dbo`」口徑得 **90**，多 2；逐筆追查後 **90 − 2 = 88，文件正確**：
> `GameForgeBilling.cpp:902`（`//` 註解）、`:905`（在 `:904` 的 `/* */` 區塊內，
> 且前面有 `// 임시` + `return iRet;` ⇒ 執行期不可達）。
> ⇒ 88 由 **B 級升為 A 級可重現**。
>
> 📌 **本輪最重要的一課**：我用粗略計數**兩次**懷疑文件（`NO_ARG` 位置、本節 88），
> **兩次都是我的工具較差**。依「先懷疑工具」原則這才是常態 ——
> 文件已被稽核 20+ 輪，我的 grep 每次都是新的。

#### (g) 交叉驗證

| 檢驗 | 結果 |
|---|---|
| `ItemConfig` 92×15，5 個小表 × 3 欄 = 15 | ✅ 欄數吻合 |
| `ItemConfig` 值域 ↔ `Item` 的 `_C` 欄位 | ✅ 值形如 `ITEM_TYPE["IT_DEFENCE"]`，與 `ItemConfig` 的 `CODE` 欄字面值同構 |
| `SubQuest` 11 個 `Clear Type` ↔ `SUB_QUEST_TYPE` 38 名稱 | ✅ 11/11 命中，0 個孤兒 |
| `SetItem` 57 列 ↔ 56 資料列 / 24 相異 `SetID` / 16 個多列 | ✅ 內部自洽 |
| `QuestTable.xls` 4 sheets ↔ `QuestTable2.xlsx` 5 sheets（多 `Sheet2`） | ✅ 與 §10.1 一致 |

### 3.1k `05` §8 / `04` §6.1 字串表的輪次 45 覆核

§8 的**維度與 `.ess` 格式全部正確**，但**格式字元表抄了死類別**、
**範例 ID 是過期資料**、**`30,548` 的來源被說反**，另有 **1 個 C 級數字被當 A 級用**。

#### (a) 全部正確的部分

| 斷言 | 文件值 | 實測 | 判定 |
|---|---|---|---|
| `StringTable` 維度 | 2,614×16,384 | **2,614×16,384** | ✅ |
| `.ess` 從 `0\t엘소드` 開始 | — | **✅ 逐字吻合** | ✅ |
| `X2Viewer/General.ess` BOM | `FF FE` | **`FF FE`**（300,904 B） | ✅ |
| 條目數 | 4,774 | **4,774** | ✅ |
| 索引連續（`index == 行號`） | 0 個不連續 | **0 個不連續**（`0..4773`） | ✅ |
| XOR 金鑰 | `0x10` | **`0x10`**（`short iKey = 16`） | ✅ |
| `STR_ID_*` 相異名稱 | 30,536 | **30,536** | ✅ |
| `STR_ID_EMPTY = -1`，`STR_ID_0..30534` 無缺號 | — | **✅**（30,535 連續 + 1 個 EMPTY） | ✅ |
| `X2BattleFieldManager.cpp:136` 用 `STR_ID_EMPTY` | — | **✅ 行號與用法都對** | ✅ |
| `@1`/`@2` 佔位符語法 | — | **✅**（362 條含 `@①`、111 條含 `@②`） | ✅ |

#### (b) 🚨 格式字元表抄了**死類別**

有**兩份**同名實作，舊文抄的是沒有使用處的那一份：

| 檔案 | 類別 | `case` 數 | 使用處 |
|---|---|---|---|
| `KTDXLIB/KTDXStringTable.cpp:26` | `CKTDXStringTable` | **15** | ✅ **活**（`KTDXStringTable.h:126` 的 `GET_REPLACED_STRING` 巨集） |
| `KTDXLIB/KTDXStringLoader.cpp:42` | `CKTDXStringLoader` | **6** | ❌ **全 repo 0 個使用處** |

* `05` §8.4 標題寫 `KTDXStringLoader.cpp`、只列 6 個字元 ⇒ **抄錯**。
* `04` §6.1 好一點（列了 8 個），但仍標 `KTDXStringLoader`、型別串 `"iI sSlL"`。

**實測活版本的 15 個 `case`**（`grep -o "case '[^']'"`，含 fallthrough）：

`h`、`i`、`e`、`f`、`I`、`s`、`S`、`l`、`L`、**`M`、`m`、`o`、`O`、`n`、`N`**

⇒ **前 9 個有實作，後 6 個是空 `case`（`{ } break;`）**：
`m/M`（英語圈日曆格式）、`o/O`、`n/N`（序數）**全部輸出空字串**，是未完成的在地化接口。
**重寫時若照語意實作，輸出會與原版不同。**

> 📐 **口徑說明**：「15 個」是 `case` **標籤數**，不是「15 種獨立行為」。
> 實際行為種類是 **9 實作 + 1 空 = 10 種**（6 個空 case 共用同一行為）。

#### (c) 🚨 §8.4 的兩條範例是**過期資料**

舊文用 `GetReplacedString(1672,"s","劍")` 與 `(1641,"ii",1,1)` 當範例，
註解聲稱 `1672 = "角色獲得 @1"`、`1641 = "@1個 @2個物品"`。
那兩行**取自 `KTDXStringLoader.cpp:32-39` 的死類別註解**，對不上現在的資料：

| ID | 註解聲稱 | `X2Viewer/General.ess` 實測 |
|---|---|---|
| `1672` | `캐릭터 @1 획득에 실패하였습니다` | **`크르르륵!!`**（無 `@1`） |
| `1641` | `@1차직업 @2단필살기` | **`크하하하핫핫핫!!`**（無 `@n`） |
| `1700` | `라스` | **`받아라 애송이!!`** |

⇒ 拿舊範例當測試案例會得到「沒有 `@1` 可替換」的空結果。已換成可複驗的樣本
（ID 5、20、54、70）。

#### (d) 🚨 `30,548` 的來源被說反（`04` §6.1）

舊文：「造成**同一名稱計數 30,548 次** …… 重複的 12 個只是別名引用」。

| 口徑 | 數量 |
|---|---|
| 所有 `STR_ID_` 字串**出現次數** | **30,548** |
| 別名定義行（`= STR_ID_… + 1`） | **12** |
| `_ENUM(` 後的**宣告名**去重 | **30,536** ✅ |

算式：**30,548 − 12 = 30,536**。

⇒ **30,548 是「字串出現次數」，不是「名稱計數」**。那 12 個重複**不是 12 個不同名稱**
各重複一次，而是**12 個別名行各把一個舊名稱多提了一次**
（`STR_ID_2500 = STR_ID_2499 + 1` ⇒ `STR_ID_2499` 第二次出現）。
⇒ 照舊文理解成「要做名稱去重」是**錯的方向**；正確做法是「只抓宣告名」，
抓到就是 30,536，**`uniq -d` 為空、不需要任何去重**。

#### (e) 🚨 `data/general.ess` 的 30,585 是 **C 級**，卻被並列在可驗證的表裡

`find . -iname "*.ess"` 的實測結果**只有一個**：`./X2Viewer/General.ess`。
**專案根目錄沒有 `data/` 目錄。**

⇒ `data/general.ess`（1,780,416 B、30,585 條、UTF-8）是**外部 HK 資產**，
本 repo 內**無法重跑驗證** ⇒ 依本卷 §0 的定義應標 **C 級**。
舊文把它與 repo 內的檔案**並列同一張表**，看起來像兩份都能驗 —— 這是誤導。
連帶作廢的推論：「30,585 與 30,536 差 49 條屬新增字串」（`04` §6.1 已加刪除線）。

#### (f) 🚨 載入器**沒有** UTF-8 分支（舊文 TS 片段有）

`CKTDXStringTable::LoadStringTable`（`KTDXStringTable.cpp:192-297`）逐字行為：

1. `fseek(fp, 2, SEEK_CUR)` —— **無條件跳 2 bytes，不驗 BOM 內容**
2. `fgetws`（上限 2,048 wchar）
3. 切掉 `\r\n`
4. **XOR `short iKey = 16`**
5. 找 `\t` → index / 內容
6. **`ASSERT(iIndexRead == iIndex)`** —— 不符時**丟棄該行內容但 `iIndex` 仍 `++`**
7. `REPLACE_PART_OF_STRING(L"\\n", L"\r\n")`

⇒ **只有 UTF-16LE 一條路徑。** 舊 `05` §8.2 的 TS 片段有 UTF-8 分支、還有
`.filter((_, i) => true)` 這種 no-op，且**沒實作第 6 步的丟棄行為** ⇒ 已改寫成忠實版本。

#### (g) 新發現：`ID 27` 是合法空字串（重寫的驗收條件）

把忠實版片段對真實檔跑完 4,774 條：**空字串恰好 1 個，位於 ID 27**
（原始行是 `27` + tab，後面沒東西）。

⇒ 這是**真資料**，不是索引錯位造成的丟棄。
**驗收條件應該是「空字串恰好 1 個且位於 ID 27」**，不是「0 個空字串」。

#### (h) 新發現：`StringTable` 的 `TYPE` 有 4 種，且**不影響執行期**

`StringTableGeneral.xlsm` `StringTable` 全 2,613 列（+1 表頭）統計：

| `TYPE` | 列數 |
|---|---|
| `CODE` | **1,027** |
| `DIALOG` | **910** |
| `NPC` | **619** |
| `UI_NPC` | **57** |

舊文只示範 `CODE`，容易誤以為是常數。但**已追查確認 `TYPE` 不進 `.ess`**
（`.ess` 每行只有 `index` + `tab` + `content` 兩個欄位），
`LoadStringTable` **完全不讀它** ⇒ **對執行期零影響**。
另外 `ID` 是 **0…2612 連續無缺號**，`ENUM` 欄全部形如 `STR_ID_<ID>`。

#### (i) 交叉驗證

| 檢驗 | 結果 |
|---|---|
| `General.ess` 4,774 條 ↔ `StringTable` 2,613 列 | 兩者**不是**同一份資料集（`.ess` 多 2,161 條）⇒ 合理，Excel 只是企劃來源的子集 |
| `.ess` 索引連續性 ↔ 載入器 `ASSERT` | ✅ 0 個不連續 ⇒ 該 `ASSERT` 在現有資料從未觸發 |
| `\n` 出現 875 行 ↔ 我的忠實片段輸出「含 CRLF 875 條」 | ✅ **兩個獨立路徑得到同一個 875** |
| `STR_ID` 宣告名 30,536 ↔ `30,535 連續編號 + STR_ID_EMPTY` | ✅ `30,535 + 1 = 30,536` |
| `StringTable` `ID` 0…2612 連續 ↔ `ENUM` = `STR_ID_<ID>` | ✅ 逐列吻合 |

### 3.1l `05` §9 掉落系統的輪次 46 覆核 —— `KLottery` 逐位元描述

`KLottery::Decision()` 的**結構描述完全正確**（`<=`、`std::map` 升序、`CASE_BLANK`、
`minstd_rand(42u)`、`Seed(time(0))` 在 `BaseServer.cpp:301` 全都逐字吻合）。
但**移植程式碼的分母錯了**，且 §9.1 的檔案清單有兩個錯。

#### (a) 逐字吻合的部分

| 斷言 | 實測 | 判定 |
|---|---|---|
| `static boost::minstd_rand generator(42u)` | `Lottery.cpp:119` ✅ | ✅ |
| `std::map<int, KCaseUnit> m_mapCase`（升序） | `Lottery.h:88` ✅ | ✅ |
| `if (dRoulette <= dAccumulate)` 用 `<=` | `Lottery.cpp:140` ✅ | ✅ |
| `CASE_BLANK = -1` | `Lottery.h:12` ✅ | ✅ |
| `AddCaseIntegerCast` 門檻 `static_cast<int>(...) > 100` | `Lottery.cpp:85` ✅ | ✅ |
| `KDropTable::AddToGroup_LUA` 呼叫它 | `KDropTable.cpp:468` ✅ | ✅ |
| `KLottery::Seed( static_cast<int>(std::time(0)) )` | `BaseServer.cpp:301` ✅ | ✅ |
| `AddToGroup` 2,523 筆 / 508 群組 | **2,523 / 508** ✅ | ✅ |
| 群組大小 1×308、2×74、8×59、16×21、4×13 | **全部吻合** ✅ | ✅ |

#### (b) 🚨 `boost::uniform_real` 的分母寫錯（`M-1` 應為 `M-2`）

舊文移植版寫：

```ts
return (this.s - 1) / 2147483646;   // ❌ 分母錯
```

`boost::minstd_rand` 的 `min() = 1`、`max() = 2147483646`
⇒ `uniform_real` 的公式是 `(x - min) / (max - min) * (b - a) + a`
⇒ **分母是 `max − min = 2147483645`**，不是 2147483646。

* 誤差量級：相對 `≈ 4.7×10⁻¹⁰`（單次抽取值差 `≈ 1.5×10⁻¹¹`）。
* **為什麼不能忽略**：`dRoulette <= dAccumulate` 在**恰好相等**的邊界會翻轉判定。
  逐位元移植的要求就是「同樣種子 → 同樣結果」。
* 已改為 `(this.nextRaw() - 1) / (2147483646 - 1)`。

#### (c) LCG 常數可獨立複驗（不需要 boost）

`minstd_rand` 是標準 LCG `x ← 16807·x mod 2^31−1`，可用已知序列驗證：

| 種子 | 前 3 個 raw 值（實測） |
|---|---|
| `seed(1)` | **16807**、**282475249**、**1622650073** |
| `seed(42)` | **705894**、**1126542223**、**1579310009** |

⇒ 常數 `16807` 與模數 `2147483647` 正確 ✅。
乘積上界 `16807 × 2147483646 ≈ 3.61×10¹³ < 2^53` ⇒ **JS `number` 不溢出**，可安全移植。

#### (d) 🚨 `seed()` 的 `|| 1` 只對「餘數為 0」正確

舊文：`seed(n) { this.s = n % 2147483647 || 1; }`

* 正確之處：`n % M == 0` ⇒ `state = 1`（符合 boost `linear_congruential_engine`）。
* **不足之處**：JS 的 `%` 對負數回傳負值，C++ 的 `%` 也是（實作定義，MSVC 取被除數符號）
  ⇒ 兩邊在 `time(0)` 為正時一致，**但若種子為負，行為需另議**。
* 本專案 `static_cast<int>(time(0))` 在 2038 前恆正 ⇒ **實務上安全**，已在文件中註明。

#### (e) 🚨 §9.1 的註冊清單有兩個錯

`CN/KDropTable::RegScriptName` 逐字實測（`CnSimLayer.cpp`）：

| 行 | 檔 | 條件 | 實測 |
|---|---|---|---|
| :272 | `DropTable.lua` | 無條件 | 載入 |
| :274 | `PvPDropTable.lua` | `#ifdef DUNGEON_ITEM` | ✅ 載入 |
| :276 | `StaticDropTable.lua` | 無條件 | 載入 |
| :277 | `DropData.lua` | 無條件 | 載入 |
| **:280** | **`NpcExpTable.lua`** | `#ifdef DUNGEON_EXP_NEW` | ✅ 載入（**舊文漏列**） |
| **:285** | **`PaymentItemTable.lua`** | `#ifdef SERV_DUNGEON_CLEAR_PAYMENT_ITEM` | ✅ 載入（**舊文漏列**） |
| :290 | `HenirSpecialNpcDrop.lua` | `#ifdef SERV_NEW_HENIR_TEST` | ✅ 載入 |
| :295-296 | `BattleFieldNpcDropTable.lua`、`BattleFieldStaticDropTable.lua` | `#ifdef SERV_BATTLE_FIELD_SYSTEM` | ❌ **兩行被 `//` 註解掉** |

⇒ **生效的是 7 個，不是 6 個。**

另外 `FieldBonusDrop.lua` **不是** `KDropTable` 的：
它由 `CXSLBattleFieldManager::RegScriptName`（`CnSimLayer.cpp:481`）載入。
舊文把它與 `KDropTable` 的 6 個並列 ⇒ **混淆了兩個不同的載入者**。

> ⚠️ **「旗標開著但功能關閉」的陷阱**：`SERV_BATTLE_FIELD_SYSTEM` 在
> `ServerDefine.h` **確實已 `#define`**，但兩行 `RegScriptName` 被 `//` 註解。
> **只查 `#ifdef` 會誤判為生效** —— 必須同時看 `#ifdef` **和** 該行是否被註解。

#### (f) 🚨 `DropTable.lua` 有 **6 份**，本節用的是頂層那份

`find . -name "DropTable.lua"` 實測 6 份，資料量差異很大：

| 檔案 | 行數 | `AddToGroup` | 群組 |
|---|---|---|---|
| `ServerResource/DropTable.lua`（**本節基準**） | **34,123** | **2,523** | **508** |
| `ServerResource/CN/DropTable.lua` | 31,445 | 1,625 | 496 |
| `ServerResource/US/DropTable.lua` | 31,377 | 1,623 | 495 |
| `ServerResource/EU/DropTable.lua` | 31,336 | 1,582 | 487 |
| `ServerResource/JP/DropTable.lua` | 30,004 | 1,592 | 488 |
| **`ServerResource/TW/DropTable.lua`（目標）** | **30,061** | **1,594** | **489** |

⇒ **TW 比頂層少 929 筆 `AddToGroup`、少 19 個群組**。
§9.2 的所有統計（2,523/508/群組分佈）**都是頂層版**，
但 **TW 才是重寫目標** ⇒ 已在 §9.1 加上醒目標記。
（TW 版群組總和 `100.0`…`100.00000000000001`，無群組偏離 100 超過 1e-9。）

#### (g) 🚨 「每個群組恰好 100.0」是錯的（浮點誤差真實存在）

舊文：「`min 100.0 / max 100.0`，無一例外」。
實測（頂層版 `double` 累加）：**`99.99999999999986` … `100.00000000000024`**。

⇒ 這不是吹毛求疵 —— 它**正好解釋了 `AddCase` 為什麼寫 `> 100.000001`**。
已改寫，並新增 §9.2.1 說明：

| 函式 | 門檻 |
|---|---|
| `AddCase`（`Lottery.cpp:47`） | `> 100.000001`（浮點容差） |
| `AddCaseIntegerCast`（`Lottery.cpp:83`） | `static_cast<int>(...) > 100`（**整數截斷**） |

**掉落群組走的是 `AddCaseIntegerCast`** ⇒ 總和 100.5 會被 `int(100.5) == 100` 放行，
只有 `>= 101` 才拒絕。**實測**：把 2,523 筆依 `float` 精度餵進該邏輯，**被拒 0 筆**。

#### (h) 🚨 `AddToGroup_LUA` 的機率參數是 `float`，不是 `double`

```cpp
void KDropTable::AddToGroup_LUA( int nGroupID, int nItemID, float fProbability )
                                                          ^^^^^
```

⇒ Lua 的 `number`（double）傳入時**先降成 float32**，再隱式升回 `double`。
**重寫時若直接用 double 讀 Lua 值，累加結果會與原版有微小差異**（這正是 (g) 的誤差來源之一）。

#### (i) 新發現：有**兩條**抽取路徑共用同一個 PRNG

| 行 | 函式 | 容器 | 消耗 `generator`？ |
|---|---|---|---|
| `:124` | `Decision()` | `std::map` | ✅ |
| `:371` | `DuplicateDecision()` | `std::multimap` | ✅（**同一個 `static generator`**） |

⇒ 兩者共用 `Lottery.cpp:119` 的 `generator` ⇒ 一次 `DuplicateDecision()` 會推進
`Decision()` 的序列。**拆成兩個 PRNG 會讓掉落序列整體偏移。**

#### (j) 新發現：repo 內有三個**不同的** PRNG，不可混用

| 隨機源 | 位置 | 用途 |
|---|---|---|
| `boost::minstd_rand` | `Common/Lottery.cpp:119` | 掉落／強化／附魔／箱子 |
| `boost::mt19937` | `Common/KncUidType.cpp:22-23`、`ChannelAccountDBThread.cpp:237/446` | UID／帳號 |
| `CKTDXRandomNumbers`（32,000 表） | 客戶端 | 命中／爆擊 |

舊文只提「不要用 32,000 表」，**沒提 `mt19937`**。誤用 `mt19937` 取代 `minstd_rand`
會讓**掉落序列完全不同**（統計分佈看起來仍均勻，所以測不出來）。

#### (k) 交叉驗證

| 檢驗 | 結果 |
|---|---|
| `minstd_rand` 已知序列（`seed(1)` → 16807/282475249/1622650073） | ✅ 常數正確 |
| 群組大小分佈合計 ↔ 總筆數 | `308+74+2+13+8+5+59+3+1+21+1+1+1+1+1+1+1+1+1+1+1+1+1+1 = 508` 組 ✅、項目合計 2,523 ✅ |
| TW 版 1,594 筆 ↔ 頂層 2,523 筆 | 差 929，與「TW 較舊」一致 ✅ |
| `AddCaseIntegerCast` 模擬 ↔ 實際資料 | 被拒 **0** 筆（`static_cast<int>` 容許到 100.999）✅ |
| `CnSimLayer` 7 行 `RegScriptName` ↔ 5 個旗標皆已定義 | ✅ 7 個載入、2 個被 `//` 關掉 |

### 3.1m `05` §10.4/§10.5/§11 的輪次 47 覆核 —— 第一次真正解開 `vbaProject.bin`

本輪用 `oletools/olevba` 把 `ItemTemplet.xlsm` 的 `xl/vbaProject.bin`（OLE 複合檔，284,672 B）
解出 **33 個 VBA 模組**（其中 `Item.bas` 25,719 字元 / 579 行），
這是**舊文所有 VBA 相關斷言的第一手來源**。

#### (a) 完全正確的部分（§10.5）

| 斷言 | 實測 | 判定 |
|---|---|---|
| 伺服器 `g_p*` 註冊 **17 個** | **17**（`lua_tinker::decl(GetLuaState(), "g_pX", …)`） | ✅ |
| 客戶端 `g_p*` 註冊 **52 個** | **52** | ✅ |
| 兩邊交集 **12 個** | **12** | ✅ |
| 「只有伺服器」的 5 個 | `g_pEDInventoryExpand`、`g_pPartyManager`、`g_pRandomItemManager`、`g_pResolveItemManager`、`g_pSynthesisManager` | ✅ **一字不差** |
| `g_pRandomItemManager` 只有伺服器 | `XSLRandomItemManager.cpp:66` **1 命中**，客戶端 0 | ✅ |
| `ScriptData` 共 **30** 檔 | **30** = 12 `.xls` + 3 `.xlsx` + 6 `.xlsm` + 7 `.mdb` + 1 `.accdb` + 1 `.txt` | ✅ **完全吻合** |
| `STR_ID_EMPTY = -1` 在第一行 | `StringID_def1.h:7` | ✅ |

#### (b) 🚨 §10.4 的欄位代號範圍與「跳號清單」**寫反了**

舊文：「欄位代號從 `A1` 到 **`DH1`**（= 第 112 欄），且**跳號**（`E1`、`F1`、`O1`、
`P1`、`Q1`、`AJ1`、`AK1`、`AL1`、`AM1`、`BU1`、`BY1`、`DH1`…）」

**實測全部反過來**：

| 舊文說「跳號」的 | 實際 `grep 'Range("X1")'` |
|---|---|
| `E1` | **4 次命中**（存在） |
| `F1` | **4 次命中** |
| `O1` / `P1` / `Q1` | **各 2 次命中** |
| `AJ1` / `AK1` / `AL1` / `AM1` | **各 2 次命中** |
| `BU1` / `BY1` / `DH1` | **各 2 次命中** |

⇒ 這 12 個**全都有用到**，不是跳號。舊文把「清單」誤標成「跳號清單」。

**真正跳號只有 11 個**：`U`、`AA`、`AU`、`BD`、`BI`、`BL`、`BO`、`BS`、`BV`、`CN`、`DJ`。

#### (c) 🚨 最大欄位是 `DK1`（第 115 欄），不是 `DH1`（第 112 欄）

第 113–115 欄實測：`DI` **2** 次、`DJ` **0** 次、`DK` **1** 次。

#### (d) 🚨 舊文的「欄位數」漏了 18 個**動態拼接**欄位

`Item.bas` 有**兩種**取欄方式，第二種純文字 `grep` 看不到：

| 方式 | 數量 | 來源 |
|---|---|---|
| 靜態 `Range("XX1")` 字面值 | **86** | 全文 |
| 動態 `"C" & str(j)` | **9** | `str(1..9)` = `E1`…`M1` ⇒ **`CE1`…`CM1`** |
| 動態 `"C" & str2(j)` | **9** | `str2(1..9)` = `O1`…`W1` ⇒ **`CO1`…`CW1`** |
| **合計相異欄位** | **104** | |

```vb
Dim str(9) As String
str(1) = "E1"  ' … str(9) = "M1"
SA_Name = "C" & str(j)          ' → CE1 … CM1  （SpecialAbility 的 9 欄）
str2(1) = "O1" ' … str2(9) = "W1"
socketOptionColumnName = "C" & str2(j)   ' → CO1 … CW1（SOCKET_OPTION 的 9 欄）
```

⇒ **這是「純文字計數」與「實際行為」分歧的典型案例**：
`grep 'Range("CE1")'` 當然找不到，因為它是執行期拼出來的。
也解釋了為什麼 `CN` 是跳號 —— 它夾在 `CM1`（SA 結尾）與 `CO1`（SO 開頭）之間。

#### (e) 🚨 有 **6 個**硬寫死的「預設值不寫」條件，不只 1 個

舊文只提 `m_EqipPosition` 排除 `EQIP_POSITION["EP_QUICK_SLOT"]`。實測共 **6 組**：

| 欄位 | Lua 欄位名 | 被排除的值（= 預設值） |
|---|---|---|
| `AC1` | `m_UseType` | `USE_TYPE["UT_NONE"]` |
| `BK1` | `m_UseCondition` | `USE_CONDITION["UC_ANYONE"]` |
| `BN1` | `m_UnitType` | `UNIT_TYPE["UT_NONE"]` |
| `BQ1` | `m_UnitClass` | `UNIT_CLASS["UC_NONE"]` |
| `BF1` | `m_PriceType` | `SHOP_PRICE_TYPE["SPT_GP"]` |
| `BU1` | `m_EqipPosition` | `EQIP_POSITION["EP_QUICK_SLOT"]` |

⇒ **這 6 個欄位的「預設值」不是 `0` 也不是空字串，而是特定的非零列舉字面值。**
只看 `<> 0` / `<> ""` 的統計會完全漏掉這一類。

**省略檢查的完整分佈**（`Item.bas`）：

| 條件 | 次數 |
|---|---|
| `<> 0 Then` | **33** |
| `<> "" Then` | **22** |
| `<> "NULL" Then` | **6** |
| `<> False Then` | **5** |
| `<> -1 Then` | **1** |
| `<> "<列舉字面值>" Then` | **6**（上表） |

#### (f) 🚨 §11 的驗證點 1 與 3 在現有資料上**都會失敗**

**驗證點 1（每列 `ID` 唯一）** —— `SpecialAbility` **不成立**：

* 1,563 資料列中 **1,331 列完全空白**（Excel 稀疏矩陣殘留）
* 有 ID 的只有 **217 列**，相異 ID **39 個**
* 其中 **`ID=500` 有 90 列、`ID=1000` 有 90 列**（`SpecialAbility` 是**兩層結構**，
  同 ID 可多列；真正有 ≥4 個非空值的只有 **53 列**）

**驗證點 3（`SetItem.Option` → `SpecialAbility.ID` 可解析）** —— 有 **28 個孤兒**：

`SetItem.Option1..9` 共 **148 筆**非空引用，**28 個相異 ID 解析不到**：

```
30005, 30015, 30020, 30030, 30040, 30045, 30050, 30055, 30060, 30065,
30070, 30075, 30080, 30085, 30090, 30095, 30100, 30105, 30110, 30115,
30120, 30125, 30130, 30135, 30140, 30145, 30150, 30155
```

* 全部落在 `30005`–`30155`、**間隔正好 5** ⇒ 另一套編號空間。
* **權威版 `ItemTemplet.xlsm` 也沒有**（有效 ID 56 個、範圍 `1`…`1050`）
  ⇒ **不是「`.xls` 太舊」，是兩版都缺。**

⇒ **匯入管線必須把「孤兒引用」當警告而非錯誤**，否則現有資料無法通過匯入。

#### (g) 交叉驗證

| 檢驗 | 結果 |
|---|---|
| 靜態欄位 86 + 動態 18 = 104，且 104 + 跳號 11 = 115 = `DK` 的欄號 | ✅ 完全自洽 |
| `str`/`str2` 拼接結果 ↔ 先前「1..115 缺 29 個」 | 補上 `CE`–`CM`、`CO`–`CW` 後剩 **11** 個 ✅ |
| `g_p*` 三種計數（17 / 52 / 12）用不同 regex 重測 | ✅ 全部吻合 |
| `ScriptData` 30 檔以 `ls \| sed 's/.*\.//'` 分組 | ✅ 12+3+6+7+1+1 = 30 |
| `.xls` 與 `.xlsm` 的 `SpecialAbility` 孤兒 ID | **兩版都沒有 30xxx** ✅ 一致（不是版本問題） |

### 3.1n `05` §12/§13 的輪次 48 覆核 —— config 目錄結構與三個資料驅動例

§13 的三個「資料驅動」例證**全部逐字吻合**；§12 的**值混用了兩個 config 檔**，
且目錄結構有三個導航陷阱。

#### (a) 完全正確（§13）

| 斷言 | 實測 | 判定 |
|---|---|---|
| `StatTable.lua` classID=1 / Lv.32 五圍 `{673, 554, 149, 124, 63562.5}` | `StatTable.lua:100` **一字不差** | ✅ |
| `SkillTemplet::m_vecPowerRate` 是 `vector<float>` | `X2SkillTree.h:2044` | ✅ |
| `SetDamageDataFromLUA(..., fPowerRate)` | `X2DamageEffect.cpp:1445` | ✅ |
| 附魔三段是**固定成員**非陣列 | `X2EnchantItem.cpp:117-122` 三個獨立成員 | ✅ |

#### (b) ✅ 也正確：`config_gs.ini` 的內容與編碼

* `[Version]` 三個值都是 **`V4.0313.3`** —— 逐字吻合。
* **編碼確實是 EUC-KR 系**：`utf-8` 解碼在**位置 117 失敗**，`cp949` / `euc-kr` 成功。
* `str_NN` 共 **9 條**（舊文只示範 2 條）。
* `.dsn` 內容逐字吻合（`DRIVER=SQL Server`、`Network=DBMSSOCN`、
  `SERVER=192.168.199.137,7752`、**明文 `PWD`**）。

#### (c) 🚨 §12.2 的範例值混用了兩個 config 檔

舊文範例寫 `SetPublisherBillingConnectType( PBCT_DB )` + `SetCheckCouponByPublisher( false )`。
實測 **5 個 config 檔各自不同**：

| 檔案 | `SetUseVersion` | `BillingConnectType` | `CheckCoupon` | `VersionFlag` |
|---|---|---|---|---|
| `config_gs_TW_SERVICE.lua` | `VE_SERVICE` | **`PBCT_UNUSUAL`** | **`true`** | `VF_SERVICE` |
| `config_gs_TW_OPEN_TEST.lua` | `VE_OPEN_TEST` | `PBCT_UNUSUAL` | `false` | `VF_OPEN_TEST` |
| `config_gs_TW_INTERNAL.lua` | `VE_INTERNAL` | `PBCT_NORMAL` | `false` | `VF_INTERNAL` |
| `config_gs_HK_SERVICE.lua` | `VE_SERVICE` | **`PBCT_DB`** | **`false`** | `VF_SERVICE` |
| `config_gs_INT_SERVICE.lua` | `VE_SERVICE` | `PBCT_NORMAL` | `false` | `VF_SERVICE` |

⇒ 舊文的 `PBCT_DB`/`false` 來自 **`HK_SERVICE`**，但同一區塊的
`SetMailingList`/`TRWorkerThreadCount(6)`/`SetPacketAuthFailLimit(100)` 來自 **`TW_SERVICE`**
⇒ **兩個檔混用**。`TW_SERVICE`（目標）真正的值是 **`PBCT_UNUSUAL` + `true`**。

#### (d) 🚨 只有 `GameServer` 的版本號是真的，其餘 4 個是 `가나다` 佔位值

| Server | INI 檔名 | `Internal Version` |
|---|---|---|
| `GameServer` | `config_gs.ini` | **`V4.0313.3`** |
| `CenterServer` | `config_cn.ini` | `가나다` |
| `LoginServer` | `config_lg.ini` | `가나다` |
| `ChannelServer` | `config_ch.ini` | `가나다` |
| `GlobalServer` | `config_gb.ini` | `가나다` |

⇒ **`가나다` 是韓文的「abc」佔位值**（g/n/d 三鍵），不是版本號。
舊文只提 `config_gs.ini`，讀者不會知道**四個 server 的版本欄位從未填過**。

#### (e) 🚨 三個目錄結構陷阱

1. **`<REGION>` 有 6 個**（`CN`/`EU`/`INT`/`JP`/`TW`/`US`），
   且 **`HK` 不是目錄**（`find -type d -name HK` = **0**）——
   它只是 `TW/` 內的**檔名後綴** `config_gs_HK_SERVICE.lua`。
2. **INI 檔名前綴各 server 不同**：`config_gs`（Game）/`config_cn`（Center）/
   `config_lg`（Login）/`config_ch`（Channel）/`config_gb`（Global）。
3. **`.dsn` 數量依 server 而異**（6/5/4/4/3），且 **`Game01_SOLES_INTERNAL.dsn`
   （大寫 G，1 份）與 `game01_SOLES_INTERNAL.dsn`（小寫 g，2 份）並存** ——
   三者內容**逐字相同**，是純命名不一致。**在 Linux 上大小寫敏感會變成不同檔。**

#### (f) 🚨 啟動流程漏了 `Begin()`

舊文：`DBLayer.Init → KSimLayer → Authenticate(10000) → NetLayer::Init → SetTagVersion()`。

實測 `BaseServer.cpp:389-405`：

```
SiKDBLayer()->Init()
KSimLayer::GetKObj()->Init()
KSimLayer::GetKObj()->Begin()        ← 漏了
Authenticate( 10000 )
KNetLayer::GetKObj()->Init()
SetTagVersion()
```

⇒ `KSimLayer` 是 **`Init()` + `Begin()` 兩段式**。只移植 `Init()` 不會啟動模擬層。
`Authenticate(10000)` 被 `_JIF(...)` 包住 ⇒ **失敗即 `return false`，不繼續啟動**。

#### (g) 新發現：`GetSkillPowerRateValue` 越界回傳 `0.f`（不是 1.0）

```cpp
const int iIndex = iLevel - 1;   // 等級從 1 起
if ( 0 <= iIndex && (int)m_vecPowerRate.size() > iIndex ) return m_vecPowerRate[iIndex];
return 0.f;                      // ★ 越界 ⇒ 傷害倍率 0
```

⇒ 資料缺級時**靜默打出 0 傷**。若重寫改成「回傳 1.0」或「拋錯」，行為不同。

#### (h) 新發現：`ReserveMemory` 的第二參數是「等級上限」，會 `resize`

`KStatTable::ReserveMemory( int nUnitClass, u_char ucMaxLevel )` →
`mit->second.resize( ucMaxLevel + 1 )`（0 號索引刻意不用）。

* 是 **`u_char`** ⇒ 上限 **255**。
* **只有第一次呼叫才 resize**（`if (mit == m_mapStat.end())`）⇒ **呼叫順序影響最終容量**。
* `SetUnitStat` 寫超過 `ucMaxLevel` 會**超出 vector 範圍**。

#### (i) 新發現：附魔 tooltip 有**兩個參數順序相反**的分支

`X2EnchantItem.cpp:1054-1066` 被 `#ifdef FIX_TOOLTIP` 切成兩版：

| `FIX_TOOLTIP` | 型別串 | 參數順序 | 生效 |
|---|---|---|---|
| 已定義 | `"if"` | `(m_Time, fFinalDamage)` | ✅ `Always.h:2621` |
| 未定義 | `"fi"` | `(fFinalDamage, m_Time)` | ❌ |

⇒ 同一句提示，兩版把「時間」與「傷害」對調。
**這裡也交叉驗證了 §8.4 的 `@n` 格式系統**：`GET_REPLACED_STRING((STR_ID_157, "if", …))`
正是「型別串 + 可變參數」的真實用法 ⇒ §8.4 不是文件推測。

#### (j) 交叉驗證

| 檢驗 | 結果 |
|---|---|
| 5 個 server × 6 個 region 目錄 | 全部存在 ✅ |
| `str_` 條數在 5 個 server 的 INI 都一樣 | 都是 **9** ✅ |
| 三個 `*ame01_SOLES_INTERNAL.dsn` 的 DB/UID/PWD/SERVER | 三者**逐字相同** ✅ |
| `utf-8` vs `cp949` 解碼 `config_gs.ini` | UTF-8 在 offset 117 失敗 ✅ 證明是 EUC-KR |
| `GET_REPLACED_STRING` 用法 ↔ §8.4 格式字元表 | 互相印證 ✅ |

### 3.1o `05` §14 的輪次 49 覆核 —— 「重寫建議」的前提有一半不成立

§14 是全卷**唯一建議「照做」**的章節，但它的輸入假設錯了。
最嚴重的一項：**repo 裡沒有 `Item.lua`。**

#### (a) 🚨 70 個被程式引用的 Lua 檔在 repo 內完全不存在

`CnSimLayer.cpp` 等處有 **151** 個相異 `RegScriptName("X.lua")` 字面值。
逐一比對檔案系統：

| 口徑 | 數字 | 指令 |
|---|---|---|
| 全 repo `.lua`（含 config / RobotPattern） | **719** | `find . -name '*.lua'` |
| `ServerResource/` 六個 region 的**相異檔名**聯集 | **91** | `basename` 去重 |
| `ServerResource/TW/`（TW 服務實際資料目錄） | **77** | `ls TW/*.lua` |
| 程式**引用**的相異檔名 | **151** | regex |
| **全 region 聯集後仍缺** | **70** | 集合差 |
| **TW 目錄缺** | **75** | 集合差 |

失蹤的核心檔包含 **`Item.lua`、`SetItem.lua`、`SkillData.lua`、`UnitTemplet.lua`、
`NPCTemplet.lua`、`NPCStat.lua`、`ExpTable.lua`、`Enum.lua`、`DungeonEnum.lua`、
`MapVillage.lua`**，以及全部 `Item_XX` / `ItemTrans_XX` / `StringFilter_XX` 多語系變體。

**四重確認不是漏看**：

| 檢驗 | 結果 |
|---|---|
| `find . -iname 'item.lua'`（不分大小寫、全 repo） | **0** |
| `git log --all --diff-filter=D --name-only -- '*/Item.lua'` | **空**（從未刪除 ⇒ 從未提交） |
| `.gitignore` 內容 | 只有 `/.svn`、`__pycache__/`、`*.pyc` ⇒ 非忽略 |
| `ScriptData/ItemTemplet.xlsm` 是否在 | **在** ⇒ 母表進了版控，**產物沒進** |

⇒ **`ServerResource/` 是一份「部分」的執行期快照。**
`Item.lua` 是 `ItemTemplet.xlsm` 經 `Lua생성`/`Gen Script` 匯出的產物（§10.3），
**產物沒進版控。**

#### (b) 🚨 舊文「100 個 Lua 檔案」沒有任何口徑能得出

77／91／151／719 —— **沒有一個是 100**。⇒ 憑空數字。

#### (c) 🚨 缺檔**不會**讓伺服器啟動失敗（移植時最容易誤判）

`SimLayer.h:22` `OPEN_SCRIPT_FILE` 巨集對 `OpenScriptFile()==false` 只做兩件事：
`START_LOG(cerr, ...)` + `AddFailScriptFileName(...)`。**不 return、不中止。**

`BaseServer.cpp:521-560` `OnServerReadyComplete()` 是 `m_vecFailScriptFileList`
**唯一的消費端**，而且只是**把清單串成信寄出去**：

```cpp
if( m_bScriptParsingErrReport == false ) return;
if( IsScriptParsingSuccess() == true )   return;
kPacket.m_wstrDesc = L"... 스크립트 파싱이 실패하였습니다! ...";
BOOST_TEST_FOREACH( ..., m_vecFailScriptFileList ) { kPacket.m_wstrDesc += ...; }
QueueingEventToMailManager( EMAIL_SEND_EMAIL_NOT, kPacket );
```

⇒ **缺 70 個資料檔 = 寄一封警告信，伺服器照常啟動、玩家照常登入。**
⚠️ 移植時若照原樣還原，會**靜默產生空資料表**。**建議改成 hard fail。**

#### (d) 🚨「27,704 群組」也是錯的：那是**列數**，相異只有 **450** 組

| 口徑 | 列數 | 相異 GroupID | 工具 |
|---|---|---|---|
| `DropTable3.xlsm` `DropGroup` | **27,703**（有值列） | **450** | `openpyxl` |
| `DropTable2.xls` `DropGroup` | **5,305**（不含表頭） | **251** | `xlrd` |

⇒ **一組佔多列**（每列一個 `ItemID`）。這與 R47「`SpecialAbility` 一 ID 90 列」
**是同一類錯誤：把 Excel 列數當記錄數。**

#### (e) 🚨 `DropTable*.xls*` 與 `DropTable.lua` **對不上**

| 檢驗 | 結果 |
|---|---|
| Excel 450 組中出現在 TW Lua 的 | **194**（43%） |
| TW Lua 489 組中 Excel 完全沒有的 | **295** |
| Excel GroupID 範圍 | **1…30,066** |
| TW Lua GroupID 範圍 | **1…503,020** |

⇒ **`DropTable*.xls*` 不是 `DropTable.lua` 的母表**（至少不是同一版）。
§10.3「匯出管線」章節**未揭露此缺口**：掉落表的 Excel↔Lua 之間
**沒有可驗證的對應關係**。

#### (f) 🚨 §14.3 的「5,306 群組」是舊版 Excel 列數

本文 §10.2 自己已裁定權威版是 `DropTable3.xlsm`，§14.3 卻用 `DropTable2.xls` 的
5,306 ⇒ **同卷內自相矛盾**。而執行期 `TW/DropTable.lua` 實測是 **489 組 / 1,594 筆**。

#### (g) 🚨 §14.4 的 `lua vs excel consistency` 測試寫不出來

`loadFromLua('Item.lua')` **必然失敗**（檔不存在）。而且
`ItemTemplet.xlsm`（14,928×118）與 `.xls`（3,984×103）**自己就不一致**
⇒ 這個測試的「預期值」沒有唯一答案。替代方案已寫入 §14.4。

#### (h) 交叉驗證

| 檢驗 | 結果 |
|---|---|
| `AddToGroup` 計數 ↔ R46 的 TW 1,594/489 | **完全吻合** ✅（口徑可重現） |
| Excel `nrows` 5,306 ↔ 文件 §10.1 | 吻合，但**語意是列數** ✅ |
| `DropTable3` `max_row` 27,704 ↔ 非空 GroupID 27,703 | 差 1 = 表頭 ✅ 自洽 |
| `m_vecFailScriptFileList` 全部出現處（4 處） | 只有 push/empty-check/迴圈 ⇒ 無 hard fail ✅ |
| `OPEN_SCRIPT_FILE` 巨集內容 ↔ `BaseServer.cpp:521` 消費端 | 兩者互相印證「只警告」✅ |

### 3.1p 輪次 50：`10_roadmap` 數字全表交叉對帳

對 `10_roadmap.md` §「關鍵數字」約 130 條逐條重測。
**方法論重點：本輪沒有任何一條「新錯誤」是工具算錯，全部是我自己的口徑錯**
—— 這正好是 R40 那條規則的反向案例（「不可預設工具對」不等於「工具一定錯」）。

#### (a) ✅ 完全吻合（工具可重現）

| 項目 | 文件值 | 我的獨立重測 | 判定 |
|---|---|---|---|
| `.dsn` 檔數 | 519 | `find -name '*.dsn'` = **519** | ✅ |
| 含明文 `PWD=` 的 `.dsn` | 519（全部） | `grep -rl 'PWD='` = **519** | ✅ |
| `.kom` 在 repo 內 | 0 | `find -iname '*.kom'` = **0** | ✅ |
| SQL Server 表 | 284（216+68） | `*.table.sql` = **284**（DB1 216 / DB2 68） | ✅ |
| SP | 395 + 132 | `*.proc.sql` = **527**（DB1 395 / DB2 132） | ✅ |
| SQL 函式 | 21 | `*.function.sql` = **21** | ✅ |
| `DECL_PACKET` 總數 | 2,090（活 1,688 / 死 402） | `count_packets.py` 逐字重現 | ✅ |
| `DECL_DATA` 總數 | 313（活 259 / 死 54） | 同上 | ✅ |
| technique 數 | 19 | `s_akTechniqueNames[]` 19 條 + `BOOST_STATIC_ASSERT(ARRAY_SIZE==RT_END)` | ✅ **編譯期保證** |
| `Quest` 列數 | 694（+815 子任務） | `QuestTable2.xlsx`：`Quest` 694 / `SubQuest` 815 | ✅ |
| `.fx` 3 個 / 1,647 行 | 1,647 | `X2Viewer/dat/System/FX/`：563+138+946 = **1,647** | ✅（範圍需指明，見 (c)） |

#### (b) 🔍 我自己算錯的兩次（記錄下來，避免重犯）

**第 1 次：`.fx` 以為文件錯。** 我用 `find -iname '*.fx'` 得 **11 個 / 3,685 行**，
一度判定「3 個 / 1,647 行」是錯的。實際上文件講的是
**`X2Viewer/dat/System/FX/` 那 3 個**（563+138+946 = 1,647 精確吻合）。
⇒ **錯在我沒有限定目錄範圍。** 文件只是沒寫明範圍，數字本身正確。

**第 2 次：`DECL_PACKET` 以為文件錯（2,064 vs 2,090）。** 原因是：

```python
# 我的寫法：用  匹配任何位置
len(re.findall(r'\bDECL_PACKET\s*\(', stripped))
# 工具的寫法：只認「行首」宣告（count_packets.py:60 t.startswith(...)）
```

⇒ 差異 26 筆是**巨集定義／其他上下文裡的 `DECL_PACKET` 字樣**，
不是宣告。**工具的口徑正確。**

🔑 **兩次都是「我沒先確認度量定義就下結論」**。
⇒ 對帳時**必須先讀工具的 `scan()` 實作**，不能只看它印出來的總數。

#### (c) 🚨 唯一需要補述的地方：`.fx` 有**兩份不一致的 `XRenderer.fx`**

| 檔案 | 行數 | technique 數 |
|---|---|---|
| `X2Viewer/dat/System/FX/XRenderer.fx` | 563 | **14** |
| `XFileCompare/Resource/System/FX/XRenderer.fx` | 532 | **12** |

`XFileCompare` 版少了 `BLACK_EDGE`／`COLOR_EDGE` 兩個 technique。
⇒ 「repo 內 `.fx` 有 14 個 technique」這句話**必須指明是哪一份**。
（已補進 `09_webgpu_client.md` §3.1.1。）

#### (d) 交叉驗證

| 檢驗 | 結果 |
|---|---|
| `count_packets.py` 的 2,090 ↔ 我自己重跑 `strip_comments` + 行首判定 | **2,090** ✅ |
| `527`（DB1 395 + DB2 132）↔ `find` 實際檔數 527 | ✅ |
| `284` ↔ DB1 216 + DB2 68 | ✅ |
| `1,647` ↔ 563+138+946 | ✅ 精確 |
| 19 ↔ `BOOST_STATIC_ASSERT` | ✅ 編譯期強制 |

### 3.1q 輪次 51：全 docs 的「檔案引用」系統性稽核 —— 並推翻我上一輪的結論

新增工具 `tools/audit_doc_file_refs.py`：抽出 12 份文件所有反引號 code span，
過濾出像檔案路徑的字串，逐一驗證存在性。

#### (a) 工具輸出（可重現）

```
OK         633
SKIP        25
PATTERN    108
BASE      1618
MISSING    253        （相異 110 個）
```

| 類別 | 意義 |
|---|---|
| `OK` | 路徑直接存在 |
| `SKIP` | 外部／產物路徑（`.kom`、`node_modules`、`D:\`） |
| `PATTERN` | 通配（`X2Lib/*.cpp`）或佔位符（`config_gs_<TAG>.lua`）—— **不是單一檔案** |
| `BASE` | 路徑不對但同名檔存在（EX：`BaseServer.cpp` → `KncWX2Server/Common/BaseServer.cpp`） |
| `MISSING` | 完全找不到 |

#### (b) 🚨🚨 **推翻輪次 49 的「70 個 Lua 失蹤」結論**

輪次 49 我斷定「70 個被引用的 Lua 在 repo 內**失蹤**」，並寫成「資料層重寫的最大阻塞」。
**這個結論是錯的。** 真相在 TW 服務的設定檔裡：

```lua
-- KncWX2Server/GameServer/config/TW/config_gs_TW_SERVICE.lua:96-97
SimLayer:AddPath( "C:\\ELS_Server\\ServerResource" ) -- server script
SimLayer:AddPath( "C:\\ELS_Server\\ClientScript" )   -- client script
```

**伺服器有一個「第二棵資料目錄」`ClientScript`**，靠 `KSimLayer::AddPath`
（`SimLayer.cpp:163-165`）→ `KAutoPath::AddPath`（`KAutoPath.cpp:5-8`）
加進 `g_vecAddPath`，再由 `KAutoPath` 建構時併入搜尋清單。

全 repo 的 config 裡共 **216 條 `AddPath(...) -- client script`**、**435 條 `AddPath`**
⇒ **「兩棵目錄樹」是設計常態，不是缺漏。**

| 口徑 | 數字 | 說明 |
|---|---|---|
| 程式引用相異 `.lua` | **151** | regex 抓 `"X.lua"` |
| 在 `ServerResource/`（六 region 聯集） | **81** | 本 repo 有的 |
| 須由 `ClientScript` 提供 | **70** | **不在本 repo，但也不是「遺失」** |

✅ **與 `00_overview.md` 的方向一致**：該處早寫「64 在 `ServerResource/`、36 由客戶端載入」
—— **方向完全正確，只是數字過時**。已更正為 **81／70**。

⚠️ **同時更正該處一個技術錯誤**：舊文說「由 `KAutoPath` 從客戶端的
`dat/Script`（**KOM 內**）載入」。但 `KAutoPath.cpp` **完全沒有 KOM 解包邏輯**，
它只是把**磁碟目錄**加進 `m_vecDirectory`。⇒ **`KAutoPath` 不從 KOM 讀任何東西。**

🔑 **我的方法錯誤**：輪次 49 我用「檔案不在 repo ⟹ 失蹤」這個推論，
**沒有先去 grep `AddPath`／`KAutoPath`**。這是**把「不在這個 repo」誤當成「不存在」**。
⇒ **新規則：斷言「檔案失蹤」前，必須先查它是否由某個 `AddPath`／搜尋路徑提供。**

#### (c) BASE 1,618 處：全是「省略目錄前綴」，**不是錯**

`BaseServer.cpp` → `KncWX2Server/Common/BaseServer.cpp`、
`ItemTemplet.xlsm` → `ScriptData/ItemTemplet.xlsm`、
`Always.h` → `KTDXLIB/Always.h` …

⇒ **文件習慣省略目錄**，這在文件寫作上是可接受的（且 §0 有給頂層結構）。
**不算缺陷**，但**重寫時若要自動比對，必須先做 basename 解析**。

#### (d) MISSING 110 個相異項的實際分類

| 類別 | 例子 | 判定 |
|---|---|---|
| **`ClientScript` 提供的表**（最大宗） | `Item.lua`(26)、`SkillData.lua`(14)、`NPCTemplet.lua`(10)、`UnitTemplet.lua`(9)、`NPCStat.lua`(7)、`SetItem.lua`(7)、`DungeonData.lua`(6)… | ✅ 正確敘述，只是不在本 repo |
| **Excel 內嵌 VBA 模組** | `Item.bas`(12)、`MakeStringTable.bas` | ✅ 正確（在 `vbaProject.bin` 內，見 R47） |
| **出貨版資產（明確標示）** | `data/general.ess`(9)、`UIEdge.tga`、`xxx.tga` | ✅ 正確（文件已寫「HK 出貨版」） |
| **KOM 內／外部工具產物** | `GameClient.exe`、`x2.exe.c`、`manifest-000.json` | ✅ 正確 |
| **少數真的有問題** | 見 (e) | ⚠️ |

#### (e) 唯一確認的實質問題：`04_assets.md` §7.2 的「範例」表未標示來源

`04_assets.md:857-868` 有一張「客戶端 Lua 分類」表，列出
`Config.lua`／`Enum.lua`／`SkillData.lua`／`Item.lua`… 等 **範例檔名**，
但**整段沒有寫「這些在 `ClientScript` 內」**。讀者會以為 repo 內有。
⇒ 已在該處補一行說明（見下方修正）。

#### (f) 交叉驗證

| 檢驗 | 結果 |
|---|---|
| 151 = 81 + 70 | ✅ 精確 |
| `ClientScript` 路徑 ↔ `00_overview.md` 的「客戶端 script」 | ✅ 同一概念 |
| `KAutoPath.cpp` 有無 KOM 解包 | **無**（只有 `GetCurrentDirectoryA` + `m_vecDirectory.push_back`）✅ |
| config 內 `AddPath` 216 條 client script ↔ 是否為常態 | ✅ 216/435 = 50% |
| `Item.bas` 在 `vbaProject.bin` ↔ R47 的 `olevba` 結果 | ✅ 吻合（33 模組） |

### 3.1s 輪次 53：`03` §1–§7 覆核 —— 3 項錯誤，其中 1 項是重大

§8 之前做過，§1–§7 從未系統覆核。本輪全部核完。

#### (a) ✅ 大量吻合（A 級）

| 節 | 斷言 | 實測 |
|---|---|---|
| §1.2 | 槽位 3,386／真實 ID 3,383／client 21..1324／server 1325..3385 | `expand_eventid.py` 逐字重現 ✅ |
| §1.2 | `ERM_JOIN_ROOM_REQ`=1,383、`DBE_GAME_SELECT_UNIT_REQ`=1,719 | ✅ |
| §1.3 | 客戶端 6 個前綴（`EGS_`1278/`ECH_`20/`ELG_`2/`ETR_`2/`ENX_`1/`ESG_`1 = 1,304） | 全部逐項吻合 ✅ |
| §1.3 | 伺服器 27 個前綴（`DBE_`744…`EVENT_`1 = 2,061） | **27 項全部吻合** ✅ |
| §2.1 | `PC_MASK`0xFF／`SC_MASK`0x0F00／`ST_MASK`0xF000 | `KncSend.h:91,101,106` ✅ |
| §2.3 | 7 個 `SC_*` 值（0x100…0x700） | `KncSend.h:94-100` ✅ |
| §2.4 | `KncSend.cpp:37` 的 `CompareServerLevel` + `PC_SERVER` 分支 | 逐字吻合 ✅ |
| §4.1 | `EGS_GOOD_JOB_1..5`=21–25、`CONNECT`=26/27、`GET_SERVER_SET_DATA`=52 | **全部逐值吻合** ✅ |
| §4.2 | `ECH_*` 20 個 | ✅ |
| §5.2 | 16 個 `NetError` 檔的條數 | `audit_net_errors.py` 0 項不符 ✅ |

#### (b) 🚨🚨 重大錯誤：TWHK **不載入** §5.2 那張表的任何一個檔案

§5.2 列了 16 個檔（都在 `KncWX2Server/Common/Neterror/`），並說 TWHK 是 1,406。
**但 TWHK 走的是另一條分支**：

```cpp
// KncWX2Server/Common/NetError.h:15-41
#ifdef SERV_SEPARATE_NET_ERROR
  #if defined( SERV_COUNTRY_TWHK )
    #include "NetError/NetError_def_TW.h"     // ← 這裡
  …
#else //SERV_SEPARATE_NET_ERROR
  #include "NetError_def.h"                    // ← TWHK 實際走這裡
#endif
```

**`SERV_SEPARATE_NET_ERROR` 只定義在 3 個檔**：
`ServerDefine_BR.h:856`、`ServerDefine_CN.h:347`、`ServerDefine_EU.h:235`
—— **TWHK 的定義處沒有它**。而 TWHK 是由
`ServerDefine.h:4599-4602` 的 `SERV_COUNTRY_TW`/`SERV_COUNTRY_HK` 推導來的。

| 檔案 | 條目 | 扣哨兵 | 大小 |
|---|---|---|---|
| **`Common/NetError_def.h`（TWHK 實際用）** | **1,367** | **1,366** | 287,913 B |
| `Common/Neterror/NetError_def.h`（EU 用） | 1,407 | 1,406 | 213,654 B |

⇒ **TWHK 的錯誤碼是 1,366 個，不是 1,406。差 40 個。**
§5.2 那 16 個檔對 TWHK 而言**全部是死路徑**。

🔑 **重寫必查**：`NetError` 條數取決於 `SERV_SEPARATE_NET_ERROR` × `SERV_COUNTRY_*` 的組合。
**只數 `Neterror/` 目錄會得到錯的答案。** 兩個同名檔差 74 KB。

#### (c) 🚨 §1.3 的 `EVENT_EVENTID_SENTINEL` 值寫錯（3383 → 3,385）

`EventID_Server.h` **本身沒有任何 `#include`**，是**獨立的 enum 檔**，
單獨展開時 SENTINEL 是第 2,061 條 ⇒ **區域值 2,060**。
三個檔靠 `Event.h:14-24` 的接續賦值串起來：

```cpp
enum ENUM_CLIENT_EVENT_ID { E_CLIENT_EVENT_ID_BEGIN = E_SYSTEM_EVENT_ID_END, #include "EventID_Client.h" };
enum ENUM_SERVER_EVENT_ID { E_SERVER_EVENT_ID_BEGIN = EGS_CLIENT_EVENT_ID_END, #include "EventID_Server.h" };
```

⇒ 絕對值 = 1,325 + 2,060 = **3,385**。§1.3 的「3383」是沒加前置偏移。

> ⚠️ **我自己也一度算出 2,060 並懷疑工具** —— 直到發現自己寫的展開器
> 少了「client 段佔 1,325 個槽」這個偏移。
> **這是同一輪裡我第 2 次懷疑工具、結果工具是對的。**

#### (d) 🚨 §4.4/§4.5 用了錯的口徑（751→744、514→509）

`tools/audit_event_scale.py` 印兩組數字，§4.4/§4.5 抓了「集合 1」：

| 集合 | `DBE_` | `ERM_` | 說明 |
|---|---|---|---|
| 集合 1：`_ENUM` **相異名** | **751** | **514** | ⚠️ 含 `//` 註解行 + 巨集定義行 |
| 權威：`expand_eventid.py` 展開 | **744** | **509** | ✅ 與 §1.3 一致 |

工具**自己的輸出就寫了**「⚠️ 這不是『槽位數』！」。
⇒ §4.4 與 §1.3 用不同口徑，**同卷自相矛盾**。已統一為 744／509。

#### (e) 交叉驗證

| 檢驗 | 結果 |
|---|---|
| 客戶端前綴 6 項總和 = 1,304 | ✅ |
| 伺服器前綴 27 項總和 = 2,061 | ✅ |
| `expand_eventid` 的 SENTINEL 3,385 ↔ 1,325+2,060 | ✅ |
| `KncSend.cpp:37` 是 `KncSend()` 定義行 | ✅ |
| `EGS_GOOD_JOB_1_REQ` 相對 0 + 21 = 21 ↔ 文件 21 | ✅ |
| `NetError` 兩份檔的 1,367/1,407 | 用工具同一個 `parse()` 邏輯獨立重跑 ✅ |

### 3.1t 輪次 54：`06` 客戶端卷覆核 —— 4 項錯誤（3 項源自「範圍界定」，1 項是更正未傳播）

#### (a) ✅ 大量吻合（A 級，工具可重跑）

| 節 | 斷言 | 實測 |
|---|---|---|
| §1.1 | `X2State*.h` 32 檔 | 32 ✅ |
| §1.1 | `switch` 區塊 21 個 `case XS_` / 21 個 `new CX2State*` | 兩者皆 21 ✅ |
| §1.1 | `X2_STATE` 列舉識別字 28（值 27） | 工具 28 ✅ |
| §1.1 | `InHouse3.h:486` 是 `//#define ELSWORD_NEW_BEGINNING` | ✅ |
| §2.2 | `InputData` 76 個 bool / 19 鍵 | 76 / 19 ✅ |
| §3.2 | `REACT_TYPE` 23 / `EXTRA_DAMAGE_TYPE` 112 / `HIT_TYPE` 55（生效 49） | 工具逐項吻合 ✅ |
| §3.3 | `DamageData` **103** 個資料成員 | 用 `_match_brace` 獨立重跑 = **103** ✅ |
| §8 | 客戶端 Lua 913 | 913 ✅ |

> 📌 §3.2 值得記一筆：`audit_client_scale.py` 對 `EXTRA_DAMAGE_TYPE` 印 **118**，
> 而 `audit_damage_enums.py` 印 **112**（正確求值 `#ifdef`）。
> **文件選了 112（權威工具）** —— 這是**正確的選擇**，與 R53 的 §4.4 剛好相反。
> 工具本身在輸出裡也寫了「權威值請看 audit_damage_enums.py」。

#### (b) 🚨 錯誤 1：`DamageData` 的範圍寫成 872-1522（正確 872-1331）

用「先剝註解 + 大括號配對」（本節自己說的正確方法）實測：

* `struct DamageData` 起於 **:872**、終於 **:1331**（`};`）。
* **:1334 起是另一個 struct `WayOfSwordConstTable`**（在 `#ifdef ELSWORD_WAY_OF_SWORD` 內）。
* **:1516 的 `m_DamageSoundName` 與 :1522 的 `};` 屬於 `WayOfSwordConstTable`。**

⇒ 原範圍 `872-1522` **跨進了第二個 struct**。

**但成員數 103 是對的** —— 因為工具的 `_match_brace` 會正確停在 1331，
範圍註解寫錯**不影響計算結果**，只影響讀者理解。已更正為 `872-1331`。

#### (c) 🚨 錯誤 2：「漏掉的 53 個成員」清單含 `m_DamageSoundName` —— 不屬於這個 struct

清單最後一項寫 `m_DamageSoundName[HIT_TYPE_COUNT][HITTED_TYPE_COUNT]`，
但它在 `WayOfSwordConstTable`（`:1516`）。**已從清單移除並加註。**

⚠️ **但「列舉位置不能刪」的結論仍成立** —— 只是**理由要改**：
約束 `HIT_TYPE_COUNT` 的是 `WayOfSwordConstTable::m_DamageSoundName`，不是 `DamageData`。

#### (d) 🚨 錯誤 3：`X2Main.cpp` 的行號（5164-5429 → 5162-5441）

`switch( stateID )` 實際在 **:5162**；對應的 `}` 在 **:5441**。
區塊共 **280 行**（文件寫「279 行」—— 差 1，可能只算到 `}` 之前）。
行號偏移不影響 21/21 的計數結果。

#### (e) 🔑 本輪的共通教訓

**兩個錯誤都是「範圍界定」錯，不是「計數方法」錯**：

| 錯誤 | 本質 |
|---|---|
| `872-1522` 跨到 `WayOfSwordConstTable` | 範圍尾端抓錯 |
| 清單含 `m_DamageSoundName` | 被錯誤範圍污染的成員 |

⇒ **寫「N 個成員」時，必須同時給出「用什麼方法界定 struct 邊界」**。
本節其實已經寫了正確方法（剝註解 + 配對），**但範圍數字沒跟著方法更新**。

#### (f) 交叉驗證

| 檢驗 | 結果 |
|---|---|
| `_match_brace` 停在 1331 ↔ 剝註解後手動配對 | 兩者都是 1331 ✅ |
| 103 成員 ↔ 用工具同一邏輯獨立重跑 | 103 ✅ |
| `m_DamageSoundName` 在 872-1331 內？ | **不在** ✅ |
| `WayOfSwordConstTable` 起於 1334 | ✅ |
| `X2_STATE` 28 識別字 ↔ 文件「27 值 + 1 共用」 | ✅ 自洽 |

### 3.1u 輪次 55：`07` 伺服器卷覆核 —— 3 項錯誤

#### (a) ✅ 大量吻合（A 級）

| 節 | 斷言 | 實測 |
|---|---|---|
| §0.1 | `EServerClass` 六個值（1..6） | `BaseServer.h:78-85` ✅ |
| §0.2 | `VERSION_ENUM` 四個值 | `BaseServer.h:64-72` ✅ |
| §0.2 | `VE_OPEN_TEST2` 受 `SERV_KR_OPEN_TEST2_VERSION` 控制 | 該巨集是 `//#define`（`ServerDefine.h:2649`）✅ |
| §1.1 | `KSimLayer::Run()` 在 `SimLayer.cpp:105` | 逐字吻合（`WaitForSingleObject(...,1)`）✅ |
| §1.2 | `KSimLayer::Tick()` 在 `:123` | 逐字吻合 ✅ |
| §1.2 | GameServer 追加 **16 個呼叫點**（14 Tick + 2 定時；7 不編譯 / 9 生效） | `audit_simlayer_ticks.py` 逐項吻合 ✅ |
| §3.3 | 6 個 FSM 的狀態數：3/9/4/5/5/3 | `_ENUM(S_*)` 計數完全吻合 ✅ |
| §6.1 | GameServer **149** 個 `.cpp` | `find -maxdepth 1` = 149 ✅（遞迴 152） |
| §2.2 | `KGSSimLayer::ShutDown` 在 `:1382+` | 實際 `:1383`，到 `:1556` ✅ |

> 📌 §3.3 值得記：我第一次用 `grep -oE "S_[A-Z_]+"` 抓到 `TradeFSM` 有 **6 個**狀態
> （多一個 `S_DEFENCE`），一度以為文件漏了。**實際上 `S_DEFENCE` 只出現在
> `//#ifdef SERV_TRADE_DDOS_DEFENCE` 這一行**（`TradeFSMState_def.h:14`），是註解。
> 改用 `_ENUM( S_* )` 精確計數後是 **5**，**文件正確**。

#### (b) 🚨 錯誤 1：§2.1 的 `PBCT_DB` —— R48 同一錯誤的殘留

§2.1 的啟動流程寫 `SimLayer:SetPublisherBillingConnectType(PBCT_DB)`。
**`config_gs_TW_SERVICE.lua:48` 實測是 `PBCT_UNUSUAL`**（`:49` 是 `SetCheckCouponByPublisher( true )`）。

> R48 已在 `05` §12.2 更正過**完全相同**的錯誤，但 `07` 這處沒同步。
> ⇒ **「更正未傳播」是第二次出現**（第一次是 R54 的 `REACT_TYPE`）。

逐行核對 `config_gs_TW_SERVICE.lua` 後，§2.1 列的 8 個設定項**只有 `PBCT_*` 這一項錯**，
其餘 7 項（`:6,:9,:12,:22,:28,:34,:35,:38`）全部吻合。

#### (c) 🚨 錯誤 2：§6.5 把 `ServerSNMaker` 列在 GlobalServer

| 目錄 | `ServerSNMaker` | `ServerSNManager` |
|---|---|---|
| `GlobalServer/` | ❌ **不存在** | ✅ |
| `ChannelServer/` | ✅ | ❌ |
| `GameServer/` | ✅ | ❌ |

⇒ GlobalServer 只有 `ServerSNManager`（管理端）；`Maker` 是 ChannelServer/GameServer 的產號器。

#### (d) 🚨 錯誤 3：§4.3 Proxy 表的「歸屬」兩項錯

| Proxy | 原文寫 | 實際 |
|---|---|---|
| `KCnProxy` | CenterServer | **`GameServer/`** |
| `KGSProxy` | LoginServer | **`GameClient/`** |

實測 `CenterServer/` 與 `LoginServer/` 的 `*Proxy*` 檔**只有 `tbbmalloc_proxy.dll`**（Intel TBB，無關）。
⇒ **被連線的伺服器自己不持有 Proxy**；Proxy 一律在**主動發起方**。

🔑 **錯誤根源**：表格第二欄「（某Server）」語意含糊 ——
是「這條連線通往哪個伺服器」還是「這個類別定義在哪」？已改成明確的「定義所在的目錄」。

#### (e) 交叉驗證

| 檢驗 | 結果 |
|---|---|
| `16 = 14 Tick + 2 定時` ↔ 工具逐項清單 | ✅ |
| `9 生效 + 7 不編譯 = 16` | ✅ |
| 6 個 FSM 狀態數 ↔ `_ENUM(S_*)` | ✅ 全部吻合 |
| `149` ↔ `find -maxdepth 1` | ✅ |
| `CenterServer`/`LoginServer` 無 Proxy | ✅ 兩處都只有 TBB |

### 3.1v 輪次 56：`02` 協定卷覆核 —— 1 項重大 + 1 項前輪遺漏

#### (a) ✅ 大量吻合（A 級，逐字對照原始碼）

| 節 | 斷言 | 實測 |
|---|---|---|
| §2 | 整數**大端**（`HTON_I16/I32`） | `ByteOrder.h:19-20` `HOST=LITTLE`/`NET=BIG` ⇒ 走 swap 分支 ✅ |
| §2 | `wchar_t` 單值**不做位元組序轉換** | 文件說明與 `WriteBytes` 一致 ✅ |
| §2 | 實務上皆 `tagging = false` | `ReadAndCheckTag` 在 `!m_tagsEnabled` 時**直接回 true、不讀 byte**（`Serializer.cpp:381-385`）；全 repo 的 `BeginWriting`/`BeginReading` **無一傳 `true`** ✅ |
| §3 | `wstring` 讀取檢查 `size % 2 != 0` → 失敗 | `Serializer.cpp:321-322` ✅ |
| §5 | `KEvent` 只有 **5 個 `Put`** | `Event.cpp:113-120` 逐字 ✅ |
| §5 | `KSerBuffer` 在 `len == 0` 時**不寫** `m_bCompress` | `SerBuffer.cpp:55-60` 逐字 ✅ |
| §5 | `UidType = __int64`（8 B）`KncUidType.h:3` | 兩份都存在 ✅ |
| §6 | `SpiType = unsigned short` | `SecureTypedef.h` ✅ |
| §6 | 6 個常數（AUTH/CRYPTO/IV/ICV/Block/MaxExtraPad）| `SecurityAssociation.h:24-63` 全部吻合 ✅ |
| §6 | `padBytes = 8 - ((payloadLen+1) % 8)`，範圍 1..8 | `SecureBuffer.cpp:396` 逐字 ✅ |
| §6 | `nRand = 0`、`GetRandomGenerator()` 被註解 | `SecureBuffer.cpp:400` 逐字 ✅ |
| §7 | `usPacketLen` 用**原生 LE**、無下界檢查 | `Session.cpp:31-40` 逐字 ✅ |
| §8 | `MAX_PACKET_SIZE = 32768`（16384/65536 註解） | `Overlapped.h:2-4` ✅ |
| §8 | 心跳 15,000 ms 僅 Proxy 端 | `Session.cpp:305-310` ✅ |
| §8 | zombie 60,000 ms | `Session.cpp:329`、`:350`（**兩處**）✅ |
| §8 | 「`usPacketLen > MAX_PACKET_SIZE` 是死碼」 | `Session.cpp:88` 是 `else if`，接在 `if(m_dwLeft>=usPacketLen)` 後 ⇒ 條件恆假 ✅ |
| 附錄A | TWHK 檔覆寫 **47** 個相異 `SERV_*` | 手算 + `audit_serv_flags.py` 都是 **47** ✅ |
| §13 | 892 這個數字 | 工具原文「742 無口徑支撐，最接近的是 892」✅ |

#### (b) 🚨🚨 重大錯誤：§13 的 `TWHK_2014_03` 旗標清單混入兩個非 TWHK 旗標

清單裡有 **`SERV_SEPARATE_NET_ERROR`** 與 **`SERV_UNITED_SERVER_EU`**：

| 旗標 | 定義處 | TWHK 有？ |
|---|---|---|
| `SERV_UNITED_SERVER_EU` | **只有** `ServerDefine_EU.h:80` | ❌ |
| `SERV_SEPARATE_NET_ERROR` | `_BR.h:856`、`_CN.h:347`、`_EU.h:235`、`_ID.h:276`、`_IN.h:174` | ❌ |

⇒ 已從清單移除。

🔗 **與 R53 交叉驗證**：R53 從 `NetError.h` 的分支推論「TWHK 不開
`SERV_SEPARATE_NET_ERROR`」；本輪從**旗標定義處**獨立驗證，**兩條路徑同一結論**。

🔑 **錯誤根源**：`TWHK_2014_03` 是**手寫的旗標集合**，不是從
`ServerDefine_TWHK.h` 抽取的。手抄清單會混入「看起來相關但屬於別國」的旗標。
**重寫時應由工具自動產生，不要手抄。**

#### (c) ⚠️ 前輪遺漏更正：`SERV_SEPARATE_NET_ERROR` 是 5 個檔，不是 3 個

R53 寫「只在 3 個檔（BR/CN/EU）」，實際 **5 個**（多了 `_ID.h:276`、`_IN.h:174`）。
**結論不變**（TWHK 仍不在其中），但數字已更正，`03` §5.2 同步。

#### (d) 🔑 本輪的計數陷阱（第 4 次同族）

驗證「47」時，`grep -oE "SERV_[A-Z0-9_]+"` 對 TWHK 檔得到 **75**
（連 `//#define` 註解行、`#undef`、`#ifdef` 引用都算）。
正確做法「只取未註解 `#define`」→ 49 行 → 去重 **47**
（重複 2 個：`SERV_NEW_ONE_PIECE_AVATAR_SLOT`、`SERV_REMOVE_SEAL_COUNT_DECREASE`）。

⇒ **同族陷阱第 4 次**（R47 `//_ENUM`、R53「集合 1」、R55 `S_DEFENCE`、R56 本項）：
**`grep` 字面值必然抓到註解，計數前必須剝註解。**

#### (e) 交叉驗證

| 檢驗 | 結果 |
|---|---|
| 47 ↔ 手算 ↔ `audit_serv_flags.py` | 三者一致 ✅ |
| TWHK 不開 `SERV_SEPARATE_NET_ERROR` ↔ R53 的 `NetError.h` 推論 | 兩路徑一致 ✅ |
| `MAX_PACKET_SIZE` 死碼 ↔ `else if` 位置 | ✅ |
| `tagging=false` ↔ `ReadAndCheckTag` 短路 | ✅ |

### 3.1w 輪次 57：`01` 架構卷覆核 —— 1 項錯誤（欄位名）+ 1 項重大遺漏

`01_architecture.md` 是總覽卷，大量引用他卷數字 —— 本輪驗證它**沒有**出現
`5,306`／`REACT_TYPE 24` 那類殘留（這點是好消息）。

#### (a) ✅ 全部吻合（A 級）

| 節 | 斷言 | 實測 |
|---|---|---|
| §1.2 | `SC_GAME 0x200`／`SC_CENTER 0x300`／mask `0xF00`／`ST_SAME_SERV_GROUP 0x1000` | 與 R53 驗證的 `KncSend.h` 一致 ✅ |
| §2.3 | `m_fConstElapsedTime = 1.0f/85.0f`（85 Hz） | `KTDXApp.cpp:333` ✅ |
| §2.3 | `P_LServerSimLayerTickLog_INS` | 3 個 `*LogDBThread.cpp` 都有 ✅ |
| §3.1 | `X2_STATE` 值 0–26（含 `XS_PVP_RESULT`=12 在 `DUNGEON_GAME` 之後） | `X2Main.h:756-790` **逐值吻合** ✅ |
| §5.2 | `FieldData.lua` `VMI_RUBEN` 的 9 個數字 | `NUM_X=4/NUM_Y=1/NUM_Z=1/SIZE 1500,800,1500/MIN 655,58,-682/MAX 4988,593,682` **全部逐字** ✅ |
| §5.3 | `KDYNAMIC_UNIT_USER_SYNC` 在 `X2UDPPacket.h:237` | ✅ |
| §5.3 | 16 個 bit 遮罩 `1<<0 … 1<<15` | **逐項一一對應** ✅ |
| §5.3 | 欄位型別（`m_usPosX/Z`=USHORT、`m_fNowHp/Mp`=float、`m_dwRelativePos`=DWORD…） | 全部吻合 ✅ |
| §5.4 | `count` 上限 255 | `X2FrameUDPPack.cpp:179` `< 255` ✅ |
| §5.4 | `dataSize` 最高位 = 壓縮旗標 `0x8000` | `:98`、`:201`、`:388` ✅ |
| §8 | 32,768 / 15 s / 173 KOM / 150 檔 | 與 `04`/`02` 的已驗值一致 ✅ |

#### (b) 🚨 錯誤：§2.1 的三個欄位名在 repo 內**完全不存在**

| 原寫 | 實際（`Event.h`） | 全 repo 命中數 |
|---|---|---|
| `m_kPerformerInfo` | **`m_kDestPerformer`**（`:101`） | **0** |
| `performerID` | **`m_dwPerformerID`**（`:43`） | **0** |
| `memberUID` | **`m_setUID`**（`:52`，`protected`） | **0** |

⇒ 若照本卷命名重寫，會與 `Event.cpp` 的 `SERIALIZE_DEFINE_PUT` 對不上。
`03_packets.md` §5 用的是**正確**名字 —— **本卷是唯一寫錯的地方**，典型的手抄漂移。

#### (c) 🆕 重大遺漏：bit 15（`RelativePos`）是**無條件生效**的

原始碼裡 bit 15 與 `m_dwRelativePos` 都被
`//#ifdef  X2OPTIMIZE_USER_USER_PUSH_PASS_SYNC` 包住，**看起來**是條件編譯。
但那兩個 `#ifdef` **前面都有 `//`**，而 `X2OPTIMIZE_USER_USER_PUSH_PASS_SYNC`
本身也是 `//#define`（`KTDXLIB/KTDX.h:289`）。

⇒ **`//#ifdef` 是註解、`#endif` 也是註解 ⇒ 中間程式碼永遠參與編譯。**
**16 個 bit 全部有效、`m_dwRelativePos` 一定存在。**

⚠️ 重寫時若把它當真的條件編譯而跳過，會少掉 bit 15 與 4 bytes 欄位。

#### (d) 🔑 同族陷阱第 5 次

| 輪次 | 陷阱 |
|---|---|
| R47 | `//_ENUM` 行數 vs 生效 `_ENUM` |
| R53 | `audit_event_scale` 的「集合 1」含 `//` 註解行 |
| R55 | `TradeFSM` 的 `S_DEFENCE` 只在 `//#ifdef` 行 |
| R56 | `grep SERV_*` 得 75，實際 47 |
| **R57** | **`//#ifdef … //#endif` 包住的程式碼是「無條件生效」** |

⇒ 這五次全部是同一件事：**`//#ifdef` 不是 `#ifdef`，它是註解。**
反過來說，**被 `//#ifdef` 包住的程式碼「一定」會編譯**，這比「不編譯」更容易誤判。

#### (e) 交叉驗證

| 檢驗 | 結果 |
|---|---|
| 三個錯誤欄位名全 repo 命中數 | 0 / 0 / 0 ✅ |
| §5.3 的 16 個 bit ↔ `eUnitUserSync_DataField_*` | 逐一對應 ✅ |
| `VMI_RUBEN` 9 個數字 ↔ `FieldData.lua:12-31` | 逐字 ✅ |
| `0x8000` 旗標 ↔ 讀取端 `bCompressed = (*pwSize & 0x8000) != 0`（`:388`） | ✅ |

### 3.1x 輪次 58：`08` 資料庫卷覆核 —— 2 項錯誤 + 1 項降級 + 1 項新發現

#### (a) 🚨 `g_szInvalidMark[]` 最後一個元素是 `♪`（U+266A），不是 `·`（U+00B7）

| 項目 | 文件原文 | 實測 `Odbc.cpp:1167` |
|---|---|---|
| 最後元素 | `L"\u00B7"` = `·` | **`L"♪"` = U+266A** |
| 個數 | 22 | **22** ✅（數量對、內容錯） |

逐行核對：`:1132`–`:1168` 共 27 行含 `L"…"`，**6 行被 `//` 註解**
（`~`:1142、`@`:1146、`-`:1152、`[`:1158、`]`:1159、`.`:1165），生效 **22** 個。

> ⚠️ 方法論陷阱（本輪親身踩到）：**最後一個元素沒有逗號**
> （`L"♪"` 後面直接是 `};`），所以 `re.findall(r'L"(.*?)",')` 會**漏掉它**，
> 讓計數變成 21。正則要寫成 `L"(.*?)"[,\s]` 才不會漏。

**兩個延伸發現**：
1. **`[` 與 `]` 是被 `//#ifdef SERV_INT_ONLY` 註解掉的**（`:1157-1159`）
   ——「`//#ifdef` 是註解」同族第 **6** 次（R47/R53/R55/R56/R57）。
     方括號在 SQL 字串裡本來就常見，移除它有實際風險。
2. **`♪` 這個元素的存在本身就是設計訊號**：玩家名字若含音符會被換成 `*`。
   這不是防注入，是**韓文環境的字集假設**。

使用處確認不是死碼：`CnLogDBThread.cpp:232`、`ChannelAccountDBThread.cpp:351,668`。

#### (b) 🚨 「31 個 `*DBThread.cpp`」是錯的 —— 31 是「含 `exec dbo` 的 `.cpp` 檔」

| 口徑 | 檔數 |
|---|---|
| 含 `exec dbo.` 的 `.cpp` | **31** |
| 其中符合 `*DBThread.cpp` | **25** |
| 其中符合 `*DBThread[0-9]*.cpp`（含 `DBThread2nd`） | **27** |

多出的 6 個：`GSGameDBThread2nd`、`GSLogDBThread2nd`、`DBConnectionManager`、
`StoredProcedure`、`GSGASHBillingThread`、`GameForgeBilling`。

#### (c) ⚠️ **B 級降級**：文件對「A 比 B 多 15 點」的解釋機制**已被證偽**

文件說差異來自「`exec dbo` 字串法會抓到巨集以外的手寫查詢
（如 `StoredProcedure.cpp`、`DBConnectionManager.cpp` 的直接 `exec`）」。

**實測反駁**：

| 檔 | `DO_QUERY` 次數 | `SQLExecDirect` |
|---|---|---|
| `StoredProcedure.cpp` | **12** | 0 |
| `DBConnectionManager.cpp` | **1** | 0 |
| `GSGASHBillingThread.cpp` | **7** | 0 |
| `GameForgeBilling.cpp` | **4** | 0 |

- **31 個含 `exec dbo` 的檔，沒有一個是「0 巨集」**。
- 全 repo `SQLExecDirect` 只出現在 3 個與 DBThread 無關的地方
  （`KncTools/…/KQuery.cpp`、`Common/ODBC/Odbc.cpp`、`X2ServerProtocol/Odbc.cpp`）；
  `SQLPrepare` 出現 **0** 次。

⇒ **本 repo 的 DB 呼叫幾乎 100% 走巨集**，所以「A 比 B 多 15 點」**不可能**來自手寫查詢。

🆕 **本輪找到的部分解釋：巨集家族不是 3 個，是 5 個。**

| 巨集 | 定義處 | `.cpp` 使用次數 |
|---|---|---|
| `DO_QUERY` | `Common/SubThread.h:86` | **1,828** |
| `DO_QUERY_NO_ARG` | `Common/SubThread.h:109` | **111** |
| `DO_QUERY_NO_PROFILE` | `Common/SubThread.h:124` | **111** |
| `DO_QUERY_DB_THREAD` | `Common/SubThread.h:145` | **0**（死巨集） |
| `DO_QUERY_ODBC` | `X2ServerProtocol/Odbc.h:17` | **0**（死巨集） |

文件 §3.10.2 標題寫「**三種**呼叫巨集（不是只有 `DO_QUERY`）」→ 實際**五種**。
（其中 2 個是死巨集，這點文件也沒說。）

**仍未定案**：`1,828 + 111 + 111 = 2,050` 與工具回報的 `1,987` 仍差 63。
差距最可能來自「同一行含多個巨集呼叫」或「`#ifdef` 死分支」，
**本輪不宣稱已定案**，維持 §3.9.1 對口徑 A 的 **B 級**標記
（原本的理由是「無工具可重跑」，現在多一條更強的理由：**解釋機制被證偽**）。

#### (d) 🆕 `檔名` ≠ `DATABASE=` —— 303 / 519（58.4%）不符

| 檔名 | 實際 `DATABASE=` |
|---|---|
| `Game01_CN_TJ01_SERVICE.dsn` | **`Game101`** |
| `Game01_CN_TJ02_SERVICE.dsn` | **`Game102`** |
| `Game01_CN_WH01_SERVICE.dsn` | **`Game10002`** |
| `Game01_CN_WH02_SERVICE.dsn` | **`Game05`** |
| `Game01_CN_ZR03_SERVICE.dsn` | **`Game03`** |
| `Game01_CN_ZR06_SERVICE.dsn` | **`Game06`** |
| `Game02_CN_INTERNAL.dsn` | **`Game06`** |

⇒ 遷移／排查時**必須讀 `DATABASE=` 行**，不可用檔名推斷連到哪個世界。

#### (e) ✅ `DATABASE=` 計數的三重口徑（文件 22/21 是對的，但推導少一層）

| 檢驗 | 結果 |
|---|---|
| `.dsn` 檔數 | **519** ✅ |
| 含 `PWD=` | **519** ✅（明文） |
| `DATABASE=` **原始字面值**種類 | **23**（不是 22） |
| 去尾隨空白、分大小寫 | **22** ✅ |
| 去尾隨空白 + 不分大小寫 | **21** ✅ |

`Game01` 有 **3 筆帶尾隨空格**（`Game01␣`），全是 `config/US/game02_US_INTERNAL.dsn`
（Center / Game / Login 三份）⇒ **先 trim 才得 22**。

#### (f) ✅ 全部吻合（A 級）

| 斷言 | 驗證 |
|---|---|
| `gup_create_unit` 的 15 個錯誤碼 `-1,-2,-3,-12…-21,-23,-222` | `.proc.sql` 逐項吻合 ✅ |
| `fnLevelToExp` Lv.0–75 | `WHEN` **76** 個；抽樣 7 值全中（2,000 / 2,020 / 7,500 / 827,200 / 1,208,200 / 177,810,200 / 1,865,394,200）✅ |
| 資料庫函式 **21** 個 | 全 repo `.function.sql` **恰 21** ✅ |
| 口徑 A 基線 2,007 點 / 1,194 名 / `P_` 778 / 31 檔 | `audit_sp_callers.py` 重跑一致 ✅ |
| 口徑 B 700 / 482；口徑 C 703 / 483 | 兩支工具重跑一致 ✅ |
| 口徑 C 的機制（SP 名在變數、參數 `+=` 追加） | `CnGameDBThread.cpp:447-452` 實例確認 ✅ |

#### (g) 交叉驗證

| 檢驗 | 結果 |
|---|---|
| `♪` 的 code point | Python 逐 byte 讀檔 → `0x266a`，非 `0x00b7` ✅ |
| 22 個生效元素 | 排除 6 個 `//` 行後重算 = 22 ✅ |
| 31 檔的分類 | 25 個 `*DBThread.cpp` + 2 個 `*2nd` + 4 個其他 ✅ |
| 巨集家族 5 個 | `grep -rhoE "#define +(DO_|NO_)"` → 5 個 `DO_QUERY*` ✅ |

### 3.2 資料庫（`08`）

| 斷言 | 值 | 等級 | 備註 |
|---|---|---|---|
| `exec dbo.*` 呼叫點 | 2,007 / 1,194 名 / **31 個檔案** | **A** | grep 可複現；`tools/audit_sp_callers.py`（輪次 27：檔數正確，但非全部 `*DBThread.cpp`） |
| TWHK 活呼叫點（`exec dbo` 字串法） | 715 / 489 名 | **B ↓** | ⚠️ **輪次 27 由 A 降 B**：原註「`tools/extract_sp_contracts.py`」**是錯的**，該工具輸出 703/483，全檔無 715/489。此組數字**沒有任何工具能重跑** |
| TWHK 活呼叫點（巨集法） | **703 / 483 名**（`extract_sp_contracts.py`）<br>**700 / 482 名**（`audit_sp_contracts.py`） | **A** | 兩支工具都實測可重跑，見 `08` §3.9.1 口徑表 |
| SP 定義覆蓋 | 53 / 489 = 10.8%（口徑 A）<br>53 / 482 = 11.0%（口徑 B） | **A**（分子）／**B**（分母） | 分子 53 兩口徑相同；分母沿用上述口徑 |
| `P_` 定義數 | 0 | **A** | 檔案清單可比對 |
| SP 參數可反推率 | 98.9%（695/703） | **A**（`tools/extract_sp_contracts.py` 可重跑；輪次 27 覆核無誤。註：`audit_sp_contracts.py` 的另一口徑為 700/482，兩者並存） |
| `SERV_ALL_RENEWAL_SP` 只 IN 開 | 是 | **A** | `ServerDefine_IN.h:199` |
| 交易 API 使用次數 | 0 | **A** | grep 可複現 |
| DB 執行緒數（TWHK） | GameServer 45 / Channel 23 / Center 25 / Login 25 / Global 8 | **A** | Lua 設定可讀 |
| `RemoveInvalidMark` 含空格 | 是 | **A** | 原始碼常數 |
| SQL Server 表數 | 291（DB1 220 + DB2 71） | **A** | `ls` 可複現 |
| **SP 本體邏輯** | — | **C** | **必須從執行中 DB 匯出（`08` §3.9.6）** |
| `DB_Backup/*` 內容 | TAPE 映像，不可讀 | **A**（「不可讀」這件事） | |

### 3.3 伺服器執行模型（`07`）

| 斷言 | 值 | 等級 |
|---|---|---|
| DB 佇列為管理器共用、無背壓 | 是 | **A** |
| `KSubThread` 輪詢 1 ms | 是 | **A** |
| `08S01` 重送同一句 SQL | 是 | **A** |
| `QUERY_BUFFER_SIZE` | 4,096（只記 log） | **A** |
| ODBC 字串讀取上限 | 511 wchar | **A** |
| `GSSimLayer` 呼叫點／TWHK 生效 | **16 呼叫／9 生效** | **A ↑**（輪次 24，`tools/audit_simlayer_ticks.py`；原 B 級「15/12」已修正） |
| 可執行檔 7 個 | — | **A** |

### 3.3b 全域計數（`00`）

| 斷言 | 值 | 等級 |
|---|---|---|
| `SERV_*` 巨集總數 | **892**（扣 `#undef` 後 836） | **A**（輪次 26，`tools/audit_serv_flags.py`；原 742 已推翻，無口徑支撐） |
| EventID 槽（`_ENUM` 生效行） | **3,386**（真實 ID 3,383） | **A**（`tools/expand_eventid.py`；輪次 40 修 regex bug 後；輪次 31 的 3,384 已作廢——當時用壞工具自洽驗證） |
| 　其中 `EGS_*` / `DBE_*` | **1,308** / **751** | **A**（同上；輪次 40 後不變，兩者皆未受 `_ENUM (` 空格 bug 影響） |
| 封包實作（`DECL_PACKET`） | **2,109** | **A**（同上） |
| 　其中 `EGS_*` / `DBE_*` | **928** / **499** | **A**（同上） |
| `X2Lib` 檔案數 | **312 `.h` / 292 `.cpp`**，930,461 行 | **A**（輪次 26；原 305/288） |
| `DataBase` 物件數 | Database1 216/395/21/5 + Database2 68/132/0/1 | **A**（輪次 26 補分庫口徑） |
| 專案數 | 29 | **A**（`.sln` 的 `Project(` 行數） |
| stored procedure 呼叫名稱 | 1,194 | **A** |

### 3.4 資產（`04`）

| 斷言 | 值 | 等級 |
|---|---|---|
| KOM 檔數 / 總量 / 各類副檔名數量 | 173 / 3.01 GB / … | **C（外部 repo）** |
| `KOM_FILE_COUNT` | 150 | **A**（`X2Lib/X2Main.cpp:783`；輪次 25 更正行號） |
| `HEADEROFFSET` = 72、magic 長度 52 | — | **B** |
| KOM 版本判斷（v0.3） | — | **B** |
| `data042.kom` 1,964 bytes / 11 成員 | — | **B**（單一取樣） |
| `.ess` 條目數 4,774 / 30,585 | — | **C** |
| repo 內 `.lua` 數 | **701**（排除 `luajitLib/`；含則 719） | **A**（輪次 25，`tools/audit_asset_counts.py`；原 308 已修正） |
| `L"*.lua"` 寬字串去重數 | 913（僅 `.cpp`）/ 914（含 `.h`） | **A**（輪次 25，口徑須註明） |
| `.lua` 互斥分割加總 | 465+137+40+35+24+18 = 719 | **A**（工具內 `assert` 強制成立） |
| `STR_ID_*` 30,536 | — | **A ↑**（輪次 24 重跑；grep 得 30,549，差 13 是 `enum STR_ID_DEF1..13` 這 13 個型別名，非字串 ID） |

### 3.5 遊戲資料（`05` / `06`）

| 斷言 | 值 | 等級 |
|---|---|---|
| `ItemTemplet.xlsm` 14,928×118 | — | **A**（openpyxl 可複現） |
| `SkillTable` 1,410 列 / 1,412 總列 | **1,410 有 ID**、1,412 含表頭 | **A** |
| 技能 × 等級 = 141 × 10 | — | **A** |
| `SKILL_ID` 新 490 / 舊 557，309 名不同 | **已更正**：實為新 521（客）/576（服）、舊 356（客）/417（服）；同平台值不同 204/202 | **A** |
| Excel ID 對舊版 131/141、新版 0/141 | — | **A** |
| `DropGroup` 27,704 | — | **A** |
| `SLV_MAX_LEVEL` = 30 vs Excel 10 級 | — | **A** |
| `HIT_TYPE` **55**（TWHK 生效 49）/ `REACT_TYPE` **23** / `EXTRA_DAMAGE_TYPE` **112** | — | **A ↑**（輪次 24，`tools/audit_damage_enums.py`；原 24/115 錯誤） |
| 客戶端 Lua 913 個 | — | **B** |

### 3.6 客戶端渲染（`09`）

| 斷言 | 值 | 等級 |
|---|---|---|
| `RT_END` = 19（`s_akTechniqueNames` 亦 19 筆，有 `BOOST_STATIC_ASSERT`） | — | **A** |
| 倉庫 `.fx` 定義 14 techniques | — | **A** |
| 全 repo `.fx` 檔數 | **11**（其中只有 1 個參與執行期，且不在 repo 內） | **A** |
| `KTDGManager` 的 render state 陣列數 | **13**（生效 state 84 條 / 註解 8 條） | **A ↑**（原標 B 級「13 presets」，數字對但語意錯） |
| 全 repo 同類 `KState` 陣列總數 | **34** | **A** |
| 隨機數表 32,000 `USHORT` | — | **A** |
| **執行期實際載入 `XRenderer.fx`（非 repo 的 `XSkinRenderer.fx`）** | `KTDGXRenderer.cpp:1156` `LoadDataFile(L"XRenderer.fx")`；`XSkinRenderer.fx` 的載入行**被註解掉**（`:1168`/`:1181`） | **A ↑**（原標 B 級） |
| C++ 要 19 個 technique、repo `.fx` 只有 14 個，缺的 5 個 | `ADD_CARTOON` / `ADD_CARTOON_BLACK_EDGE` / `ADD_CARTOON_COLOR_EDGE` / `CARTOON_FADE` / `CARTOON_FADE_NONTEX`（全是 blend state 相關） | **A**（`tools/audit_render_assertions.py`） |
| `akStates[]` 的 alpha test 設定 | 只開 `ALPHATESTENABLE`，**`ALPHAREF` / `ALPHAFUNC` 被註解掉** ⇒ 走 D3D 預設值 | **A** |

**輪次 19 修正的兩個 `09` 相關錯誤**：

| # | 先前寫的 | 實測 | 影響 |
|---|---|---|---|
| 17 | 「`KTDGManager` **13 presets**」（`11` §3.6） | 是 **13 個 render state 陣列**，不是 13 個材質預設。且 `09` 卷從未這樣寫——這是**轉述時產生的失真** | **中：語意錯誤，會讓重寫者去找不存在的「材質預設表」** |
| 18 | 求上述數量的正則 | `KState [a-zA-Z_]*\[\]` 只數到 **7**（`akRSICKTDXDeviceLayer0~5` 名稱結尾是數字）；正確為 `[A-Za-z_][A-Za-z0-9_]*` ⇒ **13**。同一個坑讓全 repo 少算成 **28**（正確 **34**） | **中：方法缺陷，會系統性少算名稱含數字的識別字** |

### 3.7 客戶端遊戲邏輯（`06`，輪次 32 全卷稽核）

工具：`tools/audit_client_scale.py`（64 項，47 項相符 / 17 項不符）。

| 斷言 | 舊值 | **實測** | 等級 | 判定 |
|---|---|---|---|---|
| `X2Lib` 前 10 大 header 行數 | — | 10/10 全符 | **A** | ✅ |
| `X2GameUnit.h` `virtual` 出現次數 | 201 | **201** | **A** | ✅（口徑須用 CP949 解碼，見下） |
| `X2UnitManager.h` `NUI_*` 唯一 | 1,869 | **1,899** | **A ↑** | ❌ 舊值少 30 |
| `X2_STATE` 列舉 | 「27 項」 | 原始碼 28 個識別字／27 個值 | **A** | ✅（語意要說清楚） |
| `switch` 的 `case XS_*` / `new CX2State*` | 21 / 21 | **21 / 21** | **A** | ✅ |
| `X2State*.h` 檔數 | 32 | **32** | **A** | ✅ |
| `struct InputData` bool 欄位 | 76（19 鍵 × 4 態） | **76 / 19** | **A** | ✅ |
| `struct DamageData` 成員數 | 「~50 欄位」 | **103** | **A ↑** | ❌ 低估一倍 |
| `MakeTableReference` 總呼叫 | 2,339 | **2,422** | **A ↑** | ❌ |
| `MakeTableReference` 唯一表名 | 1,964 | **2,044** | **A ↑** | ❌ |
| `L"…lua"` 唯一檔名（不剝註解、區分大小寫） | 913 | **913** | **A** | ✅ 但口徑要寫死 |
| 同上，**剝除註解** | — | **855** | **A** | 新增口徑：58 個只出現在註解裡 |
| 同上，**不區分大小寫** | — | **918** | **A** | 新增口徑 |
| `DLG_*` / `Config*` / 職業表 / 其他 | 681/37/5/190 | **681/37/5/190** | **A** | ✅ |
| `Config_<REGION>_<ENV>` 矩陣 | 37 | **37** | **A** | ✅（含 `Config_EU.lua` 等不規則命名） |
| `KTDXLIB/KTDGUI*.h` | 「40 個 GUI 類別」 | **20 個 `.h` / 22 個 `CKTDGUI*` 類別** | **A ↑** | ❌ 檔案數被當類別數 |
| §7 表格 18 個類別名 | 18 | **只有 9 個存在** | **A ↑** | ❌ **9 個名字全 repo 0 命中** |
| `UI_MENU_*` 唯一值 | 「~48」 | **36** | **A ↑** | ❌ |
| `HIT_TYPE` 55（TWHK 49）/ `REACT_TYPE` 23 / `EXTRA_DAMAGE_TYPE` 112 | — | **55/23/112** | **A** | ✅（`audit_damage_enums.py` 覆核一致） |
| `DAMAGE_TRIGGER_TYPE` 7 | 7 | **7** | **A** | ✅（需扣 `DTT_END` 與 4 個 `#ifdef` 關閉值） |

**最重要的一項（可移植到其他卷）**：

> 🪤 **`\b` 在 CP949 韓文旁會失效。** `X2GameUnit.h` 用 `latin-1` 讀可得到
> 201 個 `virtual`，但用 `cp949` 讀 + `\bvirtual\b` 只得 **200** ——
> Python 把韓文音節也算 word 字元，`\b` 因此在「韓文｜virtual」交界不成立。
> 必須改用 `(?<![A-Za-z0-9_])virtual(?![A-Za-z0-9_])`。
> 同理，用 `latin-1` 讀韓文檔會讓 `//` 的判斷錯位（`[0x5C,0xB0]` 之類的雙位元組
> 尾碼吃掉跳脫字元），實測 `NUI_*` 因此少算 30 個。
> ⇒ **本 repo 的 `.cpp/.h` 一律優先用 `cp949` 解碼**，不要用 `latin-1` 求方便。

---

## 4. 仍存在的「已知缺口」（需要外部資料才能補）

依影響排序：

1. **249 個 `P_*` SP 的本體**（`08` §3.9.6）
   ⇒ 需要執行中的 SQL Server，`sys.sql_modules` 匯出。
   **這是整個重寫最大的單一未知。**

   ~~部分緩解~~ ✅ **輪次 23**：`08` §3.10.8 已把 **430 個「無定義但有呼叫」的 SP
   契約全部反推出來**（`P_` 251 名 / 349 點、含 arity 分佈與完整對照表）。
   ⇒ **能做的都做了**：知道「誰呼叫、幾個參數、什麼順序」，
   可以**驗證匯出是否正確**、可以**先寫呼叫端的新實作**。
   ⇒ **不能**取代匯出：SP 內部邏輯、輸出欄位名、OUTPUT 參數型別仍然只有資料庫能回答。
   ⇒ 這條缺口因此從「完全未知」降級為「契約已知、實作未知」。

2. ~~554 個「有 struct 無 handler」的訊息語意~~ → **輪次 16 已解決**
   （`tools/audit_message_paths.py`：實際 2,651 個有活路徑、729 個真的無路徑）。
   仍待補：那 **637 個被 `#ifdef` 關掉的訊息**，需要**每個功能的政策關閉原因**
   （例如 `SERV_LOCAL_RANKING_SYSTEM` 是「2013-03-28 政策變更」），
   這在原始碼裡只有零星註解，完整清單需人工考據。

3. ~~405 處 `_CASE` 型別改綁的完整對照表~~ ✅ 已完成（輪次 22，410 個站點，見 `03` §8.1.5.2）
   ⇒ 工具已能列出，但**每一筆的商業理由**要人工判定
   （例如 `ERM_LEAVE_BATTLE_FIELD_FOR_PVP_GAME_START_REQ` → `KERM_LEAVE_ROOM_REQ`）。

4. **資產格式的「數量」層面**（`04` §1）
   ⇒ 需要 `kaze170/Els_HK_2014-03` repo 或遊戲安裝映像。
   格式**結構**已足夠重寫解析器，數量只影響容量規劃。

5. **`.kom` 內部的實際檔案清單**（KOM header 是 XML）
   ⇒ 同上。

6. **`RemoveInvalidMark` 在真實資料上的影響範圍**
   ⇒ 需要一份真實 DB dump，才能量化「有多少字串曾被 `*` 汙染」。

---

## 4.5 缺陷清單（輪次 35 汇总，**兩類嚴格分開**）

依使用者要求，把稽核過程中找到的問題分成**兩類**，不可混為一談：
**A 類 = 已證實錯誤**（有工具輸出、可重跑、已改文件）；
**B 類 = 無法證實／內部不一致**（有疑慮但 repo 不足以裁決，只能標記）。

### 4.5.1 A 類：已證實錯誤（共 105 項，全部已修正）

| # | 卷 | 位置 | 舊值 | **正確值** | 工具 | 錯誤性質 |
|---|---|---|---|---|---|---|
| 1 | `00` `03` `10` `11` | EventID 槽 | 3,448 | **3,384** | `expand_eventid.py` | 把「去重相異名」當「槽位」；含 165 行註解 + 巨集定義行 |
| 2 | `06` §7 | GUI 類別數 | 「40 個類別」 | **20 `.h` / 22 類別** | `audit_client_scale.py` | 檔案數被當類別數（40 = 20+20 個檔案） |
| 3 | `06` §7 | 類別表格 | 18 個名字 | **9 個**（其餘 9 個全 repo 0 命中） | 同上 | **整表是憑空生成的**，`CKTDGUIObject`/`TextBox`/`Tab`… 都不存在 |
| 4 | `06` §3.3 | `DamageData` 欄位 | 「~50」 | **103** | 同上 | 低估一倍；漏 `m_DamageSoundName[2D]` 等 53 個 |
| 5 | `06` §3.8.4 | `MakeTableReference` | 2,339 / 1,964 | **2,422 / 2,044** | 同上 | 「次數」與「唯一」混用；15 個前綴偏離量不等 |
| 6 | `06` §0 | `NUI_*` | 1,869 | **1,899** | 同上 | `latin-1` 解碼使 `//` 錯位，少算 30 |
| 7 | `06` §7 | `UI_MENU_*` | 「~48」 | **36** | 同上 | 概數未量測 |
| 8 | `10` §15 | 785 / 919 / 320 | 「客戶端封包」 | **序列化實作支數**（= 2,024） | `SERIALIZE_DEFINE_PUT` 計數 | 數字對，**度量名錯**；連帶 5 處描述 |
| 9 | `03` §8.2 | `typedef` | 415 / 191 種 | **417 / 410 / 192** | 輪次 24 全量 | 輪次 24 只改了一處，另 4 處漏改 |
| 10 | `03` §8.4 | 具名型別總數 | 2,362 | **2,364**（相異 2,357） | 同上 | 由 #9 傳導 |
| 11 | `03` §8.4 | 不同佈局 | 2,138 | **2,139** | 同上 | 由 #9 傳導 |
| 12 | `10` §15 | `785（728 EGS_*）` | 728 | **無此口徑** | — | 728 在輪次 26 已被推翻，速查表未同步 |
| 13 | `08` §3.9.4 | `%s` 分佈 | 507 | **623**（消毒 491） | — | 內部自洽（相加 = 507）但整體錯誤 |
| 14 | `08` §3.10.3 | `NO_PROFILE` | 90 | **88** | — | 嚴格口徑 |
| 15 | `08` §3.9.1 | 表定義檔 | 291（220+71） | **284（216+68）** | 逐檔 `CREATE TABLE` | 逐檔解析推翻了 `ls` 估算 |
| 16 | `00` | `SERV_*` | 742 | **892**（扣 `#undef` 836） | `audit_serv_flags.py` | 742 無任何口徑可得 |
| 17 | `03` §4.4 | `DBE_*` | 744 | **751** | `audit_event_scale.py` | 744 是 `EGS_` 的數被**錯位**貼過來；原分項相加僅 264 |
| 18 | `03` §4.5 | `ERM_*` | 509 | **514** | 同上 | |
| 19 | `06` §3.2 | `REACT_TYPE` / `EXTRA_DAMAGE_TYPE` | 24 / 115 | **23 / 112** | `audit_damage_enums.py` | |
| 20 | `07` §1.2 | `GSSimLayer` | 15 / 12 | **16 / 9** | `audit_simlayer_ticks.py` | 2 個誤判 |
| 21 | `02` §6.2 | `SpiType` 4 B | 4 B | **2 B** | `audit_render_assertions.py` 等 | 傳導：最小封包 60→58 B |
| 22 | `02` | `SerializeTag` 25 | 25 | **27** | — | `eTAG_LAST` 不算但漏 2 個 |
| 23 | `04` §7 | `.lua` / `config` / 其他 | 308 / 90 / 190 | **701 / 137 / 195** | `audit_asset_counts.py` | |
| 24 | `05` §10 | `NewSkillTreeTable` / `.mdb` | 16 / 6 | **15 / 8** | `audit_excel_dims.py` | |
| 25 | `03` §8.1 | 同檔重複 `DECL_PACKET` | 17 組 | **15 組**（活） | `audit_dup_decl.py` | 口徑未定義；17 對不上任一算法 |
| 26 | `07` §5.1.1 | `PC_*` 常數數 | 37 | **38** | `KncSend.h` 逐值 | 少 1，且 10 個用通配字串無法搜尋 |
| 27 | `03` §2.3 | `SC_*` 表標「完整」 | 只有 `SC_*` | 缺 **`ST_*` 整層** | `expand_performer_id.py` | §2.1 位元圖有 3 層、表格只有 2 層 |
| 28 | `03` §5.3 | `ERR_ACCOUNT_BLOCK` | `03,02,04,01` | **`00,03,02,04,01`** | `audit_net_errors.py` | 漏列 `BLOCK_00` |
| 29 | `03` §3.7 | `KUnitInfo` TWHK 欄位數 | 47 | **57** | `audit_struct_layout.py` | 漏 10 個在 TWHK 全開的欄位 ⇒ 序列化尾端錯位 |
| 30 | `03` §3.5 | `KUnitSkillData` 欄位數 | 8 | **9** | `audit_struct_layout.py` | 漏 `m_nTheNumberOfSkillPagesAvailable` |
| 31 | `03` §3.11 | `SERV_PRIVATE_IP_SERVER_NETWORKING` | 「開」 | **「關」** | `audit_struct_layout.py --traps` | `KServerInfo` 實際是單一 `m_wstrIP` |
| 32 | `03` §2.4 | `iEval < 0` 的處理 | 「`KActorManager` 佇列，下一 tick」 | **沿 trace 回退上一跳** | `KncSend.cpp:37-180` 逐行 | 原文漏掉「`PC_USER` 拒絕 / 無 trace 丟棄」兩道防護 |
| 33 | `03` §2.4 | 同層 DB `case` 數 | 13 | **15** | `KncSend.cpp:61-80` | 少算 `PC_PUBLISHER_AUTH_DB`、`PC_SCRIPT_DB` |
| 34 | `03` §5.2 | 在地化字串數 | 各 1,407 | **各 1,406** | `audit_net_errors.py` | 哨兵 `ERR_SENTINEL` 無字串 |
| 35 | `03` §8.4.4 | 跨檔同名宣告 | **6** | **3** | `audit_packet_shadow.py` | 6 對不上任何口徑 |
| 36 | `03` §8.4.4 / §6 | 同檔重複宣告 | **17** | **15** | `audit_dup_decl.py` | 已在 §8.1.8 詳述 |
| 37 | `03` §8.2 | `typedef` 宣告數 | **417** | **427 / 325（活）** | `audit_typedefs.py` | 417 是混合口徑 |
| 38 | `03` §8.2 | 相異名稱 / 指向型別 | 410 / 192 | **422 / 206（全部）** | `audit_typedefs.py` | 重現不出來 |
| 39 | `03` §8.2 | 「要搬 417 個」 | 417 | **323** | `audit_typedefs.py` | 多搬 94 個 |
| 40 | `03` §8.2.1 | 同名重複 / 不同型別 | 7 組 / 1 組 | **3 組（同 profile 全活）/ 2 組** | `audit_typedefs.py --live` | 7 含塊註解 |
| 41 | `03` §8.2.1 | `KPacketOK` 別名 | 142 | **141 / 126（活）** | `audit_typedefs.py` | 142 非任何口徑 |
| 42 | 全卷 | EventID 槽位 | **3,384** | **3,386** | `expand_eventid.py`（已修 bug） | 工具 regex 漏 `_ENUM ( X )` |
| 43 | 全卷 | 真實訊息 ID | **3,381** | **3,383** | 同上 | 連帶 |
| 44 | `03` §1.2 | `EventID_Client.h` 條目 | **1,153** | **1,304** | 同上 | 漏 Global 展開 + 空格形式 |
| 45 | `03` §1.2 | `EventID_Server.h` 條目 | **1,735** | **2,061** | 同上 | 同上 |
| 46 | `03` §1.2.2 | `EGS_CLIENT_EVENT_ID_END` | 1,322 | **1,324** | 同上 | |
| 47 | `03` §8.3 | `//_ENUM` 數 | **164** | **172 行 / 170 相異 / 61 真死** | `expand_eventid.py` | 三個都可重現，164 不行 |
| 48 | `05` §2 | 「36 個從客戶端載入」的清單 | 實列 **49 個** | **36 個** | `RegScriptName` 全量比對 | 多列的 13 個走 `LoadingTimer` 路徑 |
| 49 | `06` §3.8.1 | `SKILL_ID` NEW 名稱數 | **490** | **521（客）/ 576（服）** | `gcc -E` 求值（見 §3.1i） | 漏 `#else` 後共用尾段 86 名 |
| 50 | `06` §3.8.1 | `SKILL_ID` OLD 名稱數 | **557** | **356（客）/ 417（服）** | 同上 | 舊值把兩分支全算進去 |
| 51 | `06` §3.8.1 | 「309 名數值不同」 | **309** | **204（客）/ 202（服）** | 同上 | 309 是假想口徑，不可用 |
| 52 | `05` §6 | `Item` 欄名 `ITEMTYPE_CODE` / `EQIPTYPE_CODE` | **`ITEMTYPE_C` / `EQIPTYPE_C`** | `xlrd` 讀表頭 | 全檔 9 個 `_C` 欄位，無 `CODE` |
| 53 | `05` §6 | `FO_` 「Elsword、Lena、Aisha、Raven…」 | **恰好 4 角色 12 欄**（無 Eve） | 同上 | `.xlsm` 才有 5 角色 15 欄 |
| 54 | `05` §6 | `AttribEnchantItem` 欄名 `..._CODE` | **`ExtraDamageType_C`** | 同上 | |
| 55 | `05` §6 | 「`Rate = 0.05`、`Time = 10`」當統一值 | **`Rate` 9 種值；`Time` 0/10/13，其中 12 列為 0** | `xlrd` 全欄計數 | 會造成行為回歸的誤讀 |
| 56 | `05` §6 | 整節引用最舊的 `ItemTemplet.xls`（103 欄） | 權威為 **`.xlsm` 118 欄**；共有僅 79 欄 | 兩版表頭 diff | 版本錯置，已加版本警告 |
| 57 | `05` §7 | `Condition Item Quant` | **`Condition Item Quantity`** | `xlrd` 讀表頭 | |
| 58 | `05` §7 | `Clear Type` 含 **`DUNGEON_CLEAR`** | **該值不存在**；實為 11 種且無此名 | 815 列全量統計 + 列舉比對 | 另 `ITEM_COLLECT` 實為 `ITEM_COLLECTION` |
| 59 | `05` §8.4 / `04` §6.1 | 格式字元表標 `KTDXStringLoader.cpp`（6 個） | 活版本是 **`KTDXStringTable.cpp`（15 個 `case`）** | `grep "case '"` + 使用處搜尋 | 死類別全 repo 0 使用處 |
| 60 | `05` §8.4 | 範例 `1672`=「角色獲得 @1」、`1641`=「@1個 @2個物品」 | 實為 **`크르르륵!!`** / **`크하하하핫핫핫!!`** | `General.ess` 逐條解碼 | 註解是舊版殘留 |
| 61 | `04` §6.1 | 「同一名稱計數 30,548 次 …… 重複 12 個」 | 30,548 是**字串出現次數**；12 是**別名行引用**，非 12 個重複名稱 | `grep -o` + `uniq -d` | 30,548 − 12 = 30,536 |
| 62 | `05` §8.3 | `def1–def12` 各 2,501、`def13` 536 | **def1 2,501、def2–12 各 2,500、def13 535** | `grep -c` 逐檔 | 合計 30,536 正確 |
| 63 | `05` §8.2 / `04` §6.1 | `data/general.ess` 30,585 當可驗證值 | **該檔不在 repo**（`find` 只有 1 個 `.ess`） | `find . -iname "*.ess"` | 應降為 **C 級** |
| 64 | `05` §8.2 | TS 片段有 UTF-8 分支 + `filter(no-op)` | 原始碼**只有 UTF-16LE**；且缺「索引不符丟棄」行為 | 讀 `LoadStringTable` | 已改為忠實版 |
| 65 | `05` §9.2 | 「每個群組總和恰好 100.0，無一例外」 | 浮點誤差真實存在：**99.99999999999986 … 100.00000000000024** | `double` 累加全 508 組 | 正好解釋 `AddCase` 的 100.000001 容差 |
| 66 | `05` §9.1 | 註冊 **6 個** Lua | **實為 7 個**（漏 `NpcExpTable.lua`、`PaymentItemTable.lua`） | `grep RegScriptName` + 行號 | |
| 67 | `05` §9.1 | `FieldBonusDrop.lua` 屬 `KDropTable` | **不屬**；由 `CXSLBattleFieldManager`（`CnSimLayer.cpp:481`）載入 | 同上 | 混淆兩個載入者 |
| 68 | `05` §9.3 | 移植版分母 `2147483646` | 應為 **`2147483645`**（`max−min`） | boost 值域 `[1, M-1]` | 邊界判定會翻轉 |
| 69 | `05` §9 | 未提 `DropTable.lua` 有 6 份國別版 | **6 份**；**TW 只有 1,594 筆/489 組**（頂層 2,523/508） | `find` + 全量解析 | 可能導致國別資料錯置 |
| 70 | `05` §10.4 | 欄位代號到 **`DH1`（第 112 欄）** | **`DK1`（第 115 欄）** | `olevba` 解 `Item.bas` | |
| 71 | `05` §10.4 | 跳號清單 `E1/F1/O1/P1/Q1/AJ1…DH1` | 這些**全都有用到**；真正跳號是 `U/AA/AU/BD/BI/BL/BO/BS/BV/CN/DJ`（11 個） | `grep` 逐項 | 清單被誤標成跳號 |
| 72 | `05` §10.4 | 欄位數（未給總數） | **104 個**（靜態 86 + 動態拼接 18） | 讀 `str`/`str2` 陣列 | 純文字 grep 看不到 18 個 |
| 73 | `05` §10.4 | 只有 1 個硬寫死排除（`EP_QUICK_SLOT`） | **6 個**（`UT_NONE`/`UC_ANYONE`/`UNIT_TYPE UT_NONE`/`UC_NONE`/`SPT_GP`/`EP_QUICK_SLOT`） | 同上 | 預設值是非零列舉 |
| 74 | `05` §11 | 驗證點「`ID` 唯一」可行 | `SpecialAbility` **不成立**（500/1000 各 90 列；1,331 列空白） | `xlrd` 全量 | 需改為兩層鍵 |
| 75 | `05` §11 | 驗證點「`Option` → `SpecialAbility.ID` 可解析」可行 | **28 個孤兒 ID**（30005–30155 間隔 5），兩版都缺 | `xlrd` + `openpyxl` | 必須降級為警告 |
| 76 | `05` §12.2 | `PBCT_DB` + `SetCheckCouponByPublisher(false)` | `TW_SERVICE` 實為 **`PBCT_UNUSUAL` + `true`** | 讀 5 個 config 全比對 | 舊值來自 `HK_SERVICE`，兩檔混用 |
| 77 | `05` §12.2 | 啟動流程 5 步 | **漏 `KSimLayer::Begin()`**（`BaseServer.cpp:393`） | 讀 `BaseServer.cpp:389-405` | 只移植 `Init()` 不會啟動模擬層 |
| 78 | `05` §12.1 | 只提 `config_gs.ini` | 其餘 4 server 是 `config_cn/lg/ch/gb.ini`，版本欄位全是 **`가나다`** 佔位值 | `ls` + 逐檔讀 | 拿別人的 config 當版本來源會拿到垃圾 |
| 79 | `05` §12 | `<REGION>` 暗示 3 個（含 HK） | 實為 **6 個**；**`HK` 不是目錄**，是 `TW/` 內的檔名後綴 | `find -type d -name HK` = 0 | 導航陷阱 |
| 80 | `05` §14.1 | 「100 個 Lua 檔案全部保留」 | 77（TW）/91（聯集）/151（引用）/719（全 repo），**無一為 100** | `find` + `ls` + regex | 憑空數字 |
| 81 | `05` §14.3 | 「掉落查詢（5,306 群組）」 | **5,306 是 `DropTable2.xls` 列數**；TW Lua 為 **489 組** | `xlrd` + `AddToGroup` 計數 | 同卷自相矛盾（§10.2 已裁定權威是 `DropTable3`） |
| 82 | `05` §10.2 | 「`DropGroup` 27,704」（暗示組數） | **27,703 列／相異僅 450 組** | `openpyxl` `len(set(GroupID))` | 列數≠記錄數（同 R47 `SpecialAbility`） |
| 83 | `05` §10.3 | 暗示 Excel 是 Lua 的母表 | Excel 450 組僅 **194** 組出現在 TW Lua；TW 有 **295** 組 Excel 沒有 | 集合比對 | 母表關係**未證實** |
| 84 | `05` §14.1 | 「所有 ID 數值凍結」隱含可取 | **`Item.lua` 等 70 檔不存在**，道具 ID 只能從 Excel 反推 | 四重確認 | 重寫前提不成立 |
| 85 | `05` §14.4 | CI 測試 `lua vs excel consistency` | `Item.lua` 不存在 ⇒ **測試必然失敗** | 檔案存在性 | 且兩份 Excel 自己就不一致 |
| 86 | `05` §14（整節） | 未提「缺檔不影響啟動」 | `OPEN_SCRIPT_FILE` 只印 log + 寄警告信，**伺服器照常啟動** | `SimLayer.h:22` + `BaseServer.cpp:521-560` | 靜默空表是最難除錯的狀態 |
| 87 | `00` §7 | 「100 個 `RegScriptName` 註冊；64 在 `ServerResource/`、36 從 KOM 載入」 | **151** 個引用；**81** 在 `ServerResource/`、**70** 由 `ClientScript` 目錄提供 | regex + `AddPath` grep | 數字過時 + 機制描述錯 |
| 88 | `00` §7 | 「`KAutoPath` 從客戶端的 `dat/Script`（**KOM 內**）載入」 | `KAutoPath.cpp` **無任何 KOM 解包**，只把磁碟目錄加入搜尋清單 | 讀 `KAutoPath.cpp:5-60` | 機制誤述 |
| 89 | `05` §14.0(b)（輪次 49 我自己寫的） | 「70 個 Lua **失蹤**、重寫最大阻塞」 | 實際由 `SimLayer:AddPath("...\ClientScript")` 提供，**設計常態** | `config_gs_TW_SERVICE.lua:96-97` | **我自己的誤判，已推翻並改寫** |
| 90 | `04` §2.1（輪次 52 我自己的誤判） | 曾用 `MASSFILE_HEADER`（`char[50]`）斷言「header 是 60 不是 72」 | 真 v0.3 在 `X2Patcher/kom.cpp:381` 用 `char magicword[52]`；`[50]` 那個是 **v0.1/0.2** | `kom.cpp:381,419-424` | 同名結構跨版本，**文件本來就對** |
| 91 | `03` §5.2（整節） | TWHK 的 `NetError` 是 1,406 條（16 個 `Neterror/` 檔） | TWHK **不開** `SERV_SEPARATE_NET_ERROR` ⇒ 實際用 `Common/NetError_def.h`，**1,366** 條 | `NetError.h:15-41` + 3 個 `ServerDefine_*.h` | 16 個檔對 TWHK 全是死路徑，差 40 條 |
| 92 | `03` §1.3 | `EVENT_EVENTID_SENTINEL` 值 **3383** | **3,385**（= 1,325 + 2,060；單檔展開只得區域值） | `Event.h:14-24` 接續賦值 | 漏加 client 段前置偏移 |
| 93 | `03` §4.4/§4.5 | `DBE_` 751／`ERM_` 514 | **744／509**（751/514 是含 `//` 註解行的「集合 1」） | `audit_event_scale.py` 雙口徑 | 與 §1.3 自相矛盾 |
| 94 | `10` §關鍵數字、§6 | `REACT_TYPE` 24／`EXTRA_DAMAGE_TYPE` 115 | **23／112**（`06` §3.2 輪次 24 已更正，roadmap 沒跟上） | `audit_damage_enums.py` | 更正未傳播 |
| 95 | `06` §3.3 | `DamageData` 範圍 `872-1522` | **872-1331**；1522 屬 `WayOfSwordConstTable` | 剝註解 + 大括號配對 | 範圍跨到第二個 struct |
| 96 | `06` §3.3 | 「漏掉的 53 個成員」含 `m_DamageSoundName` | 該成員屬 `WayOfSwordConstTable:1516`，**不在 `DamageData`** | 同上 | `HIT_TYPE_COUNT` 約束來源要改寫 |
| 97 | `06` §1.1 | `X2Main.cpp:5164-5429`（279 行） | **:5162-5441**（280 行） | `grep -n "switch( stateID )"` | 行號偏移，不影響 21/21 |
| 98 | `07` §2.1 | `SetPublisherBillingConnectType(PBCT_DB)` | **`PBCT_UNUSUAL`**（`config_gs_TW_SERVICE.lua:48`） | 逐行核對 | R48 同錯誤殘留，**更正未傳播第 2 次** |
| 99 | `07` §6.5 | `ServerSNMaker` 列在 GlobalServer | 只在 `ChannelServer`/`GameServer`；GlobalServer 只有 `ServerSNManager` | `ls` + `find` | 近名檔案歸屬錯 |
| 100 | `07` §4.3 | `KCnProxy`→CenterServer、`KGSProxy`→LoginServer | 實際 `GameServer/`、`GameClient/`；兩台「被連線」的伺服器無任何 Proxy | `ls */*Proxy*` | 欄位語意含糊導致誤讀 |
| 101 | `02` §13 | `TWHK_2014_03` 清單含 `SERV_SEPARATE_NET_ERROR`、`SERV_UNITED_SERVER_EU` | 兩者 TWHK **都沒有**（EU 專屬 / BR·CN·EU·ID·IN 專屬） | `grep define` 各 `ServerDefine_*.h` | 手抄旗標清單混入別國旗標 |
| 102 | `03` §5.2（R53 我自己寫的） | 「`SERV_SEPARATE_NET_ERROR` 只在 3 個檔」 | 實際 **5 個**（含 `_ID.h:276`、`_IN.h:174`） | 全 repo `grep define` | 結論不變，數字更正 |
| 103 | `01` §2.1 | `KPerformerInfo` 欄位 `performerID`／`memberUID`；`KEvent` 成員 `m_kPerformerInfo` | 實為 `m_dwPerformerID`／`m_setUID`／`m_kDestPerformer`；**三個舊名全 repo 命中 0** | `Event.h:43,52,101` | 手抄漂移，與 `Event.cpp` 對不上 |
| 104 | `08` §3.9.5 | `g_szInvalidMark[]` 最後一個元素 `L"\\u00B7"`（`·`） | 實為 **`L"♪"`（U+266A）**；個數 22 正確但內容錯 | `Odbc.cpp:1167` | 逐 byte 確認 `0x266a`；正則漏抓「無逗號的最後元素」一度誤算 21 |
| 105 | `08` §3.9 開頭 | 「把 **31 個 `*DBThread.cpp`** 裡的 `exec dbo`」 | 31 是「含 `exec dbo` 的 `.cpp`」；真正 `*DBThread.cpp` 只有 **25**（含 `2nd` 為 27） | `grep -rlE "exec +dbo\."` + 檔名分類 | 4 個非 DBThread 檔：`DBConnectionManager`/`StoredProcedure`/`GSGASHBillingThread`/`GameForgeBilling` |

### 4.5.2 B 類：無法證實／內部不一致（共 15 項，**未改動，僅標記**）

| # | 位置 | 問題 | 為何無法裁決 | 建議處置 |
|---|---|---|---|---|
| 1 | `03` §8.4 `DECL_DATA` **286** | 與任何口徑都對不上（全 repo 369 / 6 標頭 313 / 活 259） | 找不到能產生 286 的統計方式 | **不要引用**；需要時重數並改口徑 |
| 2 | `08` §3.9.1 活呼叫 **715 / 489** | 與 `audit_sp_exec_profile.py` 的 **705 / 485** 差 10/4 | 輪次 29 窮舉 7 種假設全不成立 | 標 **B 級**；引用時附工具名 |
| 3 | `10` §15 **715 / 489** | 同上 | 同上 | 已標 B 級 |
| 4 | `08` `P_*` **249 vs 251** | 兩個口徑（含/不含 `P_` 在註解中者） | 需一個「什麼算定義」的判定規則 | 兩值並列 |
| 5 | `06` `Client_Global` **151 vs 149** | 我的正則得 151，文件 149 | 無重複名、無 `=` 賦值、無條件區塊包住 | 以 `expand_eventid.py` 的 **149** 為準 |
| 6 | `00` `SERV_*` **892** | 未計「TWHK 實際生效數」 | `SERV_*` 的定義散落在 `ServerDefine_*.h`，需完整 preprocessor | 只當「本體總數」用 |
| 7 | `04` 18 處「實測」 | 掛在 `data042.kom` 上 | **該檔不在 repo**（`04` 本身已註明） | 已標 B 級 |
| 8 | `04` `.kom` **173 / 3.01 GB** | 來自外部 fork | 不在 repo | 已標 **C 級** |
| 9 | `05` `SkillTable` **1,412 列** | 未區分「1,410 有 ID + 2 表頭」 | 純語意問題，數字本身對 | `10` 已註明 |
| 10 | `NetError_def*.h` **兩套副本** | `Common/`（1,367 條）與 `Common/Neterror/`（1,407 條）內容不同 | **看不出哪一套參與編譯**（要追 `#include` 路徑與 vcxproj） | 引用時**必須寫明是哪一套**；`03` §5.2 用的是 `Neterror/` |
| 11 | `DBE_UDP_CHECK_KICK_USER_NOT` 的兩份 guard | `UDP_CAN_NOT_SEND_USER_KICK_LOG` 與 `SERV_FIX_SYNC_PACKET_USING_RELAY` **不是** `X`/`!X` 關係 | 目前「恰好」一活一死，但不是設計上的保證 | 若有人打開 `UDP_CAN_NOT_SEND_USER_KICK_LOG` 就會重複定義，**建議在重寫時合併成單一聲明** |
| 12 | `audit_struct_layout.py` 的「文件漏欄位」判定 | 工具只求值**單一 profile**，文件若刻意並列 `#ifdef`/`#else` 兩分支，`#else` 欄位會被報成「文件有、原始碼沒有」 | 無法從原始碼裁決「文件是有意並列還是寫錯」 | 已寫進工具 docstring 的「判讀邊界 1–3」；`KUnitInfo` 那 7 個判定為**刻意並列** |
| 13 | 文件把多個 struct 併在同一節（§3.5／§3.6／§3.11） | 工具會把鄰居表格一起吃進來，`doc=` 數字偏大 | 排版導致，非內容錯誤 | 共同欄位的「順序」那一行仍可信；已用人工複核 8/3/2 等數字 |

| 14 | `03` §1.3「1302 個」「2061 個」 | 這兩個數含邊界哨兵（`_END` / `_SENTINEL`），但原文沒寫 | 純口徑問題，數字本身對 | 已補「條目／訊息」雙口徑宣告 + 逐項加總 |
### 4.5.3 本輪新發現、但**不屬於文件錯誤**的三件事
| 15 | `03` §5.2 「1406 vs 1407」 | 同一節兩個數字看似矛盾 | 純粹是「含哨兵／扣哨兵」兩口徑 | 已並列成三列口徑對照表 |

| 項目 | 事實 | 意義 |
|---|---|---|
| `\b` 在 CP949 韓文旁失效 | `X2GameUnit.h` 用 `\bvirtual\b` 得 200，用 ASCII 邊界得 **201** | **所有**韓文檔的識別字計數都要用 ASCII 邊界 |
| `latin-1` 讀韓文使 `//` 錯位 | `NUI_*` 因此少算 30（1,869 vs 1,899） | 本 repo 的 `.cpp/.h` **一律先試 `cp949`** |
| 大括號配對必先剝註解 | `DamageData` 一度算出 131（真值 103） | 成員行尾註解裡有 `{` `}`，會跨過 struct 結尾 |

---

## 5. 文件自身的已知問題

| 問題 | 狀態 |
|---|---|
| `03` §1.2.2 曾把「槽位」與「真實訊息 ID」混用 | ✅ 已於輪次 15 統一 |
| `03` §8.1 的 1,856 / 246 論述 | ✅ 已於 §8.1.5 標為不成立 |
| `04` §1 資產數字未標來源 | ✅ 已標為外部 repo（C 級） |
| `07` §8.1 曾把跨行程呼叫寫成本機呼叫 | ✅ 已於輪次 14 修正 |
| `07` §8.4 標題「三個 DSN」 | ✅ 已改為 519 個 |
| `08` §0.1 曾寫 DB2 有 68 張表 | ✅ 已改為 71（合計 291） |
| ~~`09` 引用 `XSkinRenderer.fx` 的 technique 數~~ | ✅ **輪次 19 已解決**：升為 A 級，證據見 §3.6 |
| `05` 的 `SkillTable` 用「1,412 列」，未區分「1,410 有 ID + 2 表頭」 | ⚠️ 已在 `10` 速查表註明，`05` 正文可再細分 |
| `REACT_TYPE` 24 / `EXTRA_DAMAGE_TYPE` 115 | ✅ **輪次 24 已修正為 23 / 112**（`06` §3.2） |
| `typedef` 別名 415 / 191 種 | ✅ **輪次 24 已修正為 417 宣告 / 410 名 / 192 種**（`03` §8.2） |
| `GSSimLayer` 15 呼叫 / 12 生效 | ✅ **輪次 24 已修正為 16 / 9**（`07` §1.2；含 #2、#14 兩個誤判） |
| `02` §6.2 `SpiType` 寫成 `unsigned int`（4 B） | ✅ **輪次 25 已修正為 `unsigned short`（2 B）** ⇒ 最小封包 60→**58 B**、`IsValidSize` 下限 27→**25 B**、記錄前置 16→**14 B** |
| `02` `SerializeTag` 寫 25 個 | ✅ **輪次 25 已修正為 27 個**（`SerDefs.h:12-54`，`eTAG_LAST` 不計） |
| `02` `KEvent` 位元表格偏移 | ✅ **輪次 25 已修正**（`m_usEventID` @ `24+8N`；`payloadLen`/`m_bCompress` 屬 `KSerBuffer` 內層且後者條件存在） |
| `02` 未提 `MaxExtraPadBlocks = 1` 對最小封包的影響 | ✅ **輪次 25 已補**（現況 `nRand = 0` ⇒ 58 B；若啟用隨機填充 ⇒ 66 B） |
| `04` `.lua` 總數 308、`config` 90、其他 190 | ✅ **輪次 25 已修正為 701 / 137 / 195**，並以 `tools/audit_asset_counts.py` 建立互斥分割 |
| `04` 18 處「實測」掛在不存在的 `data042.kom` 上 | ⚠️ **輪次 25 已標註為 B 級**（樣本不在本 repo，不可重現） |
| `04` / `11` `KOM_FILE_COUNT` 引用 `X2Main.cpp:776` | ✅ **輪次 25 已修正為 `X2Lib/X2Main.cpp:783`** |
| `00` `SERV_*` 巨集 742 個 | ✅ **輪次 26 已修正為 892**（`tools/audit_serv_flags.py`：本體 542 + 海外新增 350 + Always 3，扣 `#undef` 後 836）。**742 無任何統計口徑可得出** |
| `00` 訊息規模 728 / 3,383 / 744 | ✅ **輪次 26 重寫、輪次 31 再更正**：EventID 槽 **3,384**（非 3,448，後者是去重相異名）、封包實作 2,109、`EGS_` 相異名 1,308、`DBE_` EventID 名 751。原 744 是「`EGS_` 在 `ClientPacket.h` 的 `DECL_PACKET` 數」被**錯位**貼到 `DBE_` |
| `03` §4.4 `DBE_*` 744 個、§4.5 `ERM_*` 509 個 | ✅ **輪次 26 修正為 751 / 514**，分項全部重測；原 §4.4 分項相加僅 264（與表頭 744 自相矛盾）且 `DBE_UPDATE_*` 重複列兩次 |
| `00` 「六個語系覆蓋目錄」 | ✅ **輪次 26 修正為五個**（`CN/EU/JP/TW/US`） |
| `00` `X2Lib` 305 `.h` / 288 `.cpp` | ✅ **輪次 26 修正為 312 / 292** |
| `00` `DataBase/` 216 tables / 395 SP / 5 views | ⚠️ **輪次 26 補上分庫口徑**：該組數字正確但**只涵蓋 Database1**；Database2 另有 68 tables / 132 SP / 1 view ⇒ 合計 284 / 527 / 6 |
| `00` `KNCSDK/Include` 約 7.3 萬行 | ✅ **輪次 26 修正為約 7.9 萬行**（實測 79,429） |
| `01` §3 `X2_STATE` 狀態表 | ✅ **輪次 26 補註 `#ifdef` 分支**：值 5 是 `XS_SERVER_SELECT`／`XS_BEGINNING` 二選一，`ELSWORD_NEW_BEGINNING` 的唯一定義點被註解掉 ⇒ 實走 `XS_SERVER_SELECT`，但啟用後 5 以後全部位移 |
| `01` §5.3 `PosX`/`PosZ` 為 binary16 | ✅ 說法正確（`KTDXCommonFunc.h:641-727`）；**輪次 26 補上漏掉的關鍵**：寫入的是「相對線段起點」的偏移，不是絕對座標，且必須與 `m_ucLastTouchLineIndex` 同進同出 |
| `08` §3.9.1 表定義檔 291（220+71） | ✅ **輪次 27 修正為 284（216+68）**，逐檔解析 `CREATE TABLE` 表名亦為 216 相異名、無重複 |
| `08` §3.9.1「31 個 `*DBThread.cpp`」 | ✅ **輪次 27 修正命述**：檔數 31 **正確**，錯的是「都是 `*DBThread.cpp`」。實為 25 個 `*DBThread.cpp`（合計 1,941）+ 6 個他檔（66）。⚠️ 本輪曾誤判為「38」，係把含 0 次的檔案重複計入，已撤回 |
| `08` 三套「活呼叫」口徑（715/489、700/482、703/483） | ⚠️ **輪次 27 已建立口徑表**（§3.9.1）。C 組 703/483 為早期工具輸出、**無法用現行工具重現**，已標為作廢；A 組 715/489 為 B 級歷史量測 |
| `08` §3.9.2 `P_` 249 與 §3.10.8 `P_` 251 | ⚠️ **輪次 27 已標為口徑差異**，但實測顯示 `DO_QUERY ⊂ exec`（778 vs 773，差集為 0），故 2 個差額**來自 `#ifdef` 判定而非「巨集多抓」**，目前無法判定誰對 |
| `05` §1.1(c) `UnicodeFlag` 0／−1 分組 | ✅ **輪次 30 重大更正**：原文列 12 個函式「6 個 0 / 6 個 −1」，實測（`tools/audit_vba_unicodeflag.py` 解 VBA 原始碼）為 **21 個 0 / 1 個 −1**；原文列為 −1 的 6 個**全部是 0**，唯一 −1 的 `GenerateCodeString_Click` 原表沒提 |
| `05` §10.1 Excel 維度（約 60 個數字） | ✅ **輪次 30 實測 92 項全部相符**（`tools/audit_excel_dims.py`，用 openpyxl/xlrd 直讀） |
| `05` §10 `NewSkillTreeTable` 角色 sheet 數 | ✅ **輪次 30 修正 16 → 15**（18 個 sheet 扣掉 Menu/SkillEnum/SkillTable） |
| `05` §10 `.mdb`／`.accdb` 個數 | ✅ **輪次 30 修正 6 → 8**（表頭與同句列出的 8 個檔名自相矛盾） |
| `05` §10 `ScriptData` 30 檔組成 | ✅ 實測 12 xls + 3 xlsx + 6 xlsm + 7 mdb + 1 accdb + 1 txt = **30**，正確 |
| `05` §10 `StatTable.lua` | ✅ 4,406 行 / **4,198 筆 `SetUnitStat`**，完全正確 |
| `05` §10 `SkillTable` 1,410 / 141 | ✅ 實測 1,412×31、有 ID 1,410 列、唯一 ID **141**，完全正確 |
| `05` §2 `RegScriptName` 100 / 64 / 36 | ✅ 實測相異 **100**、在 `ServerResource/` **64**、不在 **36**，完全正確 |
| `05` §11 `STR_ID` 30,536 且「無缺號」 | ✅ 實測 13 個 `StringID_def*.h` 聯集 **30,536**（含 `EMPTY`）；`STR_ID_0`…`STR_ID_30534` 共 30,535 個編號，**缺號 0**，完全正確 |
| `06` §7 GUI「40 個類別」 | ✅ **輪次 32 更正**：40 是**檔案數**（20 `.h` + 20 `.cpp`），`class CKTDGUI*` 實測 **22 個**。同節表格 18 個類別名中 **9 個全 repo 0 命中**（`CKTDGUIObject`/`TextBox`/`RichTextBox`/`ProgressBar`/`Tab`/`AniButton`/`ImageBox`/`SliderBar`/`FreeTypeFont`），已整表換成真實清單 |
| `06` §3.3 `DamageData`「~50 欄位」 | ✅ **輪次 32 更正為 103 個資料成員**（低估一倍）。掉的是 `m_DamageSoundName[HIT_TYPE_COUNT][HITTED_TYPE_COUNT]`、`m_eDamageTrigger`、`m_eUsedSkillID` 等 53 個 |
| `06` §3.8.4 `2,339 / 1,964` | ✅ **輪次 32 更正為 2,422 次呼叫 / 2,044 唯一表名**。舊表各列相加恰為 2,339，卻同時宣稱唯一 1,964 ⇒ 單位混用；15 個前綴偏離量 +2…+21 不等 |
| `06` §0 `NUI_*` 1,869 | ✅ **輪次 32 更正為 1,899**（`latin-1` 解碼使 `//` 錯位而少算 30） |
| `06` §7 `UI_MENU_*`「~48」 | ✅ **輪次 32 更正為 36**（`X2Lib/**/*` 全遞迴） |
| `10` §15 / `03` §8.4 客戶端封包 785 / 伺服器 919 / 共用 320 | ⚠️ **輪次 34 釐清口徑（數字對，但描述錯）**：這三個數是**各 `*Packet.cpp` 的 `SERIALIZE_DEFINE_PUT` 支數**（實測 785 / 320 / 919 = **2,024**），**不是** `DECL_PACKET` 數。`DECL_PACKET` 在 6 個標頭只有活 **1,688**（+死 402）。原句「785（728 `EGS_*`）」的 728 也無口徑支撐。已補 `03` §8.4 的對照表 |
| `03` §8.4 `DECL_DATA` 286 | ⚠️ **輪次 34 降為 B 級**：全 repo 369 / 6 標頭 313 / 活 259，都對不上 286。無工具可重現，**不要引用** |
| `03` §8.2 殘留 `415 / 191 種` | ✅ **輪次 32** 把 §8.4 總表與 §8.2 全部改為 417/410/192；「具名型別總數」由 2,362 → **2,364**（相異名 2,357）、不同佈局 2,138 → **2,139** |
| `08` §3.9.4 `%s` 分佈表 507 | ✅ **輪次 27 修正為 623**，10 列**全部偏低**（`CnLogDBThread` 26→48 近一倍）。原表內部自洽（相加=507）卻整體錯誤，是最難察覺的一類；「有消毒/無消毒」同步 107/400→**132/491（78.8%，比例幾乎不變）** |
| `08` §3.10.3 `DO_QUERY_NO_PROFILE` 90 | ✅ **輪次 27 修正為 88**（嚴格口徑）；寬鬆口徑為 108。`DO_QUERY` 1,793 與 `NO_ARG` 106 **完全正確** |
| `08` §3.10.5 活呼叫 703 / 相異 SP 483 | ✅ **輪次 27 改為 700 / 482**（比率同步 98.9%→**99.3%**、46.8%→**46.9%**）。註：分子 695 本身無工具可重跑，屬 B 級 |
| `08` §3.11「`SQLExecDirectW` 單次」 | ⚠️ **輪次 27 補註**：全檔有 2 個呼叫點（`:329` 正常、`:377` 重連重試）。結論「同一句執行一次」不變，但重試會再送一次，影響 idempotency |
| `08` §3.11 八條「= 0」斷言 | ✅ **輪次 27 實測全部為 0**（`BeginTrans`/`CommitTrans`/`RollbackTrans`/`SQLEndTran`/`SQLTransact`/`SQLSetConnectAttr`/`SQL_AUTOCOMMIT_OFF`/`SQLMoreResults`），口徑 `KncWX2Server/` 與文件一致 |
| `08` §3.10.8 arity 分佈表 | ✅ **實測無誤**：27 列相加 = 597，300/597 = 50.25% ≈ 50.3%（初查漏看 5 列曾誤判，已更正） |
| **【全篇前提】`SERV_COUNTRY_TWHK` 在 repo 內無生效 `#define`** | ⚠️ **輪次 28 的重大發現**：它是從 `SERV_COUNTRY_TW`／`_HK` **派生**（`ServerDefine.h:4601-4604`），而後兩者在 repo 內也全被註解。所有 `SERV_COUNTRY_*` **只能由建置參數 `/D` 傳入**——伺服器專案的 `.vcxproj` 實測**一個國別巨集都沒有**。⇒ 全篇「TWHK 下生效／不生效」都建立在「建置時確實傳了 `/D SERV_COUNTRY_TW`」這條**外部假設**上。已寫入 `00` §3 |
| `SERV_COUNTRY_JP` 混入 TWHK profile | ✅ **輪次 28 修正兩支工具**（`audit_sp_exec_profile.py`、`audit_ifdef_shutdowns.py`）：`ServerDefine.h:4575` 的 JP 定義位於 `#ifdef SERV_INT_INTERNAL` 區塊內，而該巨集只能由建置參數傳入 ⇒ 必須排除，否則 JP 與 TWHK 兩國別分支會同時生效 |
| `08` §3.9.1 口徑 A（715/489） | ⚠️ **輪次 28 部分重現**：新增 `tools/audit_sp_exec_profile.py` 補上 `#ifdef` 過濾，得 **705/485**（差 −10/−4），其中 **`P_` 呼叫點 346 完全吻合**、`P_` 名 250 vs 249。**不宣稱已重現 715**，仍維持 B 級 |

---

## 6. 給接手者的五句話

1. **要引用任何數字前，先看本卷 §3 的等級欄。** A 級可直接用，B 級要抽驗，C 級不能用。
2. **本 repo 沒有資產、沒有資料庫內容、沒有封包擷取。** 這三件事都需要另外取得。
3. **所有 `#ifdef` 相關結論都以 TWHK profile 為準**（`SERV_COUNTRY_TWHK` +
   `SERV_RENEWAL_SP` 開、`SERV_ALL_RENEWAL_SP` 關）。換國別結論會變。
4. **「能與第三方自洽」不是充分理由 —— 先確認那個「第三方」不是同一個工具產生的。**
   輪次 31 把 3,383/3,384 改成 3,448（錯），理由是「剛實測」；輪次 40 又發現
   3,384 也錯（工具 regex 漏 `_ENUM (` 空格形式）。第二次的「自洽證據」是
   `EGS_CLIENT_EVENT_ID_END = 1,322` —— 但那個值**也是同一支壞工具算的**
   ⇒ **用壞工具驗證壞工具，必然自洽。**
   真正的第三方約束應該是**與工具無關的語法事實**（例：原始碼確實有人把
   `_ENUM` 與 `(` 之間加了空格，這是可以直接 `grep` 看的事實）。
   **判準：如果「第三方」和「被驗證的數字」來自同一支腳本，那它不算第三方。**
5. **先懷疑自己的工具，再懷疑文件。** 輪次 32 我對 `06` 報了 31 項不符，
   逐項追下去發現**過半是我自己的正則和解碼錯**（`\b` 對韓文失效、`latin-1` 讓 `//` 錯位、
   沒遞迴子目錄、大括號配對沒剝註解）。最後真正的文件錯誤是 17 項，不是 31 項。
   本卷 §4.5 的清單已經把這兩類分開列。

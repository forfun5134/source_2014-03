# 10 — 路線圖與工程實務

本卷是「怎麼做」：里程碑、工作分解、Bun workspace 結構、測試策略、
風險清單、以及**第一週就能開始動手**的具體步驟。

---

## 0. 一頁摘要

| 項目 | 數字 |
|---|---|
| 原始碼規模 | 約 **180 萬行** C++（其中規格密度高的 < 5%） |
| 目標規模 | 約 **65,000 行** TS（伺服器）+ **25,000 行** TS/WGSL（客戶端） |
| 資產 | 173 個 `.kom`、**3.01 GB** |
| 資料表 | 100 個 Lua + 216 個 SQL table + 395 個 SP |
| 協定 | **3,386 個 EventID** 槽（真實訊息 ID 3,383）、785 支客戶端序列化實作 |
| 預估工期 | **24 週**（4 人）；**40 週**（2 人） |
| 第一個可玩里程碑 | **第 8 週**（在魯本村莊走動） |

---

## 1. 專案分階段

```
Phase 0  基礎建設（3 週）       ← 先把「不確定性」消掉
Phase 1  資產與渲染（6 週）     ← 能畫出一個角色在一個地形上走
Phase 2  伺服器重寫（8 週）     ← 能登入、能進村莊
Phase 3  戰鬥（5 週）           ← 能打一個副本
Phase 4  系統補齊（8 週）       ← UI、道具、任務、PvP
Phase 5  相容與遷移（6 週）     ← compat-gateway、雙寫、灰度
Phase 6  上線與維運（4 週）
```

**總計 40 週（2 人）／ 24 週（4 人）**。

---

## 2. Phase 0：基礎建設（3 週）

**目標**：把「所有格式與語意的不確定性」轉成「可執行的測試」。

### 2.1 工作項

| # | 工作 | 產出 | 驗收 |
|---|---|---|---|
| 0.1 | 建 workspace | `package.json`、`tsconfig.json`、`biome` | `bun test` 綠燈 |
| 0.2 | **凍結組態**：把所有 `#ifdef` 展開成 TWHK SERVICE 的具體值 | `config/frozen.json` | 與 `ServerDefine.h` 的 892 個 `SERV_*` 逐一對照（輪次 26 更正 742→892） |
| 0.3 | KOM 讀取器 | `packages/assets/kom.ts` | 能列出 `data042.kom` 的 11 個成員並解壓 |
| 0.4 | `.ess` 讀取器 | `packages/assets/ess.ts` | `X2Viewer/General.ess` 的 4,774 條、index 連續 |
| 0.5 | KOM 索引工具 | `tools/kom-index.ts` | 產生 3 GB 全資產的查詢 JSON |
| 0.6 | 序號/EventID 產生器 | `tools/gen-eventid.ts` | 產生 3,386 個常數，數值與 C++ 一致 |
| 0.7 | 封包結構產生器 | `tools/gen-packets.ts` | 785 支序列化實作的 TS 型別 |
| 0.8 | 隨機數表移植 | `packages/game/rng.ts` | 32,000 個值與 C++ 逐一相同 |
| 0.9 | DES 實作 | `packages/crypto/des.ts` | FIPS 81 測試向量通過 |
| 0.10 | 序列化器 | `packages/protocol/serialize.ts` | 與 C++ 的 `KSerializer` 位元組相同 |

### 2.2 「凍結組態」是最重要的一件事

**問題**：同一份 C++ 在 12 個地區 × 3 個環境 × 多個版本開關下有**不同行為**。
直接重寫會變成「12 份程式的聯集」，無法維護。

**解法**：產生一份「**具體化後的組態**」：

```ts
// config/frozen.ts  （由 tools/freeze-config.ts 產生，不手改）
export const CONFIG = {
  region: 'TWHK',
  env: 'SERVICE',
  version: 'V4.0313.3',

  // 從 ServerDefine_TWHK.h + Always_*.h 展開
  flags: {
    SERV_PVP_NEW_SYSTEM: true,
    SERV_PET_SYSTEM: true,
    SERV_BATTLE_FIELD_SYSTEM: true,
    SERV_NEW_DEFINITION_DUNGEON: true,
    UPGRADE_SKILL_SYSTEM_2013: true,
    ELSWORD_NEW_BEGINNING: false,   // InHouse3.h:486 已註解；SERVICE 組態不含 _IN_HOUSE_
    // … 共 892 個
  } as const,

  // 從 #define 抽出的數值
  numbers: {
    MAX_PACKET_SIZE: 32768,
    MATRIX_PALETTE_SIZE_DEFAULT: 20,
    TRWorkerThreadCount: 6,
    // …
  } as const,
} as const;
```

**程序**：

1. 寫一個「簡易 C 前置處理器」（或用 `clang -E`，把 Win32 標頭換成 stub）。
2. 對 `ServerDefine.h` 跑 `clang -E -DSERV_COUNTRY_TWHK -D_SERVICE_`。
3. 把結果的 `#define` 全部抽出來（含被 `#if` 吃掉的）。
4. 產生 `frozen.ts`。
5. **人工複查** 20 個關鍵旗標（影響行為的，如 `SERV_PVP_NEW_SYSTEM`）。

⚠️ **前置處理器會遇到 Win32 標頭**（`windows.h`、`winsock2.h`）。做法：
寫一個 `stub/` 目錄，放最小的 `windows.h`（只定義型別，不宣告函式），
讓 `clang -E` 能跑完。

### 2.3 交付標準

```bash
$ bun run tools/verify-phase0.ts
✓ config frozen (892 flags, 0 unknown)
✓ KOM reader: data042.kom → 11 members, all checksums OK
✓ ESS reader: 4774 entries, indices contiguous
✓ EventID: 3383 slots, matches C++ enum simulation
✓ Packets: 785 client + 919 server + 320 common（SERIALIZE_DEFINE_PUT 支數）
✓ RNG: 32000 values identical
✓ DES: FIPS 81 vectors pass
✓ Serializer: 20 golden vectors identical
```

**8 個驗收項目全部通過才進 Phase 1。**

---

## 3. Phase 1：資產與渲染（6 週）

### 3.1 工作分解

| 週 | 工作 | 產出 |
|---|---|---|
| 1 | WebGPU 骨架 + 主迴圈 + 清空畫面 | `client/src/gpu/device.ts` |
| 1 | `.x` 文字解析 | `assets/xmesh.ts`（文字） |
| 2 | `.x` 二進位解析 | 同上（二進位） |
| 2 | KSM 解析（frame 階層 + mesh container） | `assets/ksm.ts` |
| 3 | 靜態網格上傳 + 基本管線 | 畫出 `arrow.x` |
| 3 | 貼圖載入（`.tga`/`.dds`/`.bmp`） | `assets/texture.ts` |
| 4 | 骨骼蒙皮（palette + shader） | 播放一組動畫 |
| 4 | 動畫控制器（關鍵影格插值） | `unit/anim.ts` |
| 5 | 卡通著色 + 黑邊 | `shaders/cartoon.wgsl`、`black-edge.wgsl` |
| 6 | 與舊版截圖比對 + 校正 | 視覺回歸測試 |

### 3.2 第一個「看得見」的里程碑

**第 3 週結束**：能在瀏覽器看到 `arrow.x`（一個箭頭模型）旋轉。

這是**信心建立的關鍵**：證明「KOM 讀取 → 解壓 → 解析 → 上傳 GPU → 畫出」全鏈路通。

### 3.3 視覺校正方法

1. 用 `X2Viewer`（原始碼內的工具，可編譯）載入同一個模型並截圖。
2. 用新客戶端載入並截圖。
3. 差異 > 5% 就調參數（光照階梯、黑邊寬度、貼圖採樣）。
4. 記錄每個模型的校正參數（有些模型需要特殊處理）。

---

## 4. Phase 2：伺服器重寫（8 週）

### 4.1 策略：先「骨架」再「肉」

```
第 1-2 週：core（Actor、FSM、Timer、EventBus、UID）
第 3-4 週：protocol + crypto + db（能收發封包、能讀寫 DB）
第 5-6 週：login + channel（能登入、能選角）
第 7-8 週：game 的 user + field（能進村莊、能走動）
```

**不做**：前 6 週完全不碰副本、PvP、道具、任務。

### 4.2 最小可運轉的伺服器

```ts
// packages/game/src/server.ts
import { SimLoop } from '@els/core';
import { NetServer } from '@els/net';
import { UserManager } from './user/manager';
import { FieldManager } from './field/manager';

export class GameServer {
  private loop = new SimLoop({ tickMs: 1 });
  private net = new NetServer({ port: 9100, host: '0.0.0.0' });
  private users = new UserManager();
  private fields = new FieldManager();

  async start() {
    await this.fields.loadAll();          // 載入 FieldData
    this.net.on('connect', (session) => this.users.onConnect(session));
    this.loop.onTick(() => {
      this.users.tick();
      this.fields.tick();
    });
    await this.net.listen();
    await this.loop.start();
  }
}
```

### 4.3 驗證方式：用「錄製的封包」重放

**關鍵技巧**：不需要客戶端也能測試伺服器。

1. 在舊伺服器上加一個「**封包錄製器**」（或從 log 抽取）。
2. 錄下一段「登入 → 選角 → 進村莊 → 走 5 秒 → 離開」的完整客戶端→伺服器封包序列。
3. 新伺服器重放這段序列，比對每個回應封包的**位元組**。

```ts
test('replay login sequence', async () => {
  const rec = await loadRecording('login-to-village.bin');
  const srv = await startTestServer();
  const sock = await connect(srv, rec.clientId);

  for (const { at, bytes } of rec.frames) {
    await waitUntil(at);
    sock.send(bytes);
  }
  const responses = await sock.drain();

  expect(responses.length).toBe(rec.expectedResponses.length);
  for (let i = 0; i < responses.length; i++) {
    expect(responses[i]).toEqual(rec.expectedResponses[i]);   // 位元組相同
  }
});
```

⚠️ **問題**：倉庫中**沒有封包錄製檔**。必須：
1. 先建一個「錄製工具」（舊伺服器端，`SET_SESSION_RECORDING` 之類）。
2. 或在 Phase 0 用 `GameClient.exe`（機器人）+ 封包嗅探錄製。
3. 或**接受「無法位元組級驗證」**，改用「行為級驗證」（登入成功、角色出現在村莊）。

**建議**：先做行為級，位元組級驗證作為 Phase 5 的加強項。

### 4.4 資料層的驗證

100 個資料 Lua（64 個在 `ServerResource/`、36 個需從 KOM 取）的轉換是**可驗證的**：

```ts
test('StatTable matches lua', async () => {
  const json = await loadStatTable();
  const lua = await runLuaSandbox('StatTable.lua', { StatTable: recorder });
  expect(json).toHaveLength(4198);
  for (const entry of lua.entries) {
    const j = json.find(x => x.classId === entry.classId && x.level === entry.level);
    expect(j).toEqual(entry);
  }
});
```

⇒ **每個 Lua 檔一個測試**，100 個測試。這是 Phase 2 的最高價值產出。

---

## 5. Phase 3：戰鬥（5 週）

| 週 | 工作 |
|---|---|
| 1 | `DamageData` 完整結構 + `SetDamageDataFromLUA` 的等價 |
| 1 | `CalcHitDodgePercent` + 4 個特殊規則 |
| 2 | `ExtraDamageData::GetCalcPerDamage`（4 個基礎值 × 3 個分支） |
| 2 | `HIT_TYPE` 55 個 → 音效 + 粒子 + 震動的映射 |
| 3 | 攻擊判定（`CT_LINE` / `CT_SPHERE`）+ 命中檢測 |
| 3 | `REACT_TYPE` **23** 個的反應（擊退、擊飛、倒地、翻滾） |
| 4 | NPC AI（`NAT_NORMAL`）：感知 → 追擊 → 攻擊 |
| 4 | 怪物死亡 + 掉落（`DropTable` 加權隨機） |
| 5 | 副本流程（`RoomFSM`：`S_INIT` → `S_LOAD` → `S_PLAY` → `S_RESULT`） |

### 5.1 戰鬥數值的「黃金測試」

**必須先建立「已知正確答案」**：

```ts
// test/combat-golden.ts
test('elsword lv32 vs npc', () => {
  const attacker = makeUnit({ class: 1, level: 32 });
  const defender = makeNpc({ id: 1001, level: 32 });
  const dmg = computeDamage(attacker, defender, {
    damageType: 'DT_PHYSIC',
    powerRate: 1.0,
    hitType: 'HT_SWORD_SLASH',
  });
  expect(dmg.physic).toBeCloseTo(EXPECTED, 2);
});
```

**`EXPECTED` 從哪來？** 三個來源：
1. 手算（用 `StatTable.lua` + 公式）。
2. 舊客戶端的實際輸出（用 `X2Viewer` 或實機測）。
3. 社群的傷害公式研究（Elsword 有成熟的社群 wiki）。

⚠️ **建議以 (2) 為準**：實機測一個「Lv.32 Elsword 普攻 Lv.32 蘑菇」的傷害，記錄 20 次取平均。

---

## 6. Phase 4：系統補齊（8 週）

| 子系統 | 週 | 難度 |
|---|---|---|
| 道具（`Item.lua` 3,984 個）+ 背包 + 裝備 | 2 | 中 |
| 技能樹（`SkillTable` 1,412 行 × 31 欄） | 2 | 中 |
| 任務（`QuestTable2` 694×105 + 815 個子任務） | 2 | 高（條件機） |
| 商店 + 現金商店 | 1 | 低 |
| 強化/附魔/鑲嵌/合成 | 1 | 中 |
| 公會（在 LoginServer） | 1 | 中 |
| 組隊 + 自動組隊 | 1 | 中 |
| PvP（`PvpMatchData` + 配對） | 1 | 高 |
| 戰場（跨 GameServer） | 1 | 高 |
| 排行 + 稱號 | 1 | 低 |
| 寵物 + 騎乘 | 1 | 中 |
| 郵件 + 好友 + 交易 | 1 | 中 |
| 結婚系統 | 0.5 | 低 |
| 教學 | 0.5 | 低 |

⇒ 總計約 **16 週**的內容，但可**並行**（4 人 × 4 週 = 8 週）。

### 6.1 優先順序（價值 / 成本）

```
高價值 + 低成本：道具、背包、技能樹、商店、強化
高價值 + 高成本：任務、PvP、戰場
低價值 + 低成本：郵件、好友、稱號、結婚
低價值 + 高成本：教學、小遊戲（Arcade）
```

**建議順序**：道具 → 技能 → 商店 → 強化 → 任務 → 組隊 → PvP → 戰場 → 其餘。

---

## 7. Phase 5：相容與遷移（6 週）

### 7.1 `compat-gateway`

**唯一目的**：讓**舊客戶端**（`x2.exe`）能連新伺服器。

```
舊 client ──TCP+DES──► compat-gateway ──gRPC/HTTP──► 新 game server
                            │
                            ├─ DES 解密/加密（記錄框）
                            ├─ KEvent 反序列化（big-endian + zlib）
                            ├─ EventID 映射（3,386 個）
                            └─ 心跳/逾時（15s/60s）
```

**規模估算**：約 **3,000 行 TS**（不含自動產生的封包轉換）。

**實作順序**：
1. 記錄框解/加密（用 `packages/crypto/des.ts`）。
2. `KEvent` 反序列化（用 `packages/protocol/serialize.ts`）。
3. 只實作「登入 → 選角 → 村莊」的 20 個封包。
4. 逐一擴充（按重要性）。

### 7.2 雙寫

```
新系統寫入 → PostgreSQL（主）
              └─► MSSQL（副，透過一個「legacy-writer」服務）
```

**legacy-writer** 用**同一個 SP** 寫入舊 DB：

```ts
class LegacyWriter {
  async insertItem(unitUid: bigint, item: NewItem) {
    await this.odbc.exec('gup_insert_item', [unitUid, item.itemId, item.category, item.slotId]);
  }
}
```

⇒ 這樣新舊系統看到的資料一致。

### 7.3 灰度

| 階段 | 新系統 % | 觀察 |
|---|---|---|
| 1 | 0%（只讀旁路） | 資料一致性 |
| 2 | 5% | 錯誤率、延遲 |
| 3 | 25% | — |
| 4 | 50% | — |
| 5 | 100% | 舊系統保留 2 週（可切回） |

**回滾條件**（自動）：
- 錯誤率 > 1%。
- P99 延遲 > 500 ms。
- DB 寫入失敗 > 0.1%。

---

## 8. Bun workspace 結構

```
elsword-rewrite/
 ├─ package.json                    workspace root
 ├─ bunfig.toml
 ├─ tsconfig.base.json
 ├─ biome.json
 │
 ├─ packages/
 │  ├─ core/                         @els/core
 │  │   src/
 │  │    ├─ actor.ts
 │  │    ├─ fsm.ts
 │  │    ├─ timer.ts
 │  │    ├─ event-bus.ts
 │  │    ├─ uid.ts
 │  │    ├─ sim-loop.ts
 │  │    └─ logger.ts
 │  │   package.json
 │  │
 │  ├─ protocol/                     @els/protocol
 │  │   src/
 │  │    ├─ generated/               ← codegen
 │  │    │    ├─ eventid.ts
 │  │    │    ├─ packets.ts
 │  │    │    └─ data.ts
 │  │    ├─ serialize.ts
 │  │    ├─ event.ts
 │  │    └─ routing.ts
 │  │
 │  ├─ crypto/                       @els/crypto
 │  │   src/
 │  │    ├─ des.ts
 │  │    ├─ hmac-md5.ts
 │  │    └─ secure-record.ts
 │  │
 │  ├─ assets/                       @els/assets
 │  │   src/
 │  │    ├─ kom.ts
 │  │    ├─ ess.ts
 │  │    ├─ ksm.ts
 │  │    ├─ xmesh.ts
 │  │    ├─ xet.ts
 │  │    ├─ tet.ts
 │  │    ├─ lua-crypto.ts
 │  │    └─ index-lookup.ts
 │  │
 │  ├─ data/                         @els/data
 │  │   src/
 │  │    ├─ json/                    ← 預轉的資料（建置期產生）
 │  │    ├─ stat-table.ts
 │  │    ├─ item-table.ts
 │  │    ├─ drop-table.ts
 │  │    ├─ field-data.ts
 │  │    ├─ skill-tree.ts
 │  │    ├─ strings.ts
 │  │    └─ registry.ts
 │  │
 │  ├─ db/                           @els/db
 │  │   prisma/
 │  │    └─ schema.prisma
 │  │   src/
 │  │    ├─ client.ts
 │  │    ├─ repository/
 │  │    └─ legacy-writer.ts
 │  │
 │  ├─ game/                         @els/game
 │  │   src/
 │  │    ├─ server.ts
 │  │    ├─ user/
 │  │    ├─ field/
 │  │    ├─ room/
 │  │    ├─ dungeon/
 │  │    ├─ pvp/
 │  │    ├─ battle-field/
 │  │    ├─ inventory/
 │  │    ├─ skill/
 │  │    ├─ quest/
 │  │    ├─ party/
 │  │    ├─ guild/
 │  │    ├─ cash-shop/
 │  │    ├─ combat/
 │  │    └─ npc-ai/
 │  │
 │  ├─ login/                        @els/login
 │  ├─ channel/                      @els/channel
 │  ├─ center/                       @els/center
 │  ├─ global/                       @els/global
 │  │
 │  ├─ gateway/                      @els/gateway      ← 對外 WebSocket/WebTransport
 │  ├─ compat/                       @els/compat       ← 舊協定翻譯
 │  └─ net/                          @els/net          ← socket 封裝、session
 │
 ├─ apps/
 │  ├─ api/                          Bun HTTP 伺服器（資產 + REST）
 │  ├─ client/                       WebGPU 客戶端（Vite）
 │  └─ admin/                        GM 工具
 │
 ├─ tools/
 │  ├─ kom-index.ts
 │  ├─ lua-to-json.ts
 │  ├─ gen-eventid.ts
 │  ├─ gen-packets.ts
 │  ├─ gen-string-ids.ts
 │  ├─ freeze-config.ts
 │  └─ verify-phase0.ts
 │
 ├─ test/
 │  ├─ golden/                       固定的輸入/輸出對（位元組級）
 │  ├─ fixtures/
 │  └─ e2e/
 │
 └─ docs/                            （本規格）
```

### 8.1 `package.json`（root）

```json
{
  "name": "elsword-rewrite",
  "private": true,
  "workspaces": ["packages/*", "apps/*"],
  "scripts": {
    "build": "bun run --filter='*' build",
    "test": "bun test",
    "test:golden": "bun test test/golden",
    "gen": "bun run tools/gen-all.ts",
    "dev:server": "bun --watch apps/api/src/index.ts",
    "dev:client": "bun --cwd apps/client run dev",
    "verify": "bun run tools/verify-phase0.ts"
  },
  "devDependencies": {
    "@biomejs/biome": "^1.9.0",
    "typescript": "^5.7.0",
    "@types/bun": "latest"
  }
}
```

### 8.2 依賴方向（嚴格）

```
core   ← 所有
protocol ← core
crypto ← core
assets ← core
data   ← core, assets
db     ← core
net    ← core, protocol, crypto
game   ← core, protocol, net, data, db
login  ← core, protocol, net, db, data
compat ← core, protocol, crypto, net
gateway ← core, net
```

⚠️ **禁止反向依賴**（例如 `core` 不能 import `game`）。
用 `biome` 的 `noRestrictedImports` 強制。

---

## 9. 測試策略

### 9.1 測試金字塔

```
        ╱╲         E2E（Playwright，5%）
       ╱  ╲
      ╱    ╲       整合（真實 DB + 假網路，15%）
     ╱──────╲
    ╱        ╲     單元（純函式，80%）
   ╱──────────╲
```

### 9.2 三類關鍵測試

#### (A) Golden（位元組級）

```ts
// test/golden/serializer.test.ts
test('KEvent encode matches C++', () => {
  const ev = makeTestEvent();
  const actual = encodeKEvent(ev);
  const expected = readFileSync('test/golden/kevent-001.bin');
  expect(actual).toEqual(expected);
});
```

**Golden 檔怎麼來？** 從 C++ 產生：
```cpp
// 一次性工具
KEvent ev; ev.SetData(0, NULL, 1701, testData);
KSerializer ks; KSerBuffer buf;
ks.BeginWriting(&buf); ks.Put(ev);
writeFile("kevent-001.bin", buf.data(), buf.size());
```

#### (B) 資料一致性

```ts
// 100 個 Lua 各一個測試
for (const lua of listServerResourceLua()) {
  test(`lua ${lua} matches json`, async () => {
    const json = await loadJson(basename(lua, '.lua'));
    const fromLua = await executeLua(lua);
    expect(json).toEqual(fromLua);
  });
}
```

#### (C) 行為（E2E）

```ts
test('login → create unit → enter village', async ({ page }) => {
  await page.goto('/');
  await login(page, 'testuser', 'testpass');
  await createUnit(page, { name: 'TestEls', class: 'ELSWORD' });
  await enterVillage(page, 'RUBEN');
  await expect(page.locator('#hud-hp')).toBeVisible();
  await expect(page.locator('#minimap')).toContainText('루벤');
});
```

### 9.3 效能測試

```ts
test('sim loop 1000 actors under 1ms', () => {
  const loop = new SimLoop({ tickMs: 1 });
  for (let i = 0; i < 1000; i++) loop.add(makeActor());
  const t0 = performance.now();
  loop.tickOnce();
  const dt = performance.now() - t0;
  expect(dt).toBeLessThan(1);
});
```

---

## 10. 風險清單

| # | 風險 | 機率 | 影響 | 對策 |
|---|---|---|---|---|
| 1 | **卡通著色參數無法還原** | 中 | 高（視覺差異） | 逐模型截圖比對；接受 95% 相似 |
| 2 | **封包語意不明**（785 支） | 高 | 高 | 先做「能玩」的 100 個；其餘按需 |
| 3 | **任務條件機太複雜**（814 個子任務列，7 列全空 ⇒ 807 有內容） | 中 | 中 | **`Clear Type` 實際只有 11 種**（不是 6 種，也不是列舉的 37 種）；**優先做這 11 種即可覆蓋 100% 資料**，列舉其餘 26 種做 stubs（見 `05` §7.1／§7.2） |
| 4 | **KOM 3 GB 載入慢** | 中 | 中 | Range + 索引 + Lazy（已設計） |
| 5 | **舊客戶端無法連新伺服器** | 中 | 高 | `compat-gateway`；若失敗則放棄舊客端 |
| 6 | **DB 遷移的資料遺失** | 低 | 極高 | 雙寫 + 校驗 + 可回滾 |
| 7 | **WebGPU 瀏覽器覆蓋率** | 高 | 中 | 明確標示需求；不做 WebGL2 fallback |
| 8 | **`.x` 格式變體** | 中 | 中 | 三種都實作 + 失敗時跳過 |
| 9 | **PvP 的同步語意**（延遲補償） | 高 | 中 | 先做「延遲容忍」的簡化版 |
| 10 | **892 個 `#ifdef` 的語意** | 高 | 高 | Phase 0 的「凍結組態」 |
| 11 | **道具 ID 引用不一致**（Lua vs Excel） | 中 | 中 | Phase 0 的交叉驗證 |
| 12 | **時間預算失控** | 高 | 高 | 每 2 週檢查；砍低價值子系統 |

---

## 11. 團隊配置

### 11.1 4 人（24 週）

| 角色 | 職責 |
|---|---|
| **A：引擎/渲染** | KOM、`.x`/KSM、WebGPU 管線、著色、動畫 |
| **B：伺服器核心** | core、protocol、crypto、db、login、channel |
| **C：遊戲邏輯** | game（user、field、room、combat、npc） |
| **D：系統與 UI** | 道具/技能/任務/商店、UI、工具、測試 |

### 11.2 2 人（40 週）

| 角色 | 職責 |
|---|---|
| **A：客戶端全端** | 引擎 + 渲染 + UI + 輸入 |
| **B：伺服器全端** | 核心 + 邏輯 + DB + 工具 |

---

## 12. 第一週的具體行動

### Day 1

```bash
mkdir elsword-rewrite && cd elsword-rewrite
bun init -y
bun add -d typescript @types/bun @biomejs/biome

mkdir -p packages/{core,protocol,crypto,assets,data,db,game} apps/{api,client} tools test/golden
```

建 `tsconfig.base.json`：

```json
{
  "compilerOptions": {
    "target": "ESNext",
    "module": "ESNext",
    "moduleResolution": "bundler",
    "strict": true,
    "noUncheckedIndexedAccess": true,
    "exactOptionalPropertyTypes": true,
    "verbatimModuleSyntax": true,
    "lib": ["ESNext", "DOM", "DOM.Iterable"],
    "types": ["bun-types"]
  }
}
```

### Day 2

把 `data042.kom`（1,964 B，11 個 `Cartoon*.bmp`）複製到 `test/fixtures/`，
寫 `packages/assets/src/kom.ts` 的第一版：

```ts
export interface KomMember {
  name: string;
  offset: number;
  size: number;
  compressedSize: number;
  algorithm: number;
  checksum: number;
}

export interface KomHeader {
  fileCount: number;
  compress: number;
  fileTime: number;
  adler32: number;
  headerSize: number;
}

export function parseKomHeader(buf: Uint8Array): KomHeader {
  if (buf.length < 72) throw new Error('too short');
  const magic = new TextDecoder('latin1').decode(buf.subarray(0, 52));
  if (!magic.startsWith('KOG GC TEAM MASSFILE V.0.3.')) {
    throw new Error(`bad magic: ${JSON.stringify(magic)}`);
  }
  const dv = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
  return {
    fileCount:  dv.getUint32(52, true),
    compress:   dv.getUint32(56, true),
    fileTime:   dv.getUint32(60, true),
    adler32:    dv.getUint32(64, true),
    headerSize: dv.getUint32(68, true),
  };
}
```

測試：

```ts
test('data042.kom header', async () => {
  const buf = new Uint8Array(await Bun.file('test/fixtures/data042.kom').arrayBuffer());
  const h = parseKomHeader(buf);
  expect(h.fileCount).toBe(11);
  expect(h.headerSize).toBeGreaterThan(0);
  expect(h.headerSize).toBeLessThan(buf.length);
});
```

### Day 3

完成 `parseKomXml` + `readMember`，驗證 11 個成員。

### Day 4

`parseEss`，驗證 `X2Viewer/General.ess` 的 4,774 條。

### Day 5

`tools/gen-eventid.ts`：從 `EventID_*.h` 產生 3,386 個常數，並用 C++ 的列舉模擬驗證
（Python 版的參考實作已存在：`tools/expand_eventid.py`）。

### Day 6-7

寫 `tools/verify-phase0.ts`，把所有驗收項目串起來。

---

## 13. 不要做的事（反模式）

| 反模式 | 為什麼 |
|---|---|
| **用 three.js / babylon.js** | 卡通著色與黑邊需要客製管線，框架會礙事 |
| **把 C++ 編成 WASM** | 依賴 DX9/Win32；成本 > 重寫 |
| **在瀏覽器跑 Lua** | 資料已預轉；行為已翻譯 |
| **保留 892 個 `#ifdef` 的語意** | 只保留 TWHK SERVICE 的展開結果 |
| **一次實作所有 785 支序列化** | 先做能玩的 100 個 |
| **追求像素級 UI 一致** | 保持邏輯佈局即可 |
| **先做 PvP** | 最難、最不影響「能玩」 |
| **跳過 Phase 0** | 後面的所有 bug 都會指向格式問題 |
| **不寫 golden test** | 位元組級差異會在生產環境炸 |
| **把 3 GB 資產進 Git** | 用 CDN 或 Git LFS |

---

## 14. 完成定義（Definition of Done）

### 14.1 每個子系統的 DoD

- [ ] 有對應的原始碼檔案引用（`07_server.md` §6.1 之類）
- [ ] 有單元測試（覆蓋率 > 70%）
- [ ] 有 golden test（若涉及位元組格式）
- [ ] 有錯誤處理（不是 `throw new Error('TODO')`）
- [ ] 有結構化日誌（關鍵路徑）
- [ ] 有指標（延遲、失敗率）
- [ ] 文件已更新（在 `docs/` 對應章節）

### 14.2 整個專案的 DoD

- [ ] 新客戶端能在魯本村莊走動、跳躍、攻擊
- [ ] 能單人打完一個副本（含掉落與結算）
- [ ] 能與另一個玩家在村莊互相看見
- [ ] 能 PvP（1v1）
- [ ] 舊客戶端能透過 `compat-gateway` 登入並進村莊
- [ ] 資料庫雙寫 72 小時無衝突
- [ ] 效能：1080p 60fps、P99 延遲 < 100 ms
- [ ] 文件完整（11 卷）

---

## 15. 附錄：關鍵數字速查

| 項目 | 值 | 出處 |
|---|---|---|
| `MAX_PACKET_SIZE` | 32768 | `02_protocol.md` |
| `MAX_FRAME_NUM` | 255（KSM 骨架節點上限） | `09_webgpu_client.md` §5.2 |
| EventID 槽總數 | **3,386**（真實訊息 ID 3,383） | `03_packets.md` §1.2.2 |
| 客戶端封包 | 785（`SERIALIZE_DEFINE_PUT` 支數，**非** `DECL_PACKET` 數） | `03_packets.md` §8.4 |
| 伺服器封包 | 919（同上口徑） | `03_packets.md` §8.4 |
| 共用封包 | 320（同上口徑） | `03_packets.md` §8.4 |
| 三檔序列化實作合計 | **2,024**（785 + 320 + 919） | 輪次 34 實測 |
| `DECL_PACKET`（6 標頭，活） | **1,688**（另有死 402） | `03_packets.md` §8.1.5 |
| `DECL_DATA`（6 標頭，活） | **259**（另有死 54；全 repo 369） | `03_packets.md` §8.1.5 |
| KOM `HEADEROFFSET` | 72 | `04_assets.md` |
| KOM magic 長度 | 52 bytes | `04_assets.md` |
| `MATRIX_PALETTE_SIZE_DEFAULT` | 20 | `04_assets.md` |
| `.ess` 條目（KR） | 4,774 | `04_assets.md` |
| `.ess` 條目（HK） | 30,585 | `04_assets.md` |
| `STR_ID_*` 名稱數 | 30,536（+`STR_ID_EMPTY=-1`） | `04_assets.md` |
| 伺服器 Lua 註冊 | 100 個（64 在 `ServerResource/`、36 從 KOM 載入） | `05_gamedata.md` |
| `StatTable` 筆數 | 4,198 | `05_gamedata.md` |
| `DropTable.lua` 群組 | 頂層 **508 組 / 2,523 筆**；**TW 版只有 489 組 / 1,594 筆**（6 份國別版本） | `05_gamedata.md` §9.1 |
| 掉落註冊的 Lua | **7 個**（`KDropTable::RegScriptName`）；`BattleFieldNpcDropTable`／`BattleFieldStaticDropTable` 兩行**被註解掉**，旗標開著也不載入 | `05_gamedata.md` §9.1 |
| `Item` 表列數 | **14,928**（`ItemTemplet.xlsm`；`xlsx` 13,930、`xls` 3,984 皆為舊版） | `05_gamedata.md` §10.2 |
| 🚨 **失蹤的資料 Lua** | 程式引用 **151** 個相異 `.lua`，`ServerResource` 六 region 聯集只有 **91** 個 ⇒ **70 個完全不存在**（含 `Item.lua`、`SetItem.lua`、`SkillData.lua`、`UnitTemplet.lua`）。母表在 `ScriptData/`，**匯出產物沒進版控** | `05_gamedata.md` §14.0(b) |
| 缺檔的後果 | **不會中止啟動**：`OPEN_SCRIPT_FILE` 只印 log，`OnServerReadyComplete()` 只寄警告信 ⇒ **靜默產生空資料表** | `05_gamedata.md` §14.0(c) |
| `DropGroup` **列數／相異組數** | **27,703 列 / 450 組**（`DropTable3.xlsm`；`DropTable2.xls` 5,305 資料列／**251 組**）。⚠️ 一組佔多列，**不可把列數當組數** | `05_gamedata.md` §10.2、§14.3 |
| `SkillTable` 列數 | 1,412（= **141 技能 × 10 級**，非 1,412 個技能） | `05_gamedata.md` §5.3.1 |
| `SKILL_ID` 列舉 | **兩套**：NEW（生效；客戶端 521 名／伺服器 576 名；100 起）/ OLD（客 356／服 417；1 起）；同平台值不同 204（客）／202（服） | `06_gameplay_client.md` §3.8.1 |
| Excel 技能 ID 對 `SKILL_ID` | 對 **OLD 131/141**、對 **NEW 0/141** ⇒ Excel 用舊編號 | `05_gamedata.md` §5.3.2 |
| 技能 Lua 動作表 | **1,964** 個唯一表名（8 角色前綴 + Raven 連段），全在 `.kom` 內 | `06_gameplay_client.md` §3.8.4 |
| 技能 → Lua 表名命名規則符不符合 | 只 **125/336（37%）** ⇒ 必須用明確對照表 | `06_gameplay_client.md` §3.8.3 |
| `SLV_MAX_LEVEL` | **30**，但 `SkillTable` 每技能只有 10 列 ⇒ `SA_*` 加成靜默變 0 | `06_gameplay_client.md` §3.8.6 |
| ScriptData 唯一權威檔 | 道具 `ItemTemplet.xlsm`（14,928 列）；任務 `QuestTable2.xlsx`（694）；掉落 `DropTable3.xlsm`（27,704） | `05_gamedata.md` §10.2 |
| ScriptData VBA 匯出器 | **6 個 `.xlsm` 內建 `vbaProject.bin`**（不是外部工具） | `05_gamedata.md` §1.1 |
| Excel 匯出的 Lua API | **17 個 `g_p*:Add*`**，全部對得上 `lua_tinker::decl` | `05_gamedata.md` §1.1 |
| `g_p*` 註冊數 | 伺服器 **17**、客戶端 **52**、交集 **12**；只有伺服器的 5 個（`EDInventoryExpand`/`PartyManager`/`RandomItemManager`/`ResolveItemManager`/`SynthesisManager`） | `05_gamedata.md` §10.5 |
| `Item.bas` 取用欄位 | **104 個**（靜態 `Range("XX1")` 86 + 動態拼接 `"C"&str` 18），最大 `DK1`(115)；跳號 11 個 | `05_gamedata.md` §10.4 |
| `SetItem.Option` 孤兒引用 | **28 個**（`30005`–`30155` 間隔 5，`.xls` 與 `.xlsm` 皆缺）⇒ 匯入須降為警告 | `05_gamedata.md` §11 |
| `Quest` 列數 | 694（+815 子任務） | `05_gamedata.md` |
| `X2_STATE` 實際使用 | 22 個 | `06_gameplay_client.md` |
| `USI_*` 玩家狀態 | 84 個 | `06_gameplay_client.md` |
| `HIT_TYPE` | 55 個（TWHK 生效 **49**，6 個被 `#ifdef` 關掉） | `06_gameplay_client.md` §3.2 |
| `REACT_TYPE` | **23** 個 | `06_gameplay_client.md` §3.2 |
| `EXTRA_DAMAGE_TYPE` | **112** 個 | `06_gameplay_client.md` §3.2 |
| `InputData` bool | 76 個（19 鍵 × 4 態） | `06_gameplay_client.md` |
| 隨機數表 | 32,000 個 `USHORT` | `09_webgpu_client.md` |
| SimLayer tick | 1 ms（`WaitForSingleObject`） | `07_server.md` §1.1 |
| `GSSimLayer` 追加子系統 | **16 個呼叫點**；TWHK 實際生效 **9**（7 個不編譯） | `07_server.md` §1.2 |
| `KActorManager::Tick` 順序 | 走訪 → 先刪 → 後增（新增/刪除延後一輪） | `07_server.md` §1.2 |
| ODBC 字串上限 | 1,023 bytes / **511 wchar**（固定 1,024 緩衝） | `07_server.md` §8.2.2 |
| TR 工作執行緒 | 6（TWHK `config_gs_TW_SERVICE.lua:28`；HK 也 6，INT 為 4） | `07_server.md` §1.3 |
| **DB 執行緒（TWHK GameServer）** | Account 10 / **Game 15** / Log 10 / Publisher 5 / KOG 5 = **45** | `07_server.md` §8.3.3 |
| DB 執行緒（TWHK 其他） | Channel **23**（Account 20 + Log 3）/ Center 25 / Login 25 / Global 8 | `07_server.md` §8.3.3 |
| DB 佇列結構 | **每個 `KDBThreadManager` 一條共用佇列**，N worker 競爭；無上限、無背壓 | `07_server.md` §8.3.2 |
| DB worker 輪詢間隔 | **1 ms**（`WaitForSingleObject( m_killEvent, 1 )`） | `07_server.md` §8.3.4 |
| 交易 API 使用次數 | **0**（`BeginTrans`/`SQLEndTran`/`SQLSetConnectAttr` 全無）⇒ autocommit | `07_server.md` §8.3.5 |
| 斷線處理 | `08S01`/`24000` → 重連後**直接重送同一句 SQL**（可能重複執行） | `07_server.md` §8.3.6 |
| 查詢字串上限 | 4,096 字元，**超過只記 log 仍照送** | `07_server.md` §8.3.7 |
| 明文 `PWD=` 的 `.dsn` | **519 / 519（全部）**，同一組帳密 | `07_server.md` §8.4 |
| 可執行檔 | 7 個（6 伺服器 + `X2`） | `07_server.md` |
| `exec dbo.*` SP 呼叫點（原始碼） | **2,007**（1,194 個相異名；31 個檔） | `08_database.md` §3.9 |
| `exec dbo.*` 活呼叫點（**TWHK profile**，口徑 A） | **715**（**489** 個相異名）⚠️ **B 級**：無工具可完整重跑（近似值 705/485，見 `08` §3.9.1） | `08_database.md` §3.9.3 |
| SP 定義覆蓋率（TWHK 活路徑） | **53 / 489 = 10.8%**；436 個無定義 | `08_database.md` §3.9.2 |
| `P_` 系列定義數 | **0**（249 個活 SP 名全無定義；另一口徑為 251，見 §3.9.1 口徑表） | `08_database.md` §3.9.2 |
| `#ifdef` 死分支的呼叫點 | **931 點 / 569 名**（`SERV_ALL_RENEWAL_SP` 僅 IN 版開） | `08_database.md` §3.9.3 |
| `%s` 字串參數（非繫結） | **623**；**491（78.8%）無消毒**（輪次 27 更正；原 507/400） | `08_database.md` §3.9.4 |
| `RemoveInvalidMark` 副作用 | 把**一般空格與全形空格**都換成 `*` | `08_database.md` §3.9.5 |
| SP 呼叫巨集 | `DO_QUERY` 1,793 / `NO_ARG` 106 / `NO_PROFILE` **88**（輪次 27 更正） | `08_database.md` §3.10.2 |
| SP 參數個數可反推率 | **98.9%**（695/703 活記錄） | `08_database.md` §3.10.1 |
| 同 SP 多簽名 | **4 / 483**，其中僅 1 個是真的 arity 不同 | `08_database.md` §3.10.3 |
| 活 SP 有可觀測輸出欄位 | **226 / 483（46.8%）** | `08_database.md` §3.10.5 |
| 🔴 bug：`P_GSkill_New_UPD` 漏逗號 | `%d, %d, %d, %d %d` 於 2 處活站點 → SQL 語法錯誤、靜默失效 | `08_database.md` §3.10.4 |
| 🔴 bug：`EBP_BuyCashItemTake_SET` arity | 同 SP 被 4 參數與 5 參數兩種呼叫，TWHK 兩條都活 | `08_database.md` §3.10.4 |
| `UidType` = `__int64` vs `%d` | `%I64d` 用 0 次；`%d` 7,567 次 → 64-bit UID 可能被截斷 | `08_database.md` §3.10.6 |
| SQL Server 表 | **284**（DB1 216 + DB2 68）（輪次 27 更正；原 291） | `08_database.md` |
| SP | 395（DB1）+ 132（DB2） | `08_database.md` |
| SQL 函式 | 21 | `08_database.md` |
| `.dsn` 檔 | 519（**全部**含明文 PWD） | `08_database.md` |
| 資料庫 | **22 個**（`ES_Billing`/`ES_BILLING` 大小寫不同、實為同一庫） | `08_database.md` §0.2 |
| 資產 `.kom` | 173 個 / 3.01 GB —— **⚠️ 外部 repo，本 repo 內 0 個** | `04_assets.md` §1 |
| 客戶端 Lua | **913**（`L"...lua"` 寬字串去重；repo 內 719 個與此無關） | `06_gameplay_client.md` §8 |
| `.fx` 著色器 | 3 個 / 1,647 行 | `06_gameplay_client.md` |
| `technique` 數 | 19（程式碼 `RT_END`）；倉庫 `.fx` 僅 14 | `06_gameplay_client.md` |
| EventID 槽位 / 真實訊息 ID | **3,386 / 3,383**（+2 別名不佔槽） | `03_packets.md` §1.2.2 |
| 幽靈 guard 巨集（struct 永遠不存在） | **245**（59 個 guard） | `03_packets.md` §8.1.5 |
| `DECL_PACKET` 總數（6 封包標頭） | **2,090**（活 **1,688** / 死 402） | `03_packets.md` §8.1.5 |
| `DECL_DATA` 總數 | **313**（活 **259** / 死 54） | `03_packets.md` §8.1.5 |
| 序列化 schema 總量 | **1,947**（1,688 + 259） | `03_packets.md` §8.1.5 |
| 有 handler 的訊息 | **1,467** | `03_packets.md` §8.1.5 |
| 訊息路徑分類（4 條路徑） | 多路徑 **756** / 僅伺服器 handler **1,451** / 僅發送端 **444** / 僅客戶端註冊 **4** | `03_packets.md` §8.1.6 |
| **完全無任何路徑的訊息** | **729**（其中 **614** 有現成程式碼被 `#ifdef` 關掉、**115** 連 struct 都沒有） | `03_packets.md` §8.1.6 |
| 有活路徑、必須實作的訊息 | **2,652**（以「分派點是否存在」為準，`2,872 − 220`） | `03_packets.md` §8.1.6.1 |
| 客戶端 `Handler_*` 函式 | **1,179**（`X2Lib/`，前綴會剝除） | `03_packets.md` §8.1.6 |
| 伺服器路由具名常數 `PI_*` | **84 + `PI_NULL`**（`ePerformerID`，非 `_ENUM` 巨集） | `07_server.md` §5.3 |
| 送包出口 | **4 類**：`KncSend` 364（`.h` 251 / `.cpp` 113）、`SetData` 282、`Session::SendPacket` 12、本行程 `Queueing*` 381 | `07_server.md` §5A.1 |
| `ImplPfID` 綁定 | **101 處**（26 處綁 `PI_NULL`）→ 75 個有效，覆蓋 **61 個** `PI_*` | `07_server.md` §5A.2 |
| 分派函式 / 實作數 | **5 種**：`ProcessEvent`102、`ProcessNativeEvent`6、`ProcessRecvEvent`1、`ProcessEventExpand`1、`ProcessAdminEvent`1 | `07_server.md` §5A.3 |
| 分派目標（去重前 / 後） | **2,831 / 2,495** 個相異 EventID | `07_server.md` §5A.3 |
| `KGSUser` 的分派量 | **1,250**（佔全體 44%，用 `EVENT_HANDLER` 巨集，非 `CASE`） | `07_server.md` §5A.4 |
| `KGSUser` TWHK 生效分派 | **1,084** 次出現（22 個子系統；含 `GSUserParty.h` 75 條不編譯） | `07_server.md` §5A.4.2 |
| `KGSUser` 最大子系統 | `GSUserGameCommon.h` 151 / `GSUserRoomCommon.h` 101 / `GSUserAdminCheat.h` 79 | `07_server.md` §5A.4.2 |
| 執行期載入的 shader 檔 | `XRenderer.fx`（`KTDGXRenderer.cpp:1156`，從 `.kom` 載入；repo 內只有 14/19 個 technique 的除錯副本） | `09_webgpu_client.md` §3.1.2 |
| 缺失的 5 個 technique | `ADD_CARTOON` / `ADD_CARTOON_BLACK_EDGE` / `ADD_CARTOON_COLOR_EDGE` / `CARTOON_FADE` / `CARTOON_FADE_NONTEX` | `09_webgpu_client.md` §3.1.2 |
| render state 陣列 | `KTDGManager.cpp` **13** 個（生效 state 84 條）；全 repo **34** 個 | `09_webgpu_client.md` §3.1.3 |
| TWHK 整檔可刪的子系統 | `GSUserGiant.h`（7 條全死於 `SERV_COUNTRY_CN`） | `07_server.md` §5A.4.2 |
| `ServerDefine_Global.h` 的 `#undef` 清單 | **37 條**（27 條附日期，2011-03 ～ 2013-03） | `03_packets.md` §8.1.7 |
| 無路徑訊息的 guard 巨集 | **133 個**（`//#define` 68 / `#undef` 25 / 僅他國 36 / 未知 4） | `03_packets.md` §8.1.7.2 |
| 影響最大的單次關閉 | `SERV_LOCAL_RANKING_SYSTEM`（**47 個 EventID**，2013-03-28 三項功能同日關閉） | `03_packets.md` §8.1.7.1 |
| `KGSUser` 七個工單的 EventID 清單 | **1,084 條**（P0 252 / P1 195 / P2 110 / P3 172 / P4 103 / P5 185 / PX 67） | `07_server.md` §5A.4.3 |
| `_CASE` 型別改綁 | **410 / 427 站點**（struct 374 / 純量 31 / STL 5） | `03_packets.md` §8.1.5.2 |
| 無定義 SP 的呼叫契約 | **430 個名字**（`P_` 251）；arity 分佈已反推 | `08_database.md` §3.10.8 |
| 對帳式 −91 的拆解 | 75（`GSUserParty.h` 不編譯）+ **16**（`#ifdef/#else` 互斥分支，非 bug） | `07_server.md` §5A.4.3 |
| 綁了 PI 卻無任何分派的類別 | **41** | `07_server.md` §5A.5 |
| 真實封包 struct | **1,947**（1,688 `DECL_PACKET` + 259 `DECL_DATA`） | `03_packets.md` §8.1.5 |
| 封包 `typedef` 別名訊息 | **417** 宣告 / 410 相異名 / 192 型別（輪次 24 更正；原 415） | `03_packets.md` §8.2 |
| `SERIALIZE_DEFINE_PUT` 實作 | **2,403** 支（活，`KncWX2Server/`） | `03_packets.md` §8.4.3 |
| 同檔兩份 `DECL_PACKET`（`#ifdef` 分歧） | **17** 組 | `03_packets.md` §8.4.4 |

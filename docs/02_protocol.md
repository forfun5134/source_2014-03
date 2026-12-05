# 02 — 通訊協定：Legacy Wire、相容層與新協定

本卷定義三件事：

1. **Legacy wire**：2014 年版本在 TCP 上實際跑的二進位格式（完整、位元級）。
2. **相容層（Adapter）**：新系統如何在同一份遊戲邏輯上重現 legacy wire，以支援舊客戶端、舊工具與離線回放。
3. **新協定（Default Path）**：WebSocket/HTTP2 + TLS + TypedArray 二進位，作為預設傳輸。

---

## 第一部分：Legacy Wire

### 1. 檔案對照

| 檔案 | 內容 |
|---|---|
| `KNCSDK/Include/Serializer/BaseTypes.h` | `UCHAR/USHORT/DWORD/UINT/INT64/UINT64` 定義 |
| `KNCSDK/Include/Serializer/SerDefs.h` | `SerializeTag` 列舉（25 個 tag）與 `SERIALIZE_*` 巨集 |
| `KNCSDK/Include/Serializer/SerializeMacro.h` | `DECL_DATA` / `DECL_PACKET` / `PUT` / `GET` / `PUTARRAY` |
| `KNCSDK/Include/Serializer/Serializer.{h,cpp}` | 序列化核心 |
| `KNCSDK/Include/Serializer/SerBuffer.{h,cpp}` | 位元組緩衝 + zlib 壓縮 |
| `KNCSDK/Include/Serializer/Ser{Vector,List,Deque,Map,Set,Pair}.h` | STL 容器序列化 |
| `KNCSDK/Include/KncSecurity/*` | `KSecureBuffer`、`KSecurityAssociation`、`KSADatabase` |
| `KncWX2Server/Common/Event.{h,cpp}` | `KEvent`、`KPerformerInfo`、`_CASE` |
| `KncWX2Server/Common/Socket/Session.cpp` | framing、SA 交換、心跳、失敗計數 |

### 2. `KSerializer` 基本型別（精確規格）

`KSerializer` 有兩種模式：`tagging = true`（每筆資料前多 1 byte tag）與 `tagging = false`。
**實務上所有封包都用 `tagging = false`**（`KEvent::SetData`、`KSession::SendPacket` 皆未傳 `true`）。
因此以下為 `tagging = false` 的實際位元格式。

| C++ 型別 | 位元組 | 位元組序 | 備註 |
|---|---|---|---|
| `char` | 1 | — | 有號 |
| `UCHAR` | 1 | — | |
| `bool` | 1 | — | `1` = true，其餘視為 false（讀取端判斷 `val == 1`） |
| `short` | 2 | **大端** | `HTON_I16` |
| `USHORT` | 2 | 大端 | |
| `int` | 4 | 大端 | `HTON_I32` |
| `DWORD` | 4 | 大端 | |
| `UINT` | 4 | 大端 | 直接轉 `DWORD` |
| `INT64` / `UINT64` | 8 | 大端 | `HTON_I64` |
| `float` | 4 | 大端 | `HTON_F32`（IEEE-754 bit swap） |
| `double` | 8 | 大端 | `HTON_F64` |
| `wchar_t` 單值 | 4 | **原生（小端 on x86）** | 直接 `WriteBytes(&x, sizeof(T))`，**未做位元組序轉換**；實務上幾乎不用單值 `wchar_t` |

> ⚠️ **關鍵陷阱**：`wchar_t` 單值沒有做 `HTON` 轉換，但 `std::wstring` 的內容是 `memcpy` 原始 UTF-16LE。
> 新實作必須「照抄」（即 `wstring` 內容為小端 UTF-16LE）。

### 3. 字串與容器

```
std::string  := DWORD(byteLen, 大端) + bytes[byteLen]        // 無 NUL 結尾
std::wstring := DWORD(byteLen, 大端) + UTF-16LE[byteLen]     // byteLen 必須為偶數
```

- `Get(std::wstring&)` 會檢查 `size % 2 != 0` → 失敗，並檢查剩餘長度是否足夠。
- 空字串：`DWORD 0`，之後無資料。

容器（`SerVector.h` 等）格式統一為：

```
container := DWORD(count, 大端) + element[count]
```

- `std::vector<T>`、`std::list<T>`、`std::deque<T>`、`std::set<T>`、`std::multiset<T>`、`std::map<K,V>`（元素為 `pair`）、`std::multimap<K,V>`。
- `std::pair<A,B>` := `A` 緊接 `B`。
- 陣列 `PutArray(objs, n)` := `DWORD(n)` + 元素；`GetArray` 需呼叫端先給容量上限，超過即失敗（防 DoS）。

### 4. `KSerBuffer`（嵌套緩衝）

`KSerBuffer` 是「資料中的資料」，用於 `KEvent::m_kbuff`：

```
KSerBuffer := DWORD(len, 大端)
             + (len == 0 ? ∅ : BOOL(isCompressed) + raw[len])
```

- `isCompressed` 為 1 byte bool。
- 若 `isCompressed == true`，`raw` 的內容是：
  ```
  DWORD(originalLen, 小端!) + zlib_deflate(data, level=1)
  ```
  注意：`KSerBuffer::Compress()` 直接 `Write(&dwOriginSize, sizeof(dwOriginSize))`，**未做位元組序轉換**，故為原生小端。
  壓縮用 `compress2(..., Z_BEST_SPEED=1)`。

> 這是一個真正的「大小端混用」陷阱：外層 `DWORD len` 是大端，內部壓縮標頭是原生小端。

### 5. `KEvent` 的線上格式

```cpp
SERIALIZE_DEFINE_PUT( KEvent, obj, ks ) {
    ks.Put( obj.m_kDestPerformer );   // KPerformerInfo
    ks.Put( obj.m_anTrace[0] );       // INT64 大端
    ks.Put( obj.m_anTrace[1] );       // INT64 大端
    ks.Put( obj.m_usEventID );        // USHORT 大端
    ks.Put( obj.m_kbuff );            // KSerBuffer
}
```

```
KPerformerInfo := DWORD(performerID, 大端) + std::set<UidType>
                 // set 展開為 DWORD(count) + INT64[count]（升冪）
```

完整 `KEvent`：

| 偏移 | 大小 | 欄位 |
|---|---|---|
| 0 | 4 | `m_dwPerformerID`（大端） |
| 4 | 4 | `uidCount`（大端） |
| 8 | 8×N | UID 陣列（大端 INT64，升冪） |
| 8+8N | 8 | `m_anTrace[0]` |
| 16+8N | 8 | `m_anTrace[1]` |
| 24+8N | 2 | `m_usEventID` |
| 26+8N | 4 | `payloadLen`（大端） |
| 30+8N | 1 | `payloadCompressed` |
| 31+8N | L | payload（序列化後的封包結構） |

`SERV_KEVENT_FROM` 啟用時（TWHK 服務版預設啟用），`m_usFromType` **不參與序列化**（不在 `Put` 清單中），
它是進程內標記（`EFT_SERVER` / `EFT_CLIENT`），僅用於防止客戶端偽造來源。

### 6. 加密記錄：`KSecureBuffer`

#### 6.1 參數

| 項目 | 值 |
|---|---|
| `SpiType` | `unsigned int`（4 bytes） |
| `SeqType` | `unsigned int`（4 bytes） |
| `AUTH_KEY_SIZE` | 8 bytes |
| `CRYPTO_KEY_SIZE` | 8 bytes |
| `IVSize` | 8 bytes |
| `ICVSize` | **10 bytes**（HMAC-MD5 截斷） |
| `BlockSize` | 8 bytes（DES） |
| `MaxExtraPadBlocks` | 1 |
| 加密演算法 | `CryptoPP::CBC_Mode<DES>` |
| 認證演算法 | `CryptoPP::HMAC<MD5>`，`TruncatedFinal(icv, 10)` |

#### 6.2 記錄格式（送出方向，`Create_notRWM`）

```
offset  size   content
0       4      SPI        (原生小端 — 直接 Append(m_nSPIndex))
4       4      Seq        (原生小端)
8       8      IV         (每 byte 為 'A'..'h' 隨機：'A' + rand()%40)
16      P      DES-CBC 密文
P = payloadLen + padBytes + 1
```

其中：

```
padBytes = 8 - ((payloadLen + 1) % 8) + 8 * (nRand % 2)     // nRand 恆為 0（已註解掉）
```

因此實務上 `padBytes = 8 - ((payloadLen+1) % 8)`，範圍 1..8。
填充內容為 `1,2,3,...,padBytes`（RFC 2406 風格）。
密文最後一個 byte 是 `padBytes`（1 byte，**未加密前附加**，所以實際是加密的一部分）。

ICV：

```
ICV = HMAC-MD5(authKey, bytes[0 .. 16+P))[0..10)
```

即 ICV 涵蓋 **SPI + Seq + IV + 密文**（不含 ICV 本身）。

完整記錄長度 = `16 + P + 10`。

#### 6.3 接收驗證順序（`IsAuthentic_notRWM`）

1. `IsValidSPIndex`：讀取 offset 0 的 4 bytes 為 SPI，檢查 SADB 是否存在；不存在則回退到 SPI 0（default SA）。
2. `IsValidSize`：長度至少 `4+4+8+10` = 26 bytes。
3. （非 SPI 0 且 `bCheckSequenceNum`）`IsValidSequenceNum_notRWM`：要求 `Seq == LastSeq + 1`（嚴格遞增，無 replay window）。
4. `IsValidICV`：以 `authKey` 重算 HMAC-MD5，取前 10 bytes 比對；以常數時間比較為佳（原始碼用 `memcmp`）。
5. 驗證通過後 `GetPayload_notRWM`：解密、讀取最後 1 byte 的 `padBytes`、檢查填充值 `1..padBytes`、截除。

#### 6.4 SPIndex 0 的預設 SA

`KSADatabase` 建構時插入 `SPI 0 → KSecurityAssociation()`（金鑰全為 0 的預設物件）。
**設計意圖**（原始碼註解明述）：TCP 連線建立後，第一筆 `E_ACCEPT_CONNECTION_NOT` 必須以 SPI 0 驗證，
因為此時客戶端還沒有正式金鑰。

#### 6.5 金鑰交換

```
Server                                    Client
  │  (accept)                                │
  │  CreateNewSA(&spi)  → 隨機 spi, 隨機金鑰 │
  │  ── E_ACCEPT_CONNECTION_NOT ──────────►  │  以 SPI 0 加密
  │     KEvent{ E_ACCEPT_CONNECTION_NOT,     │
  │       spi: UINT, sa: KSecurityAssociation}│
  │                                          │  SADB.Insert(spi, sa)
  │                                          │  m_nSPIndex = spi
  │  ◄──────── 後續封包以 spi 加密 ──────────  │
```

`KSecurityAssociation` 的序列化內容（`SERIALIZE_*`）：`authKey`（`KByteStream` = DWORD len + bytes，8 bytes）、
`cryptoKey`（8 bytes）、`sequenceNum`、`lastSequenceNum`、`replayWindowMask`。
`ResetRandomizeKey()` 以 `CryptoPP::RandomNumberGenerator` 產生金鑰。

`SECURE_KEY_WAITING_TIME`：伺服器等待客戶端回送金鑰確認的時間，逾時則 `ReserveDestroy()`。

#### 6.6 反 DoS 機制（TWHK 服務版啟用）

- `NetLayer:SetCheckSequenceNum( true )`
- `NetLayer:SetPacketAuthFailLimit( 100 )`
- `KSession` 每次 `IsAuthentic_notRWM` 失敗 → `IncreasePacketAuthFailCnt()`；
  當 `> limit` 時記錄 `"Find Traffic Attacker!"`，設定 `eSIColDR_Traffic_Attack`，斷線且**不呼叫 `InitRecv()`**（避免 IOCP 事件繼續產生）。
- `SERV_CHECK_RECV_BUFFER_FULL`：當 `usPacketLen > MAX_PACKET_SIZE(32768)` 時記錄 `"[Disconnect] Recv Buffer Full!"` 並斷線。

### 7. TCP framing

```
bytes[0..2)  = USHORT totalLen  （小端，值 = 2 + secureRecordLen）
bytes[2..)   = KSecureBuffer 記錄
```

- 讀取端在 `while (m_dwLeft >= sizeof(USHORT))` 迴圈中，先讀 2 bytes 長度，再等資料齊備。
- **注意**：長度前置是**小端**（`bsbuff.Assign(len, sizeof(USHORT))` 直接寫記憶體），
  與封包內部的**大端**序列化形成對比。這是 legacy wire 最容易寫錯的地方。

**位元組序總表**

| 位置 | 位元組序 |
|---|---|
| TCP 長度前綴（2 bytes） | 小端 |
| SPI / Seq / IV（secure header） | 小端 |
| `KEvent` 內所有整數 | 大端 |
| `KSerBuffer` 的壓縮原始長度 | 小端 |
| `wstring` 內容 | UTF-16LE |

### 8. 心跳與逾時

| 常數 | 值 | 出處 |
|---|---|---|
| `E_HEART_BEAT` 發送週期 | 15 秒 | `KSession::Tick` |
| zombie 判定 | 60 秒無心跳 | `KSession` |
| 心跳封包 | 不記錄 log、不寫統計 | `if (m_usEventID != E_HEART_BEAT)` 守衛 |
| `Run()` 迴圈等待 | 100 ms（0.1s） | `WaitForMultipleObjects(..., 100)` |

### 9. 參考實作：TypeScript 骨架

```ts
// packages/legacy-codec/src/writer.ts
export class LegacyWriter {
  private buf = new Uint8Array(1024);
  private view = new DataView(this.buf.buffer);
  private pos = 0;
  private grow(n: number) { /* 2x 擴容 */ }

  u8(v: number)  { this.grow(1); this.buf[this.pos++] = v & 0xff; }
  u16be(v: number){ this.grow(2); this.view.setUint16(this.pos, v, false); this.pos += 2; }
  u32be(v: number){ this.grow(4); this.view.setUint32(this.pos, v >>> 0, false); this.pos += 4; }
  i64be(v: bigint){ this.grow(8); this.view.setBigInt64(this.pos, v, false); this.pos += 8; }
  f32be(v: number){ this.grow(4); this.view.setFloat32(this.pos, v, false); this.pos += 4; }
  bool(v: boolean){ this.u8(v ? 1 : 0); }

  str(s: string)  {                       // std::string（ASCII/UTF-8 bytes）
    const b = new TextEncoder().encode(s);
    this.u32be(b.length); this.bytes(b);
  }
  wstr(s: string) {                       // std::wstring（UTF-16LE，長度為位元組數）
    const b = new Uint8Array(s.length * 2);
    const dv = new DataView(b.buffer);
    for (let i = 0; i < s.length; i++) dv.setUint16(i * 2, s.charCodeAt(i), true);
    this.u32be(b.length); this.bytes(b);
  }
  bytes(b: Uint8Array) { this.grow(b.length); this.buf.set(b, this.pos); this.pos += b.length; }
  container<T>(items: T[], put: (t: T) => void) {
    this.u32be(items.length);
    for (const it of items) put(it);
  }
  finish(): Uint8Array { return this.buf.subarray(0, this.pos); }
}
```

```ts
// packages/legacy-secure/src/record.ts
export interface SecureRecord { spi: number; seq: number; iv: Uint8Array; cipher: Uint8Array; icv: Uint8Array; }

export function encodeRecord(sa: SecurityAssociation, payload: Uint8Array): Uint8Array {
  const seq = sa.nextSeq();
  const iv  = randomIv();                       // 8 bytes，'A'..'h'
  const padLen = 8 - ((payload.length + 1) % 8);
  const plain = new Uint8Array(payload.length + padLen + 1);
  plain.set(payload, 0);
  for (let i = 1; i <= padLen; i++) plain[payload.length + i - 1] = i;
  plain[plain.length - 1] = padLen;

  const cipher = desCbcEncrypt(sa.cryptoKey, iv, plain);
  const head = concat(u32le(sa.spi), u32le(seq), iv, cipher);
  const icv  = hmacMd5(sa.authKey, head).subarray(0, 10);
  return concat(head, icv);
}
```

> **注意**：Node/Bun 內建 crypto **不支援 DES**（OpenSSL 3 預設關閉 legacy provider）。
> 相容層必須自帶純 TS 的 DES 實作（`packages/legacy-secure/src/des.ts`），或載入 OpenSSL legacy provider。
> 規格建議：實作純 TS DES（~400 行，可用公開測試向量驗證），避免部署環境依賴。

---

## 第二部分：相容層設計

### 10. 目標

1. **舊客戶端可連新伺服器**（用於驗證重寫正確性）。
2. **舊資料/回放可重播**（把 legacy 封包流當成測試向量）。
3. **同一份遊戲邏輯**同時服務 legacy 與新協定（不重複實作）。

### 11. 架構

```
                 ┌─────────────────────────────┐
   Legacy TCP ──►│ LegacyTransport             │
   (DES/HMAC)    │  frame → KEvent → Message   │──┐
                 └─────────────────────────────┘  │
                 ┌─────────────────────────────┐  ├──► MessageBus ──► Realm
   WSS binary ──►│ WsTransport                 │  │       (GameMessage)
   (TLS)         │  frame → Envelope → Message │──┘
                 └─────────────────────────────┘
```

- `MessageBus` 是唯一的邏輯入口，訊息型別為 `GameMessage`。
- `LegacyTransport` 內部把 `KEvent` 轉成 `GameMessage`：`performerID` → `RealmAddress`、`memberUID` set → `broadcastGroup`、
  `eventId` 原值保留、`payload` 以 `LegacyReader` 解成對應的 `interface`。
- 反向（伺服器 → 客戶端）在 `LegacyTransport` 用 `LegacyWriter` 重新序列化。

### 12. 訊息描述表（single source of truth）

舊系統的封包結構散在 `CommonPacket.h`（243 個 `DECL_DATA`）、`ClientPacket.h`（10 個 `DECL_DATA`、776 個 `DECL_PACKET`）、
`ServerPacket.h`（33 個 `DECL_DATA`、887 個 `DECL_PACKET`），
序列化實作在對應 `.cpp`（`CommonPacket.cpp` 320 對、`ClientPacket.cpp` 785 對、`ServerPacket.cpp` 919 對 `SERIALIZE_DEFINE_PUT/GET`）。

新系統以**宣告式 schema** 描述，範例：

```ts
// packages/protocol/src/schema/common.ts
export const KItemAttributeEnchantInfo = struct('KItemAttributeEnchantInfo', {
  m_cAttribEnchant0: i8,
  m_cAttribEnchant1: i8,
  m_cAttribEnchant2: i8,
});

export const KItemInfo = struct('KItemInfo', {
  m_iItemID:        i32,
  m_cUsageType:     i8,
  m_iQuantity:      i32,
  m_sEndurance:     i16,
  m_ucSealData:     u8,
  m_cEnchantLevel:  i8,
  m_kAttribEnchantInfo: KItemAttributeEnchantInfo,
  m_vecItemSocket:  vec(i32),        // SERV_ITEM_OPTION_DATA_SIZE 啟用時為 i32，否則 i16
  m_vecRandomSocket:vec(i32),        // SERV_NEW_ITEM_SYSTEM_2013_05
  m_cItemState:     i8,              // 同上
  m_sPeriod:        i16,
  m_wstrExpirationDate: wstring,
  m_iGoldTicketKeyUID:  uid,         // SERV_GOLD_TICKET
  m_byteExpandedSocketNum: u8,       // SERV_BATTLE_FIELD_BOSS
});
```

`struct()` 產生的描述物件同時具備：
- `encode(value, writer)`：legacy 序列化
- `decode(reader)`：legacy 反序列化
- `encodeNew(value, buf)`：新協定序列化（見 §20）
- `schema`：可供程式碼產生（型別、文件、驗證器）

**這份 schema 是整個重寫的骨幹**：只要 schema 與 legacy 序列化位元級一致，就能用回放資料自動驗證。

### 13. 版本旗標的處理

舊碼以 742 個 `SERV_*` 巨集切換欄位，造成**同一 EventID 有多種位元佈局**。
新系統以「**協定版本（ProtoVersion）**」表示一組旗標快照：

```ts
export interface ProtoProfile {
  name: string;              // 'TWHK_2014_03'
  flags: ReadonlySet<string>;
}
export const TWHK_2014_03: ProtoProfile = { name: 'TWHK_2014_03', flags: new Set([
  'SERV_PVP_NEW_SYSTEM', 'SERV_2012_PVP_SEASON2', 'SERV_BATTLE_FIELD_SYSTEM',
  'SERV_NEW_ITEM_SYSTEM_2013_05', 'SERV_ITEM_OPTION_DATA_SIZE', 'SERV_GOLD_TICKET',
  'SERV_BATTLE_FIELD_BOSS', 'SERV_REFORM_THE_GATE_OF_DARKNESS', 'SERV_TITLE_DATA_SIZE',
  'SERV_LIMITED_DUNGEON_PLAY_TIMES', 'SERV_UNIT_WAIT_DELETE', 'SERV_PC_BANG_TYPE',
  'SERV_SKILL_NOTE', 'SERV_SKILL_PAGE_SYSTEM', 'SERV_SERVER_BUFF_SYSTEM',
  'SERV_KEVENT_FROM', 'SERV_SEPARATE_NET_ERROR', 'SERV_SERVER_ROLL_TYPE',
  'SERV_PRIVATE_IP_SERVER_NETWORKING', 'SERV_UNITED_SERVER_EU',
  'SERV_DUNGEON_OPTION_IN_LUA', 'SERV_DUNGEON_REQUIRE_ITEM_LEVEL',
  'SERV_NEW_DEFENCE_DUNGEON', 'SERV_PVP_REMATCH', 'SERV_INTEGRATE_THE_CHANNEL_INFO',
  'SERV_CHECK_RECV_BUFFER_FULL', 'SERV_DISCONNECT_LOG_FOR_SENDBUFFERFULL',
  'SERV_SELECT_UNIT_NEW', 'SERV_DAILY_CHAR_FIRST_SELECT', 'SERV_SELECT_UNIT_PACKET_DIVISION',
  // ... 完整清單見附錄 A
]) };
```

`struct()` 的欄位可用 `on(flag)` 條件化：

```ts
const KUnitInfo = struct('KUnitInfo', {
  m_iOwnerUserUID: uid,
  m_cAuthLevel: i8,
  // ...
  m_kLastPos: on('SERV_BATTLE_FIELD_SYSTEM', KLastPositionInfo),
  m_mapID:    off('SERV_BATTLE_FIELD_SYSTEM', i32),
  // ...
});
```

- 每個 profile 產生一份「扁平化 schema」。執行期只使用扁平化結果，零條件判斷。
- profile 的選擇由連線握手決定：legacy 連線 → `TWHK_2014_03`；新客戶端 → 最新 profile。

### 14. 驗證策略

1. **回放測試**：錄製伺服器與舊客戶端之間的 TCP 流（含 SA 交換），在 CI 中重跑 `LegacyTransport`，
   比對 `GameMessage` 序列與封包 bytes 完全一致。
2. **雙向模糊測試**：對每個 schema，產生隨機合法值 → encode → decode → 深層比對；再對隨機 bytes 做 decode 確認不崩潰、不越界。
3. **大小邊界測試**：空字串、256 字元字串、`INT64` 極值、`float` NaN/Inf、空容器、超大容器（驗證 DoS 上限）。

---

## 第三部分：新協定（預設路徑）

### 20. 設計原則

| 原則 | 說明 |
|---|---|
| TLS 為前提 | 所有連線走 `wss://` 或 HTTP/2 + TLS；不再自製加密層 |
| 二進位、可選壓縮 | `ArrayBuffer` payload；`permessage-deflate`（WebSocket）或 HTTP/2 內建 |
| 明確版本 | 握手交換 `protoVersion` 與 `schemaHash`，不匹配即拒絕 |
| 無狀態 framing | 每則訊息自帶長度，可 pipeline |
| 可重放 | 每則訊息有 `seq`；伺服器記錄 `ackSeq`，用於重連續傳 |

### 21. 訊息外框（`Envelope`）

```ts
export interface Envelope {
  v: number;            // protocol version（u16）
  op: number;           // 操作碼：0=request, 1=response, 2=notify, 3=sync, 4=control
  id: number;           // EventID 原值（u16），語意與 legacy 相同
  seq: number;          // 連線內遞增序號（u32）
  ack: number;          // 對端最後確認的 seq（u32）
  corr: number;         // 對應的請求 seq（u32，0 表示非回應）
  body: Uint8Array;     // 訊息內容
}
```

線路編碼（固定 16 bytes 標頭 + body）：

```
u8   v
u8   op
u16  id      (big-endian)
u32  seq     (big-endian)
u32  ack     (big-endian)
u32  corr    (big-endian)
u32  bodyLen (big-endian)
body[bodyLen]
```

選用 big-endian：與 schema 內部整數一致，避免再犯 legacy 的大小端混用錯誤。
`bodyLen` 上限 64 KiB；超過則以 `ChunkedBody`（`op=3` 的 `chunk` 子型別）傳輸。

### 22. body 編碼

三段式：**控制標頭 + 可選壓縮旗標 + 內容**。

```
u8   codec          // 0 = raw schema, 1 = zstd, 2 = msgpack-like TLV
u32  rawLen         // 解壓後長度
...  content
```

- `codec = 0`：直接使用 schema 的「新協定編碼」。與 legacy 編碼的差異：
  - 整數一律 **varint（LEB128，zigzag for signed）**；
  - `bool` 用 1 bit（bit-packed flags 區）；
  - `wstring` 一律 **UTF-8 + varint 長度**，不再用 UTF-16；
  - 容器用 varint 長度前綴。
- `codec = 1`：整段以 zstd 壓縮（Bun 內建 `Bun.zstdCompress`）。
- `codec = 2`：TLV 模式，供「未知欄位可跳過」的前向相容。

### 23. 同步通道（`op = 3`）

沿用 legacy 差分模型的語意（見 `01_architecture.md` §5.3），但改為：

```ts
// 伺服器 → 客戶端
interface SyncFrame {
  tick: number;            // 伺服器 tick
  baselineSeq: number;     // 此 delta 所基於的 baseline 版本
  actors: ActorDelta[];
}
interface ActorDelta {
  uid: bigint;
  flags: number;           // 32-bit，語意由 SyncFieldSpec 表定義
  values: Uint8Array;      // 只含 flags 標記的欄位，varint/f32 混合
}
```

- `flags` 擴充到 32 bits（legacy 只有 16 bits，已經不夠用）。
- `baselineSeq` 允許客戶端偵測「delta 鏈斷裂」，要求重送完整快照：
  客戶端送 `op=4, id=SYNC_RESYNC_REQ`，伺服器回應 `ActorSnapshot[]`。
- 高頻位置更新走 **WebRTC DataChannel（unreliable）**；若不可用，走 WebSocket 但每隔 N 幀合併。

### 24. 握手流程

```
Client                                    Server
  │  WSS connect (TLS 1.3)                  │
  │  ── op=4 HELLO ───────────────────────► │  { v, schemaHash, clientBuild, locale }
  │  ◄──────────────── op=4 HELLO_ACK ────  │  { v, sessionId, serverTime, tickRate,
  │                                         │    profile: 'TWHK_2014_03' 或 'modern' }
  │  ── op=0 EGS_CONNECT_REQ ─────────────► │
  │  ◄──────────────── op=1 EGS_CONNECT_ACK │  { result, serverKey? }
  │  ── op=0 EGS_VERIFY_ACCOUNT_REQ ──────► │
  │  ◄──────────────── EGS_VERIFY_ACCOUNT_ACK
  │  ... 之後與 legacy 相同的訊息序列
```

**重要**：握手後的訊息序列與 legacy **完全一致**（相同的 EventID、相同的語意），
差別僅在於位元編碼（varint vs 大端定長）與傳輸（WSS vs TCP+DES）。

### 25. 錯誤與重連

| 情況 | 行為 |
|---|---|
| TLS 失敗 | 客戶端顯示「無法建立安全連線」，不重試（避免降級攻擊） |
| `schemaHash` 不符 | 回 `HELLO_NACK { reason: 'SCHEMA_MISMATCH', required: <hash> }`，客戶端觸發更新 |
| 心跳逾時（30s） | 斷線，客戶端以指數退避重連（1s, 2s, 4s…上限 30s） |
| 重連成功 | `op=4 RESUME_REQ { sessionId, lastAckSeq }`；伺服器若保有 session 則續傳，否則要求完整重登 |
| 伺服器主動踢除 | `op=4 KICK { reason: NetErrorID, message }`（ID 沿用 `NetError_def_TW.h` 的列舉值） |

### 26. 傳輸選擇

| 用途 | 傳輸 | 理由 |
|---|---|---|
| 登入、選角、清單、商店、信件 | WebSocket（可靠、有序） | 低頻、需保證送達 |
| 戰鬥同步（位置、動作） | WebRTC DataChannel（unreliable, unordered） | 低延遲、丟包可容忍 |
| 資產下載 | HTTP/2（Bun `Bun.serve` 靜態 + Range） | 可快取、可並行 |
| 大廳/公告 | HTTP GET（輪詢）或 SSE | 可 CDN 化 |
| 伺服器間 | Bun 內部 `MessagePort`（單進程）或 `Bun.connect` + mTLS（多進程） | — |

### 27. 流量估算

以 4 人副本、50 Hz 同步、每人每秒 4 次動作事件估算：

| 項目 | 大小 | 頻率 | 每秒 |
|---|---|---|---|
| SyncFrame（4 actors，平均 12 bytes/actor） | ~64 B | 20 Hz | 1.28 KB |
| 動作/技能事件 | ~30 B | 4 Hz × 4 人 | 0.48 KB |
| 傷害回報 | ~40 B | 命中時 | ~0.2 KB |
| 心跳/控制 | 16 B | 0.1 Hz | 2 B |
| **合計上行（每人）** | | | **≈ 2 KB/s** |
| 下行（4 人互看） | | | **≈ 8 KB/s** |

比 legacy（未壓縮、UTF-16、定長整數）約節省 **55–70%** 頻寬。

### 28. 安全要點

1. **伺服器權威**：所有傷害、掉落、金錢、經驗值由伺服器計算；客戶端只送「意圖」（`op=0` 的輸入訊息）。
2. **速率限制**：每個 EventID 有獨立配額（例如 `EGS_*_SYNC` 上限 60/s、`EGS_*_BUY` 上限 5/s），
   超出即計入 `PacketAuthFailCnt`（沿用 legacy 的 100 次上限）。
3. **輸入驗證**：所有 schema 解碼必須帶長度上限；容器長度上限 4096（可依型別調整）。
4. **重放防護**：`seq` 嚴格遞增 + `sessionId` 綁定；`corr` 必須對應未完成的請求。
5. **不再使用 DES**：新協定完全依賴 TLS；legacy 的 DES 僅存在於相容層，且預設關閉。

---

## 附錄 A：TWHK 服務版關鍵旗標（節錄）

完整清單可從 `KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_TWHK.h` 與各 `Always_*.h` 抽取，共 742 個。

以下為**影響 wire format** 的旗標（必須納入 `ProtoProfile`）：

| 旗標 | 影響 |
|---|---|
| `SERV_PVP_NEW_SYSTEM` | `KUnitInfo` 的 PvP 欄位群完全不同 |
| `SERV_2012_PVP_SEASON2` | `KUnitInfo` 增加 `m_cRank`、`m_fKFactor` 等 |
| `SERV_BATTLE_FIELD_SYSTEM` | `KUnitInfo` 的 `m_kLastPos` vs `m_nMapID`；`KRoomInfo` 增加 `m_iBattleFieldID` |
| `SERV_NEW_ITEM_SYSTEM_2013_05` | `KItemInfo` 增加 `m_vecRandomSocket`、`m_cItemState` |
| `SERV_ITEM_OPTION_DATA_SIZE` | `m_vecItemSocket` 元素型別 i32 vs i16 |
| `SERV_GOLD_TICKET` | `KItemInfo` 增加 `m_iGoldTicketKeyUID` |
| `SERV_BATTLE_FIELD_BOSS` | `KItemInfo` 增加 `m_byteExpandedSocketNum`；`KLastPositionInfo` 增加 `m_bIgnoreLastTouch` |
| `SERV_TITLE_DATA_SIZE` | `KUnitInfo.m_iTitleID`（int）vs `m_sTitleID`（short） |
| `SERV_LIMITED_DUNGEON_PLAY_TIMES` | `KUnitInfo` 增加 `m_mapDungeonPlay` |
| `SERV_UNIT_WAIT_DELETE` | `KUnitInfo` 增加刪除/恢復時間欄位 |
| `SERV_PC_BANG_TYPE` | `KUnitInfo` 增加 `m_iPcBangType` |
| `SERV_SKILL_NOTE` / `SERV_SKILL_PAGE_SYSTEM` | `KUnitSkillData` 增加欄位 |
| `SERV_REFORM_THE_GATE_OF_DARKNESS` | `KUnitInfo` 增加 `m_vecBuffInfo` |
| `SERV_SERVER_BUFF_SYSTEM` | `KBuffInfo` 相關結構存在 |
| `SERV_KEVENT_FROM` | `KEvent.m_usFromType`（不序列化，但影響驗證） |
| `SERV_SERVER_ROLL_TYPE` | `KServerInfo` 增加 `m_cServerRollType` |
| `SERV_PRIVATE_IP_SERVER_NETWORKING` | `KServerInfo` 的 IP 欄位拆分為 public/private |
| `SERV_INTEGRATE_THE_CHANNEL_INFO` | `KChannelInfo` 增加 `m_kBonusInfo` |
| `SERV_SELECT_UNIT_PACKET_DIVISION` | `EGS_SELECT_UNIT_ACK` 拆分為 `KDBE_SELECT_UNIT_ACK` |

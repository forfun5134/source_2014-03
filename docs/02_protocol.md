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
| `KNCSDK/Include/Serializer/SerDefs.h` | `SerializeTag` 列舉（**27 個 tag** + `eTAG_LAST` 哨兵）與 `SERIALIZE_*` 巨集 |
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
             + (len == 0 ? ∅ : BOOL(isCompressed, 1 byte，值 0/1) + raw[len])
```

- `isCompressed` 是 `Put(bool)` ⇒ **1 byte，值 0/1**（不是 tag）。
- 若 `isCompressed == true`，`raw[len]` 的內容是：
  ```
  DWORD(originalLen, 小端!) + zlib_deflate(data, level=1)
  ```
  `KSerBuffer::Compress()` 直接 `Write(&dwOriginSize, sizeof(dwOriginSize))`，**未做位元組序轉換**，故為原生小端。
  壓縮用 `compress2(..., Z_BEST_SPEED = 1)`（`SerBuffer.cpp:101`）。
  解壓時先讀 4 bytes 原長、再 `uncompress()`，並檢查 `dwRetSize == dwOriginSize`。

> 這是一個真正的「大小端混用」陷阱：外層 `DWORD len` 是大端，內部壓縮標頭是原生小端。

⚠️ **`len` 的語意會隨 `isCompressed` 改變 —— 這是重寫時最容易搞錯的一點：**

| `isCompressed` | `len` 代表 | `raw` 長度 | **實際解出的 `KEvent` 內容長度** |
|---|---|---|---|
| `0` | **未壓縮資料長度** | `len` | `len` |
| `1` | **壓縮後資料長度**（含那 4 bytes 原長前綴） | `len` | `originalLen`（**≠ `len`**） |

也就是說 `len` **永遠是「後面跟著幾個 byte」**，不是「解壓後多大」。
`KSerBuffer::Compress()` 會 `Clear()` 後重寫，所以 `GetLength()` 在壓縮後回傳的是**壓縮後**大小
（`SerBuffer.cpp:108-112`）。

⇒ **讀取端必須**先讀 `len` bytes 到暫存區、再看 `isCompressed` 決定要不要解壓，
**不能**用 `len` 去 `resize` 解壓後緩衝（會得到「看起來正確但尾端被截斷」的 `KEvent`，
症狀是 EventID 正確、參數卻全 0）。舊程式碼在 `SERIALIZE_DEFINE_GET` 裡
先 `resize(len)` 再 `GetRaw(&m_buf[0], len)`，正是「照 `len` 配置」——
之後 `UnCompress()` 才把它換成解壓內容，順序不能顛倒。

另一個細節：`PutRaw` 會 `WriteTag(eTAG_RAWBYTES)`（`Serializer.cpp:344-351`），
但 `tagging = false` 時 `WriteTag` 是空操作，所以**線上沒有 tag byte**。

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
| 26+8N | 4 | `payloadLen`（大端）— **`KSerBuffer` 的內層欄位** |
| 30+8N | 1 | `m_bCompress` — **條件性：只在 `payloadLen > 0` 時才寫** |
| 31+8N | L | payload（序列化後的封包結構；`payloadLen == 0` 時不存在） |

`SERV_KEVENT_FROM` 啟用時（TWHK 服務版預設啟用），`m_usFromType` **不參與序列化**（不在 `Put` 清單中），
它是進程內標記（`EFT_SERVER` / `EFT_CLIENT`），僅用於防止客戶端偽造來源。

⚠️ **輪次 25 修正表格的兩處**：

1. **`KEvent` 的 `Put` 只有 5 個欄位**（`Event.cpp:113-120`）：
   `m_kDestPerformer`、`m_anTrace[0]`、`m_anTrace[1]`、`m_usEventID`、`m_kbuff`。
   **`payloadLen` 與 `m_bCompress` 不是 `KEvent` 的成員**，它們是 `KSerBuffer` 序列化時寫出的
   （`SerBuffer.cpp:55-60`）：

   ```cpp
   SERIALIZE_DEFINE_PUT(KSerBuffer, obj, serializer)
   {
     DWORD len = obj.GetLength();
     return serializer.Put(len) &&
           ((len == 0) || ( serializer.Put( obj.m_bCompress ) && serializer.PutRaw(obj.GetData(), len) ));
   }
   ```

   先前的表格把它們畫成 `KEvent` 的欄位，**語意上會讓重寫者以為每個 `KEvent` 都有那 1 byte**。
   實際上 **`len == 0` 時不寫 `m_bCompress`**。

2. **`payload` 起點取決於 `len`**：`len == 0` 時不寫 `m_bCompress`
   ⇒「空 payload」的 `KEvent` 到 `30+8N` 為止，`payload` 那兩列不存在。

⇒ **結論：總長度 30 bytes（`N=0`、`len=0`）的推導仍然正確**，
   但「每個 `KEvent` 都有 payloadLen + payloadCompressed 兩欄」是錯的。

補充精確事實：

* `UidType` = **`__int64`（8 bytes）**，定義於 `KncWX2Server/Common/KncUidType.h:3`
  （客戶端側 `X2ServerProtocol/KncUidType.h:3` 同）。⇒ UID 一律 INT64 大端。
* `m_kDestPerformer` 的 `m_setUID` 是 `std::set<UidType>`，所以是**升冪排序**的
  —— 序列化順序就是排序結果，重寫時若用雜湊集合會產生不同的位元組流（ICV 不受影響，
  但封包比對測試會失敗）。
* `m_anTrace[]` 是 **`INT64`**，兩個，固定存在（即使不用也是 0）。
* `KEvent` 的 `m_kbuff` 即使沒有 payload，`payloadLen` 仍寫 `DWORD 0`（4 bytes），
  所以**最小 `KEvent` = 4 + 4 + 16 + 2 + 4 = 30 bytes**（`N = 0`，無 UID、無 payload）。
  逐項對應（依 §5 的序列化順序，輪次 25 補標）：

  | 項 | 大小 | 欄位 |
  |---|---|---|
  | 4 | `m_dwPerformerID` | 大端 |
  | 4 | `uidCount` | 大端，值 0 |
  | 0 | UID 陣列 | `8 × N`，`N = 0` |
  | 16 | `m_anTrace[0]` + `m_anTrace[1]` | 各 8 bytes（INT64） |
  | 2 | `m_usEventID` | 大端 |
  | 4 | `payloadLen` | `KSerBuffer` 內層，值 0 ⇒ **不寫** `m_bCompress` |
  | **30** | **合計** | 無 payload 時到此為止 |

**最小線路封包長度推導**（可直接當測試斷言）：

```
payloadLen = 30                                   // 最小 KEvent
padBytes   = 8 - ((30 + 1) % 8) = 8 - 7 = 1       // 範圍 1..8
P          = 30 + 1 + 1 = 32                      // 必為 8 的倍數
recordLen  = 2 + 4 + 8 + 32 + 10 = 56             // SPI(2) + Seq(4) + IV(8) + 密文(32) + ICV(10)
wireLen    = 2 + 56 = 58                          // 前綴的值（57）含自己 2 bytes，故實際在位元流上佔 58
```

⇒ **合法的最小 TCP 封包在位元流上佔 58 bytes**（長度前綴的值為 **57**）；
小於 57 的封包必定不是合法 `KEvent`
（但仍會通過 `IsValidSize` 的 **25** bytes 下限，靠 ICV 失敗被擋下）。

⚠️ **輪次 25 的重大修正**：本節先前寫「60 bytes / 前綴 59 / 下限 27」，
**根因是把 `SpiType` 當成 4 bytes**。實際：

| 型別 | 定義 | 大小 |
|---|---|---|
| `SpiType` | `KNCSDK/Include/KncSecurity/SecureTypedef.h:6` `typedef unsigned short SpiType;` | **2** |
| `SeqType` | `SecurityAssociation.h:16` `typedef unsigned int SeqType;` | 4 |

`SecureBuffer.h:70` 的 `m_nSPIndex` 就是 `SpiType` ⇒ `Append(m_nSPIndex)` 只寫 **2 bytes**。

`IsValidSize()`（`SecureBuffer.cpp:462-472`）的下限也因此是
`SPI(2) + Seq(4) + IV(8) + padSize(1) + ICV(10)` = **25 bytes**，不是 27。

⇒ 這個錯誤會讓「位元組級測試斷言」全部偏 2 bytes，是**最典型的一類離線推導誤差**。

⚠️ **輪次 25 補上一個隱含前提**：上面的 **58** bytes 成立，只因為
`SecureBuffer.cpp:400` 把隨機填充硬編碼成 0：

```cpp
unsigned char nRand = 0; // GetRandomGenerator().GenerateByte();   ← 被停用
unsigned long nRandBlocks = 0;
nRandBlocks = nRand % (GetSA().GetMaxExtraPadBlocks() + 1);
nPadBytes += nBlockBytes * nRandBlocks;
```

而 `SecurityAssociation.h:63` 的 `GetMaxExtraPadBlocks()` **回傳 1**（不是 0）。
⇒ **機制還在，只是被 `nRand = 0` 關掉**。若重寫時把隨機填充恢復，
   最小封包會變成 **66 bytes**（多 1 個 8-byte block，即 +8）：

| `nRandBlocks` | `padBytes` | 密文長 | `recordLen`（SPI2+Seq4+IV8+密文+ICV10） | 位元流總長（+2 前綴） |
|---|---|---|---|---|
| **0（現況）** | 1 | 32 | 56 | **58** |
| 1（若啟用） | 9 | 40 | 64 | **66** |

⇒ 重寫時若要「完全等價」，**必須保留 `nRand = 0`**，否則封包長度分佈會不同
（不影響正確性，但會讓「位元組級比對測試」全部失敗）。

### 6. 加密記錄：`KSecureBuffer`

#### 6.1 參數

| 項目 | 值 |
|---|---|
| `SpiType` | **`unsigned short`（2 bytes）** — `SecureTypedef.h:6`。⚠️ 輪次 25 更正：原寫 `unsigned int`（4 bytes）是錯的 |
| `SeqType` | `unsigned int`（4 bytes） |
| `AUTH_KEY_SIZE` | 8 bytes |
| `CRYPTO_KEY_SIZE` | 8 bytes |
| `IVSize` | 8 bytes |
| `ICVSize` | **10 bytes**（HMAC-MD5 截斷） |
| `BlockSize` | 8 bytes（DES） |
| `MaxExtraPadBlocks` | 1 |
| 加密演算法 | `CryptoPP::CBC_Mode<DES>`（`SecurityAssociation.cpp:268-278`） |
| 認證演算法 | `CryptoPP::HMAC<MD5>`，`TruncatedFinal(icv, 10)`（`SecurityAssociation.cpp:292-303`） |
| 金鑰來源 | `HSecurityAssociation` 的 `m_bsAuthKey` / `m_bsCryptoKey`，長度取自串流內容（8） |
| DES 金鑰 | **8 bytes，無 parity 調整**（直接當 raw key 給 CryptoPP） |

#### 6.2 記錄格式（送出方向，`Create_notRWM`）

```
offset  size   content
0       2      SPI        (原生小端 — Append(m_nSPIndex)，型別 SpiType = unsigned short)
2       4      Seq        (原生小端，SeqType = unsigned int)
6       8      IV         (每 byte 為 'A'..'h' 隨機：'A' + rand()%40)
14      P      DES-CBC 密文
P = payloadLen + padBytes + 1
```

其中（`KNCSDK/Include/KncSecurity/SecureBuffer.cpp:387-419` 的 `GeneratePadding`）：

```
padBytes = 8 - ((payloadLen + 1) % 8) + 8 * nRandBlocks
nRandBlocks = nRand % (MaxExtraPadBlocks + 1)     // nRand = 0（隨機源已註解掉）⇒ nRandBlocks 恆為 0
```

因此實務上 `padBytes = 8 - ((payloadLen+1) % 8)`，**範圍 1..8（永不為 0）**。
填充內容為 `1,2,3,...,padBytes`（RFC 2406 風格）。
⚠️ 順序是：`payload ‖ pad ‖ padBytes(1 byte)` **全部一起送進 CBC 加密**
（`GenerateCrypt` 先 append pad 再 `Append(pad.length(), 1)`，最後才 `Encryption(...)`）。
所以 **`padBytes` 也是密文的一部分**，不是明文尾綴。

⚠️ **`nRand` 註解掉是刻意的**：程式碼保留 `MaxExtraPadBlocks = 1` 與整個 `nRandBlocks` 計算，
但「隱藏真實長度」的隨機 padding 從未生效。⇒ 重寫時**不要**「順手」把它打開，
否則 DES 區塊數會變成 1 或 2 個區塊浮動，舊伺服器的 `IsValidPadding` 仍可接受（它只驗證 1..padBytes），
但流量特徵會改變、且與封包擷取比對會失敗。

ICV：

```
ICV = HMAC-MD5(authKey, bytes[0 .. 16+P))[0..10)
```

即 ICV 涵蓋 **SPI + Seq + IV + 密文**（不含 ICV 本身）。

完整記錄長度 = `14 + P + 10`。（`2(SPI) + 4(Seq) + 8(IV)` = 14；輪次 25 更正，原寫 16）

#### 6.3 接收驗證順序（`IsAuthentic_notRWM`）

1. `IsValidSPIndex`（`SecureBuffer.cpp:476-488`）：
   ⚠️ **實作與名稱不符** —— 它**會讀出** offset 0 的 2 bytes（`SpiType`）到 `nSPIndex`，
   但**回傳值檢查的是 `m_nSPIndex`（建構時傳入的本端 SPI），不是封包裡的 SPI**：

   ```cpp
   nSPIndex = *reinterpret_cast< const SpiType* >( m_bsBuf.data() );   // 讀出來…
   //return GetSADB().Find( nSPIndex );          // ← 已被註解掉
   return GetSADB().Find( m_nSPIndex );           // 實際檢查的是建構子參數
   ```

   註解說明（`060302. florist`）是「讓伺服器端不要被客戶端送來的 SPIndex 牽著走」。
   ⇒ **接收端必須用「自己預期的 SPI」建立 `KSecureBuffer`**；封包內的 SPI 欄位
   在驗證路徑上**只被讀出、不被信任**（但仍參與 ICV 計算，所以不能亂填）。
2. `IsValidSize`（`SecureBuffer.cpp:464-474`）：長度至少
   `2(SPI) + 4(Seq) + 8(IV) + 1(padLen) + 10(ICV)` = **25 bytes**
   —— 注意**含那 1 byte 的 padLen**，所以是 25 不是 24。
   ⚠️ 輪次 25 更正：原寫「4(SPI) … = 27 bytes」是把 `SpiType` 誤當 4 bytes。
   這只是寬鬆的快速檢查（註解直言「Assume no padding for quick check」）；
   真正的長度一致性由 `GetPayload_notRWM` 的切片範圍檢查負責。
3. （非 SPI 0 且 `bCheckSequenceNum`）`IsValidSequenceNum_notRWM`
   （`SecurityAssociation.cpp:144-167`）—— **不是**「必須 +1」，規則如下：

   | 條件 | 結果 |
   |---|---|
   | `Seq == 0` | **拒絕**（0 保留給 SPI 0 的第一個封包） |
   | `Seq > LastSeq` | 接受，`LastSeq = Seq` |
   | `Seq == LastSeq` | **拒絕**（重播） |
   | `Seq < LastSeq` 且 `LastSeq != 0xFFFFFFFF` | **拒絕** |
   | `Seq < LastSeq` 且 `LastSeq == 0xFFFFFFFF` | 接受（**序號回繞**） |

   即「**嚴格遞增，但允許回繞一次**」，**沒有 replay window**。
   （`MAX_SEQUENCE_NUM = 0xFFFFFFFF`，`SecurityAssociation.h:18`。）
   ⚠️ 這比典型 IPsec 寬鬆：只要序號比上次大就接受，中間的缺口不補。
   重寫時若採用滑動視窗（RFC 4303）反而會**拒絕舊客戶端**在回繞後送來的合法封包。
4. `IsValidICV`（`:513-540`）：取 `buf[len-10 .. len)` 為收到的 ICV、`buf[0 .. len-10)` 為被認證資料，
   以 `authKey` 重算 HMAC-MD5 並截斷 10 bytes 比對。
   ⚠️ 比對用的是 `KByteStream`（`std::vector`）的 `operator!=`，**會在第一個不同 byte 就返回**，
   不是常數時間比較。⇒ 理論上存在 timing oracle；重寫時應改用 `crypto.timingSafeEqual`，
   但**不影響互通性**（只影響驗證失敗時的回應時間）。
   失敗時會 `START_LOG` 印出 `SPI / icv / icvCompare` 三個值（`:529-534`）——
   **不要在生產環境保留這行 log**（等於把預期 ICV 直接寫進日誌）。
5. 驗證通過後 `GetPayload_notRWM`（`:276-322`）：切出 `crypt = buf[16 .. len-10)`、以 IV 解密、
   讀取最後 1 byte 的 `padBytes`、檢查填充值確為 `1..padBytes`、截除
   （`payload.resize(len - padBytes - 1)`）。

⚠️ **SPI 0 完全不檢查序號也不遞增序號**（`Create_notRWM` 的
`if( !IsDefaultSPIndex() ) GetSA().IncrSequenceNum();`，`:236-241`）。
⇒ 第一個 `E_ACCEPT_CONNECTION_NOT` 永遠帶 `Seq = 0`，且預設 SA 的 `LastSequenceNum` 停在 0。
重寫時若對 SPI 0 也做序號檢查，**握手會在第一個封包就失敗**。

#### 6.4 SPIndex 0 的預設 SA ⚠️ 金鑰是**寫死的韓文常數**

`KSADatabase` 建構時插入 `SPI 0 → KSecurityAssociation()`（`SADatabase.cpp:12-24`）。

**預設 SA 的金鑰不是隨機、也不是全 0，而是硬編碼的 CP949 韓文字串**
（`SecurityAssociation.cpp:38-39`，`ByteStream::Assign(const T&, size_t)` 是
`reinterpret_cast<const unsigned char*>(&obj)` 的**原始記憶體拷貝**，`ByteStream.h:27-30`）：

```cpp
m_bsAuthKey  .Assign( "임시로만드는키",   AUTH_KEY_SIZE   );   // 14 bytes in CP949 → 取前 8
m_bsCryptoKey.Assign( "해커들절대모를키", CRYPTO_KEY_SIZE );   // 16 bytes in CP949 → 取前 8
```

| 用途 | 原始字串 | CP949 bytes | 長度 | **實際使用的 8 bytes（hex）** |
|---|---|---|---|---|
| AuthKey | `임시로만드는키` | `C0 D3 BD C3 B7 CE B8 B8 B8 C5 B0 D9` | 14 | `C0 D3 BD C3 B7 CE B8 B8` |
| CryptoKey | `해커들절대모를키` | `C7 D8 C4 BF B5 E9 C0 FD B8 F0 B8 A6 C5 B0` | 16 | `C7 D8 C4 BF B5 E9 C0 FD` |

⇒ **第一個 `E_ACCEPT_CONNECTION_NOT` 是可以用這兩把金鑰解開的** ——
這代表舊協定的握手階段**完全沒有機密性**（金鑰寫在客戶端二進位裡）。
重寫時務必保留這個行為以維持互通，但要在相容層標記為「已知弱點」，
且**新協定（第三部分）不得沿用**。

⚠️ 注意 `KSecurityAssociation` 的初始值：`m_nSequenceNum(1)`、`m_nLastSequenceNum(0)`、
`m_nReplayWindowMask(0)`（`:34-36`）。若建構子未把 `m_nSequenceNum` 歸零，
**第一個封包會帶 `Seq = 1` 而不是 0** —— 兩邊都必須一致（`IsValidSequenceNum_notRWM`
對 `Seq == 0` 直接拒絕），否則握手第一個封包被丟棄。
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

`KSecurityAssociation` 的序列化內容（`SecurityAssociation.cpp:12-28`，順序即線上順序）：

| # | 欄位 | 型別 | bytes |
|---|---|---|---|
| 1 | `m_bsAuthKey` | `KByteStream`（`DWORD` len + raw） | 4 + 8 |
| 2 | `m_bsCryptoKey` | `KByteStream` | 4 + 8 |
| 3 | `m_nSequenceNum` | `SeqType`（`uint32`） | 4 |
| 4 | `m_nLastSequenceNum` | `SeqType` | 4 |
| 5 | `m_nReplayWindowMask` | `DWORD` | 4 |

合計 **36 bytes**（在 `KEvent` 內，整數為**大端**）。

⚠️ **`m_nReplayWindowMask` 會被序列化、但 `IsValidSequenceNum_notRWM` 完全不使用它。**
它是舊的滑動視窗機制（對應 `IsValidSequenceNum` 那條路徑）留下的殘骸。
⇒ 重寫時必須**照樣寫入/讀出這個欄位**（否則 SA 位元組長度不符），但**不要**據此實作 replay window。

`ResetRandomizeKey()`（`:82-110`）不是用 `CryptoPP::RandomNumberGenerator`，而是
**`boost::mt19937` + `boost::uniform_int<DWORD>(1, 255)`**，且 RNG 是 `static`（跨 SA 共用、非加密安全）：
逐 byte 填 `AUTH_KEY_SIZE` 與 `CRYPTO_KEY_SIZE`（各 8 bytes），值域 **1..255（不含 0）**。
⇒ 正式金鑰的熵上限只有 `8 × log2(255) ≈ 63.9 bits`，且**沒有** seed 外部熵源。
這是可重寫的第二個弱點。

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

**接收端的精確行為**（`KncWX2Server/Common/Socket/Session.cpp:24-84`）：

```cpp
USHORT usPacketLen = 0;
memcpy( &usPacketLen, m_ovlRecv.m_pBuffer, sizeof(usPacketLen) );   // 原生 LE
if( m_ovlRecv.m_dwLeft >= usPacketLen ) {
    KSecureBuffer kSecBuff( spSession->m_nSPIndex,
                            m_ovlRecv.m_pBuffer + sizeof(usPacketLen),
                            usPacketLen - sizeof(usPacketLen) );     // ★ 可能下溢
    if( !kSecBuff.IsAuthentic_notRWM( spSession->IsCheckSequenceNum() ) ) { … }
    else {
        KByteStream payload;
        kSecBuff.GetPayload_notRWM( payload, false );   // ★ 第二個參數 false
        spSession->OnRecvCompleted( payload );
    }
}
```

三個必須照抄／必須修掉的點：

1. **`usPacketLen` 包含自己的 2 bytes**，所以送出的值是 `2 + secureRecordLen`。
   ⇒ 合法最小值是 `2 + 27 = 29`。
2. ⚠️ **`usPacketLen - 2` 是無號運算，沒有下界檢查**。若攻擊者送 `usPacketLen = 0` 或 `1`，
   `0 - 2` 會下溢成 `0xFFFFFFFE`，直接丟給 `KByteStream::assign(ptr, 4294967294)` ⇒
   **配置失敗／讀越界／當機**。重寫時**必須**加上
   `if (usPacketLen < 2 + MIN_RECORD_LEN) { disconnect(BadLength); return; }`。
   這是本檔案中最實際的遠端 DoS 面（比 `MAX_PACKET_SIZE` 檢查更早觸發）。
3. **`GetPayload_notRWM(payload, false)` 的第二個參數是 `false`** —— 因為
   `IsAuthentic_notRWM` 已經驗證過一次，避免重複計算 HMAC（每封包省一次 MD5）。
   重寫時若把驗證放進 `getPayload` 內部，會變成每封包算兩次 HMAC。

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
| `E_HEART_BEAT` **主動發送**週期 | 15 秒，**僅 Proxy 端**（`if(m_bIsProxy)`） | `Session.cpp:303-325` |
| 心跳前置條件 | `m_bAuthKeyRecved == true` 才會送 | `Session.cpp:313` |
| zombie 判定 | 60 秒內沒收到任何封包（`m_bCheckHBTick && now - HB > 60000`） | `Session.cpp:340` |
| zombie 動作 | `SetDisconnectReason(eSIColDR_Heart_Beat)` + `ReserveDestroy()` | `Session.cpp:362-364` |
| 心跳封包 | 不記錄 log、不寫統計 | `Session.cpp:436`、`:627` |
| `Run()` 迴圈等待 | 100 ms | `WaitForMultipleObjects(..., 100)` |

⚠️ **兩個最容易誤解的地方**：

1. **心跳是「Proxy 主動送」，不是「雙向送」。** `m_bIsProxy` 為真的 Session（代表遠端玩家的
   代理）每 15 秒送一次 `E_HEART_BEAT`；非 proxy 端**只被動檢查**收到的時間戳。
   ⇒ 重寫時若做成雙向心跳，會多出約 1 倍的心跳流量。
   `SERV_SESSION_HEART_BEAT_CHECK_BUG_FIX`（`ServerDefine.h:3516`）
   修正了「`Tick()` 內兩次 `GetTickCount()` 不一致導致心跳計時器永不更新」的老 bug ——
   修法是把 tick 值抄到 `dwOldHBTick` 再比較（`Session.cpp:307-311`）。
   **目前版本已啟用此修正**，所以 60 秒判定用的是「同一輪 Tick 的兩個時間戳」。
2. **60 秒是 idle timeout，不是「心跳間隔」的倍數。** 只要有任何封包到達就算活著
   （`m_dwHBTick` 在每個送到的事件上更新，`Session.cpp:436` 只是在寫 log/統計時略過心跳）。
   ⇒ 繁忙連線（每秒都在同步）**永遠不會**觸發 zombie 判定，不需要心跳。

**收包上限**：`MAX_PACKET_SIZE = 32768`（`Common/Socket/Overlapped.h:3`，
另有註解掉的 16384 / 65536 版本）。`SERV_CHECK_RECV_BUFFER_FULL`（`ServerDefine.h:1740`）
啟用後，`usPacketLen > 32768` 即記錄 `"[Disconnect] Recv Buffer Full!"` 並斷線
（`Session.cpp:86-97`，`eSIColDR_RecvBufferFull`）。

⚠️ **這個檢查實際上永遠不會觸發** —— 原因有三，重寫時不要誤以為它提供了上限保護：
1. `m_ovlRecv` 的緩衝就是 `char m_pBuffer[MAX_PACKET_SIZE]`（`Overlapped.h:37`），
   且 `WSARecv` 的 `len` 由 `MAX_PACKET_SIZE - m_dwLeft` 決定（`SocketObject.cpp:206`），
   所以 `m_dwLeft <= 32768` 恆成立。
2. 進入檢查前已先通過 `m_dwLeft >= usPacketLen`（`:34`），
   故 `usPacketLen <= m_dwLeft <= 32768`。
3. 檢查是 `else if`，接在 `if( m_dwLeft >= usPacketLen )` 之後。

⇒ 該分支是**死碼**；真正的邊界是「累積緩衝 32 KB 滿了就停止 `WSARecv`」。
真正的長度攻擊面是上面第 2 點的 `usPacketLen - 2` 下溢。
所以**單一 TCP 訊息不可能超過 32 KB**；
`KEvent` 若序列化超過此值，接收端會**永遠等不齊資料**（不是明快地斷線），
直到 zombie 60 秒 timeout。

⚠️ **送出端只擋不擋？不擋。** `KSession::SendPacket` 的檢查
（`Session.cpp:442-452`，`SERV_CHECK_RECV_BUFFER_FULL`）**只寫 log、完全沒有回傳或中斷**：

```cpp
if( bsbuff.length() > MAX_PACKET_SIZE ) {
    START_LOG( cout, L"[check] max packet size… recv buffer full…" ) …;
    // 不做任何處理，只留 log！
}
```

⇒ 超過 32 KB 的封包**照樣送出**，對端則卡在 `m_dwLeft >= usPacketLen` 永遠不成立。
重寫時必須把這個「只 log」改成**送出前拒收並回報**，同時自行保證
`KEvent` 序列化後 ≤ `32768 - 2 - 27 = 32739` bytes。
這是全篇最典型的「舊系統靜默失敗」案例：沒有例外、沒有錯誤碼，只有 60 秒後莫名斷線。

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
  // ★ SPI 0 = 預設 SA：序號「不遞增」，且永遠送建構子給的初始值（1）
  const seq = sa.spi === 0 ? sa.seq : sa.nextSeq();
  const iv  = randomIv();                       // 8 bytes，'A'..'h'
  const padLen = 8 - ((payload.length + 1) % 8);  // 1..8，永不為 0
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

> **⚠️ `encodeRecord` 必須逐條對齊的三個細節**（寫錯就是「封包看起來合法但對端解不開」）：
>
> 1. **`padLen` 範圍是 1..8，不是 0..7。** 當 `(payload.length + 1) % 8 == 0` 時
>    `padLen = 8`（會多出整整一個 DES 區塊）。若改成 PKCS#7 的 0..7 語意，長度會差 8 bytes。
> 2. **`padLen` 那個 byte 也在密文裡**（`plain[plain.length-1]`），不是明文尾綴。
> 3. **SPI 0 不遞增序號**。`KSecurityAssociation` 的初始 `m_nSequenceNum = 1`，
>    所以**第一個 `E_ACCEPT_CONNECTION_NOT` 帶 `Seq = 1`**（不是 0 —— 0 會被
>    `IsValidSequenceNum_notRWM` 直接拒絕，但那條路徑對 SPI 0 不執行，所以 0 也可接受，
>    只是實際送的永遠是 1）。重寫時兩端都應「SPI 0 固定送 1」。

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

舊系統的封包結構散在六個標頭：`ClientPacket.h` / `CommonPacket.h` / `ServerPacket.h`
（含 286 個 `DECL_DATA` 純巢狀結構）與 `OnlyGlobal/Packet/*_Global.h`；
序列化實作在對應 `.cpp` 的 `SERIALIZE_DEFINE_PUT/GET`。

**規模（全 repo 交叉比對，詳見 `03_packets.md` §8.4）**：

| 項目 | 數量 |
|---|---|
| EventID 槽位 / 真實訊息 ID | **3,386 / 3,383** |
| `DECL_PACKET` 行（含 `#ifdef` 兩份） | **2,090** |
| 其中永遠不會編譯的「幽靈包」 | **245** |
| **序列化 schema 總量** | **1,947**（1,688 `DECL_PACKET` + 259 `DECL_DATA`） |
| `typedef` 別名訊息 | 415 |
| `DECL_DATA` 純巢狀結構 | 286 |
| 活的 `SERIALIZE_DEFINE_PUT` | **2,403** |

> ⚠️ **不要用「標頭檔的 `DECL_PACKET` 行數」估工作量**。
> `DECL_PACKET(id)` 只產生 `struct K##id` 與兩個**宣告**（`PutInto`/`GetFrom`），
> 真正的欄位順序寫在 `.cpp` 的另一個 `SERIALIZE_DEFINE_PUT` 裡。
> 兩者不成對會在連結期爆 undefined symbol。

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

舊碼以 **892 個 `SERV_*`** 巨集切換欄位（輪次 26 更正：原寫 742，見 `tools/audit_serv_flags.py`），造成**同一 EventID 有多種位元佈局**。

> 🚨🚨 **輪次 56 重大更正：上面的 `TWHK_2014_03` 清單原本含
> `SERV_SEPARATE_NET_ERROR` 與 `SERV_UNITED_SERVER_EU`，這兩個 TWHK 都沒有。**
>
> | 旗標 | 定義處 | TWHK 有？ |
> |---|---|---|
> | `SERV_UNITED_SERVER_EU` | **只有** `ServerDefine_EU.h:80` | ❌ |
> | `SERV_SEPARATE_NET_ERROR` | `ServerDefine_BR.h:856`、`_CN.h:347`、`_EU.h:235`、`_ID.h:276`、`_IN.h:174` | ❌ |
>
> ⇒ 已從清單移除。
>
> 🔗 **與 R53 的關聯**：R53 從 `NetError.h` 的分支推論出「TWHK 不開
> `SERV_SEPARATE_NET_ERROR`」，本輪從旗標定義處**獨立驗證**了同一結論
> —— 兩條不同路徑得到相同答案。
>
> ⚠️ **同時更正 R53 的一個遺漏**：R53 寫「只定義在 3 個檔（BR/CN/EU）」，
> 實際是 **5 個**（多了 `ServerDefine_ID.h:276`、`ServerDefine_IN.h:174`）。
> **不影響 R53 的結論**（TWHK 仍不在其中），但數字要改。
>
> 🔑 **這個錯誤的教訓**：`TWHK_2014_03` 這個 profile 是**手寫的旗標集合**，
> 不是從 `ServerDefine_TWHK.h` 抽取的。**手寫清單會混入「看起來相關但其實屬於別國」的旗標。**
> 重寫時應**由工具從 TWHK 的巨集定義自動產生**，不要手抄。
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
  'SERV_KEVENT_FROM', 'SERV_SERVER_ROLL_TYPE',
  'SERV_PRIVATE_IP_SERVER_NETWORKING',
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

完整清單可從 `KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_TWHK.h` 與各 `Always_*.h` 抽取；
**全量聯集為 892 個**（輪次 26 更正：原寫 742，無口徑支撐；TWHK 檔本身只覆寫 47 個相異 `SERV_*`）。

> ✅ **輪次 56 驗證這兩個數字**：
>
> | 口徑 | 結果 | 對照文件 |
> |---|---|---|
> | TWHK 檔**未註解**的 `#define SERV_*` **相異名** | **47** | ✅ 精確吻合 |
> | 其中**行數**（含重複） | 49 | — |
> | 全 repo 所有 `.h` 的 `#define SERV_*` 相異名 | **893** | ≈ 892（差 1，可能是掃描範圍差一個檔） |
>
> 📌 **`47` 的陷阱**：`grep -oE "SERV_[A-Z0-9_]+" ` 對同一檔會得到 **75**
> （因為它連 **`//#define` 註解行**、`#undef`、`#ifdef` 的引用都算進去）。
> 正確做法是「只取未註解的 `#define`」→ 49 行 → 去重 **47**。
> 重複的 2 個是 `SERV_NEW_ONE_PIECE_AVATAR_SLOT` 與 `SERV_REMOVE_SEAL_COUNT_DECREASE`
> （同檔被 `#define` 兩次）。
>
> 🔑 **又是同一族陷阱**（R47 `//_ENUM`、R53「集合 1」、R55 `S_DEFENCE`）：
> **`grep` 字面值必然抓到註解裡的東西，計數前必須先剝註解。**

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

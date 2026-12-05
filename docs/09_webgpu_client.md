# 09 — WebGPU 客戶端

本卷是「用 WebGPU 重寫 `x2.exe`」的實作規格：技術選型、渲染架構、
資產執行期解碼、狀態機移植、以及與 DX9 版的逐項對照。

前置：`04_assets.md`（格式）、`06_gameplay_client.md`（邏輯）。

---

## 0. 不可妥協的技術決策

| 決策 | 理由 |
|---|---|
| **執行期直讀 `.kom` v0.3**（不預轉） | 使用者明確要求；也讓資產更新只需換 KOM |
| **保留原始 ID 與數值** | 協定、DB、EventID 全部依賴 |
| **desktop-first**（Chrome/Edge 113+） | WebGPU 在 Safari/Firefox 仍落後；不為它們降級功能 |
| **Web Worker 解壓/解碼** | KOM 解壓（zlib/LZMA）與網格解析會卡主執行緒 |
| **單一 render pass 為主** | 卡通著色只有 2–3 個 pass，不需要複雜的 pass graph |
| **不做 WASM 移植既有 C++** | 保留 DX9 的 C++ 在瀏覽器無意義（見 §12） |

---

## 1. 技術棧

```
┌─────────────────────────────────────────────────────┐
│  應用層                                              │
│  TypeScript 5.x + Vite（dev）/ esbuild（prod）        │
├─────────────────────────────────────────────────────┤
│  框架                                                │
│  · 狀態管理：自製（Scene 樹 + EventBus），不用 React  │
│  · UI：HTML/CSS overlay（自製輕量元件）+ WebGPU sprite │
├─────────────────────────────────────────────────────┤
│  渲染                                                │
│  · 原生 WebGPU API（不引入 three.js / babylon.js）    │
│  · 自製 WGSL（由 XSkinRenderer.fx 手工翻譯）          │
├─────────────────────────────────────────────────────┤
│  資產                                                │
│  · KOM 讀取：自製                                    │
│  · zlib：`fflate`（純 JS，快）                        │
│  · LZMA：`lzma`（純 JS）                              │
│  · 紋理：`createImageBitmap`（瀏覽器內建）            │
│  · 音效：WebAudio + `AudioWorklet`                   │
├─────────────────────────────────────────────────────┤
│  網路                                                │
│  · WebSocket（TCP 等價）                              │
│  · WebTransport / WebRTC DataChannel（UDP 等價）      │
├─────────────────────────────────────────────────────┤
│  儲存                                                │
│  · IndexedDB（KOM 片段快取、設定）                     │
│  · OPFS（Optional：完整 KOM 快取）                     │
└─────────────────────────────────────────────────────┘
```

**為什麼不用 three.js**：艾爾之光的渲染有非常特定的需求（卡通階梯光照、
反向剔除黑邊、20 骨骼 palette、`.xet` 貼圖變換矩陣、線性地圖碰撞），
用框架反而要「繞過」它。自製管線約 3,000 行，比「框架 + 客製」少。

---

## 2. 啟動流程

```
1. index.html 載入 → 顯示 loading
2. navigator.gpu.requestAdapter() → requestDevice()
   · 無 WebGPU → 顯示「請使用 Chrome/Edge 113+」
3. 建立 canvas + configure({ format: 'bgra8unorm', alphaMode: 'opaque' })
4. 啟動 3 個 Worker：
      · asset-worker   （KOM 解壓 + 解析）
      · decode-worker  （紋理解碼、音訊解碼）
      · lua-worker     （Lua → JSON，僅開發期；生產用預轉 JSON）
5. 從 IndexedDB 讀取「KOM 索引快取」（若有）
6. fetch HEAD 每個 dataNNN.kom → 比對 ETag/Last-Modified
   · 有變化 → 重新抓 header + XML 清單
7. 進入 XS_START_UP
```

### 2.1 為什麼「不」一次抓完 3 GB

資產庫是 173 個 `.kom`、共 3.01 GB。但 KOM 的 header（XML 清單）只有幾百 KB。

```ts
// 只抓 header：HTTP Range 請求
async function fetchKomHeader(url: string): Promise<KomHeader> {
  const head = await fetch(url, { headers: { Range: 'bytes=0-71' } });
  const buf = new Uint8Array(await head.arrayBuffer());
  // 52 bytes magic + 5 × u32
  const view = new DataView(buf.buffer);
  const fileCount = view.getUint32(52, true);
  const headerSize = view.getUint32(68, true);

  const xmlRes = await fetch(url, { headers: { Range: `bytes=72-${72 + headerSize - 1}` } });
  const xml = new TextDecoder('utf-8').decode(await xmlRes.arrayBuffer());
  return { fileCount, headerSize, xml: parseKomXml(xml) };
}
```

⚠️ **需要伺服器支援 `Range`**（`Bun.serve` 與大多數 CDN 都支援；見 §7.4）。

### 2.2 延遲載入策略

| 階段 | 載入 | 大小 |
|---|---|---|
| 登入畫面 | `dataINT.kom` 的 UI 部分 + 字型 | ~15 MB |
| 選角 | 各角色的 `KSM` + 待機動畫 | ~5 MB/角色 |
| 進入村莊 | 該村莊的 `.x` 地形 + 貼圖 + `FieldData.lua` | ~40 MB |
| 進副本 | 該副本的地形 + 怪物 KSM | ~60 MB |
| 戰鬥中 | 技能特效（`Effect_*`）按需 | 串流 |

⇒ **首次可操作（村莊）≈ 60 MB**，不是 3 GB。

---

## 3. 渲染架構

### 3.1 整體結構

```
Renderer
 ├─ DeviceContext      （adapter/device/queue/limits）
 ├─ ResourceCache      （GPUBuffer/GPUTexture/GPUSampler 的 key→值 快取）
 ├─ PipelineCache      （key 為 technique+頂點格式+混合狀態）
 ├─ FrameGraph         （簡化的 pass 順序）
 │    ├─ ShadowPass（可選，關閉時省 30%）
 │    ├─ MainPass
 │    │    ├─ OpaqueList      （地形、角色、怪物）
 │    │    ├─ CartoonEdgeList （黑邊，反向剔除）
 │    │    └─ TransparentList （特效）
 │    └─ UIPass         （世界內 UI：血條、傷害數字）
 └─ Present
```

### 3.2 頂點格式（對應 `VS_INPUT`）

```ts
// 一個 skinned mesh 的頂點 = 48 bytes
const VERTEX_LAYOUT: GPUVertexBufferLayout = {
  arrayStride: 48,
  attributes: [
    { shaderLocation: 0, offset: 0,  format: 'float32x3' }, // POSITION
    { shaderLocation: 1, offset: 12, format: 'float32x3' }, // NORMAL
    { shaderLocation: 2, offset: 24, format: 'float32x2' }, // TEXCOORD
    { shaderLocation: 3, offset: 32, format: 'unorm8x4' },  // BLENDINDICES (4 bytes)
    { shaderLocation: 4, offset: 36, format: 'float32x3' }, // BLENDWEIGHT (3 floats)
  ],
};
```

⚠️ **`BlendIndices` 是 `unorm8x4`**：DX9 的 `D3DDECLTYPE_UBYTE4` 對應 WebGPU 的 `unorm8x4`。
但 DX9 的 `BLENDINDICES` 對某些 mesh 是 `UBYTE4N`（正規化）——
`KTDXDeviceXSkinMesh.cpp:2396` 有一段「把 BLENDINDICES 改成 D3DCOLOR」的特例：

```cpp
if ((pDeclCur->Usage == D3DDECLUSAGE_BLENDINDICES) && (pDeclCur->UsageIndex == 0))
    pDeclCur->Type = D3DDECLTYPE_D3DCOLOR;   // ← 因為某個 Max 匯出外掛寫錯
```

⇒ 新架構必須**在載入時偵測**：「若 `BlendIndices` 的 4 個 byte 各自 ≥ 0 且 < numFrames，
就是正常的 UBYTE4；若值看起來像 0-255 的顏色，需要除以 255 還原」。實務上：

```ts
function fixBlendIndices(tuple: Uint8Array, numFrames: number): Uint32Array {
  // 若任一 index >= numFrames，假設是 UBYTE4N（除以 255 的顏色）
  const looksNormalized = tuple.some(b => b >= numFrames);
  if (!looksNormalized) return new Uint32Array(tuple);
  // 還原：原本的值 = round(b / 255) * 255 … 無法還原，只能丟棄
  throw new Error('BLENDINDICES appears normalized (legacy exporter bug)');
}
```

（實務上這個特例影響極少數舊模型，可先忽略並記錄。）

### 3.3 骨骼蒙皮（取代 DX9 的 shader 陣列）

```wgsl
// skin.wgsl
struct Uniforms {
  world       : mat4x4<f32>,
  viewProj    : mat4x4<f32>,
  worldViewProj: mat4x4<f32>,
  color       : vec4<f32>,
  lightPos    : vec4<f32>,
  outlineColor: vec4<f32>,
  outlineWide : f32,
  numBones    : u32,
  _pad        : vec2<f32>,
};

@group(0) @binding(0) var<uniform> u : Uniforms;
@group(0) @binding(1) var<storage, read> palette : array<mat4x4<f32>, 20>;
@group(0) @binding(2) var texSampler : sampler;
@group(0) @binding(3) var tex : texture_2d<f32>;

struct VSIn {
  @location(0) pos     : vec3<f32>,
  @location(1) normal  : vec3<f32>,
  @location(2) uv      : vec2<f32>,
  @location(3) joints  : vec4<u32>,
  @location(4) weights : vec3<f32>,
};

struct VSOut {
  @builtin(position) clip : vec4<f32>,
  @location(0) uv         : vec2<f32>,
  @location(1) normal     : vec3<f32>,
};

@vertex
fn vs_main(in: VSIn) -> VSOut {
  var skinned = vec4<f32>(0.0);
  var normal  = vec3<f32>(0.0);

  if (u.numBones == 0u) {
    skinned = vec4<f32>(in.pos, 1.0);
    normal  = in.normal;
  } else {
    for (var i = 0u; i < 3u; i = i + 1u) {
      let w = in.weights[i];
      if (w == 0.0) { continue; }
      let m = palette[in.joints[i]];
      skinned += (m * vec4<f32>(in.pos, 1.0)) * w;
      normal  += (m * vec4<f32>(in.normal, 0.0)).xyz * w;
    }
  }

  var out: VSOut;
  out.clip   = u.worldViewProj * skinned;
  out.uv     = in.uv;
  out.normal = normalize(normal);
  return out;
}
```

**關鍵**：DX9 版為了 96 個常數暫存器的限制，編譯了 **5 份 shader**（0/1/2/3/4 骨骼）。
WebGPU 用 **storage buffer + 迴圈**，只需 **1 份**，且 `numBones` 是 uniform。

⚠️ **座標系**：D3D 左手 → WebGPU 右手。

```ts
// 投影矩陣乘 diag(1,1,-1,1)（z 軸反轉），並反轉 cullMode
const proj = mat4.perspectiveZO(fovY, aspect, near, far);  // ZO = [0,1] 深度
const flip = mat4.fromValues(1,0,0,0, 0,1,0,0, 0,0,-1,0, 0,0,0,1);
const finalProj = mat4.multiply(proj, flip);
// pipeline.primitive.cullMode = 'front'（因為座標系反轉，原 'back' 變 'front'）
```

### 3.4 卡通著色（`CARTOON` technique）

從 `XSkinRenderer.fx` 的 `VertCartoon` / 像素階段推出：

```wgsl
// cartoon.wgsl — 量化光照（VSOut 需額外帶世界座標）
// 在 vs_main 內補：out.worldPos = (u.world * skinned).xyz;
struct VSOut {
  @builtin(position) clip : vec4<f32>,
  @location(0) uv         : vec2<f32>,
  @location(1) normal     : vec3<f32>,
  @location(2) worldPos   : vec3<f32>,
};

@fragment
fn fs_cartoon(in: VSOut) -> @location(0) vec4<f32> {
  let base = textureSample(tex, texSampler, in.uv) * u.color;
  let n = normalize(in.normal);
  let l = normalize(u.lightPos.xyz - in.worldPos);
  let ndotl = max(dot(n, l), 0.0);

  // 量化成 3 階（暗 / 中 / 亮）—— 階梯值需與 .fx 的 ps_* 比對校正
  var shade: f32;
  if (ndotl < 0.33)      { shade = 0.55; }
  else if (ndotl < 0.66) { shade = 0.78; }
  else                   { shade = 1.0; }

  return vec4<f32>(base.rgb * shade, base.a);
}
```

⚠️ **實際的階梯值需從 `.fx` 的 `ps_*` 函式確認**（`XSkinRenderer.fx` 的像素著色器本體）。
若無法完全確定，用**視覺比對**（同一模型在舊版與新版截圖比較）校正。

### 3.5 黑邊（`BLACK_EDGE` technique）

DX9 的做法：
```hlsl
pass p1 {                       // 第二次繪製
  AlphaBlendEnable = True;
  SrcBlend = Zero; DestBlend = Zero;   // 只寫，不混合
  CullMode = CW;                       // 反向剔除（只畫背面）
  VertexShader = vsArrayBlackEdge11[CurNumBones];
}
// 頂點著色器內：pos += normal * g_fOutLineWide
```

WebGPU 對應：

```wgsl
@vertex
fn vs_black_edge(in: VSIn) -> @builtin(position) vec4<f32> {
  // 與 vs_main 相同的蒙皮
  var skinned = ...;
  var normal  = ...;

  // 沿法線外推（螢幕空間外推更穩定）
  let clip = u.worldViewProj * skinned;
  let n_clip = u.worldViewProj * vec4<f32>(normal, 0.0);
  let offset = normalize(n_clip.xy) * u.outlineWide * clip.w;
  return vec4<f32>(clip.xy + offset, clip.z, clip.w);
}
```

管線設定：

```ts
const edgePipeline = device.createRenderPipeline({
  ...,
  primitive: { topology: 'triangle-list', cullMode: 'front' },   // ← 反向剔除
  depthStencil: {
    format: 'depth24plus',
    depthWriteEnabled: false,     // 黑邊不寫深度
    depthCompare: 'less-equal',
  },
  fragment: {
    targets: [{
      format: 'bgra8unorm',
      blend: {                     // SrcBlend=Zero, DestBlend=Zero 的等價
        color: { srcFactor: 'zero', dstFactor: 'one', operation: 'add' },
        alpha: { srcFactor: 'zero', dstFactor: 'one', operation: 'add' },
      },
      writeMask: GPUColorWrite.RED | GPUColorWrite.GREEN | GPUColorWrite.BLUE,
    }],
  },
});
```

⚠️ `SrcBlend=Zero, DestBlend=Zero` 在 DX9 的語意是「**結果為 0**」（不是「保留 dest」）。
所以是「把像素寫成黑色」。WebGPU 的 `{src: 'zero', dst: 'one'}` 是「結果 = 0 + dest」= 保留 dest，
**不等價**！

真正的等價是：**fragment 著色器直接 `return vec4(0,0,0,1)`，blend 設 `src:'one', dst:'zero'`（覆寫）**。

```wgsl
@fragment
fn fs_black_edge() -> @location(0) vec4<f32> {
  return vec4<f32>(0.0, 0.0, 0.0, 1.0);       // 純黑
}
```

⇒ 這是一個**必須實測驗證**的細節（DX9 的 blend 組合語意容易誤讀）。

### 3.6 貼圖變換（`.xet` / `.tet`）

`.xet` 提供「同一個 mesh 在不同動畫時間用不同貼圖」+「UV 偏移」。
DX9 版在 `SetVertexShaderConstantF` 時傳 `g_TexOffSet01`。

```ts
// 每個 XETAniData 有 transitionTime / aniMaxTime
// 每幀算出當前 frame index，取出對應的貼圖與 UV 偏移
function updateXetUniforms(xet: XetData, animTime: number, anim: AnimState) {
  const idx = Math.floor(animTime / xet.aniData[0].transitionTime);
  const change = xet.aniData[anim.aniIndex];   // 由 AniData 的 indexEvent 選
  const tex = xet.changeTextures[change.indexTexture];
  const uvOffset = [change.texOffsetU, change.texOffsetV];

  // 寫入 uniform
  queue.writeBuffer(texUniformBuffer, 0, new Float32Array([...uvOffset, 0, 0]));
  bindTexture(0, tex);
}
```

### 3.7 粒子特效

資產庫的粒子定義在 Lua（`Effect_*`）。格式：每個 effect 有 N 個 emitter，
每個 emitter 有：
- 貼圖（多為 `.tga`）
- 生命週期曲線（大小 / 顏色 / alpha / 速度隨時間變化）
- 發射形狀（點 / 球 / 盒 / 圓柱 / 沿骨骼）

**實作**：GPU instanced billboard + CPU 端更新 emitter 狀態（每個 emitter 最多幾千粒子）。

```ts
// CPU 端：更新每個粒子的位置/生命
class ParticleSystem {
  private particles: Float32Array;   // [x,y,z, vx,vy,vz, age, life, size, rot]
  private capacity: number;

  update(dt: number) {
    for (let i = 0; i < this.particles.length; i += 10) {
      const age = this.particles[i + 6] + dt;
      if (age > this.particles[i + 7]) { this.respawn(i); continue; }
      this.particles[i + 6] = age;
      this.particles[i + 0] += this.particles[i + 3] * dt;
      // …重力、拖曳
    }
    // 上傳到 GPU 的 instance buffer
    queue.writeBuffer(this.instanceBuffer, 0, this.particles);
  }
}
```

### 3.8 效能目標

| 指標 | 目標 | 策略 |
|---|---|---|
| 幀時間 | < 16.6 ms | — |
| draw call | < 800 | instancing + 材質排序 |
| 頂點 | < 2 M | LOD + 剔除 |
| 骨骼數 | ≤ 20 / 單位 | 與 `MATRIX_PALETTE_SIZE_DEFAULT` 一致 |
| 同時角色 | 8（副本 4 + 怪物 4+） | — |
| 紋理記憶體 | < 512 MB | 串流 + 壓縮格式 |

**批次策略**：

1. **地形**：合併同一材質的多個 mesh（村莊通常 20–40 個 draw call）。
2. **角色**：每個角色 1–3 個 draw call（主體 + 黑邊 + 武器）。
3. **怪物**：同種怪物用 instanced draw（palette 用 storage buffer array）。
4. **特效**：所有 billboard 粒子一次 draw（instanced）。

---

## 4. KOM 執行期讀取（核心）

完整格式見 `04_assets.md` §2。此處只講**瀏覽器端的實作策略**。

### 4.1 三層

```
KomLocator（知道「哪個檔在 173 個 KOM 的哪一個」）
   │  ← 來自一個預先產生的 index JSON（見 §4.4）
   ▼
KomArchive（單一 .kom：header + XML 清單 + Range 取成員）
   │  ← 用 HTTP Range 只抓需要的成員
   ▼
KomMemberReader（解壓：zlib / LZMA）
```

### 4.2 `KomArchive`

```ts
export class KomArchive {
  private constructor(
    readonly url: string,
    readonly members: ReadonlyMap<string, KomMember>,
    readonly dataStart: number,       // = 72 + headerSize
  ) {}

  static async open(url: string): Promise<KomArchive> {
    // 1) header (72 bytes)
    const hdr = new Uint8Array(await rangeFetch(url, 0, 71));
    if (!isKomMagic(hdr)) throw new Error(`not a KOM: ${url}`);

    const dv = new DataView(hdr.buffer);
    const fileCount  = dv.getUint32(52, true);
    const compress   = dv.getUint32(56, true);
    const fileTime   = dv.getUint32(60, true);
    const adler32    = dv.getUint32(64, true);
    const headerSize = dv.getUint32(68, true);

    // 2) XML 清單
    const xmlBytes = new Uint8Array(await rangeFetch(url, 72, 72 + headerSize - 1));
    if (adler32 !== 1 && adler(0, xmlBytes) !== adler32) {
      // 注意：多數檔案的 adler32 欄位是 1（未計算），要容忍
      console.warn(`adler32 mismatch for ${url}`);
    }
    const doc = new DOMParser().parseFromString(
      new TextDecoder('utf-8').decode(xmlBytes), 'text/xml');

    // 3) 成員表（offset 由 CompressedSize 累加，按文件順序）
    let cursor = 72 + headerSize;
    const members = new Map<string, KomMember>();
    for (const el of doc.getElementsByTagName('File')) {
      const offset = el.getAttribute('Offset');     // 若 XML 有，用它；否則用累加
      const size   = Number(el.getAttribute('Size'));
      const csize  = Number(el.getAttribute('CompressedSize'));
      members.set(el.getAttribute('Name')!, {
        name: el.getAttribute('Name')!,
        size, compressedSize: csize,
        algorithm: Number(el.getAttribute('Algorithm') ?? 0),
        checksum:  Number(el.getAttribute('Checksum') ?? 0),
        offset: offset != null ? Number(offset) : cursor,
      });
      cursor += csize;
    }
    return new KomArchive(url, members, 72 + headerSize);
  }

  async read(name: string): Promise<Uint8Array> {
    const m = this.members.get(name);
    if (!m) throw new Error(`member not found: ${name}`);
    const raw = new Uint8Array(await rangeFetch(this.url, m.offset, m.offset + m.compressedSize - 1));
    if (m.checksum !== 0 && adler(1, raw) !== m.checksum) throw new Error(`checksum fail: ${name}`);
    if (m.algorithm === 0) return inflateRaw(raw);       // ⚠️ 見下
    if (m.algorithm === 1) return lzmaDecompress(raw);
    throw new Error(`unknown algorithm ${m.algorithm}`);
  }
}
```

⚠️ **`Algorithm 0` 是「zlib 格式（有 2 byte header）」還是「raw deflate」？**
`X2Patcher/kom.cpp` 用 zlib 的 `uncompress()`，那是 **zlib 格式（含 2-byte header + 4-byte adler32 trailer）**。

所以：
```ts
import { unzlibSync } from 'fflate';
if (m.algorithm === 0) return unzlibSync(raw);    // 不是 inflateRawSync！
```

⇒ **必須先驗證**：取一個已知成員，用 `unzlibSync` 與 `inflateRawSync` 各試一次，看哪個成功。
（文件與 `kom.cpp` 都指向 `uncompress` ⇒ zlib 容器。）

### 4.3 在 Worker 中做

```ts
// asset-worker.ts
let archives = new Map<string, KomArchive>();

self.onmessage = async (e) => {
  const { id, type, payload } = e.data;
  try {
    switch (type) {
      case 'open':
        archives.set(payload.url, await KomArchive.open(payload.url));
        self.postMessage({ id, ok: true, result: [...archives.get(payload.url)!.members.keys()] });
        break;
      case 'read': {
        const arch = archives.get(payload.komUrl);
        const data = await arch!.read(payload.name);
        // 用 transferable 回傳，避免複製
        self.postMessage({ id, ok: true, result: data }, [data.buffer]);
        break;
      }
    }
  } catch (err) {
    self.postMessage({ id, ok: false, error: String(err) });
  }
};
```

### 4.4 KOM 索引（建置期產生的 `< 2 MB` JSON）

3 GB 的 KOM 無法一次列舉（每次開一個 KOM 要抓 72 B + XML 幾十 KB）。
⇒ **建置期工具**（`tools/kom-index`）產生：

```json
{
  "version": 3,
  "archives": {
    "data000.kom": { "size": 20971520, "etag": "...", "members": 1832 },
    "...": {}
  },
  "lookup": {
    "effects/basic_slash.ksm": { "kom": "data012.kom", "offset": 41234, "size": 8123, "csize": 2345, "alg": 0 }
  }
}
```

- `lookup` 的 key 是**小寫相對路徑**（與 `KGCMassFileManager` 的查詢一致）。
- 3 GB 的 173 個 KOM 約有 **35 萬個成員** ⇒ JSON 約 **15–25 MB**（gzip 後 2–4 MB）。
- ⚠️ 若嫌大，可拆成「每個 KOM 一個索引檔」，按需載入。

```ts
// 查詢一個資產
async function locateAsset(path: string): Promise<{ kom: string; offset: number }> {
  const idx = await loadIndex();
  const hit = idx.lookup[path.toLowerCase()];
  if (!hit) throw new Error(`asset not found: ${path}`);
  return hit;
}
```

### 4.5 快取策略（四層）

| 層 | 位置 | 生命週期 | 內容 |
|---|---|---|---|
| L1 | `Map`（記憶體） | 執行期 | 已解壓的成員 |
| L2 | GPU 資源 | 執行期 | 已上傳的 texture/buffer（用 LRU 淘汰） |
| L3 | IndexedDB | 跨次啟動 | 已解壓的成員（按 hash 鍵） |
| L4 | HTTP cache | 瀏覽器 | 原始 Range 位元組（KOM 是 immutable ⇒ 可永久快取） |

**L4 是關鍵**：KOM 一旦發布就不變，所以 `Cache-Control: public, max-age=31536000, immutable`。
第二次進同一個村莊時完全不會有網路請求。

---

## 5. 格式解碼器清單

| 格式 | 模組 | 難度 | 備註 |
|---|---|---|---|
| **KOM v0.3** | `kom/archive.ts` | 中 | zlib + XML + Range |
| **`.x` 文字** | `mesh/xtext.ts` | 低 | `xof 0303txt 0032`，自己寫 tokenizer |
| **`.x` 二進位** | `mesh/xbinary.ts` | 中 | `xof 0302bin 0032`，長度前綴的遞迴結構 |
| **KSM** | `mesh/ksm.ts` | 中 | 見 `04_assets.md` §3.2，offset 鏈 |
| **`.xet`** | `mesh/xet.ts` | 低 | 固定 header + 陣列 + 字串池 |
| **`.tet`** | `mesh/tet.ts` | 低 | 同上（有些 `.tet` 其實是 Lua） |
| **`.ess`** | `text/ess.ts` | 低 | BOM 嗅探 + XOR 0x10 |
| **`.tga`** | `texture/tga.ts` | 低 | 但用 `createImageBitmap` 更快 |
| **`.dds`** | `texture/dds.ts` | 中 | DXT1/3/5 → 用手寫解碼或 `createImageBitmap`（Safari 不支援 DDS） |
| **`.bmp`** | 內建 | 低 | `createImageBitmap` |
| **`.ogg`** | `audio/ogg.ts` | 中 | `decodeAudioData` 原生支援；Safari 需預轉 m4a |
| **Lua（資料）** | `lua/`（開發期）→ JSON（生產） | — | 見 §6 |
| **`.fx`（HLSL）** | — | — | **不解析**：手工翻譯成 WGSL（見 §3.3–3.5） |

### 5.1 `.x` 文字的解析

`xof 0303txt 0032` 的格式是「關鍵字 + 大括號」的遞迴結構：

```
Frame Root {
  FrameTransformMatrix {
    1.000000,0.000000,0.000000,0.000000,
    0.000000,1.000000,0.000000,0.000000,
    ...
  }
  Mesh {
    12;                       // 頂點數
    0.0;0.0;0.0;,             // 每個頂點
    ...
    8;                        // 面數
    3;0,1,2;,                 // 每個面
    MeshNormals { ... }
    MeshTextureCoords { ... }
    MeshMaterialList {
      1;                      // 材質數
      8;                      // 每個面對應的材質索引
      0,0,0,0,0,0,0,0;,
      Material {
        1.0;1.0;1.0;1.0;;     // RGBA
        0.0;                  // power
        0.0;0.0;0.0;;         // specular
        0.0;0.0;0.0;;         // emissive
        TextureFilename { "foo.tga"; }
      }
    }
  }
}
```

⇒ 寫一個簡單的遞迴下降解析器（約 400 行）。

⚠️ **`.x` 的座標系也是左手**（D3DX），所以與 KSM 用同一套轉換。

### 5.2 KSM 的 offset 鏈

見 `04_assets.md` §3.2。核心：

```ts
export function parseKsm(buf: Uint8Array): KsmModel {
  const dv = new DataView(buf.buffer, buf.byteOffset);
  const magic = String.fromCharCode(...buf.subarray(0, 4));
  if (magic !== 'KSM ') throw new Error('bad KSM magic');

  const version = dv.getUint32(4, true);
  const offsetAnimController = dv.getUint32(8, true);
  const center = readVec3(dv, 12);
  const maxBoundingRadius = dv.getFloat32(24, true);
  const numFrames = dv.getUint32(28, true);

  // 逐 frame 讀（每 frame 是 4 + 16*4 + 4 + 4 + 4 + 4 = 84 bytes？）
  // 實際是變動的：offset_Name(4) + matrix(64) + radius(4) + offset_MeshContainer(4) + sibling(4) + firstChild(4) = 84
  let off = 32;
  const frames: KsmFrame[] = [];
  for (let i = 0; i < numFrames; i++) {
    const f: KsmFrame = {
      offsetName: dv.getUint32(off, true),
      matrix: readMat4(dv, off + 4),
      radius: dv.getFloat32(off + 68, true),
      offsetMeshContainer: dv.getUint32(off + 72, true),
      sibling: dv.getInt32(off + 76, true),
      firstChild: dv.getInt32(off + 80, true),
    };
    frames.push(f);
    off += 84;
  }
  // 字串池與 mesh container 都靠 offset 定位（相對於檔案開始）
  const strings = new StringPool(buf);
  // …
  return { frames, strings, /* … */ };
}
```

⚠️ **`offset_*` 是「相對於檔案起點」的絕對位移**，不是相對前一筆。
`-1` 表示「無」（`sibling` / `firstChild`）。

---

## 6. Lua → TS 的處理

### 6.1 三類 Lua

| 類別 | 例子 | 處理 |
|---|---|---|
| **資料型**（表／呼叫樣板） | `FieldData.lua`、`Item.lua`、`DLG_*.lua` | **預轉 JSON**（建置期，跑一次沙箱 Lua） |
| **行為型**（定義函式） | `DungeonData.lua` 的部分副本腳本 | 手工翻譯成 TS |
| **設定型** | `Config_*.lua` | 預轉 JSON + 環境覆蓋 |

### 6.2 為什麼不「在瀏覽器跑 Lua」

1. **體積**：Lua VM（wasm）約 300 KB，可接受，但…
2. **安全**：Lua 能做的事太多（檔案 IO、無限迴圈）。
3. **型別**：TS 的好處是完全失去。
4. **可除錯性**：Lua 錯誤的堆疊追蹤在瀏覽器內很差。

⇒ **資料型預轉成 JSON + TS 型別**，行為型手工翻譯。

### 6.3 預轉工具

```ts
// tools/lua-to-json.ts  （Node/Bun 端執行，不進生產包）
import { LuaFactory } from 'wasmoon';   // 或 fengari

async function convert(src: string, calls: Record<string, (...args: any[]) => void>) {
  const factory = new LuaFactory();
  const lua = await factory.createEngine();
  // 注入「假物件」收集呼叫
  for (const [name, fn] of Object.entries(calls)) lua.global.set(name, fn);
  await lua.doString(src);
  return lua.global.get('__result__');
}
```

**例：`FieldData.lua` → JSON**

```ts
const fields: any[] = [];
await convert(fieldDataLua, {
  FieldManager: {
    AddFieldInfo: (info: any) => { fields.push(info); },
  },
  VILLAGE_MAP_ID: { VMI_RUBEN: 20000, VMI_EL_TREE: 20001, /* … */ },
});
writeFile('data/fields.json', JSON.stringify(fields));
```

⇒ 這也**驗證了資料的正確性**：轉換時若 Lua 執行錯誤，就知道格式假設錯了。

---

## 7. 伺服器端（給瀏覽器用的靜態資產服務）

### 7.1 需求

| 需求 | 原因 |
|---|---|
| HTTP Range | KOM 只抓需要的成員 |
| `Cache-Control: immutable` | KOM 不變 |
| CORS | 客戶端與資產不同源時 |
| gzip/brotli for JSON | 索引檔 15 MB → 3 MB |
| 不支援 Range 的 fallback | 極少數 CDN |

### 7.2 `Bun.serve` 實作

```ts
// server/assets.ts
Bun.serve({
  port: 8080,
  hostname: '0.0.0.0',   // ⚠️ 必須，否則預覽環境無法連線
  async fetch(req) {
    const url = new URL(req.url);

    // CORS preflight
    if (req.method === 'OPTIONS') {
      return new Response(null, {
        headers: {
          'Access-Control-Allow-Origin': '*',
          'Access-Control-Allow-Headers': 'Range',
          'Access-Control-Expose-Headers': 'Content-Range, Accept-Ranges',
        },
      });
    }

    if (url.pathname.startsWith('/assets/')) {
      const file = Bun.file(`./assets${url.pathname.slice(7)}`);
      if (!(await file.exists())) return new Response('not found', { status: 404 });

      const size = file.size;
      const range = req.headers.get('range');

      if (range) {
        const m = /^bytes=(\d+)-(\d*)$/.exec(range);
        if (!m) return new Response('bad range', { status: 416 });
        const start = Number(m[1]);
        const end = m[2] ? Number(m[2]) : size - 1;
        if (start > end || end >= size) return new Response('bad range', { status: 416 });

        return new Response(file.slice(start, end + 1), {
          status: 206,
          headers: {
            'Content-Type': 'application/octet-stream',
            'Content-Range': `bytes ${start}-${end}/${size}`,
            'Accept-Ranges': 'bytes',
            'Content-Length': String(end - start + 1),
            'Cache-Control': 'public, max-age=31536000, immutable',
            'Access-Control-Allow-Origin': '*',
          },
        });
      }

      return new Response(file, {
        headers: {
          'Content-Type': 'application/octet-stream',
          'Accept-Ranges': 'bytes',
          'Cache-Control': 'public, max-age=31536000, immutable',
          'Access-Control-Allow-Origin': '*',
        },
      });
    }

    if (url.pathname === '/index.json') {
      const file = Bun.file('./data/index.json');
      return new Response(file, {
        headers: { 'Content-Type': 'application/json', 'Cache-Control': 'public, max-age=3600' },
      });
    }

    return new Response('not found', { status: 404 });
  },
});
```

⚠️ **預覽環境要求**：
- `hostname: '0.0.0.0'`（不是 `127.0.0.1`）
- 不能有 host/origin 白名單
- 不能 `X-Frame-Options: DENY`（會被 iframe 擋）

### 7.3 生產環境（CDN）

```
/assets/*.kom   → 物件儲存（S3/R2）+ CDN，Range 原生支援，immutable
/index.json     → CDN，1 小時快取
/               → 靜態網站（Vite build 的 dist/）
```

### 7.4 Range 的陷阱

有些 CDN 對「非 200 的檔案」不支援 Range。所以：
1. 確認 `< 200` 狀態正確（不能回 200 帶完整 body）。
2. 確認 `Content-Range` 格式（`bytes 0-71/20971520`）。
3. 確認 `ETag` 與 `If-Range` 的互動（資產 immutable ⇒ 不用 `If-Range`）。

**fallback**（若 Range 不可用）：抓整個 KOM（最大 3 GB 中的一個檔，通常 20–100 MB）。
用 `ReadableStream` + `Content-Length` 判斷是否需要 abort。

---

## 8. 主迴圈與狀態機移植

### 8.1 `X2_STATE` → Scene

```ts
export enum X2State {
  INVALID = 0, START_UP, LOGIN, JOIN, LOADING, BEGINNING, CREATE_UNIT,
  PVP_LOBBY, PVP_ROOM, PVP_GAME, PVP_RESULT,
  DUNGEON_ROOM, DUNGEON_GAME, DUNGEON_RESULT,
  VILLAGE_MAP, SQUARE_GAME,
  TRAINING_SCHOOL, TRAINING_GAME, TRAINING_RESULT,
  CLASS_CHANGE,
  ARCADE_RESULT, ARCADE_GAME, ARCADE_LOBBY, ARCADE_ROOM,
  BATTLE_FIELD, WEDDING_GAME,
  END,
}

export interface Scene {
  readonly id: X2State;
  enter(params: unknown): Promise<void>;
  update(dt: number): void;
  render(pass: GPURenderPassEncoder, dt: number): void;
  exit(): void;
  handleEvent(ev: InputEvent): boolean;
  /** 世界內 UI（可選） */
  renderUI?(pass: GPURenderPassEncoder): void;
}

export class SceneManager {
  private current: Scene | null = null;
  private factory = new Map<X2State, () => Scene>();

  register(id: X2State, make: () => Scene) { this.factory.set(id, make); }

  async change(id: X2State, params?: unknown) {
    this.current?.exit();
    const make = this.factory.get(id);
    if (!make) throw new Error(`no scene registered for ${X2State[id]}`);
    this.current = make();
    await this.current.enter(params);
  }

  update(dt: number) { this.current?.update(dt); }
  render(pass: GPURenderPassEncoder, dt: number) { this.current?.render(pass, dt); }
}
```

**對應關係**：

| 舊 | 新 |
|---|---|
| `CX2Main::StateChange` `new CX2StateXxx()` | `sceneManager.change(X2State.XXX)` |
| `CX2State::OnFrameMove` | `Scene.update` |
| `CX2State::OnFrameRender` | `Scene.render` |
| `CX2State::MsgProc` | `Scene.handleEvent` |
| `CX2State::UI*Proc`（5 個） | `EventBus`（見 §8.3） |
| `CX2State::SetLuaFrameMoveFunc_LUA` | 不需要（TS 直接寫邏輯） |

### 8.2 主迴圈

```ts
export class GameLoop {
  private running = false;
  private last = 0;
  private acc = 0;
  private readonly FIXED_DT = 1 / 60;      // 邏輯步長
  private readonly MAX_ACC = 0.25;          // 最多補 4 步

  constructor(
    private scenes: SceneManager,
    private input: InputSystem,
    private net: NetworkSystem,
    private renderer: Renderer,
  ) {}

  async start() {
    this.running = true;
    this.last = performance.now();
    requestAnimationFrame(this.frame);
  }

  private frame = (now: number) => {
    if (!this.running) return;

    const raw = (now - this.last) / 1000;
    this.last = now;
    const dt = Math.min(raw, this.MAX_ACC);

    // 1) 輸入
    this.input.beginFrame();

    // 2) 網路（非阻塞，只是把收到的封包放進佇列）
    this.net.poll();

    // 3) 固定步長邏輯
    this.acc += dt;
    let steps = 0;
    while (this.acc >= this.FIXED_DT && steps < 4) {
      this.scenes.update(this.FIXED_DT);
      this.acc -= this.FIXED_DT;
      steps++;
    }
    if (steps === 4) this.acc = 0;    // 放棄追趕（避免死亡螺旋）

    // 4) 事件 flush（在邏輯之後，渲染之前）
    EventBus.flush();

    // 5) 渲染
    this.renderer.render(this.scenes, raw);

    // 6) 輸入結束
    this.input.endFrame();

    requestAnimationFrame(this.frame);
  };

  stop() { this.running = false; }
}
```

### 8.3 事件系統

舊架構的 5 個 `*Proc` 是「**依來源分類**」的：

| `*Proc` | 來源 |
|---|---|
| `UIEventProc` | UI 控制項 |
| `UICustomEventProc` | 自訂 UI 訊息（`SUCM_*`） |
| `UICustomFuncProc` | 自訂 UI 函式 |
| `UIServerEventProc` | 伺服器封包 |
| `UIServerTimeOutProc` | 伺服器逾時 |
| `UIP2PEventProc` | P2P（UDP）封包 |

**新架構**：一個 `EventBus` + 事件通道：

```ts
export enum EventChannel {
  UI = 'ui',
  UI_CUSTOM = 'ui:custom',
  UI_FUNC = 'ui:func',
  SERVER = 'net:server',
  SERVER_TIMEOUT = 'net:server:timeout',
  P2P = 'net:p2p',
}

export class EventBus {
  private static queues = new Map<EventChannel, unknown[]>();
  private static handlers = new Map<EventChannel, ((e: unknown) => void)[]>();

  static emit(channel: EventChannel, payload: unknown) {
    (this.queues.get(channel) ?? this.queues.set(channel, []).get(channel)!).push(payload);
  }

  static on(channel: EventChannel, fn: (e: unknown) => void) {
    const list = this.handlers.get(channel) ?? [];
    list.push(fn);
    this.handlers.set(channel, list);
  }

  /** 在幀邊界呼叫：統一處理，避免重入 */
  static flush() {
    for (const [channel, q] of this.queues) {
      const hs = this.handlers.get(channel) ?? [];
      for (const payload of q) for (const h of hs) h(payload);
      q.length = 0;
    }
  }
}
```

### 8.4 單位狀態機（雙時間軸）

來自 `06_gameplay_client.md` §2.5。

```ts
export interface UnitStateData {
  stateId: number;
  spLevel: number;
  powerRate: number;
  skillId: number;
  isHyper: boolean;
  on: {
    stateInit?: () => void;
    stateStartFuture?: () => void;
    stateStart?: () => void;
    frameMoveFuture?: () => void;
    frameMove?: () => void;
    cameraMove?: () => void;
    eventProcess?: () => void;
    stateEndFuture?: () => void;
    stateEnd?: () => void;
  };
}

export class GameUnit {
  private now: UnitStateData;
  private future: UnitStateData;
  private frameNow: FrameData;
  private frameFuture: FrameData;
  private states = new Map<number, UnitStateData>();

  doStateEndStartFuture() {
    if (this.frameFuture.sync.stateChangeNum !== this.frameFuture.cond.stateChangeNum) {
      this.frameFuture.sync.stateChangeNum = this.frameFuture.cond.stateChangeNum;
      (this.future.on.stateEndFuture ?? this.commonStateEndFuture)();
      this.future = this.states.get(this.frameFuture.sync.nowState)!;
      (this.future.on.stateStartFuture ?? this.commonStateStartFuture)();
    }
  }

  doStateEndStart() {
    if (this.frameNow.sync.stateChangeNum !== this.frameNow.cond.stateChangeNum) {
      this.frameNow.cond.stateChangeNum = this.frameNow.sync.stateChangeNum;
      (this.now.on.stateEnd ?? this.commonStateEnd)();
      this.now = this.states.get(this.frameNow.sync.nowState)!;
      (this.now.on.stateStart ?? this.commonStateStart)();
    }
  }

  doFrameMoveFuture() {
    (this.future.on.frameMoveFuture ?? this.commonFrameMoveFuture)();
    this.future.on.eventProcess?.();
  }

  doFrameMove() {
    (this.now.on.frameMove ?? this.commonFrameMove)();
  }
}
```

### 8.5 隨機數（必須逐位一致）

`KTDXLIB/KTDXRandomNumbers.cpp` 有一個 **32,000 個 `USHORT` 的固定表**：

```cpp
static const int RANDOM_NUMBER_COUNT = 32000;
static const float MIN_PROBABILITY_RATE;    // = 2 / 32000 = 0.0000625
static const USHORT s_RandomTable[32000];

float GetRandomFloat(int iIndex) {
  while (iIndex >= 32000) iIndex -= 32000;
  while (iIndex < 0)      iIndex += 32000;
  return (float)s_RandomTable[iIndex] / 32000.f;
}
int GetRandomInt(int iIndex) {
  ... return (int)((float)s_RandomTable[iIndex] / 32000.f * 100.f);
}
```

**設計**：每個單位有一個 `m_usRandomTableIndex`（USHORT），
每次查表用 `index + offset`（`SRO_*` 常數），**不做消耗**（同一個 index 查不同 offset 得到不同值）。

⇒ **這是一個「預先決定序列」的設計**：伺服器與客戶端只需同步 `m_usRandomTableIndex`，
兩邊的「亂數」就完全一致。

```ts
export const RANDOM_NUMBER_COUNT = 32000;
export const SRO = {
  ATTACK_CRITICAL: 1,
  HIT_DODGE: 2,
  ATTACK_EXTRA_DAMAGE_ENCHANT: 3,
  ATTACK_EXTRA_DAMAGE_MULTIPLE: 4,
  IMMUNE_EXTRA_DAMAGE_SCRIPTED: 5,
  RESIST_EXTRA_DAMAGE_ENCHANT: 6,
  SUPER_ARMOR_WHEN_ATTACKED: 7,
  ADD_MANA_ON_ATTACK: 8,
  ADD_MANA_WHEN_ATTACKED: 9,
  STAT_PERCENT_UP: 10,
  CURE_DEBUFF: 11,
  DEBUFF_ATTACKER: 12,
  BONE_SHIELD: 13,
  ATTACK_SPEED_UP: 14,
  ICE_NOVA: 15,
  VITALPOINT_PIERCING: 16,
  POISON_BURST: 17,
  ABSORB_HP: 18,
  ACTIVE_BUFF: 19,
} as const;

export function getRandomFloat(index: number): number {
  let i = index;
  while (i >= RANDOM_NUMBER_COUNT) i -= RANDOM_NUMBER_COUNT;
  while (i < 0) i += RANDOM_NUMBER_COUNT;
  return RANDOM_TABLE[i] / RANDOM_NUMBER_COUNT;
}
```

⚠️ **`RANDOM_TABLE` 必須從 `KTDXRandomNumbers.cpp` 逐值複製**（32,000 個 `USHORT`，約 200 KB 的 TS 檔）。
這是**唯一能保證與舊版完全一致的隨機數做法**。

⚠️ **`SRO_*` 的數值取決於 `#ifdef`**（`KTDXRandomNumbers.h:28-41`）：
`SRO_VITALPOINT_PIERCING`（`SERV_TRAPPING_RANGER_TEST`）、`SRO_POISON_BURST` / `SRO_ABSORB_HP`
（`ADD_SOCKET_FOR_SECRET_SET`）、`SRO_ACTIVE_BUFF`（`HAMEL_SECRET_DUNGEON`）在中間插入。
實測這三個巨集在 `ServerDefine.h:1637` 與 `KTDXLIB/Always.h:1153, 2326` **皆為無條件定義（啟用）**，
所以上面的 19 個值即為 TWHK 服務版的正確編號。若之後要支援其他地區，`SRO` 必須跟著 `frozen.ts` 走。

⚠️ **`MIN_PROBABILITY_RATE = 2/32000 ≈ 0.0000625`** ⇒ 任何 < 0.00625% 的機率都會被視為 0。
這是很多「理論上該掉但實際不掉」的道具的原因。

---

## 9. 輸入系統

### 9.1 鍵位映射

`06_gameplay_client.md` §2.2 的 76 個 bool（19 鍵 × 4 態）。

```ts
const KEY_MAP: Record<string, string> = {
  ArrowLeft: 'Left', ArrowRight: 'Right', ArrowUp: 'Up', ArrowDown: 'Down',
  KeyZ: 'Z', KeyX: 'X', KeyC: 'C',
  KeyA: 'A', KeyS: 'S', KeyD: 'D', KeyF: 'F',
  KeyQ: 'Q', KeyW: 'W', KeyE: 'E', KeyR: 'R',
  ShiftLeft: 'LShift', AltLeft: 'LAlt', Space: 'Space', ControlLeft: 'LCtr',
};

export interface KeyState {
  held: boolean;         // pure<Key>
  pressed: boolean;      // one<Key>
  heldDouble: boolean;   // pureDouble<Key>
  pressedDouble: boolean;// oneDouble<Key>
}

export class InputSystem {
  private keys = new Map<string, KeyState>();
  private lastPressTime = new Map<string, number>();
  private DOUBLE_TAP_MS = 250;

  constructor(canvas: HTMLCanvasElement) {
    window.addEventListener('keydown', (e) => this.onDown(e));
    window.addEventListener('keyup', (e) => this.onUp(e));
    window.addEventListener('blur', () => this.releaseAll());
    // 防止方向鍵捲動頁面
    window.addEventListener('keydown', (e) => {
      if (KEY_MAP[e.code]) e.preventDefault();
    });
  }

  private onDown(e: KeyboardEvent) {
    const name = KEY_MAP[e.code];
    if (!name || e.repeat) return;
    const k = this.keys.get(name) ?? this.blank();
    k.held = true;
    k.pressed = true;

    const now = performance.now();
    const last = this.lastPressTime.get(name) ?? -Infinity;
    if (now - last < this.DOUBLE_TAP_MS) {
      k.heldDouble = true;
      k.pressedDouble = true;
    }
    this.lastPressTime.set(name, now);
    this.keys.set(name, k);
  }

  /** 每幀結束時清除「one*」 */
  endFrame() {
    for (const k of this.keys.values()) {
      k.pressed = false;
      k.pressedDouble = false;
    }
  }

  get(name: string): KeyState { return this.keys.get(name) ?? this.blank(); }

  private blank(): KeyState {
    return { held: false, pressed: false, heldDouble: false, pressedDouble: false };
  }
}
```

### 9.2 與舊版的差異

⚠️ 舊版用 **DirectInput**（`KTDIDeviceWinKey`），有「**連按兩次**」的判定（`pureDouble*`）。
瀏覽器用 DOM `keydown`，**沒有 key repeat 的差異**（`e.repeat` 可過濾）。

**連按判定**：舊版是「**兩次按下之間 < 某個時間**」，值不明（可能在 `Always.h` 的常數）。
新架構用 250 ms（可調整），需**實測校正**（用連段成功率比較）。

### 9.3 遊戲手把

`navigator.getGamepads()` → 映射到同一組 `KeyState`。可選功能。

---

## 10. UI 層

### 10.1 混合架構

```
┌─────────────────────────────────────────┐
│  <canvas>（WebGPU）                      │   3D 世界
├─────────────────────────────────────────┤
│  <div id="ui">（HTML/CSS，pointer-events）│   面板（背包、技能、商店）
├─────────────────────────────────────────┤
│  WebGPU sprite batch                     │   世界內 UI（血條、傷害數字）
└─────────────────────────────────────────┘
```

**為什麼混合**：
- 背包、技能樹、任務列表需要**大量文字 + 捲動 + 輸入框** ⇒ HTML 是最佳解。
- 血條、傷害數字需要**跟隨 3D 物件** ⇒ 必須在 canvas 內。

### 10.2 座標同步

世界內 UI 需要把 3D 位置投影到螢幕：

```ts
function worldToScreen(pos: vec3, viewProj: mat4, viewport: { w: number; h: number }) {
  const clip = mat4.transformVec4(viewProj, [pos[0], pos[1], pos[2], 1]);
  const ndc = [clip[0] / clip[3], clip[1] / clip[3], clip[2] / clip[3]];
  return {
    x: (ndc[0] * 0.5 + 0.5) * viewport.w,
    y: (-ndc[1] * 0.5 + 0.5) * viewport.h,
    visible: clip[3] > 0 && Math.abs(ndc[0]) <= 1 && Math.abs(ndc[1]) <= 1,
  };
}
```

### 10.3 `DLG_*.lua` 的再利用

`DLG_*.lua` 是「控制項 + 座標 + 貼圖 + 事件」的宣告式資料（約 400 個）。

```ts
// tools/dlg-to-json.ts
// 把 DLG_*.lua 轉成：
interface DlgDef {
  name: string;
  controls: {
    type: 'button' | 'static' | 'editbox' | 'listbox' | 'checkbox' | 'slot';
    id: number;
    rect: [x: number, y: number, w: number, h: number];
    texture?: string;
    text?: number;          // STR_ID
    events: { on: 'click' | 'enter' | 'leave'; msg: number }[];
  }[];
}
```

⇒ 轉成 JSON 後，用一個通用的 `<DlgRenderer>` 元件渲染（CSS absolute positioning）。

⚠️ **不追求像素級一致**：舊 UI 是 1024×768 設計、固定像素；新架構用 CSS 響應式，
但**保持相同的邏輯佈局**（同一個按鈕在同一位置附近）。

---

## 11. 音效

```ts
export class AudioSystem {
  private ctx = new AudioContext({ latencyHint: 'interactive' });
  private master = this.ctx.createGain();
  private bgmBus = this.ctx.createGain();
  private sfxBus = this.ctx.createGain();

  constructor() {
    this.master.connect(this.ctx.destination);
    this.bgmBus.connect(this.master);
    this.sfxBus.connect(this.master);
  }

  async load(url: string): Promise<AudioBuffer> {
    const res = await fetch(url);
    return await this.ctx.decodeAudioData(await res.arrayBuffer());
  }

  play3D(buffer: AudioBuffer, pos: [number, number, number], listener: Listener) {
    const src = this.ctx.createBufferSource();
    src.buffer = buffer;
    const panner = this.ctx.createPanner();
    panner.panningModel = 'HRTF';
    panner.distanceModel = 'inverse';
    panner.refDistance = 100;
    panner.maxDistance = 2000;
    panner.positionX.value = pos[0];
    panner.positionY.value = pos[1];
    panner.positionZ.value = pos[2];
    src.connect(panner).connect(this.sfxBus);
    src.start();
  }
}
```

⚠️ **`AudioContext` 需要使用者手勢才能啟動** ⇒ 在「點擊開始」按鈕時 `ctx.resume()`。

⚠️ **OGG 在 Safari 不支援** ⇒ 見 `04_assets.md` §8。策略：
1. 偵測 `Audio.canPlayType('audio/ogg; codecs="vorbis"')`。
2. 若不支援 → 從 `/assets/audio-m4a/<hash>.m4a` 抓預轉檔（建置期用 ffmpeg 產生）。

---

## 12. 不移植的部分（明確拒絕）

| 項目 | 理由 |
|---|---|
| **把 C++ 編成 WASM** | 它依賴 DX9、Win32、HShield、IOCP；移植成本 > 重寫 |
| **DX9 → WebGPU 自動轉譯** | 沒有可靠工具（`.fx` 的固定功能管線無對應） |
| **保留 Lua VM 在客戶端** | 資料已預轉，行為已翻譯（§6） |
| **HackShield / XTRAP / XignCode** | 瀏覽器沙箱不需要，且無法實作 |
| **Themida / VMProtect** | 無意義（JS 本來就可讀） |
| **Nexon 帳號整合** | 抽象成 `AuthProvider` |
| **`KGCMassFileManager`（v0.1）** | 與出貨資產（v0.3）不符 |
| **`BandiVideo*`（Bink 影片）** | 改用 `<video>` + WebM/MP4（需轉檔） |

---

## 13. 開發里程碑

### M0：骨架（1 週）

- [ ] Vite + TS 專案
- [ ] WebGPU device 初始化 + 清空畫面（純色）
- [ ] 主迴圈 + FPS 顯示
- [ ] `Bun.serve` 資產伺服器（支援 Range）

### M1：KOM 讀取（1 週）

- [ ] `KomArchive.open()` + Range fetch
- [ ] `read()` + zlib 解壓
- [ ] 列出 `data042.kom` 的 11 個成員（已知小檔，適合驗證）
- [ ] 索引 JSON 產生工具

### M2：靜態模型（2 週）

- [ ] `.x` 文字解析
- [ ] `.x` 二進位解析
- [ ] KSM 解析
- [ ] 上傳 GPU + 用固定管線畫出（無光照）
- [ ] 驗證：畫出 `arrow.x`、`sphere0.x`、`StartPos_Elsword.x` 三種格式

### M3：骨骼動畫（2 週）

- [ ] KSM 的 frame 階層 + inverse bind matrix
- [ ] palette 上傳 + 蒙皮 shader
- [ ] 動畫取樣（關鍵影格插值）
- [ ] 播放 Elsword 的 `USI_WAIT`

### M4：卡通著色（1 週）

- [ ] `CARTOON` pipeline
- [ ] `BLACK_EDGE` pipeline（反向剔除）
- [ ] 與舊版截圖比對

### M5：地形與移動（2 週）

- [ ] `FieldData.lua` → JSON
- [ ] `LineMap` 線段碰撞
- [ ] 單位在線上移動（走路、跳躍、落下）
- [ ] 鏡頭跟隨

### M6：UI 骨架（2 週）

- [ ] HTML overlay 基礎元件
- [ ] 登入畫面
- [ ] 村莊 HUD（血條、MP、快捷欄）
- [ ] `DLG_*.lua` 轉換工具

### M7：網路（2 週）

- [ ] WebSocket 連線
- [ ] 封包序列化（與 `03_packets.md` 一致）
- [ ] 登入流程
- [ ] 進入村莊

### M8+：戰鬥（4 週）

- [ ] `DamageData` + `CalcHitDodgePercent`
- [ ] 攻擊判定（`CT_LINE` / `CT_SPHERE`）
- [ ] NPC AI 基礎
- [ ] 傷害數字

**總計：約 17 週（單人）／ 9 週（2 人）**

---

## 14. 測試策略

### 14.1 單元測試（Bun test）

| 模組 | 測試 |
|---|---|
| `kom/archive` | 用 `data042.kom`（1,964 B）驗證 header/XML/offset/解壓 |
| `mesh/ksm` | 解析後驗證 `numFrames`、bounding radius 合理 |
| `mesh/xtext` | 已知檔案的字串/數值比對 |
| `text/ess` | `X2Viewer/General.ess` 的 4,774 條 |
| `lua/rng` | 與 C++ 的 `GetRandomFloat(0..31999)` 逐值比對（需先從 C++ 產生期望值） |

### 14.2 資產快照測試

```ts
test('all shipped KOMs parse', async () => {
  for (const kom of await listKoms()) {
    const a = await KomArchive.open(kom);
    expect(a.members.size).toBeGreaterThan(0);
    // 抽樣 3 個成員解壓
    for (const name of sample([...a.members.keys()], 3)) {
      const data = await a.read(name);
      expect(data.length).toBe(a.members.get(name)!.size);
    }
  }
});
```

⚠️ 這需要 3 GB 的資產在測試環境 ⇒ 標記為 `@slow`，只在 CI 的 nightly 跑。

### 14.3 視覺回歸

用 Playwright + WebGPU（headless Chrome 有支援）：

```ts
test('cartoon shading matches reference', async ({ page }) => {
  await page.goto('/?test=cartoon&model=elsword');
  await page.waitForFunction(() => (window as any).__READY__);
  const shot = await page.screenshot();
  expect(shot).toMatchSnapshot('elsword-cartoon.png', { threshold: 0.02 });
});
```

⇒ **先用人眼校正一次**，之後用快照防止回歸。

### 14.4 效能測試

```ts
test('village frame time < 16.6ms', async () => {
  const stats = await runBenchmark({ scene: 'village_ruben', seconds: 30 });
  expect(stats.p95FrameTime).toBeLessThan(16.6);
  expect(stats.drawCalls).toBeLessThan(800);
});
```

---

## 15. 風險與對策

| 風險 | 影響 | 對策 |
|---|---|---|
| **WebGPU 瀏覽器支援不足** | 無法給所有玩家用 | 明確標示「需 Chrome/Edge 113+」；不做 WebGL2 fallback |
| **KOM 3 GB 太大** | 首次載入慢 | Range + 索引 + Lazy（§2） |
| **`.x` 格式的變體太多** | 解析失敗 | 三種格式都實作（§5.1）+ 失敗時記錄並跳過該模型 |
| **卡通著色的參數不明** | 視覺不一致 | 逐項與舊版截圖比對；必要時反向工程 `.fx` 的 `ps_*` |
| **連段判定手感** | 玩家抱怨 | 用「輸入緩衝」+ 可調參數，實測校正 |
| **骨骼數 > 20** | 部分模型無法畫 | 分批（同一模型拆成兩個 draw call，各用一套 palette） |
| **音效 OGG 在 Safari** | 無聲 | 預轉 m4a + 偵測 |
| **KOM 的 LZMA 成員** | 解壓失敗 | `lzma` 套件；若無成員使用則可先不實作 |
| **`.tet` 有些是 Lua** | 解析失敗 | 嗅探（`AddRect` 開頭 ⇒ 走 Lua 路徑） |
| **記憶體（3 GB 資產 + GPU）** | 瀏覽器 crash | 嚴格 LRU；不在記憶體保留原始位元組 |

---

## 16. 檔案結構（建議）

```
client/
 ├─ index.html
 ├─ src/
 │   ├─ main.ts                   入口
 │   ├─ loop.ts                   GameLoop
 │   ├─ config.ts                 常數（含 SRO、KEY_MAP）
 │   │
 │   ├─ gpu/
 │   │   ├─ device.ts             adapter/device 初始化
 │   │   ├─ renderer.ts           主渲染器
 │   │   ├─ pipeline-cache.ts
 │   │   ├─ resource-cache.ts
 │   │   └─ shaders/
 │   │       ├─ skin.wgsl
 │   │       ├─ cartoon.wgsl
 │   │       ├─ black-edge.wgsl
 │   │       ├─ terrain.wgsl
 │   │       └─ sprite.wgsl
 │   │
 │   ├─ assets/
 │   │   ├─ kom.ts                KomArchive
 │   │   ├─ index.ts              KOM 索引查詢
 │   │   ├─ ksm.ts
 │   │   ├─ xmesh.ts              文字 + 二進位 .x
 │   │   ├─ xet.ts
 │   │   ├─ tet.ts
 │   │   ├─ ess.ts
 │   │   ├─ texture.ts            createImageBitmap 封裝
 │   │   └─ audio.ts
 │   │
 │   ├─ scene/
 │   │   ├─ manager.ts
 │   │   ├─ start-up.ts
 │   │   ├─ login.ts
 │   │   ├─ create-unit.ts
 │   │   ├─ village.ts
 │   │   ├─ dungeon-game.ts
 │   │   ├─ pvp-game.ts
 │   │   └─ result.ts
 │   │
 │   ├─ unit/
 │   │   ├─ game-unit.ts
 │   │   ├─ user.ts
 │   │   ├─ npc.ts
 │   │   ├─ state-machine.ts
 │   │   └─ anim.ts
 │   │
 │   ├─ world/
 │   │   ├─ line-map.ts
 │   │   ├─ camera.ts
 │   │   ├─ collision.ts
 │   │   └─ sector.ts
 │   │
 │   ├─ combat/
 │   │   ├─ damage.ts             DamageData
 │   │   ├─ hit-dodge.ts          CalcHitDodgePercent
 │   │   ├─ extra-damage.ts       EDT_* 的基礎值
 │   │   └─ buff.ts
 │   │
 │   ├─ ui/
 │   │   ├─ overlay.ts            HTML 層管理
 │   │   ├─ dlg-renderer.ts       DLG_*.json → DOM
 │   │   └─ panels/
 │   │
 │   ├─ net/
 │   │   ├─ websocket.ts
 │   │   ├─ serialize.ts          與 03_packets.md 一致
 │   │   └─ dispatch.ts
 │   │
 │   ├─ data/                    預轉的 JSON + 型別
 │   │   ├─ fields.ts
 │   │   ├─ items.ts
 │   │   ├─ skills.ts
 │   │   └─ strings.ts
 │   │
 │   ├─ input.ts
 │   ├─ event-bus.ts
 │   └─ rng.ts                    32,000 表
 │
 ├─ workers/
 │   ├─ asset-worker.ts
 │   └─ decode-worker.ts
 │
 ├─ tools/                       建置期工具
 │   ├─ kom-index.ts
 │   ├─ lua-to-json.ts
 │   ├─ dlg-to-json.ts
 │   └─ gen-string-ids.ts
 │
 └─ public/
     └─ assets/                   .kom 檔（或連到 CDN）
```

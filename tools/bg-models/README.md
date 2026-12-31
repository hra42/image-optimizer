# Background-removal models

Packages and verifies the ONNX models the browser uses for the "Remove
background" feature. Inference runs client-side (onnxruntime-web in a Web
Worker); these files are static assets the operator hosts somewhere with CORS,
e.g. a Cloudflare R2 bucket, and points the app at via `BG_MODEL_BASE_URL`.

| Model | Used when | License | File |
|---|---|---|---|
| BiRefNet-V2_lite (DIS5K), 1024², fp16 | Browser has WebGPU with `shader-f16` and ≥410 MB storage buffer limits | MIT + Meta DINOv3 License | `birefnet-v2-lite-1024/1/model.onnx` (~72 MB) |
| ormbg (IS-Net), 1024², fp16 weights / fp32 compute | Fallback: no compatible WebGPU, or the GPU run fails | Apache-2.0 | `ormbg/1/model.onnx` (~88 MB) |

## Packaging details

`ZhengPeng7/BiRefNet-V2_lite-DIS5K` ships an official fp16 ONNX graph
(`onnx/model_fp16.onnx`, already rescaled for fp16 safety with attention scores
kept in fp32) that uses only standard WebGPU-supported ops (no deformable
convolutions or GridSample). Its output is raw logits, so `export_birefnet.py`
simply appends a single `Sigmoid` node (`mask` in `[0, 1]`), checks the graph,
and copies `LICENSE-DINOv3.md` alongside the artifact.

Because DINOv3's global self-attention and the decoder materialize tensors up to
~385 MiB, `pickModel()` in `frontend/src/lib/bgremove.js` also checks
`adapter.limits.maxStorageBufferBindingSize` and `maxBufferSize` so adapters
with smaller limits skip straight to the CPU fallback.

For ormbg, the published int8 build is ~6× *slower* than fp32 on
onnxruntime-web's WASM backend (~43 s vs ~7 s single-threaded in Chromium, since
`ConvInteger` has no optimized WASM kernel). `export_ormbg.py` therefore stores
fp16 weights behind fp32 casts: half the download, fp32 speed.

`webgpu_check.py` verifies every op has a kernel in the pinned onnxruntime
WebGPU execution provider and that no node exceeds 8 storage-buffer bindings.

## Usage

Requires [uv](https://docs.astral.sh/uv/). CPU-only; no GPU needed.

```sh
cd tools/bg-models
uv run python export_birefnet.py                      # -> dist/birefnet-v2-lite-1024/1/
uv run python webgpu_check.py dist/birefnet-v2-lite-1024/1/model.onnx
uv run python verify.py dist/birefnet-v2-lite-1024/1/model.onnx
uv run python export_ormbg.py                         # -> dist/ormbg/1/ (verifies vs fp32)
```

`verify.py` compares the packaged fp16+sigmoid model with the upstream fp32 ONNX
reference on sample photos (downloaded from a pinned revision, not committed)
plus a synthetic logo, and fails if the mask MAE exceeds 0.01 or IoU drops
below 0.98. Reference results for export version 1:

| Model | Max mask MAE | Min IoU |
|---|---|---|
| birefnet-v2-lite-1024 fp16 | 0.000022 | 0.9999 |
| ormbg fp16-weights vs fp32 | 0.00001 | 1.0000 |

Each output directory gets a `manifest.json` with the file's size and sha256.
**Copy the size and hash into `frontend/src/lib/bgModels.js`**; the browser
refuses any model whose hash doesn't match.

Upstream sources are pinned in `common.py`. Changing the export recipe means
bumping `EXPORT_VERSION` (it's part of the URL path, so caches never serve a
stale model).

## Hosting on Cloudflare R2

Upload the model files with long-lived, immutable caching (and include
`LICENSE-DINOv3.md` alongside the BiRefNet-V2 weights, as required by the DINOv3
License). The paths are versioned, so they never change in place:

```sh
for f in birefnet-v2-lite-1024/1/model.onnx ormbg/1/model.onnx; do
  npx wrangler r2 object put "<bucket>/bg/$f" --remote --file "dist/$f" \
    --content-type application/octet-stream \
    --cache-control "public, max-age=31536000, immutable"
done
npx wrangler r2 object put "<bucket>/bg/birefnet-v2-lite-1024/1/LICENSE-DINOv3.md" \
  --remote --file "dist/birefnet-v2-lite-1024/1/LICENSE-DINOv3.md" \
  --content-type "text/markdown; charset=utf-8" \
  --cache-control "public, max-age=31536000, immutable"
```

Allow the app's origin to read them (bucket → Settings → CORS policy):

```json
[{ "AllowedOrigins": ["https://your-app.example"], "AllowedMethods": ["GET"], "AllowedHeaders": ["*"], "MaxAgeSeconds": 86400 }]
```

Then expose the bucket on a custom domain and run the app with
`BG_MODEL_BASE_URL=https://models.your-domain.example/bg`. Any static host with
CORS works the same way. Leave the variable unset to hide the feature.

## License note

BiRefNet-V2 code and weights are MIT, and because the backbone embeds Meta's
DINOv3-S+ weights, use and redistribution of the model weights must also follow
the **Meta DINOv3 License** (`LICENSE-DINOv3.md`, copied into the output
directory by `export_birefnet.py`). Commercial use is permitted under the DINOv3
License subject to its terms (including providing a copy of the license when
distributing the weights and standard trade-control / acceptable-use
restrictions).

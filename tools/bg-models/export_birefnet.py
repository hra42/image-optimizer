"""Package BiRefNet-V2_lite (MIT + DINOv3 License) for the browser WebGPU EP.

Upstream ships an official fp16 ONNX graph (already rescaled for fp16 safety
with attention scores kept in fp32) that uses only standard WebGPU-supported
ops (no DeformableConv2d or GridSample). Its output is raw float32 logits, so
this script appends a single Sigmoid node (emitting probability mask `mask` in
[0, 1]), checks the resulting graph, copies LICENSE-DINOv3.md alongside the
artifact, and writes manifest.json with size and sha256.

Usage: uv run python export_birefnet.py
"""

import shutil
from pathlib import Path

import onnx
from huggingface_hub import hf_hub_download
from onnx import helper

from common import (
    BIREFNET_REPO,
    BIREFNET_REV,
    DIST,
    EXPORT_VERSION,
    IMAGENET_MEAN,
    IMAGENET_STD,
    write_manifest,
)

SIZE = 1024
VARIANT = f"birefnet-v2-lite-{SIZE}"


def append_sigmoid(model: onnx.ModelProto, output_name: str = "mask") -> onnx.ModelProto:
    """Bake Sigmoid onto the single logit output so the browser gets [0, 1] directly."""
    if len(model.graph.output) != 1:
        raise ValueError(f"expected 1 graph output, got {len(model.graph.output)}")
    orig_out = model.graph.output[0]
    logits_name = orig_out.name

    sig = helper.make_node(
        "Sigmoid",
        inputs=[logits_name],
        outputs=[output_name],
        name="output_sigmoid",
    )
    model.graph.node.append(sig)

    new_out = onnx.ValueInfoProto()
    new_out.CopyFrom(orig_out)
    new_out.name = output_name
    del model.graph.output[:]
    model.graph.output.append(new_out)

    onnx.checker.check_model(model)
    return model


def export() -> Path:
    src = hf_hub_download(BIREFNET_REPO, "onnx/model_fp16.onnx", revision=BIREFNET_REV)
    license_dinov3 = hf_hub_download(BIREFNET_REPO, "LICENSE-DINOv3.md", revision=BIREFNET_REV)

    out_dir = DIST / VARIANT / EXPORT_VERSION
    out_dir.mkdir(parents=True, exist_ok=True)
    final = out_dir / "model.onnx"

    m = append_sigmoid(onnx.load(src))
    onnx.save(m, str(final))
    shutil.copyfile(license_dinov3, out_dir / "LICENSE-DINOv3.md")

    write_manifest(out_dir, {
        "file": final.name,
        "model": VARIANT,
        "upstream": f"{BIREFNET_REPO}@{BIREFNET_REV} (onnx/model_fp16.onnx)",
        "license": "MIT + DINOv3 License",
        "input": {
            "name": m.graph.input[0].name,
            "size": SIZE,
            "mean": IMAGENET_MEAN,
            "std": IMAGENET_STD,
        },
        "output": {"name": "mask", "activation": "sigmoid"},
        "precision": "fp16 (attention scores fp32)",
    })
    return final


if __name__ == "__main__":
    export()

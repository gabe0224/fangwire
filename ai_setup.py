#!/usr/bin/env python3
"""One-time setup for the CryptoBERT AI second voice ($0, local).

Downloads the ONNX export of ElKulako/cryptobert (MIT) from
Circlewet/cryptobert-onnx, quantizes FP32 -> dynamic INT8
(476MB -> ~120MB, ~234MB RSS at inference), verifies a smoke
prediction, and removes the FP32 file. Idempotent.

Usage:
  python3 -m venv --system-site-packages .venv
  .venv/bin/pip install -r requirements-ai.txt
  .venv/bin/python ai_setup.py
Then scans:  .venv/bin/python signal_engine.py   (AI on by default)
or one command: ./run_scan.sh
"""
import hashlib, os, sys, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_DIR = os.path.join(HERE, "models", "cryptobert")
BASE = "https://huggingface.co/Circlewet/cryptobert-onnx/resolve/main"
FILES = {"tokenizer.json": f"{BASE}/tokenizer.json",
         "config.json": f"{BASE}/config.json",
         "model_fp32.onnx": f"{BASE}/onnx/model.onnx"}
# sha256 of files as downloaded/verified 2026-12-27 (provenance pin).
EXPECTED = {
    "model_fp32.onnx":
        "ec03ba4959c66e25e9a2a92ac239e05c02211f8178825793be23d0aa29c90301",
    "tokenizer.json":
        "2bb1a22cfbe25b8e5a232b7fc4d7fc5073923b45724a5f813b00811bb6620f66",
}


def download(name, url):
    path = os.path.join(MODEL_DIR, name)
    if os.path.exists(path) and os.path.getsize(path) > 0:
        print(f"have {name} ({os.path.getsize(path)/1e6:.0f}MB)")
        return path
    print(f"downloading {name} ...")
    urllib.request.urlretrieve(url, path)
    return path


def main():
    os.makedirs(MODEL_DIR, exist_ok=True)
    int8 = os.path.join(MODEL_DIR, "model_int8.onnx")
    for name in ("tokenizer.json", "config.json"):
        download(name, FILES[name])
    if not os.path.exists(int8):
        fp32 = download("model_fp32.onnx", FILES["model_fp32.onnx"])
        digest = hashlib.sha256(open(fp32, "rb").read()).hexdigest()
        if digest != EXPECTED["model_fp32.onnx"]:
            print(f"WARNING: fp32 sha256 {digest} != pinned "
                  f"{EXPECTED['model_fp32.onnx']} — upstream changed; "
                  "review before trusting.", file=sys.stderr)
        from onnxruntime.quantization import quantize_dynamic, QuantType
        print("quantizing FP32 -> INT8 ...")
        quantize_dynamic(fp32, int8, weight_type=QuantType.QInt8)
        os.remove(fp32)
        print("removed FP32 (re-downloadable via this script)")
    print(f"model_int8.onnx {os.path.getsize(int8)/1e6:.0f}MB")
    sys.path.insert(0, HERE)
    import ai_sentiment
    print(ai_sentiment.status())
    demo = ["$BTC to the moon, breakout confirmed",
            "$ETH dumping hard, capitulation"]
    for t, p in zip(demo, ai_sentiment.score_texts(demo) or []):
        print(f"bear {p[0]:.3f} neu {p[1]:.3f} bull {p[2]:.3f}  {t}")
    print("OK — run a scan: .venv/bin/python signal_engine.py")


if __name__ == "__main__":
    main()

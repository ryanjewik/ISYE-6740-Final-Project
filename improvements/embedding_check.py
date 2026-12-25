"""Check the embedding model on a handful of grammar points and words before trusting it.

The plan in TODO.md (step 6) uses intfloat/multilingual-e5-small, run with ONNX Runtime, to find
confusable grammar points and words by meaning. This script runs that model the same way the
`embed` Lambda would (ONNX + tokenizer, mean pooling, unit-length vectors) on a small fixed set of
items, and checks it against pairs whose answer we already know:

- Triplets: the anchor should be closer in meaning to the first item than to the second
  (ために is closer to ように than to ばかり). Any failure is printed and the exit code is 1.
- Sound pairs (ばかり / ばかりに, 病院 / 美容院): printed with both the meaning similarity and a
  kana-bigram similarity, to show why the plan keeps a separate sound check: these pairs sound
  alike but don't mean the same thing.

With --quantize it also builds the int8 model planned for Lambda and reports how far its vectors
drift from the full-precision ones.

Usage:
    pip install onnxruntime "tokenizers<1" huggingface_hub numpy   # plus onnx for --quantize
    # (tokenizers 1.x renamed encode_batch / enable_padding; the Lambda pins the same <1)
    python embedding_check.py                     # downloads the model from Hugging Face
    python embedding_check.py --revision <commit> # pin a commit, as the Lambda will
    python embedding_check.py --model-dir DIR     # use files already on disk (model.onnx, tokenizer.json)
    python embedding_check.py --quantize          # also check an int8 copy
"""
import argparse
import sys
from pathlib import Path

import numpy as np

REPO = "intfloat/multilingual-e5-small"
PREFIX = "query: "  # e5 expects a prefix; item-to-item similarity uses the same one on both sides

# Text that would be embedded for each item: English meaning + formation + one example, the same
# fields the app's grammar details step already stores. `reading` feeds the sound check.
ITEMS = {
    # grammar
    "ために": ("ために", "in order to; for the purpose of (with an action the subject controls)",
             "V-dictionary + ために; N + の + ために", "留学するために、お金を貯めている。"),
    "ように": ("ように", "so that; in order that (with something the subject can't directly control)",
             "V-dictionary / V-potential / V-ない + ように", "日本語が話せるように、毎日練習している。"),
    "ばかり": ("ばかり", "nothing but; only; (after V-た) just did",
             "N + ばかり; V-て + ばかり; V-た + ばかり", "弟はゲームばかりしている。"),
    "ばかりに": ("ばかりに", "simply because (leading to a bad result)",
               "V-た + ばかりに", "一言言ったばかりに、けんかになった。"),
    "てしまう": ("てしまう", "to end up doing; to do completely (often with regret)",
               "V-て + しまう", "財布をなくしてしまった。"),
    "ておく": ("ておく", "to do in advance; to leave something in a state",
             "V-て + おく", "旅行の前にホテルを予約しておいた。"),
    "はず": ("はず", "should be; is expected to (based on reasoning)",
           "plain form + はず; N + の + はず", "彼はもう着いているはずだ。"),
    "べき": ("べき", "should; ought to (obligation)",
           "V-dictionary + べき", "約束は守るべきだ。"),
    # vocab
    "始める": ("はじめる", "to begin; to start", "verb", "授業を始める。"),
    "開始する": ("かいしする", "to start; to commence", "verb", "試合を開始する。"),
    "待つ": ("まつ", "to wait", "verb", "駅で友達を待つ。"),
    "持つ": ("もつ", "to hold; to carry", "verb", "かばんを持つ。"),
    "病院": ("びょういん", "hospital", "noun", "病院に行く。"),
    "美容院": ("びよういん", "beauty salon; hair salon", "noun", "美容院で髪を切る。"),
    "機会": ("きかい", "opportunity; chance", "noun", "いい機会だ。"),
    "機械": ("きかい", "machine", "noun", "機械が壊れた。"),
}

# (anchor, should be closer, than this one)
TRIPLETS = [
    ("ために", "ように", "ばかり"),
    ("はず", "べき", "ておく"),
    ("てしまう", "ておく", "べき"),
    ("始める", "開始する", "待つ"),
]

SOUND_PAIRS = [("ばかり", "ばかりに"), ("病院", "美容院"), ("機会", "機械"), ("待つ", "持つ")]


def item_text(key: str) -> str:
    _, meaning, formation, example = ITEMS[key]
    return f"{PREFIX}{key}: {meaning}. Formation: {formation}. Example: {example}"


def kana_similarity(a: str, b: str) -> float:
    """Jaccard overlap of character bigrams, with the ends padded (like pg_trgm, but bigrams,
    since kana words are short)."""
    def grams(s: str) -> set[str]:
        s = f" {s} "
        return {s[i:i + 2] for i in range(len(s) - 1)}
    ga, gb = grams(a), grams(b)
    return len(ga & gb) / len(ga | gb)


class Embedder:
    """intfloat/multilingual-e5-small via ONNX Runtime: tokenize, run, mean-pool, normalize."""

    def __init__(self, model_path: Path, tokenizer_path: Path):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.session = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.session.get_inputs()}
        self.tokenizer = Tokenizer.from_file(str(tokenizer_path))
        self.tokenizer.enable_truncation(max_length=512)
        pad = self.tokenizer.token_to_id("<pad>")
        self.tokenizer.enable_padding(pad_id=pad if pad is not None else 0, pad_token="<pad>")

    def __call__(self, texts: list[str]) -> np.ndarray:
        enc = self.tokenizer.encode_batch(texts)
        ids = np.array([e.ids for e in enc], dtype=np.int64)
        mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self.inputs:
            feed["token_type_ids"] = np.zeros_like(ids)
        hidden = self.session.run(None, feed)[0]           # (batch, tokens, 384)
        m = mask[..., None].astype(hidden.dtype)
        vec = (hidden * m).sum(axis=1) / m.sum(axis=1)     # mean over real tokens
        return vec / np.linalg.norm(vec, axis=1, keepdims=True)


def fetch(args) -> tuple[Path, Path]:
    if args.model_dir:
        d = Path(args.model_dir)
        return d / "model.onnx", d / "tokenizer.json"
    from huggingface_hub import hf_hub_download
    model = hf_hub_download(REPO, "model.onnx", subfolder="onnx", revision=args.revision)
    tok = hf_hub_download(REPO, "tokenizer.json", revision=args.revision)
    return Path(model), Path(tok)


def quantize(model_path: Path) -> Path:
    from onnxruntime.quantization import QuantType, quantize_dynamic

    out = model_path.with_name("model_int8.onnx")
    if not out.exists():
        quantize_dynamic(str(model_path), str(out), weight_type=QuantType.QInt8)
    mb = lambda p: p.stat().st_size / 1e6  # noqa: E731
    print(f"int8 model: {mb(out):.0f} MB (full precision {mb(model_path):.0f} MB)")
    return out


def report(name: str, vecs: dict[str, np.ndarray]) -> int:
    sim = lambda a, b: float(vecs[a] @ vecs[b])  # noqa: E731  (unit vectors: dot = cosine)
    print(f"\n== {name} ==")

    failures = 0
    print("\nTriplets (anchor closer to the first than the second):")
    for a, near, far in TRIPLETS:
        ok = sim(a, near) > sim(a, far)
        failures += not ok
        print(f"  {'PASS' if ok else 'FAIL'}  {a}: {near} {sim(a, near):.3f}  vs  {far} {sim(a, far):.3f}")

    print("\nSound-alike pairs (meaning vs kana similarity):")
    for a, b in SOUND_PAIRS:
        print(f"  {a} / {b}:  meaning {sim(a, b):.3f}   kana {kana_similarity(ITEMS[a][0], ITEMS[b][0]):.2f}")

    print("\nTop 3 neighbours by meaning:")
    keys = list(vecs)
    for a in keys:
        ranked = sorted((k for k in keys if k != a), key=lambda k: -sim(a, k))[:3]
        print(f"  {a:<6} " + "  ".join(f"{k} {sim(a, k):.3f}" for k in ranked))
    return failures


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--revision", help="Hugging Face commit to pin (default: latest main)")
    ap.add_argument("--model-dir", help="folder with model.onnx and tokenizer.json, instead of downloading")
    ap.add_argument("--quantize", action="store_true", help="also check an int8-quantized copy")
    args = ap.parse_args()

    model_path, tok_path = fetch(args)
    keys = list(ITEMS)
    texts = [item_text(k) for k in keys]

    full = Embedder(model_path, tok_path)(texts)
    failures = report("full precision", dict(zip(keys, full)))

    if args.quantize:
        q = Embedder(quantize(model_path), tok_path)(texts)
        drift = (full * q).sum(axis=1)  # cosine between each item's two vectors
        print(f"int8 vs full precision: cosine min {drift.min():.4f}, mean {drift.mean():.4f}")
        failures += report("int8", dict(zip(keys, q)))

    print(f"\n{failures} triplet failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

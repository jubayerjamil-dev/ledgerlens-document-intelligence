"""Download the optional embedding model once at setup time."""
from argparse import ArgumentParser
from pathlib import Path

from fastembed import TextEmbedding

from app.semantic import MODEL


def main():
    parser = ArgumentParser()
    parser.add_argument("--cache", type=Path, default=Path("workspace/models"))
    args = parser.parse_args()
    model = TextEmbedding(model_name=MODEL, cache_dir=str(args.cache.resolve()), threads=2)
    vector = next(model.embed(["invoice search"]))
    print(f"Prepared {MODEL} ({len(vector)} dimensions) in {args.cache}")


if __name__ == "__main__":
    main()

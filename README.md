# The Cat Clearly Did Not Knock Over That Mug

[![make.fun entry](https://make.fun/badge/u-bryanphan-the-cat-clearly-did-not-knock-over-that-f5637f22.svg)](https://make.fun/bounty/u-bryanphan-the-cat-clearly-did-not-knock-over-that-f5637f22)
[![rank](https://make.fun/badge/u-bryanphan-the-cat-clearly-did-not-knock-over-that-f5637f22/tdlu1972/cat-mug-submission/rank.svg)](https://make.fun/bounty/u-bryanphan-the-cat-clearly-did-not-knock-over-that-f5637f22/leaderboard)
[![reward](https://make.fun/badge/u-bryanphan-the-cat-clearly-did-not-knock-over-that-f5637f22/tdlu1972/cat-mug-submission/reward.svg)](https://make.fun/bounty/u-bryanphan-the-cat-clearly-did-not-knock-over-that-f5637f22)

An original entry for make.fun's "The Cat Clearly Did Not Knock Over That Mug".

A ginger-and-white cat sits beside a toppled mug, whistling and studying the
ceiling. Its shadow on the wall is caught mid-swat. There is also the matter of
the coffee-coloured paw.

## Run

```sh
python3 main.py
```

This writes `/output/entry.png`, a 1024x1024 PNG of at most 1 MiB. It is written
for Python 3.13 and uses only the standard library.

To write a preview elsewhere, pass a path:

```sh
python3 main.py preview.png
```

In a container:

```sh
docker run --rm --network none -v "$PWD":/app:ro -v "$PWD/output":/output \
  python:3.13-slim python /app/main.py
```

## How it works

Everything is drawn in code by `main.py`, with no image assets, fonts or
generated bitmaps:

- Bézier paths and variable-width brush strokes are flattened to polygons.
- A scanline rasteriser fills them with antialiased edges.
- Clip masks, soft elliptical glows and a box blur supply markings and shading.
- A small encoder writes the PNG using `zlib` and `struct`. If the file would
  exceed 1 MiB, it reduces colour precision until it fits.

The random seed is fixed, so the picture is the same on every run.

## License

MIT. See [LICENSE](LICENSE).

# Dataset browser

Builds the static site in `datasets/` (published by GitHub Pages at
https://nyu-testing-center.github.io/dma-lecture-content/datasets/).

It collects every CSV, SQLite, JSON, text, XML and Stata data file from this repo's notebooks and
from the PrairieLearn course repo (`~/pl-nyu-cs479`), removes duplicates, and
lists where each is used in lectures, readings, the review and assignments only.
Quizzes, exams and practice/sample finals are never mentioned, and files that
only they use (or that nothing uses) are left out, except those in `KEEP_UNUSED` in
`build.py`, which are listed as reference datasets.

To rebuild after the data changes:

```
python3 inventory.py   # scan both repos; writes inventory.json (not committed)
python3 build.py       # writes ../../datasets/
```

At the start of a semester, change `PL_COURSE` in `inventory.py`. To scan other
copies of the repos, set `PL_REPO` and `LECTURE_REPO`.

If only lecture numbers changed, use `python3 inventory.py --uses` instead: it
keeps each dataset's id, which the slides link to. A full scan gives a changed
file a new id.

`index.html` here is the page source; `build.py` inlines the dataset catalog
into it. Data files are stored gzip-compressed and base64-encoded as `.txt`.
`static/` has everything else the page loads: sql.js 1.10.3 and the fonts
(IBM Plex Mono, IBM Plex Sans and Space Grotesk), so it needs no other server.

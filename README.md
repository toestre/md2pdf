# md2pdf

Small HTTP service that turns Markdown into PDF using [Pandoc](https://pandoc.org/) with the [Typst](https://typst.app/) PDF engine. Packaged as a Docker image for homelab or CI use.

The image is **self-contained**: it ships **`templates/default.typ`** and **Adobe Source Serif Pro / Source Sans Pro** (OFL) under `/templates` and `/fonts`, so `docker run` with no volumes still produces PDFs with predictable typography.

## What you get

- **POST `/convert`** — returns a PDF (attachment) from Markdown
- **GET `/health`** — JSON health check for orchestration
- **GET `/debug`** — lists templates under `/templates`, Typst/Pandoc versions, and whether `default.typ` exists

The container listens on **port 3000** (Gunicorn, 2 workers, 30s request timeout for conversion).

## Run

Pre-built images are published to GitHub Container Registry on pushes to `main` and on SemVer tags (`v*.*.*`):

`ghcr.io/toestre/md2pdf`

```bash
docker run --rm -p 3000:3000 ghcr.io/toestre/md2pdf:main
```

### Overriding templates and fonts

Requests use **`/templates/default.typ`** when no `template` is specified. Typst loads fonts from **`/fonts`** (`TYPST_FONT_PATHS` in the Dockerfile).

To use your own layouts or typefaces, bind-mount directories **over** `/templates` and/or `/fonts`. A mount **replaces** the in-image directory on that path, so your mount should include every template or font file you need (for example copy `default.typ` onto the host tree if you rely on it).

```bash
docker run --rm -p 3000:3000 \
  -v /path/to/your/templates:/templates:ro \
  -v /path/to/your/fonts:/fonts:ro \
  ghcr.io/toestre/md2pdf:main
```

## API: `POST /convert`

Send Markdown in one of three ways. Optional **`template`** (filename under `/templates`, e.g. `brief.typ`) and **`filename`** (download name for the PDF) can be set in the body or as query parameters for all modes.

| Mode | How |
|------|-----|
| Raw body | `Content-Type: text/plain`, body = Markdown |
| JSON | `Content-Type: application/json`, body `{"markdown": "...", "template": "...", "filename": "..."}` |
| Upload | `multipart/form-data` with field **`file`** (.md); optional form fields `template`, `filename` |

Query override example:

`POST /convert?template=brief.typ&filename=report.pdf`

Success: **`200`** with `Content-Type: application/pdf` and the PDF as an attachment.

| Status | Meaning |
|--------|---------|
| `400` | Empty Markdown or missing `file` in multipart |
| `422` | Pandoc/Typst conversion failed (JSON body may include `detail`) |
| `504` | Conversion timed out (30s) |

Example (plain text):

```bash
curl -sS -X POST http://localhost:3000/convert \
  -H 'Content-Type: text/plain' \
  --data-binary $'# Hello\n\nSome **markdown**.' \
  -o out.pdf
```

Example (JSON):

```bash
curl -sS -X POST http://localhost:3000/convert \
  -H 'Content-Type: application/json' \
  -d '{"markdown":"# Hi","filename":"hi.pdf"}' \
  -o hi.pdf
```

## Build locally

```bash
docker build -t md2pdf:local .
docker run --rm -p 3000:3000 md2pdf:local
```

## Stack

- Base: `python:3.13-alpine`
- Pandoc + Typst (see `Dockerfile` for pinned Typst version)
- Bundled: `default.typ`, Source Serif/Sans Pro in the image (`COPY` in the Dockerfile)
- App: Flask + Gunicorn (`app.py`)

"""
Minimale API zur Markdown-zu-PDF-Konvertierung via Pandoc + Typst.

Endpunkte:
  POST /convert    — Markdown → PDF
  GET  /health     — Healthcheck
  GET  /debug      — Zeigt erkannte Templates und Konfiguration

Drei Eingabemodi für /convert:

  1. Raw-Text:       Body = Markdown-String, Content-Type: text/plain
  2. JSON:           Body = {"markdown": "...", "template": "...", "filename": "..."}
  3. Datei-Upload:   multipart/form-data mit Feld "file" (.md-Datei)
                     Optionale Felder: "template", "filename"

Template und Filename können IMMER auch per Query-Parameter gesetzt werden:
  POST /convert?template=brief.typ&filename=ergebnis.pdf
"""

import logging
import subprocess
import sys
import tempfile
import time
import os
from pathlib import Path
from flask import Flask, request, send_file, jsonify

app = Flask(__name__)

# ── Logging direkt auf stdout, damit docker logs es anzeigt ───────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    stream=sys.stdout,
)
log = logging.getLogger("md2pdf")

TEMPLATE_DIR = Path("/templates")
DEFAULT_TEMPLATE = TEMPLATE_DIR / "default.typ"


def resolve_template(name=None):
    """Template-Pfad auflösen. Gibt (Path, Quelle) oder (None, Grund) zurück."""
    if name:
        candidate = TEMPLATE_DIR / name
        if candidate.is_file():
            return candidate, f"explizit: {name}"
        return None, f"nicht gefunden: {candidate}"

    if DEFAULT_TEMPLATE.is_file():
        return DEFAULT_TEMPLATE, "default.typ (Fallback)"

    return None, f"kein Template vorhanden in {TEMPLATE_DIR}"


# ── Startup-Log ───────────────────────────────────────────────────────────
@app.before_request
def log_request():
    """Jeden eingehenden Request loggen."""
    request._start_time = time.time()

    # Health-Checks nicht loggen (zu viel Noise)
    if request.path == "/health":
        return

    params = dict(request.args)
    log.info(
        ">>> %s %s | Content-Type: %s | Query: %s | Body-Länge: %d Bytes",
        request.method,
        request.path,
        request.content_type or "-",
        params if params else "-",
        request.content_length or 0,
    )


@app.after_request
def log_response(response):
    """Jede Antwort loggen."""
    if request.path == "/health":
        return response

    duration_ms = (time.time() - getattr(request, "_start_time", time.time())) * 1000

    if response.content_type and "application/pdf" in response.content_type:
        size_kb = response.content_length / 1024 if response.content_length else 0
        log.info(
            "<<< %s %s | Status: %d | PDF: %.1f KB | Dauer: %.0f ms",
            request.method,
            request.path,
            response.status_code,
            size_kb,
            duration_ms,
        )
    else:
        # JSON-Antworten (Fehler, Debug, Health)
        log.info(
            "<<< %s %s | Status: %d | Dauer: %.0f ms",
            request.method,
            request.path,
            response.status_code,
            duration_ms,
        )

    return response


# ── Endpunkte ─────────────────────────────────────────────────────────────

@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})


@app.route("/debug", methods=["GET"])
def debug():
    """Zeigt Templates, Pfade und Pandoc/Typst-Versionen."""
    templates = []
    if TEMPLATE_DIR.is_dir():
        templates = [f.name for f in TEMPLATE_DIR.iterdir() if f.is_file()]

    pandoc_ver = subprocess.run(
        ["pandoc", "--version"], capture_output=True, text=True
    ).stdout.split("\n")[0]

    typst_ver = subprocess.run(
        ["typst", "--version"], capture_output=True, text=True
    ).stdout.strip()

    default_ok = DEFAULT_TEMPLATE.is_file()

    return jsonify({
        "template_dir": str(TEMPLATE_DIR),
        "default_template_exists": default_ok,
        "available_templates": templates,
        "pandoc": pandoc_ver,
        "typst": typst_ver,
    })


@app.route("/convert", methods=["POST"])
def convert():
    content_type = request.content_type or ""

    # -- Markdown und Parameter aus dem Request lesen -----------------------
    template = None
    filename = None
    input_mode = "raw-text"

    if "multipart/form-data" in content_type:
        input_mode = "multipart"
        file = request.files.get("file")
        if file is None:
            log.warning("Multipart-Request ohne 'file'-Feld")
            return jsonify({"error": "Kein 'file'-Feld im Upload"}), 400
        markdown = file.read().decode("utf-8", errors="replace")
        template = request.form.get("template")
        filename = request.form.get("filename")
        log.info("    Eingabe: Datei-Upload (%s, %d Zeichen)", file.filename, len(markdown))
    elif "application/json" in content_type:
        input_mode = "json"
        data = request.get_json(silent=True) or {}
        markdown = data.get("markdown", "")
        template = data.get("template")
        filename = data.get("filename")
        log.info("    Eingabe: JSON (%d Zeichen Markdown)", len(markdown))
    else:
        markdown = request.get_data(as_text=True)
        log.info("    Eingabe: Raw-Text (%d Zeichen)", len(markdown))

    # Query-Parameter als Fallback für ALLE Modi
    template = template or request.args.get("template")
    filename = filename or request.args.get("filename", "output.pdf")

    if not markdown or not markdown.strip():
        log.warning("    Abbruch: Leerer Markdown-Body (Modus: %s)", input_mode)
        return jsonify({"error": "Leerer Markdown-Body"}), 400

    # -- Template auflösen -------------------------------------------------
    template_path, template_info = resolve_template(template)
    log.info("    Template: %s", template_info)
    log.info("    Dateiname: %s", filename)

    # -- Konvertierung -----------------------------------------------------
    with tempfile.TemporaryDirectory() as tmpdir:
        md_file = os.path.join(tmpdir, "input.md")
        pdf_file = os.path.join(tmpdir, "output.pdf")

        with open(md_file, "w", encoding="utf-8") as f:
            f.write(markdown)

        cmd = [
            "pandoc", md_file,
            "--standalone",
            "--pdf-engine=typst",
            "-o", pdf_file,
        ]

        if template_path:
            cmd.append(f"--template={template_path}")

        log.info("    Pandoc: %s", " ".join(cmd))

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=30,
            )
        except subprocess.TimeoutExpired:
            log.error("    Timeout nach 30s")
            return jsonify({"error": "Konvertierung hat zu lange gedauert"}), 504

        if result.returncode != 0:
            log.error("    Pandoc fehlgeschlagen (Exit %d)", result.returncode)
            log.error("    stderr: %s", result.stderr.strip())
            return jsonify({
                "error": "Konvertierung fehlgeschlagen",
                "detail": result.stderr,
                "template_used": template_info,
            }), 422

        pdf_size = os.path.getsize(pdf_file)
        log.info("    Erfolg: %s (%.1f KB)", filename, pdf_size / 1024)

        return send_file(
            pdf_file,
            mimetype="application/pdf",
            as_attachment=True,
            download_name=filename,
        )

# OCR-EMS — Packaging Code Inspection

[Português (Brasil)](README.pt-BR.md) · [Automated tests](https://github.com/melokn/ocr-ems/actions/workflows/tests.yml)

A computer vision prototype for inspecting batch numbers, manufacturing dates and expiration dates printed on pharmaceutical secondary packaging (cartons). It combines OpenCV, character template matching, asynchronous Tesseract-assisted learning, and a local touchscreen-oriented human–machine interface (HMI).

**Status:** functional software prototype with a simulation mode. Intended for a Raspberry Pi 4; not deployed or validated on an industrial packaging line.

## Motivation

This project was inspired by two incidents observed in a pharmaceutical manufacturing environment, described here from firsthand workplace experience without identifying the people or equipment involved.

- **Incorrect secondary packaging code:** a batch started with a printed code that differed from its manufacturing order. The discrepancy went unnoticed during line release and subsequent operation and was identified only during the final verification stage. Approximately four hours of production and 8,000 units required secondary packaging rework. The incident also had serious professional consequences for the team involved.
- **Incorrect primary packaging code after maintenance:** in a separate incident, an inkjet printer was inadvertently restarted during maintenance. An incorrect code was entered when the equipment was reconfigured, and the discrepancy was not caught when production resumed. It was detected in less than an hour, limiting the amount of rework.

The two incidents illustrate why checking a code at startup alone is insufficient: coding errors can also be introduced during an ongoing process. The goal is to explore continuous, unit-by-unit inspection as an additional layer of verification, rather than replace existing quality procedures.

The original idea came from a maintenance mechanic who approached Gabriel Melo, then a Software Engineering student and production operator, to discuss a computer vision solution. Gabriel took on the software development. Although the second incident involved blisters, this prototype focuses on cartons, whose printed codes follow a predictable three-line layout.

## Features

- Local Flask HMI for operation, recipe configuration, inspection history, diagnostics and training.
- Optical character segmentation using the expected three-line layout.
- Template matching restricted to the expected character class (letter or digit).
- Asynchronous Tesseract suggestions for uncertain glyphs, reviewed manually before joining the active library.
- Template deduplication, bounded examples per character and archival on manual replacement.
- Validation against the expected batch, manufacturing date and expiration date.
- SQLite persistence for inspection records and available processed images.
- Server-Sent Events (SSE) for live HMI status updates.
- Simulated approvals, rejections and configurable rejection timing, without hardware.

## Architecture

```mermaid
flowchart LR
    S["Sensor trigger / camera"] --> O["OCR pipeline"]
    F["Training image upload"] --> O
    O --> V["Recipe validation"]
    V -->|"Training mode"| U
    V -->|"Operation mode"| I["Inspection result"]
    O -. "Uncertain glyphs" .-> Q["Bounded learning queue"]
    Q --> T["Tesseract worker"]
    T --> C["Pending candidates"]
    C --> H["Manual review"]
    H --> L["Active template library"]
    L --> O
    I --> D[("SQLite history")]
    I --> R["Simulated rejection timer"]
    D --> A["Flask REST + SSE"]
    R --> A
    A --> U["Chromium kiosk / touchscreen"]
    U --> A
    U --> H
```

The sensor and camera path exists as a prototype; its industrial integration and physical rejection output have not been implemented. Training uploads run the OCR pipeline while operation is paused, without creating production inspection records.

| Component | Responsibility |
| --- | --- |
| [`kiosk.py`](kiosk.py) | Flask routes, recipe, sensor loop, simulated timing and persistence |
| [`web/index.html`](web/index.html) | Touch-oriented HMI, JavaScript, REST and EventSource |
| [`ocr.py`](ocr.py) | OCR pipeline orchestration |
| [`nucleo/captura.py`](nucleo/captura.py) | Webcam frame acquisition |
| [`nucleo/processamento.py`](nucleo/processamento.py) | Region of interest (ROI) and image preprocessing |
| [`nucleo/segmentacao.py`](nucleo/segmentacao.py) | Line and character segmentation |
| [`nucleo/reconhecimento.py`](nucleo/reconhecimento.py) | Character recognition and fallback selection |
| [`nucleo/biblioteca.py`](nucleo/biblioteca.py) | Template storage, caching and deduplication |
| [`nucleo/aprendizado.py`](nucleo/aprendizado.py) | Background learning queue and candidate review |
| [`nucleo/tesseract.py`](nucleo/tesseract.py) | Single-character Tesseract recognition |
| [`nucleo/validacao.py`](nucleo/validacao.py) | Batch and date validation |

The supported kiosk entry point is `kiosk.py`.

## OCR and incremental learning

The carton format is constrained to a batch line and two date lines. For example, using fictional data:

```text
L5A1234
F 0127
V 0129
```

The HMI accepts the values without the leading letters (L/F/V by default) and inserts the configured prefixes. The current implementation supports alternative **single-letter** prefixes, not arbitrary international phrases.

The matching pipeline uses normalized glyphs and OpenCV similarity scores:

| Score | Behavior |
| --- | --- |
| ≥ 0.80 | Accept the recognized character for subsequent recipe validation |
| ≥ 0.40 and < 0.80 | Reject that recognition and attempt to queue the glyph for background Tesseract review |
| < 0.40 | Reject the recognition without fallback |

These scores are similarity thresholds, not calibrated probabilities. An accepted character does not automatically approve a package: the complete recognized data must still match the recipe. An uncertain character is never approved retroactively by Tesseract. In training mode, glyphs may also be queued when the relevant character-category library is empty.

A bounded in-memory queue (32 items, with up to 500 stored pending candidates) and a background worker separate Tesseract from the inspection decision. The template library stores up to five active examples per character; candidates with similarity ≥ 0.95 to an existing example are treated as duplicates. If a character's library is full, manual review can select an existing example for replacement, and the old example is archived. No candidate is promoted automatically.

A library that is incomplete can confuse visually similar glyphs or fail to propose new ones. Thresholds, segmentation quality and recognition accuracy still require a representative validation dataset.

## Running locally

### Prerequisites

- Python 3.11 or newer.
- Tesseract OCR executable installed separately for the learning workflow (and available on PATH, or configured via `TESSERACT_CMD`).
- No Raspberry Pi, sensor or camera is required for the software simulation.

Clone the development branch while it contains the current kiosk implementation:

```bash
git clone https://github.com/melokn/ocr-ems.git
cd ocr-ems
git switch feature/raspberry-kiosk
python -m venv .venv
```

**Linux / macOS**

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
OCR_SIMULATION=1 python kiosk.py
```

**Windows (PowerShell)**

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:OCR_SIMULATION = "1"
python kiosk.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000).

### Demonstration

1. In **Receita**, choose Cartucho and enter a fictional batch `5A1234`, manufacturing date `0127` and expiration date `0129`. Save the recipe.
2. In **Operação**, start the operation and simulate an approved and rejected package. Observe the counters, history and simulated rejection diagnostics.
3. Pause operation before changing the recipe or uploading a training image.
4. In **Treinamento**, submit an authorized, properly oriented JPEG or PNG image (up to 8 MB). Review candidate glyphs, correct their labels if needed, and approve or discard them.

The approval/rejection simulation bypasses OCR; the training upload exercises the actual image recognition pipeline. An active, representative template library is required for meaningful recognition results. Start with a tightly cropped, oriented code region for initial experimentation. Training data and real manufacturing images should remain local and must not be published without authorization.

### Raspberry Pi kiosk (planned target)

Install the Python dependencies, Tesseract and Chromium on Raspberry Pi OS. With the Flask service running locally, launch the browser in kiosk mode:

```bash
chromium --kiosk http://127.0.0.1:5000
```

The executable name can vary by system. Automatic startup can be configured after manual validation. See [KIOSK.md](KIOSK.md) for prototype details. Do not connect industrial sensors directly to Raspberry Pi GPIO or use this software to control machinery.

## Communication and timing

The frontend sends commands using REST (recipe, start/pause and simulation). It subscribes to `GET /api/events` using EventSource. Flask compares state snapshots approximately every 150 ms and sends an SSE event when the snapshot changes; SQLite retains inspection history. This is not a durable per-package event stream.

The rejection timer is based on elapsed monotonic time from the inspection trigger, with an adjustable delay and pulse duration. The defaults (1,100 ms and 100 ms) are illustrative. A late or overlapping simulated pulse can raise a fault and pause the software. There is **no physical pneumatic rejection output**.

The intended operating scenario is around 2,000–2,500 packages/hour, a conveyor speed of 25–30 m/min and a 50–60 cm camera-to-rejection distance. These are design inputs, not measured prototype performance.

## Tests and continuous integration

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
```

Optional coverage:

```bash
python -m pytest --cov=nucleo --cov-report=term-missing
```

The [existing unit tests](tests/unitarios/test_validacao.py) cover validation scenarios, and [GitHub Actions](.github/workflows/tests.yml) runs pytest with Python 3.11 on pushes and pull requests. The current suite is intentionally limited; it is not evidence of end-to-end industrial reliability.

## Limitations and roadmap

- [x] Refactored OCR pipeline and fixed-layout segmentation.
- [x] Local HMI, recipe, persistence, simulation and SSE.
- [x] Asynchronous learning with manual candidate review.
- [x] Initial unit tests and continuous integration.
- [ ] Expand the template library and evaluate against a separate labeled image dataset.
- [ ] Measure recognition accuracy, false acceptance/rejection and end-to-end latency on the target device.
- [ ] Validate imaging under motion and variable lighting with a suitable camera (global shutter is a candidate).
- [ ] Validate sensor integration, package tracking and rejection timing with authorized hardware.
- [ ] Expand automated tests, fault handling, access control, audit trail and data retention.
- [ ] Obtain all applicable industrial and pharmaceutical quality approvals before any deployment.

This is a personal portfolio project, not an approved production system. It is not a substitute for authorized quality inspections, machine safety controls or regulated validation.

# AI3 demo files

Purpose: local upload and UI demo only. These files are excluded from the final acceptance/evaluation split and are not training data.

Source owner: Neural Research Lab (nrl-ai), dataset `vn_documents_ocr_v2`.
Source repository: https://github.com/nrl-ai/nom-vn/tree/2c99458ff55d7aa6b8c97398e2f0b1282efbcb73/benchmarks/data/vn_documents_ocr_v2
Pinned commit: `2c99458ff55d7aa6b8c97398e2f0b1282efbcb73`
Purpose from source: Vietnamese scanned-document OCR examples.
License: each selected record is marked `CC0 1.0 (rendered)` in the source `metadata.jsonl`; source license copy is in `SOURCE_LICENSE.txt`.
Data: three synthetic VAT invoice variants (`synth_receipt_00_00` to `synth_receipt_00_02`), each with an image-only PDF and a page PNG.
Privacy: source describes these as synthetic records with fictional values, not real customer files. Keep any Gemini transfer subject to the user's explicit consent in the demo UI.

These three variants are for demonstrating file upload, preview, and OCR flow only. They do not meet the 30-document-per-selected-type acceptance requirement and are not an accuracy claim.

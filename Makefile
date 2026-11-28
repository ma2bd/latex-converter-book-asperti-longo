PYTHON := .venv/bin/python
PDF := inputs/book.pdf
PDF_URL := https://www.di.ens.fr/users/longo/files/CategTypesStructures/book.pdf
OUT := build/latex
IR := build/ir
REPORT := build/reports
ERRATA_FLAG ?= --apply-errata

.PHONY: fetch inspect extract latex pdf validate benchmark test determinism clean

fetch:
	mkdir -p inputs
	curl -fsSL -o $(PDF) $(PDF_URL)
	shasum -a 256 $(PDF)

inspect:
	$(PYTHON) tools/inspect_pdf.py $(PDF) --json-out build/inspect/report.json

extract:
	$(PYTHON) -m pdf2latex extract $(PDF) --out $(IR)

latex:
	$(PYTHON) -m pdf2latex build $(PDF) --out $(OUT) --report-dir $(REPORT) $(ERRATA_FLAG)

pdf: latex
	$(PYTHON) -m pdf2latex compile $(OUT)/main.tex

validate:
	$(PYTHON) -m pdf2latex validate $(PDF) --out $(OUT) --report-dir $(REPORT) $(ERRATA_FLAG)

benchmark:
	$(PYTHON) -m pdf2latex benchmark $(PDF) --profile profiles/categories-types-structures/benchmark.yaml --out build/benchmark $(ERRATA_FLAG)

determinism:
	$(PYTHON) -m pdf2latex check-determinism $(PDF) --out-a build/det_a --out-b build/det_b $(ERRATA_FLAG)

test:
	$(PYTHON) -m pytest -q

clean:
	rm -rf build/

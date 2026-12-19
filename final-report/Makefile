# Build the report: make (needs pandoc and xelatex). Figures: python analysis/analyze.py && python analysis/figures.py
report.pdf: report.md figures/*.pdf
	pandoc report.md -o report.pdf --pdf-engine=xelatex --number-sections --resource-path=. 2> build.log || (cat build.log; false)
	@grep -i "missing character" build.log || true

clean:
	rm -f report.pdf build.log

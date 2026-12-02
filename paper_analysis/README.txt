Py2Lean paper analysis (offline)
Requires Python 3.9+, numpy, matplotlib.
From project root: python paper_analysis.py --input results/final-comparative/final-paid-r123-complete --out results/paper-analysis
Alternatively pass the original final results ZIP as --input.
Outputs seven figures (PNG 600 DPI, PDF, SVG), eight CSV/LaTeX table pairs and NOTES.txt.
LaTeX: add \\usepackage{booktabs}; use selected columns for narrow paper layouts.
No API calls, no changes to experiment inputs. Existing output files with identical names are overwritten.

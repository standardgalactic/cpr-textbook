# Makefile  —  CPR Textbook build targets
# Requires: latexmk, LuaLaTeX, biber, makeindex

MAIN    := main
BUILDDIR:= build
OUTPDF  := $(BUILDDIR)/$(MAIN).pdf

.PHONY: all pdf fast draft stubs clean distclean count watch

# ── Default ──────────────────────────────────────────────────
all: pdf

# ── Full build (bib + index) ─────────────────────────────────
pdf:
	latexmk $(MAIN).tex

# ── Fast single-pass (no bib) ────────────────────────────────
fast:
	lualatex -synctex=1 -interaction=nonstopmode \
	         -output-directory=$(BUILDDIR) $(MAIN).tex

# ── Draft mode (faster rendering, no microtype) ──────────────
draft:
	lualatex -synctex=1 -interaction=nonstopmode \
	         -output-directory=$(BUILDDIR) \
	         "\PassOptionsToClass{draft}{book}\input{$(MAIN)}"

# ── Generate stub chapters ───────────────────────────────────
stubs:
	python3 scripts/generate_stubs.py

# ── Word / character count ───────────────────────────────────
count:
	@echo "=== Word count (approximate) ==="
	@find parts front back -name "*.tex" | \
	  xargs cat | \
	  sed '/^%/d; s/\\[a-zA-Z]*{[^}]*}//g; s/\\[a-zA-Z]*//g; s/[{}]//g' | \
	  wc -w

# ── Chapter-by-chapter count ─────────────────────────────────
countbypart:
	@for d in parts/*/; do \
	  count=$$(find $$d -name "ch*.tex" | xargs cat 2>/dev/null | \
	           sed '/^%/d' | wc -w); \
	  echo "$$count  $$d"; \
	done | sort -n

# ── Watch mode ───────────────────────────────────────────────
watch:
	latexmk -pvc $(MAIN).tex

# ── Clean auxiliary files ────────────────────────────────────
clean:
	latexmk -c $(MAIN).tex
	rm -f $(BUILDDIR)/*.aux $(BUILDDIR)/*.log

# ── Full clean (removes PDF too) ────────────────────────────
distclean:
	latexmk -C $(MAIN).tex
	rm -rf $(BUILDDIR)

# ── Ensure build dir exists ──────────────────────────────────
$(BUILDDIR):
	mkdir -p $(BUILDDIR)

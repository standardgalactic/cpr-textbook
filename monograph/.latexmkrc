# .latexmkrc  —  latexmk config for CPR textbook
# Place this in the cpr-textbook/ root.

$pdf_mode          = 4;      # 4 = LuaLaTeX
$lualatex          = 'lualatex -synctex=1 -interaction=nonstopmode -shell-escape %O %S';
$bibtex_use        = 2;      # run biber
$biber             = 'biber %O %S';
$makeindex         = 'makeindex -s assets/tikz/indexstyle.ist %O -o %D %S';
$clean_ext         = 'synctex.gz run.xml bcf bbl blg idx ilg ind lof lot toc aux log out';
$out_dir           = 'build';
$pdf_previewer     = 'start evince';

# Extra dependency: rebuild if any included file changes
add_cus_dep('glo', 'gls', 0, 'makeglossaries');
sub makeglossaries {
    system("makeglossaries '$_[0]'");
}

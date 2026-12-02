NAME := main

.PHONY: pdf clean

pdf:
	latexmk -xelatex -interaction=nonstopmode -halt-on-error $(NAME).tex

clean:
	latexmk -C $(NAME).tex

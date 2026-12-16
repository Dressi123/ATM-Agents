---
title: "TITLE"
author: "Andreas Jack Christiansen, Thomas Yeung, Mowei Zhang"
mainfont: "Liberation Serif"
geometry: "margin=1in"
colorlinks: true
linkcolor: "blue!60!black"
citecolor: "blue!60!black"
urlcolor: "blue!60!black"
header-includes:
    - \usepackage{caption}
    - \captionsetup{font=small,labelfont=bf}
    - \usepackage{float}
    - \floatplacement{figure}{!htb}
    - \usepackage{titlesec}
    - \titlespacing*{\section}{0pt}{1.5ex}{0.8ex}
    - \usepackage{booktabs}
    - \AtBeginDocument{\renewcommand{\sectionautorefname}{Section}\renewcommand{\subsectionautorefname}{Section}}
---

<!--
Syntax reminders (comments are not rendered):
  Figure:        ![Caption.](figures/fig4_live.pdf){#fig:live width=100%}
  Refer to it:   \autoref{fig:live}            -> clickable "Figure N"
  Section label: ## Some heading {#sec:name}   -> \autoref{sec:name}
  Table label:   end the caption line ": Caption. \label{tbl:name}" -> \autoref{tbl:name}
  Citation:      \[[1](#ref-1)\]   with   [\[1\]]{#ref-1} Author. Title. <https://...>   in References
  Build:         make -C final-report
-->

# Introduction

# Background and related work

# Method

# Evaluation

# Discussion

# References {.unnumbered}

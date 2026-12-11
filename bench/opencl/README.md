# OpenCL ceiling (Dan 12/11): the kit's matmul is a kernel number, not a chip number
`cl_layers.py`: raw FMA peak, naive, 16x16 tiled (the kit's mu_cl_probe.py kernel) and register-blocked (reg4: 64x64
tile, 4x4 outputs per work-item) matmul, each checked against numpy. Results: `cl_layers_results.txt`.
NUC UHD 620: theory 384, FMA 352.6 (rusticl), kit 26.2, reg4 59.7 (NEO 72.7). Asus GT 745M (nouveau 0f, 836 MHz):
theory 642, FMA 394, kit 28.7, reg4 30.6. Proposed: mu_cl_probe.py uses reg4 (not yet changed).

# µ nodes (capabilities, December 2026)

Measured numbers come from `docs/bench/` and grokcode `docs/bench/FLEET_HW_INVENTORY_2026-12-02.md`. "Spec" means the published spec, not measured.

## Acer C740 Chromebook: the Molden Ticket node
| | |
|---|---|
| CPU | Intel Celeron 3205U, 2 cores / 2 threads, 1.5 GHz (Broadwell) |
| GPU | Intel HD Graphics (Broadwell GT1), about 0.1 TFLOPS FP32 (spec) |
| RAM / disk | 4 GB / 16 GB SSD; game images over SMB3 or a USB3 drive |
| Upscaling | FSR 1 (default), FSR 3 |
| Measured | Crysis 640×480 Low → FSR 1: 34–46 fps most of the time. DOOM 320×200 → 960×720: 150 fps raw, 87 with FSR 1. NES / Genesis / Master System → 720p: locked 60 |
| Who | Molden Ticket winners |

## Asus Q550LF laptop: the bigger µ node
| | |
|---|---|
| CPU | Core i7-4500U, 2 cores / 4 threads, up to 3.0 GHz (Haswell) |
| GPU | GeForce GT 745M (Kepler, 384 cores, about 0.7 TFLOPS FP32 spec) with nouveau + NVK, no NVIDIA driver; Intel HD 4400 drives the panel |
| RAM / disk | 8 GB; SATA SSD (per Dan 12/05, to confirm: the 12/02 read showed USB boot only); 128 GB USB3 drive for scratch and ISO loading |
| Upscaling | FSR 1, FSR 3.1 including frame generation |
| Measured | Crysis 800×600 → 1440×1080 FSR 1: 52 fps (1% low 45). Crysis 43–48 / GTA III 59 in the game matrix. NES 1440×1080 FSR 1: 75–89 fps. SNES → 960×720 FSR 3.1: 48 fps. Matmul: CPU 107 GFLOPS, GT 745M 28.7 GFLOPS (v0.1.0) |
| Who | more games and bigger images (next round) |

## MRGPU: Dan's jobs only
RTX 4060 Ti 16 GB. On mu-tiny: tinygrad matmul 2,094–2,293 GFLOPS and YOLO26l at 39–40 ms per frame, with no NVIDIA driver stack. Not for rent.

## HPE ML350 Gen10: scaled compute tests
Booted 12/05 with one CPU, 16 GB ECC and P106-100 6 GB Pascal cards (testing two, six on hand). Boots M.U.T.I.N.Y. from its internal USB port. *The µ is coming from inside the server.* Not benchmarked yet.

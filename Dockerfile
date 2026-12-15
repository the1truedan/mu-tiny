FROM python:3.12-alpine AS shim
RUN apk add --no-cache gcc make musl-dev
COPY glibcshim.c /
RUN gcc -O2 -shared -fPIC -o /libglibcshim.so /glibcshim.c
# libtcc.so (musl, ~0.4 MB) replaces llvm-libs (183 MB) for tinygrad's CPU side (HCQ_RUNTIME_DEV, CPU device). NAK itself
# does not link LLVM (libtinymesa NEEDED = libz, libzstd, libc). Tested 12/12 on the 4060 Ti with LLVM deleted: NAK 2,243 /
# 2,528 GFLOPS (2048/4096), BEAM=2 4096 4,364, CPU:TCC matmul matches numpy. tinycc pinned to the commit tinygrad pins.
ARG TCC=aade7bafb59641660bc9a0e21ad0a9a4a1ed346e
# 0.2.2: VSTACK_SIZE 512 -> 65536. Stock tinycc overflowed ("memory full (vstack)") on tinygrad's CUDA kernargs code (12/13).
RUN wget -q -O /t.tgz https://github.com/TinyCC/tinycc/archive/$TCC.tar.gz && tar xzf /t.tgz -C / && cd /tinycc-$TCC \
 && f=$(grep -rl '#define VSTACK_SIZE' *.c *.h | head -1) && sed -i 's/#define VSTACK_SIZE .*/#define VSTACK_SIZE 65536/' $f \
 && grep -q '#define VSTACK_SIZE 65536' $f \
 && ./configure --config-musl --disable-static --prefix=/usr >/dev/null && make -j"$(nproc)" >/dev/null && cp libtcc.so /libtcc.so \
 && gcc -O2 -shared -fPIC -o /libtcc1.so lib/libtcc1.c
# 0.3.0: libtcc1.so = TCC's runtime helpers (__floatundisf ...), which libgcc_s does not export on x86-64; patch_tcc.sh loads it.

FROM python:3.12-alpine
RUN apk upgrade --no-cache && apk add --no-cache gcompat libstdc++ zstd-libs
COPY --from=shim /libglibcshim.so /libtcc.so /libtcc1.so /usr/lib/
ARG TG=git+https://github.com/tinygrad/tinygrad.git@c7e030726128997280bef5e7c5a25ffec5cd6616
RUN apk add --no-cache --virtual .b git && pip install --no-cache-dir "$TG" numpy tiktoken && apk del .b \
 && pip install --no-cache-dir --no-deps --target /usr/local/lib/python3.12/site-packages --platform manylinux_2_32_x86_64 --only-binary=:all: tinymesa==25.2.7.2 \
 && rm -f /usr/local/lib/python3.12/site-packages/tinymesa/libtinymesa_cpu.so \
 && pip uninstall -y -q pip
COPY patch_nak.sh tests/tg_test.py tests/y26_tg.py /opt/tg/
RUN sh /opt/tg/patch_nak.sh
# 0.3.0: TCC gaps (builtins prelude + libtcc1), found by test_custom_kernel test_gemm_multi on CPU:TCC (12/14)
COPY patch_tcc.sh /opt/tg/
RUN sh /opt/tg/patch_tcc.sh
# 0.2.2: SUNBEAM v5 (spiral kernel search) with its launch guard (drops kernels over 1,024 threads/block that never launch
# yet time "fast"; caught 13 on the P2000 gpt2 run, 12/13). Any BEAM=N run uses it via sitecustomize; SUNBEAM=0 = tinygrad BEAM.
# Plus the gpt2-medium tok/s check (tinygrad's own example, pinned commit): T=/opt/tg/tok_gpt2.py python -P /opt/tg/sb_run.py
COPY tg/sunbeam.py tg/sitecustomize.py /usr/local/lib/python3.12/site-packages/
COPY tg/sb_run.py tg/tok_gpt2.py /opt/tg/
COPY tg/gpt2/ /opt/tg/gpt2/
ENV TCC_PATH=/usr/lib/libtcc.so HCQ_RUNTIME_DEV=CPU:TCC LD_PRELOAD="/lib/libgcompat.so.0 /usr/lib/libglibcshim.so" DEV="NV:NAK;CPU:TCC" \
    SUNBEAM_V=5 TOK_GPT2=/opt/tg/gpt2/gpt2.py PYTHONPATH=/opt/tg/gpt2 \
    CUDA_PATH=/usr/lib/x86_64-linux-gnu/libcuda.so.1
# DEV=CUDA works too when the host's NVIDIA container runtime injects libcuda (it lands at CUDA_PATH; 4060 Ti 12/13: matches numpy).
# DEV=NV:PTX needs nvJitLink (92 MB, NVIDIA): pulled, not bundled, mounted with NVJITLINK_PATH=<dir>/libnvJitLink.so.12.
# models are mounted or pulled at runtime into /models (not baked)
LABEL org.opencontainers.image.title="M.U.T.I.N.Y." org.opencontainers.image.source="https://github.com/the1truedan/mu-tiny" org.opencontainers.image.description="GPU compute on Alpine, no libcuda (µ's ¬ Q'B'N'R; GPU compute via tinygrad, MIT)" org.opencontainers.image.licenses="MIT"

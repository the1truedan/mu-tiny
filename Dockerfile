FROM python:3.12-alpine AS shim
RUN apk add --no-cache gcc make musl-dev
COPY glibcshim.c /
RUN gcc -O2 -shared -fPIC -o /libglibcshim.so /glibcshim.c
# libtcc.so (musl, ~0.4 MB) replaces llvm-libs (183 MB) for tinygrad's CPU side (HCQ_RUNTIME_DEV, CPU device). NAK itself
# does not link LLVM (libtinymesa NEEDED = libz, libzstd, libc). Tested 12/12 on the 4060 Ti with LLVM deleted: NAK 2,243 /
# 2,528 GFLOPS (2048/4096), BEAM=2 4096 4,364, CPU:TCC matmul matches numpy. tinycc pinned to the commit tinygrad pins.
ARG TCC=aade7bafb59641660bc9a0e21ad0a9a4a1ed346e
RUN wget -q -O /t.tgz https://github.com/TinyCC/tinycc/archive/$TCC.tar.gz && tar xzf /t.tgz -C / && cd /tinycc-$TCC \
 && ./configure --config-musl --disable-static --prefix=/usr >/dev/null && make -j"$(nproc)" >/dev/null && cp libtcc.so /libtcc.so

FROM python:3.12-alpine
RUN apk upgrade --no-cache && apk add --no-cache gcompat libstdc++ zstd-libs
COPY --from=shim /libglibcshim.so /libtcc.so /usr/lib/
ARG TG=git+https://github.com/tinygrad/tinygrad.git@c7e030726128997280bef5e7c5a25ffec5cd6616
RUN apk add --no-cache --virtual .b git && pip install --no-cache-dir "$TG" numpy && apk del .b \
 && pip install --no-cache-dir --no-deps --target /usr/local/lib/python3.12/site-packages --platform manylinux_2_32_x86_64 --only-binary=:all: tinymesa==25.2.7.2 \
 && rm -f /usr/local/lib/python3.12/site-packages/tinymesa/libtinymesa_cpu.so \
 && pip uninstall -y -q pip
COPY patch_nak.sh tests/tg_test.py tests/y26_tg.py /opt/tg/
RUN sh /opt/tg/patch_nak.sh
ENV TCC_PATH=/usr/lib/libtcc.so HCQ_RUNTIME_DEV=CPU:TCC LD_PRELOAD="/lib/libgcompat.so.0 /usr/lib/libglibcshim.so" DEV="NV:NAK;CPU:TCC"
# models are mounted or pulled at runtime into /models (not baked)
LABEL org.opencontainers.image.title="M.U.T.I.N.Y." org.opencontainers.image.source="https://github.com/the1truedan/mu-tiny" org.opencontainers.image.description="GPU compute on Alpine, no libcuda (µ's ¬ Q'B'N'R; GPU compute via tinygrad, MIT)" org.opencontainers.image.licenses="MIT"

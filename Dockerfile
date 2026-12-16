FROM python:3.12-alpine AS shim
RUN apk add --no-cache gcc make musl-dev
COPY glibcshim.c /
RUN gcc -O2 -shared -fPIC -o /libglibcshim.so /glibcshim.c

# Use a stable TinyCC release that builds cleanly with musl
RUN wget -q -O /t.tgz https://download.savannah.gnu.org/releases/tinycc/tinycc-0.9.27.tar.gz && \
    tar xzf /t.tgz -C / && cd /tinycc-0.9.27 \
 && sed -i 's/#define VSTACK_SIZE .*/#define VSTACK_SIZE 65536/' tcc.h \
 && ./configure --config-musl --disable-static --prefix=/usr >/dev/null && make -j"$(nproc)" >/dev/null && cp libtcc.so /libtcc.so \
 && gcc -O2 -shared -fPIC -o /libtcc1.so lib/libtcc1.c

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

COPY patch_tcc.sh /opt/tg/
RUN sh /opt/tg/patch_tcc.sh

COPY tg/sunbeam.py tg/sitecustomize.py /usr/local/lib/python3.12/site-packages/
COPY tg/sb_run.py tg/tok_gpt2.py /opt/tg/
COPY tg/gpt2/ /opt/tg/gpt2/

ENV TCC_PATH=/usr/lib/libtcc.so HCQ_RUNTIME_DEV=CPU:TCC LD_PRELOAD="/lib/libgcompat.so.0 /usr/lib/libglibcshim.so" DEV="NV:NAK;CPU:TCC" \
    SUNBEAM_V=5 TOK_GPT2=/opt/tg/gpt2/gpt2.py PYTHONPATH=/opt/tg/gpt2 \
    CUDA_PATH=/usr/lib/x86_64-linux-gnu/libcuda.so.1

LABEL org.opencontainers.image.title="M.U.T.I.N.Y." \
      org.opencontainers.image.source="https://github.com/the1truedan/mu-tiny" \
      org.opencontainers.image.description="GPU compute on Alpine, no libcuda (µ's ¬ Q'B'N'R; GPU compute via tinygrad, MIT)" \
      org.opencontainers.image.version="0.3.0" \
      org.opencontainers.image.licenses="MIT"

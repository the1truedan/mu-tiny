FROM python:3.12-alpine AS shim
RUN apk add --no-cache gcc musl-dev
COPY glibcshim.c /
RUN gcc -O2 -shared -fPIC -o /libglibcshim.so /glibcshim.c

FROM python:3.12-alpine
RUN apk upgrade --no-cache && apk add --no-cache gcompat libstdc++ llvm-libs && ln -sf $(ls /usr/lib/libLLVM-*.so | head -1) /usr/lib/libLLVM.so
COPY --from=shim /libglibcshim.so /usr/lib/
ARG TG=git+https://github.com/tinygrad/tinygrad.git@c7e030726128997280bef5e7c5a25ffec5cd6616
RUN apk add --no-cache --virtual .b git && pip install --no-cache-dir "$TG" numpy && apk del .b \
 && pip install --no-cache-dir --no-deps --target /usr/local/lib/python3.12/site-packages --platform manylinux_2_32_x86_64 --only-binary=:all: tinymesa==25.2.7.2 \
 && rm -f /usr/local/lib/python3.12/site-packages/tinymesa/libtinymesa_cpu.so \
 && pip uninstall -y -q pip
COPY patch_nak.sh tests/tg_test.py tests/y26_tg.py /opt/tg/
RUN sh /opt/tg/patch_nak.sh
ENV LLVM_PATH=/usr/lib/libLLVM.so LD_PRELOAD="/lib/libgcompat.so.0 /usr/lib/libglibcshim.so" DEV="NV:NAK;CPU:LLVM"
# models are mounted or pulled at runtime into /models (not baked)
LABEL org.opencontainers.image.title="M.U.T.I.N.Y." org.opencontainers.image.source="https://github.com/the1truedan/mu-tiny" org.opencontainers.image.description="GPU compute on Alpine, no libcuda (µ's ¬ Q'B'N'R; GPU compute via tinygrad, MIT)" org.opencontainers.image.licenses="MIT"

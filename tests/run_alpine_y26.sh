apk add -q git gcompat libstdc++ llvm-libs >/dev/null 2>&1; apk add -q -t .sb gcc musl-dev >/dev/null 2>&1 && gcc -O2 -shared -fPIC -o /usr/lib/libglibcshim.so /t/glibcshim.c && apk del -q .sb
export LLVM_PATH=$(ls /usr/lib/libLLVM*.so* | head -1)
pip -q install 'git+https://github.com/tinygrad/tinygrad.git' numpy 2>&1 | grep -v notice | tail -1
SP=$(python -c 'import site;print(site.getsitepackages()[0])'); pip -q install --no-deps --target $SP --platform manylinux_2_32_x86_64 --only-binary=:all: 'tinymesa==25.2.7.2' 2>&1 | grep -v -e notice -e Wheel-Version
sh /t/patch_nak.sh >/dev/null
LD_PRELOAD="/lib/libgcompat.so.0 /usr/lib/libglibcshim.so" DEV=NV:NAK timeout 1200 python /t/y26_tg.py 2>&1 | grep -vE "^\s+\^" | tail -12 | cut -c1-600

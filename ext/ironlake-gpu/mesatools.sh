#!/bin/sh
# Mesa intel tools (intel_dump_gpu + aubinator) for Alpine edge, crocus for Gen5 genxml/elk (Dan 12/11 batch diff)
mkdir -p ~/mesatools && cd ~/mesatools
[ -f mesa-26.1.6.tar.xz ] || wget -q https://archive.mesa3d.org/mesa-26.1.6.tar.xz || { echo DL_FAIL; exit 2; }
docker run --rm -v ~/mesatools:/w alpine:edge sh -c '
apk add -q build-base meson ninja pkgconf python3 py3-mako py3-yaml py3-packaging bison flex expat-dev zlib-dev zstd-dev libdrm-dev elfutils-dev xz >/dev/null 2>&1 || { echo APK_FAIL; exit 3; }
cd /w && rm -rf mesa-26.1.6 && tar xJf mesa-26.1.6.tar.xz && cd mesa-26.1.6
# musl declares ioctl(int, int, ...): give the preload lib the musl signature (exported ioctl + its libc pointer) (Dan 12/11)
sed -i -e "740s/unsigned long request/int request/" -e "59s/unsigned long request/int request/" -e "55s/unsigned long request/int request/" -e "782s/unsigned long request/int request/" -e "s/ret = intercept_ioctl(fd, request, argp);/ret = intercept_ioctl(fd, (unsigned int)request, argp);/" src/intel/tools/intel_dump_gpu.c
# i965 VA uploads its GPU kernels with GEM_PWRITE; mark those BOs dirty too or the AUB never holds the kernels (Dan 12/11)
python3 - <<"PY"
p="src/intel/tools/intel_dump_gpu.c"; s=open(p).read()
a="      case DRM_IOCTL_I915_GEM_MMAP: {"
b="""      case DRM_IOCTL_I915_GEM_PWRITE: {
         ret = libc_ioctl(fd, request, argp);
         if (ret == 0) {
            struct drm_i915_gem_pwrite *pw = argp;
            get_bo(fd, pw->handle)->dirty = true;
         }
         return ret;
      }
""" + a
assert s.count(a) == 1; open(p, "w").write(s.replace(a, b, 1))
PY
meson setup b -Dgallium-drivers= -Dvulkan-drivers= -Dplatforms= -Dglx=disabled -Degl=disabled -Dgbm=disabled -Dllvm=disabled -Dtools=intel -Dbuildtype=release > /w/meson.log 2>&1 || { echo MESON_FAIL; tail -15 /w/meson.log; exit 4; }
ninja -C b src/intel/tools/aubinator src/intel/tools/libintel_dump_gpu.so > /w/ninja.log 2>&1 || { echo NINJA_FAIL; grep -m5 -B2 error /w/ninja.log; exit 5; }
mkdir -p /w/out && cp b/src/intel/tools/aubinator b/src/intel/tools/libintel_dump_gpu.so /w/out/ && cp b/src/intel/tools/intel_dump_gpu /w/out/ 2>/dev/null; ls -la /w/out'
echo MESATOOLS_DONE

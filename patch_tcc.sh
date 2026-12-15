# patch_tcc.sh: fill the gaps between tinygrad's Clang-style C and TCC (Dan 12/14 "fix tcc gaps").
# Since 0.2.1 the CPU side is TCC, not LLVM. tinygrad's TCCRenderer inherits the Clang renderer's output, which uses GCC/clang
# builtins TCC does not have (__builtin_inff, __builtin_nanf, __builtin_sqrtf, __builtin_truncf), and TCC's own objects call
# its runtime helpers (__floatundisf, __fixunssfdi ...) that normally come from libtcc1.a, not from libgcc_s.
# Found by test_custom_kernel::TestCustomKernelSharded::test_gemm_multi (CPU:0/CPU:1) on mu-tiny:0.3.0: 83/1.
# Fix: a short C prelude on every TCC compile (builtins -> plain C / libm), and libtcc1.so (built from the pinned tinycc in the
# Dockerfile) loaded as a DLL so tinygrad's ELF loader can link those helpers.
F=$(python -c 'import tinygrad.runtime.support.compiler_cpu as m;print(m.__file__)')
python - "$F" <<'EOF'
import sys
p = sys.argv[1]; s = open(p).read()
pre = '''
# mu-tiny patch_tcc.sh: TCC lacks these GCC/clang builtins and the libtcc1 runtime helpers
_TCC_PRELUDE = """float sqrtf(float); double sqrt(double); float truncf(float); double trunc(double);
#define __builtin_sqrtf sqrtf
#define __builtin_sqrt sqrt
#define __builtin_truncf truncf
#define __builtin_trunc trunc
#define __builtin_inff() (1.0f/0.0f)
#define __builtin_nanf(x) (0.0f/0.0f)
"""
def _tcc_runtime():
  from tinygrad.runtime.support.c import DLL
  if "tcc1" not in DLL._loaded_: DLL("tcc1", "tcc1")
_tcc_runtime()  # at import, not only in compile(): a kernel from the disk cache skips compile() but still needs the helpers

class TCCCompiler(ClangCompiler):'''
a = "\nclass TCCCompiler(ClangCompiler):"
b = "err = tcc.tcc_compile_string(s, src.encode())"
assert s.count(a) == 1 and s.count(b) == 1, "patch_tcc: anchor lines not found exactly once"
s = s.replace(a, pre, 1).replace(b, "_tcc_runtime(); err = tcc.tcc_compile_string(s, (_TCC_PRELUDE + src).encode())", 1)
open(p, "w").write(s)
EOF
find "$(dirname "$F")" -name 'compiler_cpu*.pyc' -delete
python -m py_compile "$F" && grep -q "_TCC_PRELUDE + src" "$F" && echo "patch_tcc: TCC prelude + libtcc1 patched" || { echo "patch_tcc: failed" >&2; exit 1; }

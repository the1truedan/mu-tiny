F=$(python -c 'import tinygrad.runtime.ops_nv as m;print(m.__file__)' 2>/dev/null || python -c 'import site;print(site.getsitepackages()[0]+"/tinygrad/runtime/ops_nv.py")')
sed -i 's/^\(    self.lmem_size = \)\(self.lmem_per_tpc \* .*\)$/\1max(0x200000, \2)/' "$F"; grep -n "self.lmem_size = max(0x200000, " "$F" || { echo "patch_nak: lmem_size line not found, nothing patched" >&2; exit 1; }
# Second fix, by Cintu07 (tinygrad PR 18356): a load that comes after a store must not be marked reorderable, or a loop that
# reads and writes one buffer sums a stale value.
N=$(dirname "$F")/../renderer/nir.py
sed -i '/ACCESS_CAN_REORDER} if space==AddrSpace.GLOBAL else/s/if space==AddrSpace.GLOBAL else/if space==AddrSpace.GLOBAL and u.src[0].src[0].op is not Ops.AFTER else/' "$N"
[ "$(grep -c 'AddrSpace.GLOBAL and u.src\[0\].src\[0\].op is not Ops.AFTER else' "$N")" = 1 ] || { echo "patch_nak: nir.py load line not found exactly once" >&2; exit 1; }
find "$(dirname "$F")/.." -name '*.pyc' -path '*nir.cpython*' -delete
python -m py_compile "$N" && echo "patch_nak: nir.py load-after-store patched"

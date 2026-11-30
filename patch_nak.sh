F=$(python -c 'import tinygrad.runtime.ops_nv as m;print(m.__file__)' 2>/dev/null || python -c 'import site;print(site.getsitepackages()[0]+"/tinygrad/runtime/ops_nv.py")')
sed -i 's/^\(    self.lmem_size = \)\(self.lmem_per_tpc \* .*\)$/\1max(0x200000, \2)/' "$F"; grep -n "self.lmem_size = " "$F" | head -1

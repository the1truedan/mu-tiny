import sys,struct
b=open(sys.argv[1],'rb').read()
h=struct.unpack('>25I',b[:100]); hs,_,_,depth,w,hh=h[0],h[1],h[2],h[3],h[4],h[5]; bpl=h[12]; ncol=h[19]
off=hs+ncol*12; px=b[off:off+bpl*hh]
order=h[7]  # byte_order
out=bytearray()
for y in range(hh):
    row=px[y*bpl:y*bpl+w*4]
    for x in range(w):
        p=row[x*4:x*4+4]
        out+= bytes((p[2],p[1],p[0])) if order==0 else bytes((p[1],p[2],p[3]))
open(sys.argv[2],'wb').write(b'P6 %d %d 255\n'%(w,hh)+out)
print(w,hh,depth,'order',order,'ncol',ncol)

import struct
def blocksizes(id_packet): b=id_packet[28]; return 1<<(b&15), 1<<(b>>4)
def mode_flags(setup):
    """block flags of the Vorbis modes, read backwards from the end of the setup header (modes are its last element)"""
    bits=int.from_bytes(setup,'little'); n=len(setup)*8
    def get(pos,cnt): return (bits>>pos)&((1<<cnt)-1)
    pos=n-1
    while not get(pos,1): pos-=1            # framing bit
    flags=[]; best=None
    while pos>=41:
        p=pos-41
        if get(p+1,32)!=0: break             # window type + transform type must be 0
        flags.insert(0,get(p,1)); pos=p
        if get(pos-6,6)==len(flags)-1: best=list(flags)
    return best
def granules(packets, setup, id_packet):
    """end position (in samples) after each audio packet"""
    fl=mode_flags(setup); short,long_=blocksizes(id_packet); mb=(len(fl)-1).bit_length(); out=[]; tot=0; prev=None
    for p in packets:
        assert not p[0]&1; m=(p[0]>>1)&((1<<mb)-1); bs=long_ if fl[m] else short
        if prev: tot+=(prev+bs)//4
        prev=bs; out.append(tot)
    return out
if __name__=="__main__":
    import voggs
    pk,pages=voggs.ogg_packets('dz.ogg'); print(blocksizes(pk[0]), mode_flags(pk[2]))
    g=granules(pk[3:],pk[2],pk[0]); print('mine total',g[-1],'ogg last',pages[-1][0], 'check page granules',[(gp,g[i-3]) for gp,i in pages[2:6]])
    data,smp,ck=voggs.template_sample(3); o=0; tp=[]; offs=[]
    while o+2<=len(data):
        n=struct.unpack_from('<H',data,o)[0]
        if n==0: break
        offs.append(o); tp.append(data[o+2:o+2+n]); o+=2+n
    tg=granules(tp,pk[2],pk[0]); print('template total',tg[-1],'samples',smp)
    v=ck[11]; seek=struct.unpack_from('<%dI'%((len(v)-8)//4),v,8); idx={o:i for i,o in enumerate(offs)}
    for i in range(0,len(seek),2)[:6]:
        k=idx[seek[i+1]]; print('entry',seek[i],seek[i+1],'packet',k,'end granule of k-1',tg[k-1],'of k',tg[k],'of k+1',tg[k+1])
    # rule check over the whole table: entry pos == end granule of packet k ; and k = ?
    ok=all(seek[i]==tg[idx[seek[i+1]]] for i in range(0,len(seek),2)); print('pos == end granule of the packet at offset:',ok)
    ks=[idx[seek[i+1]] for i in range(0,len(seek),2)]
    print('is k the last packet with end granule <= N*48000?', all(tg[k]<=(j+1)*48000<tg[k+1] for j,k in enumerate(ks)), 'entries',len(ks),'dur',smp/48000)
    # same with page boundaries of my ogg
    print('my page-end packets (audio idx):',[i-3 for gp,i in pages[2:8]],'template ks',ks[:6])

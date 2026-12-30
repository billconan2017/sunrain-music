"""Confirm repeated MP3 data byte for byte, ignoring leading ID3v2 and trailing ID3v1."""
import collections,hashlib,os
from indexer import plain,identity

def compare(items,db):
    counts=collections.Counter(t.get('_sample') for t,_,_ in items.values())
    sets=collections.defaultdict(list)
    done={k for k, in db.execute('select id from content_hash')}
    for key,(t,p,root) in items.items():
        if not t.get('_sample') or counts[t['_sample']]<2 or p.suffix.lower()!='.mp3':continue
        sets[t['_sample']].append(key)
    for candidates in sets.values():
        if all(key in done for key in candidates):continue
        check=collections.defaultdict(list)
        for key in candidates:
            t,p,root=items[key]
            if not plain(p,root):continue
            with p.open('rb') as stream:
                end=p.stat().st_size
                stream.seek(max(0,end-128))
                if stream.read(3)==b'TAG':end-=128
                offset=t['_offset'];length=end-offset
                if length<131072:continue
                h=hashlib.sha256()
                for pos in (length//3,length//2,length-65536):
                    stream.seek(pos+offset);h.update(stream.read(65536))
                check[length,h.digest()].append((key,p,offset,length))
        for pairs in check.values():
            if len(pairs)<2:continue
            for key,p,offset,length in pairs:
                if key in done:continue
                h=hashlib.sha256()
                with p.open('rb') as stream:
                    stream.seek(offset)
                    while length:
                        data=stream.read(min(length,1024*1024))
                        if not data:raise RuntimeError('文件已变化')
                        length-=len(data);h.update(data)
                    if key!=identity(items[key][0]['path'],os.fstat(stream.fileno())):continue
                with db:db.execute('insert or replace into content_hash values (?,?)',(key,h.hexdigest()))

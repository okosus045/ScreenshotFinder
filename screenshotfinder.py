#!/usr/bin/env python3
"""ScreenshotFinder — local, opt-in, volatile screenshot text search."""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import time
import warnings
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PIL import Image, ImageOps

VERSION='0.1.0'
IMAGE_EXT={'.png','.jpg','.jpeg','.webp','.bmp','.gif','.tif','.tiff','.avif'}
MAX_FILE_MIB=32
MAX_PIXELS=16_000_000
MAX_FILES=1000
MAX_ENTRIES=20_000
MAX_DEPTH=32
MAX_FILE_TEXT=32_000
MAX_INDEX_TEXT=2_000_000


class Cancelled(Exception):
    pass


class OCRUnavailable(RuntimeError):
    pass


def _cancel(check):
    if check is not None and check():raise Cancelled()


def _link(st):
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st,'st_file_attributes',0)&0x400)


def real_root(folder:Path)->Path:
    p=folder.expanduser().absolute()
    st=p.lstat()
    if not stat.S_ISDIR(st.st_mode) or _link(st):raise ValueError('Choose a real directory, not a symlink or junction')
    return p.resolve(strict=True)


def _within(path,root):
    return path.resolve(strict=True).is_relative_to(root)


def _normalize(value):
    # Strip control/format characters so terminal and UI do not interpret OCR
    # output as commands or invisible control sequences. Collapse whitespace.
    import unicodedata
    return ' '.join(''.join(' ' if unicodedata.category(c) in ('Cc','Cf','Cs') else c for c in value).split())


def _display_path(value):
    # Paths can contain unusual control characters on Unix. Show an inert
    # representation, but retain the actual Path internally for local preview.
    import unicodedata
    return ''.join(f'\\u{ord(c):04x}' if unicodedata.category(c) in ('Cc','Cf','Cs') else c for c in value)


@dataclass(frozen=True)
class Record:
    relative:str
    text:str=''


@dataclass(frozen=True)
class Match:
    relative:str
    snippet:str
    source:str
    score:int
    def as_dict(self):
        return {'file':_display_path(self.relative),'snippet':self.snippet,'source':self.source}


@dataclass
class Index:
    root:Path
    records:list[Record]
    scanned:int
    ocr_done:int
    text_chars:int
    skipped:dict[str,int]
    limited:bool=False
    def stats(self):
        # Aggregate-only; do not expose filenames or OCR content before query.
        return {'indexed_files':len(self.records),'scanned_candidates':self.scanned,'ocr_completed':self.ocr_done,
                'indexed_text_chars':self.text_chars,'skipped':dict(self.skipped),'limited':self.limited}

    def search(self,query:str,limit=50)->list[Match]:
        terms=query_terms(query)
        if type(limit) is not int or not 1<=limit<=200:raise ValueError('Result limit must be 1..200')
        results=[]
        for r in self.records:
            name=r.relative.replace('\\','/').casefold();body=r.text.casefold()
            if not all(t in name or t in body for t in terms):continue
            matched_name=[t for t in terms if t in name]
            matched_text=[t for t in terms if t in body]
            source='filename + OCR' if matched_name and matched_text else 'filename' if matched_name else 'OCR'
            score=3*len(matched_name)+len(matched_text)
            snippet=excerpt(r.text,matched_text) if matched_text else ''
            results.append(Match(r.relative,snippet,source,score))
        results.sort(key=lambda m:(-m.score,m.relative.casefold(),m.relative))
        return results[:limit]


def query_terms(query):
    if not isinstance(query,str) or len(query)>256:raise ValueError('Query must be 2–256 characters')
    query=_normalize(query)
    if len(query)<2:raise ValueError('Enter an explicit query of at least two characters')
    try:parts=shlex.split(query,posix=True)
    except ValueError:raise ValueError('Unclosed quote in query') from None
    terms=list(dict.fromkeys(_normalize(p).casefold() for p in parts if _normalize(p)))
    if not terms or len(terms)>12:raise ValueError('Use 1–12 nonempty search terms')
    if not any(len(t)>=2 for t in terms):raise ValueError('At least one search term must contain two characters')
    return terms


def excerpt(text,terms,limit=160):
    if not text or not terms:return ''
    folded=text.casefold();positions=[folded.find(t) for t in terms if t in folded]
    if not positions:return ''
    offset=min(positions)
    # Translate folded offsets back to original Unicode (e.g., Straße/STRASSE).
    total=0;original=0
    for i,c in enumerate(text):
        total+=len(c.casefold())
        if offset<total:original=i;break
    left=max(0,original-44);right=min(len(text),left+limit)
    return ('…' if left else '')+text[left:right]+('…' if right<len(text) else '')


def _safe_image(path:Path,root:Path,max_bytes:int)->Image.Image:
    before=path.lstat()
    if _link(before) or not stat.S_ISREG(before.st_mode) or not _within(path,root):raise ValueError('not_regular')
    if before.st_size>max_bytes:raise ValueError('file_size_limit')
    # Confirm the opened descriptor is still the expected file before decoding.
    flags=os.O_RDONLY|getattr(os,'O_BINARY',0)|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0)
    fd=os.open(path,flags)
    with os.fdopen(fd,'rb') as f:
        opened=os.fstat(f.fileno())
        def identity(st):return st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns
        if not stat.S_ISREG(opened.st_mode) or identity(opened)!=identity(before):raise ValueError('file_changed')
        with warnings.catch_warnings():
            warnings.simplefilter('error',Image.DecompressionBombWarning)
            with Image.open(f) as im:
                if im.width*im.height>MAX_PIXELS:raise ValueError('pixel_limit')
                if getattr(im,'n_frames',1)!=1:raise ValueError('animated_or_multipage')
                original=ImageOps.exif_transpose(im)
                image=Image.new('RGB',original.size,'white')
                if original.mode in ('RGBA','LA','PA') or 'transparency' in original.info:
                    layer=original.convert('RGBA');image.paste(layer.convert('RGB'),mask=layer.getchannel('A'))
                else:image.paste(original.convert('RGB'))
        current=path.lstat()
        if _link(current) or identity(opened)!=identity(os.fstat(f.fileno())) or identity(opened)!=identity(current):raise ValueError('file_changed')
    return image


def preview(index:Index,relative:str)->Image.Image:
    # Preview is permitted only for an indexed entry, and user explicitly
    # selects a search result. It never launches an external application.
    if not any(r.relative==relative for r in index.records):raise ValueError('Not indexed')
    return _safe_image(index.root/relative,index.root,MAX_FILE_MIB*1024*1024)


def _lang(value):
    if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9_]+(?:\+[A-Za-z0-9_]+)*',value) or len(value)>80:
        raise ValueError('Invalid Tesseract language code')
    return value


def get_engine(language):
    _lang(language)
    exe=shutil.which('tesseract')
    if not exe:raise OCRUnavailable('Tesseract is not installed or on PATH. Use filename-only mode or install it separately.')
    return exe


def read_ocr(image:Image.Image,exe:str,language='eng',timeout=20,cancel=None)->str:
    _lang(language);_cancel(cancel)
    if not 1<=timeout<=60:raise ValueError('OCR timeout must be 1–60 seconds')
    stream=io.BytesIO();image.save(stream,'PNG',pnginfo=None)
    _cancel(cancel)
    # Local pipes only; silence stderr (could contain image-derived text).
    # Never invoke a shell or store OCR input/results in files.
    proc=subprocess.Popen([exe,'stdin','stdout','-l',language,'--psm','11'],
        stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    deadline=time.monotonic()+timeout
    first=True
    try:
        while True:
            _cancel(cancel)
            wait=min(0.25,deadline-time.monotonic())
            if wait<=0:raise TimeoutError('ocr_timeout')
            try:
                out,_=proc.communicate(input=stream.getvalue() if first else None,timeout=wait)
                break
            except subprocess.TimeoutExpired:
                first=False
        _cancel(cancel)
        if proc.returncode:raise OCRUnavailable('ocr_failed')
        return _normalize(out.decode('utf-8','replace'))[:MAX_FILE_TEXT]
    finally:
        if proc.poll() is None:
            proc.kill()
            try:proc.communicate(timeout=2)
            except subprocess.TimeoutExpired:pass


def build_index(folder:Path,*,ocr=False,language='eng',recursive=False,max_files=200,max_mib=16,timeout=20,cancel=None,progress:Callable|None=None)->Index:
    if type(max_files) is not int or not 1<=max_files<=MAX_FILES:raise ValueError(f'File count must be 1–{MAX_FILES}')
    if type(max_mib) is not int or not 1<=max_mib<=MAX_FILE_MIB:raise ValueError(f'OCR file size must be 1–{MAX_FILE_MIB} MiB')
    if type(timeout) is not int or not 1<=timeout<=60:raise ValueError('OCR timeout must be 1–60 seconds')
    root=real_root(Path(folder));_cancel(cancel)
    exe=get_engine(language) if ocr else None
    records=[];scanned=ocr_done=chars=entries=0;skips=Counter();limited=False;stack=[(root,0)]
    while stack and scanned<max_files and entries<MAX_ENTRIES:
        _cancel(cancel)
        directory,depth=stack.pop()
        try:
            st=directory.lstat()
            if _link(st) or not stat.S_ISDIR(st.st_mode) or not _within(directory,root):
                skips['linked_or_changed_directory']+=1;continue
            with os.scandir(directory) as listing:
                children=[]
                for item in listing:
                    _cancel(cancel)
                    if entries>=MAX_ENTRIES:limited=True;break
                    entries+=1;children.append(item)
                for item in sorted(children,key=lambda x:x.name.casefold()):
                    _cancel(cancel)
                    if scanned>=max_files:limited=True;break
                    try:
                        st=item.stat(follow_symlinks=False)
                        path=Path(item.path)
                        if _link(st):skips['linked_path']+=1;continue
                        if stat.S_ISDIR(st.st_mode):
                            if recursive and depth<MAX_DEPTH:stack.append((path,depth+1))
                            elif recursive:skips['depth_limit']+=1
                            continue
                        if not stat.S_ISREG(st.st_mode) or path.suffix.casefold() not in IMAGE_EXT:continue
                        scanned+=1
                        text=''
                        if ocr:
                            remaining=MAX_INDEX_TEXT-chars
                            if remaining<=0:skips['text_budget']+=1
                            elif st.st_size>max_mib*1024*1024:skips['file_size_limit']+=1
                            else:
                                try:
                                    image=_safe_image(path,root,max_mib*1024*1024)
                                    text=read_ocr(image,exe,language,timeout,cancel)[:remaining]
                                    ocr_done+=1;chars+=len(text)
                                except TimeoutError:skips['ocr_timeout']+=1
                                except OCRUnavailable:skips['ocr_failed']+=1
                                except ValueError as err:
                                    code=str(err)
                                    skips[code if code in ('not_regular','file_size_limit','file_changed','pixel_limit','animated_or_multipage') else 'unreadable_image']+=1
                                except (OSError,SyntaxError,Image.DecompressionBombError,Image.DecompressionBombWarning):skips['unreadable_image']+=1
                        # Filename fallback still works for OCR failures. No
                        # record contents emitted until explicitly queried.
                        records.append(Record(str(path.relative_to(root)),text))
                        if progress:progress({'indexed_files':len(records),'scanned':scanned,'ocr_completed':ocr_done,'skipped':sum(skips.values())})
                    except OSError:skips['inaccessible_entry']+=1
        except OSError:skips['inaccessible_directory']+=1
    _cancel(cancel)
    if stack or entries>=MAX_ENTRIES or scanned>=max_files:limited=True
    return Index(root,records,scanned,ocr_done,chars,dict(skips),limited)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path,nargs='?',help='explicit screenshot folder')
    p.add_argument('--gui',action='store_true',help='native desktop app')
    p.add_argument('--query',help='explicit search query; quote phrases inside the string')
    p.add_argument('--ocr',action='store_true',help='opt in to installed local Tesseract OCR; otherwise filenames only')
    p.add_argument('--language',default='eng',help='installed OCR language(s), e.g. eng+rus')
    p.add_argument('--recursive',action='store_true',help='opt in to subfolders')
    p.add_argument('--max-files',type=int,default=200,help='candidate file cap (1–1000)')
    p.add_argument('--max-mib',type=int,default=16,help='per-image OCR size cap (1–32 MiB)')
    p.add_argument('--timeout',type=int,default=20,help='OCR timeout per file (1–60 seconds)')
    p.add_argument('--limit',type=int,default=50,help='maximum search matches (1–200)')
    p.add_argument('--json',action='store_true',help='explicit query results only to stdout; not persistent index')
    p.add_argument('--version',action='version',version=VERSION)
    args=p.parse_args(argv)
    if args.gui or args.folder is None:
        try:
            from screenshotfinder_gui import launch
            return launch(args.folder)
        except (RuntimeError,ImportError) as err:p.error(f'GUI unavailable: {err}')
    if args.query is None:p.error('An explicit --query is required; filenames/OCR text are never listed automatically')
    try:
        query_terms(args.query)
        if not 1<=args.limit<=200:raise ValueError('Result limit must be 1..200')
        index=build_index(args.folder,ocr=args.ocr,language=args.language,recursive=args.recursive,max_files=args.max_files,max_mib=args.max_mib,timeout=args.timeout)
        matches=index.search(args.query,args.limit)
    except (OSError,ValueError,OCRUnavailable) as err:p.error(str(err))
    except KeyboardInterrupt:
        print('Cancelled; no index was saved.',file=sys.stderr);return 130
    if args.json:
        print(json.dumps({'stats':index.stats(),'matches':[m.as_dict() for m in matches]},ensure_ascii=False))
    else:
        print(f"Indexed {len(index.records)} files; OCR completed {index.ocr_done}; {len(matches)} matches (limited to {args.limit}).")
        if index.limited:print('Scan reached a configured safety limit; results may be incomplete.')
        if index.skipped:print('Skipped/limited tasks: '+', '.join(f'{k}={v}' for k,v in sorted(index.skipped.items())))
        for match in matches:
            print(f'{_display_path(match.relative)} [{match.source}]')
            if match.snippet:print('  '+match.snippet)
    return 0

if __name__=='__main__':sys.exit(main())

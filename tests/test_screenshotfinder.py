import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch,MagicMock
from PIL import Image
from screenshotfinder import (Index,Record,build_index,preview,query_terms,read_ocr,
                              Cancelled,OCRUnavailable,MAX_INDEX_TEXT)
from examples.generate_demo import generate

ROOT=Path(__file__).resolve().parents[1]

def checksums(folder):
    return {str(p.relative_to(folder)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in folder.rglob('*') if p.is_file() and not p.is_symlink()}

class FinderTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.folder=Path(self.tmp.name)/'screenshots с пробелами';generate(self.folder)
    def tearDown(self):self.tmp.cleanup()
    def test_filename_only_does_not_open_images(self):
        (self.folder/'malformed.png').write_bytes(b'Not an image')
        with patch('screenshotfinder._safe_image',side_effect=AssertionError('unexpected decoder')):
            index=build_index(self.folder)
        self.assertEqual(len(index.records),4);self.assertEqual(index.ocr_done,0)
        self.assertEqual(index.search('malformed')[0].relative,'malformed.png')
        self.assertFalse(index.search('malformed')[0].snippet)
    def test_query_stats_no_automatic_disclosure(self):
        index=Index(self.folder,[Record('private-name.png','private text')],1,1,12,{})
        serialized=json.dumps(index.stats())
        self.assertNotIn('private-name',serialized);self.assertNotIn('private text',serialized)
        self.assertEqual(index.search('not there'),[])
        self.assertEqual(index.search('private-name')[0].snippet,'')
    def test_casefold_phrase_and_across_fields(self):
        index=Index(self.folder,[Record('Router.png','An example Straße gateway diagnostics.'),Record('other.png','gateway but nothing else')],2,2,70,{})
        match=index.search('router "STRASSE gateway"')
        self.assertEqual(len(match),1);self.assertEqual(match[0].source,'filename + OCR');self.assertIn('Straße',match[0].snippet)
    def test_invalid_queries(self):
        for s in ('',' ','a','"broken','x '*200,'""'):
            with self.assertRaises(ValueError,msg=repr(s)):query_terms(s)
        self.assertEqual(query_terms('"hello world" test TEST'),['hello world','test'])
    def test_snippets_limited(self):
        index=Index(self.folder,[Record('long.png','a'*500+' needle '+ 'b'*500)],1,1,1010,{})
        m=index.search('needle')[0]
        self.assertIn('needle',m.snippet);self.assertLessEqual(len(m.snippet),162);self.assertTrue(m.snippet.startswith('…'))
    def test_recursive_opt_in(self):
        sub=self.folder/'nested';sub.mkdir();Image.new('RGB',(16,16)).save(sub/'target.png')
        self.assertEqual(build_index(self.folder).search('target'),[])
        self.assertEqual(build_index(self.folder,recursive=True).search('target')[0].relative,str(Path('nested')/'target.png'))
    def test_symlink_skips(self):
        outside=self.folder.parent/'elsewhere';outside.mkdir();Image.new('RGB',(16,16)).save(outside/'external.png')
        try:(self.folder/'linked').symlink_to(outside,target_is_directory=True);(self.folder/'external.png').symlink_to(outside/'external.png')
        except OSError:self.skipTest('Host symlink unavailable')
        index=build_index(self.folder,recursive=True)
        self.assertFalse(index.search('external'));self.assertEqual(index.skipped.get('linked_path'),2)
        with self.assertRaises(ValueError):build_index(self.folder/'linked')
    def test_cap_and_traversal_bound(self):
        a=build_index(self.folder,max_files=1)
        self.assertEqual(len(a.records),1);self.assertTrue(a.limited)
        with patch('screenshotfinder.MAX_ENTRIES',2):b=build_index(self.folder)
        self.assertLessEqual(len(b.records),2);self.assertTrue(b.limited)
    def test_cancel_before_and_mid(self):
        with self.assertRaises(Cancelled):build_index(self.folder,cancel=lambda:True)
        flag=threading.Event()
        with self.assertRaises(Cancelled):build_index(self.folder,progress=lambda _:flag.set(),cancel=flag.is_set)
    def test_no_persistence_no_source_change(self):
        before=checksums(self.folder);build_index(self.folder)
        self.assertEqual(before,checksums(self.folder))
    def test_missing_ocr_explicit(self):
        with patch('screenshotfinder.shutil.which',return_value=None):
            with self.assertRaises(OCRUnavailable):build_index(self.folder,ocr=True)
    def test_bounded_text_and_ocr_fallback(self):
        (self.folder/'bad.png').write_bytes(b'bad')
        large=self.folder/'oversize.png'
        with large.open('wb') as f:f.truncate(1024*1024+1)
        with patch('screenshotfinder.get_engine',return_value='local-test'),patch('screenshotfinder.read_ocr',return_value='abcdefghij'),patch('screenshotfinder.MAX_INDEX_TEXT',14):
            index=build_index(self.folder,ocr=True,max_mib=1)
        self.assertLessEqual(index.text_chars,14);self.assertTrue(index.search('bad'));self.assertTrue(index.search('oversize'))
        self.assertTrue(index.skipped)
    def test_preview_explicit_safe(self):
        index=build_index(self.folder);m=index.search('capture-001')[0]
        self.assertEqual(preview(index,m.relative).size,(960,440))
        with self.assertRaises(ValueError):preview(index,'../elsewhere.png')
    def test_cancel_kills_local_engine(self):
        flag=threading.Event();proc=MagicMock();calls=[];proc.poll.return_value=None
        def communicate(*args,**kwargs):
            calls.append(1)
            if len(calls)==1:flag.set();raise subprocess.TimeoutExpired('fixture',0.25)
            return b'',None
        proc.communicate.side_effect=communicate
        with patch('screenshotfinder.subprocess.Popen',return_value=proc):
            with self.assertRaises(Cancelled):read_ocr(Image.new('RGB',(12,12)), 'fixture',cancel=flag.is_set)
        proc.kill.assert_called_once();self.assertEqual(len(calls),2)
    def test_cli_requires_explicit_query_and_limits_output(self):
        missing=subprocess.run([sys.executable,str(ROOT/'screenshotfinder.py'),str(self.folder)],capture_output=True,text=True)
        self.assertEqual(missing.returncode,2);self.assertNotIn('capture-001',missing.stdout+missing.stderr)
        run=subprocess.run([sys.executable,str(ROOT/'screenshotfinder.py'),str(self.folder),'--query','capture-002','--json'],capture_output=True,text=True,check=True)
        data=json.loads(run.stdout);self.assertEqual(data['matches'][0]['file'],'capture-002.png');self.assertNotIn('capture-001',run.stdout)
    @unittest.skipUnless(shutil.which('tesseract'),'optional Tesseract missing')
    def test_actual_local_ocr(self):
        before=checksums(self.folder)
        index=build_index(self.folder,ocr=True,language='eng')
        if not index.ocr_done:self.skipTest('optional OCR English language unavailable')
        self.assertEqual(index.ocr_done,3)
        self.assertEqual(index.search('"gateway diagnostics"')[0].relative,'capture-001.png')
        self.assertEqual(index.search('"mountain trail"')[0].relative,'capture-003.png')
        self.assertEqual(before,checksums(self.folder))

if __name__=='__main__':unittest.main()

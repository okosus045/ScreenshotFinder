"""Native desktop interface. All indexing is explicit and in memory only."""
from __future__ import annotations

from queue import Queue,Empty
from threading import Thread,Event
from pathlib import Path
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from PIL import Image,ImageTk
from screenshotfinder import build_index,preview,Cancelled,query_terms,_display_path

BG='#101920';PANEL='#1d2a35';EDGE='#334657';TEXT='#e5edf1';MUTED='#9aadb8';ACCENT='#71d9ce';AMBER='#ffc46e'
FONT=('Segoe UI',10)


class Window:
    def __init__(self,root,initial=None):
        self.root=root;self.index=None;self.matches={};self.photo=None;self.running=False;self.worker=None;self.closing=False
        self.events=Queue();self.stop=Event()
        self.folder=tk.StringVar(value=str(initial or ''));self.ocr=tk.BooleanVar(value=False);self.recursive=tk.BooleanVar(value=False)
        self.language=tk.StringVar(value='eng');self.limit=tk.IntVar(value=200);self.query=tk.StringVar()
        self.status=tk.StringVar(value='Choose a screenshot folder. Nothing is indexed automatically.')
        self.summary=tk.StringVar(value='0 files · index not built')
        self.build()

    def build(self):
        w=self.root;w.title('ScreenshotFinder — Local screenshot search');w.geometry('1120x735');w.minsize(890,660);w.configure(bg=BG)
        st=ttk.Style(w);st.theme_use('clam');st.configure('.',background=BG,foreground=TEXT,font=FONT,borderwidth=0)
        st.configure('TFrame',background=BG);st.configure('TLabel',background=BG,foreground=TEXT)
        st.configure('Muted.TLabel',foreground=MUTED);st.configure('Accent.TLabel',foreground=ACCENT)
        st.configure('TButton',background=PANEL,foreground=TEXT,padding=(11,7),bordercolor=EDGE,borderwidth=1)
        st.map('TButton',background=[('active','#334653'),('disabled','#181f27')],foreground=[('disabled','#71838e')])
        st.configure('Primary.TButton',background='#23655e',foreground='#fff');st.map('Primary.TButton',background=[('active','#347e75'),('disabled','#181f27')])
        for name in ('TEntry','TSpinbox'):
            st.configure(name,fieldbackground=PANEL,foreground=TEXT,insertcolor=TEXT,arrowcolor=MUTED,padding=6)
        st.configure('TCheckbutton',background=BG,foreground=TEXT,padding=4);st.map('TCheckbutton',background=[('active',BG)])
        st.configure('Treeview',background=PANEL,fieldbackground=PANEL,foreground=TEXT,rowheight=29,borderwidth=0)
        st.configure('Treeview.Heading',background=BG,foreground=MUTED,padding=6,font=('Segoe UI',9,'bold'));st.map('Treeview',background=[('selected','#36545b')],foreground=[('selected',TEXT)])
        st.configure('TScrollbar',background=EDGE,troughcolor=BG,arrowcolor=MUTED)
        st.configure('Horizontal.TProgressbar',troughcolor=PANEL,background=ACCENT)
        outer=ttk.Frame(w,padding=(18,15));outer.pack(fill='both',expand=True)
        outer.columnconfigure(0,weight=1);outer.rowconfigure(4,weight=1)
        head=ttk.Frame(outer);head.grid(row=0,column=0,sticky='ew')
        ttk.Label(head,text='ScreenshotFinder',font=('Segoe UI',24,'bold')).pack(side='left')
        ttk.Label(head,text='LOCAL  /  MEMORY ONLY',style='Accent.TLabel',font=('Segoe UI',10,'bold')).pack(side='right')
        ttk.Label(outer,text='Find saved screenshots by filename or optional local OCR text. No automatic scraping.',style='Muted.TLabel').grid(row=1,column=0,sticky='w',pady=(0,12))
        form=ttk.Frame(outer);form.grid(row=2,column=0,sticky='ew',pady=(0,9));form.columnconfigure(1,weight=1)
        ttk.Label(form,text='Folder',style='Muted.TLabel').grid(row=0,column=0,sticky='w',padx=(0,7))
        self.path_entry=ttk.Entry(form,textvariable=self.folder);self.path_entry.grid(row=0,column=1,sticky='ew')
        self.choose_btn=ttk.Button(form,text='Choose…',command=self.choose);self.choose_btn.grid(row=0,column=2,padx=(7,0))
        opts=ttk.Frame(form);opts.grid(row=1,column=0,columnspan=3,sticky='ew',pady=(5,0))
        self.ocr_btn=ttk.Checkbutton(opts,text='Local OCR (Tesseract)',variable=self.ocr);self.ocr_btn.pack(side='left')
        self.rec_btn=ttk.Checkbutton(opts,text='Include subfolders',variable=self.recursive);self.rec_btn.pack(side='left',padx=(7,0))
        ttk.Label(opts,text='OCR language:',style='Muted.TLabel').pack(side='left',padx=(10,3))
        self.lang_entry=ttk.Entry(opts,textvariable=self.language,width=9);self.lang_entry.pack(side='left')
        ttk.Label(opts,text='Max files:',style='Muted.TLabel').pack(side='left',padx=(10,3))
        self.cap=ttk.Spinbox(opts,from_=1,to=1000,textvariable=self.limit,width=5);self.cap.pack(side='left')
        self.clear_btn=ttk.Button(opts,text='Clear index',command=self.clear,state='disabled');self.clear_btn.pack(side='right')
        self.cancel_btn=ttk.Button(opts,text='Cancel',command=self.cancel,state='disabled');self.cancel_btn.pack(side='right',padx=5)
        self.build_btn=ttk.Button(opts,text='Build index',command=self.start,style='Primary.TButton');self.build_btn.pack(side='right',padx=5)
        search=ttk.Frame(outer);search.grid(row=3,column=0,sticky='ew',pady=(0,10));search.columnconfigure(1,weight=1)
        ttk.Label(search,text='Search',style='Accent.TLabel',font=('Segoe UI',11,'bold')).grid(row=0,column=0,sticky='w',padx=(0,7))
        self.query_entry=ttk.Entry(search,textvariable=self.query,state='disabled');self.query_entry.grid(row=0,column=1,sticky='ew');self.query_entry.bind('<Return>',lambda _:self.search())
        self.search_btn=ttk.Button(search,text='Find matches',command=self.search,style='Primary.TButton',state='disabled');self.search_btn.grid(row=0,column=2,padx=(7,0))
        self.clear_results_btn=ttk.Button(search,text='Hide results',command=lambda:self.hide_results(True),state='disabled');self.clear_results_btn.grid(row=0,column=3,padx=(7,0))
        body=ttk.Panedwindow(outer,orient='horizontal');body.grid(row=4,column=0,sticky='nsew')
        left=ttk.Frame(body);right=ttk.Frame(body,padding=(12,0,0,0));body.add(left,weight=2);body.add(right,weight=1)
        left.columnconfigure(0,weight=1);left.rowconfigure(1,weight=1)
        ttk.Label(left,text='QUERY RESULTS',style='Muted.TLabel',font=('Segoe UI',10,'bold')).grid(row=0,column=0,sticky='w',pady=(0,5))
        self.tree=ttk.Treeview(left,columns=('source',),show='tree headings',selectmode='browse',height=7)
        self.tree.heading('#0',text='File');self.tree.heading('source',text='Match')
        self.tree.column('#0',width=280,minwidth=150);self.tree.column('source',width=110,minwidth=90)
        self.tree.grid(row=1,column=0,sticky='nsew');ys=ttk.Scrollbar(left,orient='vertical',command=self.tree.yview);ys.grid(row=1,column=1,sticky='ns');self.tree.configure(yscrollcommand=ys.set)
        self.tree.bind('<<TreeviewSelect>>',self.select)
        right.columnconfigure(0,weight=1);right.rowconfigure(3,weight=1)
        ttk.Label(right,text='MATCH EXCERPT / PREVIEW',style='Muted.TLabel',font=('Segoe UI',10,'bold')).grid(row=0,column=0,sticky='w')
        self.snippet=tk.Text(right,width=32,height=4,wrap='word',background=PANEL,foreground=TEXT,relief='flat',padx=8,pady=8)
        self.snippet.grid(row=1,column=0,sticky='ew',pady=(5,7));self.snippet.configure(state='disabled')
        self.preview_btn=ttk.Button(right,text='Preview selected image',command=self.show_preview,state='disabled');self.preview_btn.grid(row=2,column=0,sticky='ew',pady=(0,5))
        self.canvas=tk.Canvas(right,width=190,height=100,background='#0a1118',highlightthickness=0);self.canvas.grid(row=3,column=0,sticky='nsew')
        self.canvas.bind('<Configure>',lambda _:self.clear_preview())
        ttk.Label(right,text='Only an explicit query reveals matching filenames or text excerpts. Preview requires a separate click.',style='Muted.TLabel',wraplength=280,justify='left').grid(row=4,column=0,sticky='ew',pady=(8,0))
        footer=ttk.Frame(outer);footer.grid(row=5,column=0,sticky='ew',pady=(10,0));footer.columnconfigure(0,weight=1)
        ttk.Label(footer,textvariable=self.summary,style='Accent.TLabel').grid(row=0,column=0,sticky='w')
        ttk.Label(footer,textvariable=self.status,style='Muted.TLabel',wraplength=900).grid(row=1,column=0,sticky='ew',pady=(3,0))
        self.progress=ttk.Progressbar(footer,mode='indeterminate',length=130);self.progress.grid(row=0,column=1,sticky='e')
        w.protocol('WM_DELETE_WINDOW',self.close)
        for value in (self.folder,self.ocr,self.recursive,self.language,self.limit):
            value.trace_add('write',self.settings_changed)

    def settings_changed(self,*_):
        if self.index is not None and not self.running:
            self.clear();self.status.set('Index settings changed. Build the index again before searching.')

    def choose(self):
        if self.running:return
        folder=filedialog.askdirectory()
        if folder:
            self.clear();self.folder.set(folder);self.status.set('Folder selected. Build index to start.')

    def clear_preview(self):
        self.photo=None;self.canvas.delete('all')

    def show_text(self,value):
        self.snippet.configure(state='normal');self.snippet.delete('1.0','end');self.snippet.insert('1.0',value);self.snippet.configure(state='disabled')

    def hide_results(self,clear_query=False):
        if clear_query:self.query.set('');self.status.set('Visible results and query hidden. Index remains in RAM.')
        for item in self.tree.get_children():self.tree.delete(item)
        self.matches={};self.show_text('');self.clear_preview();self.preview_btn.configure(state='disabled');self.clear_results_btn.configure(state='disabled')

    def clear(self):
        if self.running:return
        self.index=None;self.hide_results();self.query.set('');self.query_entry.configure(state='disabled');self.search_btn.configure(state='disabled');self.clear_btn.configure(state='disabled')
        self.summary.set('0 files · index not built');self.status.set('Index and results cleared from the app. No file was written.')

    def start(self):
        if self.running or self.closing:return
        if not self.folder.get().strip():messagebox.showwarning('Choose folder','Select a screenshot folder first.');return
        try:
            n=self.limit.get()
            if not 1<=n<=1000:raise ValueError()
        except (ValueError,tk.TclError):messagebox.showwarning('Invalid limit','Choose 1–1000 files.');return
        folder=Path(self.folder.get()).expanduser();use_ocr=self.ocr.get();lang=self.language.get().strip();recursive=self.recursive.get()
        self.clear();self.running=True;self.stop.clear()
        for w in (self.path_entry,self.choose_btn,self.ocr_btn,self.rec_btn,self.lang_entry,self.cap,self.build_btn,self.clear_btn):w.configure(state='disabled')
        self.cancel_btn.configure(state='normal');self.progress.start(18);self.status.set('Indexing selected folder locally…')
        def worker():
            try:
                idx=build_index(folder,ocr=use_ocr,language=lang,recursive=recursive,max_files=n,cancel=self.stop.is_set,progress=lambda counts:self.events.put(('progress',counts)))
                self.events.put(('done',idx))
            except Cancelled:self.events.put(('cancel',None))
            except Exception as exc:self.events.put(('error',str(exc)))
        self.worker=Thread(target=worker,daemon=True);self.worker.start();self.root.after(70,self.poll)

    def cancel(self):
        self.stop.set();self.cancel_btn.configure(state='disabled');self.status.set('Cancel requested; stopping local OCR and discarding partial index…')

    def poll(self):
        try:
            while True:
                kind,data=self.events.get_nowait()
                if kind=='progress':
                    if not self.stop.is_set():self.summary.set(f"{data['indexed_files']} files indexed · {data['ocr_completed']} OCR completed")
                    continue
                if self.closing:
                    self.running=False;self.root.destroy();return
                self.running=False;self.progress.stop();self.cancel_btn.configure(state='disabled')
                for w in (self.path_entry,self.choose_btn,self.ocr_btn,self.rec_btn,self.lang_entry,self.cap,self.build_btn):w.configure(state='normal')
                if kind=='done' and not self.stop.is_set():
                    self.index=data;s=data.stats();self.summary.set(f"{s['indexed_files']} files · {s['ocr_completed']} OCR · {sum(s['skipped'].values())} skipped tasks")
                    warning=' Safety limit reached; results may be incomplete.' if s['limited'] else ''
                    if self.ocr.get() and not s['ocr_completed']:warning+=' No OCR completed; verify installed OCR language or use filename search.'
                    self.status.set('Index ready in RAM. Enter an explicit query.'+warning)
                    self.query_entry.configure(state='normal');self.search_btn.configure(state='normal');self.clear_btn.configure(state='normal')
                else:
                    self.clear()
                    if kind=='error':messagebox.showwarning('Index unavailable',data);self.status.set('Index failed; no data saved.')
                    else:self.status.set('Cancelled; partial index discarded.')
                return
        except Empty:pass
        self.root.after(70,self.poll)

    def search(self):
        if self.index is None or self.running:return
        self.hide_results()
        try:matches=self.index.search(self.query.get(),limit=200)
        except ValueError as exc:messagebox.showwarning('Query',str(exc));return
        for i,m in enumerate(matches):
            key=str(i);self.matches[key]=m;self.tree.insert('','end',iid=key,text=_display_path(m.relative),values=(m.source,))
        self.clear_results_btn.configure(state='normal' if matches else 'disabled')
        self.status.set(f'{len(matches)} matches (up to 200 shown). Select a result to inspect its excerpt.')

    def select(self,_=None):
        self.clear_preview();s=self.tree.selection();m=self.matches.get(s[0]) if s else None
        self.show_text(m.snippet if m and m.snippet else 'Filename matched. No OCR excerpt is displayed.' if m else '')
        self.preview_btn.configure(state='normal' if m else 'disabled')

    def show_preview(self):
        s=self.tree.selection();m=self.matches.get(s[0]) if s else None
        if not m or self.index is None:return
        self.clear_preview()
        try:
            image=preview(self.index,m.relative);image.thumbnail((max(80,self.canvas.winfo_width()-16),max(80,self.canvas.winfo_height()-16)),Image.Resampling.LANCZOS)
            self.photo=ImageTk.PhotoImage(image);self.canvas.create_image(self.canvas.winfo_width()//2,self.canvas.winfo_height()//2,image=self.photo)
        except Exception:messagebox.showwarning('Preview unavailable','This image may be inaccessible, changed, too large, or unsupported. The filename match has been preserved.')

    def close(self):
        self.stop.set();self.index=None;self.matches={}
        if self.running:
            self.closing=True;self.root.withdraw()
            # Keep the event loop until the worker has killed/reaped any OCR
            # subprocess and returned. No orphaned OCR worker on normal close.
        else:self.root.destroy()


def launch(initial=None):
    try:w=tk.Tk()
    except tk.TclError as exc:raise RuntimeError(str(exc)) from exc
    Window(w,initial);w.mainloop();return 0

if __name__=='__main__':launch()

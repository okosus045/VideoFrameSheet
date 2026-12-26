"""Native desktop local-video still-frame sheet, with no player or audio path."""
from __future__ import annotations

from queue import Queue,Empty
from threading import Thread,Event
from pathlib import Path
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from PIL import Image,ImageTk
from videoframesheet import probe,build_sheet,export_png,even_times,explicit_times,display_time,Cancelled

BG='#101920';PANEL='#1d2a35';EDGE='#334657';TEXT='#e5edf1';MUTED='#9aadb8';ACCENT='#71d9ce';AMBER='#ffc46e'
FONT=('Segoe UI',10)


class Window:
    def __init__(self,root,initial=None):
        self.root=root;self.info=None;self.path=None;self.sheet=None;self.photo=None;self.kind=None;self.worker=None;self.closing=False
        self.events=Queue();self.stop=Event();self.resize_after=None
        self.mode=tk.StringVar(value='even');self.start=tk.StringVar(value='0');self.end=tk.StringVar(value='');self.custom=tk.StringVar(value='');self.count=tk.IntVar(value=8);self.cols=tk.IntVar(value=3)
        self.status=tk.StringVar(value='Choose a local video. No playback or audio extraction.')
        self.meta=tk.StringVar(value='No video selected')
        self.build()
        if initial:self.open(Path(initial))

    def build(self):
        w=self.root;w.title('VideoFrameSheet — Local still-frame contact sheet');w.geometry('1120x735');w.minsize(850,560);w.configure(bg=BG)
        st=ttk.Style(w);st.theme_use('clam');st.configure('.',background=BG,foreground=TEXT,font=FONT,borderwidth=0)
        st.configure('TFrame',background=BG);st.configure('TLabel',background=BG,foreground=TEXT)
        st.configure('Muted.TLabel',foreground=MUTED);st.configure('Accent.TLabel',foreground=ACCENT)
        st.configure('TButton',background=PANEL,foreground=TEXT,padding=(11,8),bordercolor=EDGE,borderwidth=1)
        st.map('TButton',background=[('active','#334653'),('disabled','#181f27')],foreground=[('disabled','#71838e')])
        st.configure('Primary.TButton',background='#23655e',foreground='#fff');st.map('Primary.TButton',background=[('active','#347e75'),('disabled','#181f27')])
        for name in ('TEntry','TSpinbox'):st.configure(name,fieldbackground=PANEL,foreground=TEXT,insertcolor=TEXT,arrowcolor=MUTED,padding=6)
        st.configure('TRadiobutton',background=BG,foreground=TEXT,padding=4);st.map('TRadiobutton',background=[('active',BG)])
        st.configure('Horizontal.TProgressbar',troughcolor=PANEL,background=ACCENT)
        outer=ttk.Frame(w,padding=(18,15));outer.pack(fill='both',expand=True)
        outer.columnconfigure(0,weight=1);outer.rowconfigure(5,weight=1)
        head=ttk.Frame(outer);head.grid(row=0,column=0,sticky='ew')
        ttk.Label(head,text='VideoFrameSheet',font=('Segoe UI',24,'bold')).pack(side='left')
        ttk.Label(head,text='LOCAL  /  VIDEO STILLS ONLY',style='Accent.TLabel',font=('Segoe UI',10,'bold')).pack(side='right')
        ttk.Label(outer,text='Choose a local video and create a compact sheet of up to twelve requested still frames.',style='Muted.TLabel').grid(row=1,column=0,sticky='w',pady=(0,12))
        files=ttk.Frame(outer);files.grid(row=2,column=0,sticky='ew',pady=(0,9));files.columnconfigure(1,weight=1)
        self.open_btn=ttk.Button(files,text='Choose video…',command=self.open);self.open_btn.grid(row=0,column=0,sticky='w',padx=(0,8))
        ttk.Label(files,textvariable=self.meta,style='Muted.TLabel',wraplength=650).grid(row=0,column=1,sticky='w')
        self.probe_btn=ttk.Button(files,text='Re-probe',command=self.reprobe,state='disabled');self.probe_btn.grid(row=0,column=2,padx=5)
        settings=ttk.Frame(outer);settings.grid(row=3,column=0,sticky='ew',pady=(0,7));settings.columnconfigure(1,weight=1);settings.columnconfigure(3,weight=1);settings.columnconfigure(5,weight=1)
        modes=ttk.Frame(settings);modes.grid(row=0,column=0,columnspan=6,sticky='ew')
        self.even_btn=ttk.Radiobutton(modes,text='Evenly spaced interval',variable=self.mode,value='even',command=self.mode_changed);self.even_btn.pack(side='left')
        self.custom_btn=ttk.Radiobutton(modes,text='Custom timestamps',variable=self.mode,value='custom',command=self.mode_changed);self.custom_btn.pack(side='left',padx=14)
        ttk.Label(settings,text='Start',style='Muted.TLabel').grid(row=1,column=0,sticky='w',padx=(0,5))
        self.start_entry=ttk.Entry(settings,textvariable=self.start,width=15);self.start_entry.grid(row=1,column=1,sticky='ew',padx=(0,12))
        ttk.Label(settings,text='End',style='Muted.TLabel').grid(row=1,column=2,sticky='w',padx=(0,5))
        self.end_entry=ttk.Entry(settings,textvariable=self.end,width=15);self.end_entry.grid(row=1,column=3,sticky='ew',padx=(0,12))
        ttk.Label(settings,text='Frames',style='Muted.TLabel').grid(row=1,column=4,sticky='w',padx=(0,5))
        self.frames_entry=ttk.Spinbox(settings,textvariable=self.count,from_=1,to=12,width=6);self.frames_entry.grid(row=1,column=5,sticky='ew')
        ttk.Label(settings,text='Custom times',style='Muted.TLabel').grid(row=2,column=0,sticky='w',pady=(6,0))
        self.custom_entry=ttk.Entry(settings,textvariable=self.custom);self.custom_entry.grid(row=2,column=1,columnspan=5,sticky='ew',pady=(6,0))
        ttk.Label(settings,text='Seconds, MM:SS or HH:MM:SS; separate custom times with commas.',style='Muted.TLabel').grid(row=3,column=0,columnspan=6,sticky='w',pady=(5,0))
        action=ttk.Frame(outer);action.grid(row=4,column=0,sticky='ew',pady=(0,9))
        ttk.Label(action,text='Columns:',style='Muted.TLabel').pack(side='left')
        self.cols_entry=ttk.Spinbox(action,textvariable=self.cols,from_=1,to=4,width=5);self.cols_entry.pack(side='left',padx=(5,10))
        self.render_btn=ttk.Button(action,text='Create still sheet',command=self.render,style='Primary.TButton',state='disabled');self.render_btn.pack(side='left')
        self.cancel_btn=ttk.Button(action,text='Cancel',command=self.cancel,state='disabled');self.cancel_btn.pack(side='left',padx=5)
        self.save_btn=ttk.Button(action,text='Export new PNG…',command=self.save,state='disabled');self.save_btn.pack(side='right')
        self.canvas=tk.Canvas(outer,width=300,height=160,background='#0a1118',highlightthickness=0);self.canvas.grid(row=5,column=0,sticky='nsew');self.canvas.bind('<Configure>',self.resize)
        ttk.Label(outer,text='Captions show requested seek times, not exact decoded frame presentation times. Only video stills are rendered; audio is never extracted or played.',style='Muted.TLabel',wraplength=950,justify='left').grid(row=6,column=0,sticky='ew',pady=(10,0))
        footer=ttk.Frame(outer);footer.grid(row=7,column=0,sticky='ew',pady=(10,0));footer.columnconfigure(0,weight=1)
        ttk.Label(footer,textvariable=self.status,style='Muted.TLabel',wraplength=900).grid(row=0,column=0,sticky='ew');self.progress=ttk.Progressbar(footer,mode='determinate',length=130,maximum=100);self.progress.grid(row=0,column=1,sticky='e')
        self.controls=[self.open_btn,self.probe_btn,self.even_btn,self.custom_btn,self.start_entry,self.end_entry,self.frames_entry,self.custom_entry,self.cols_entry,self.render_btn]
        for v in (self.start,self.end,self.custom,self.count,self.cols):v.trace_add('write',lambda *_:self.invalidate())
        self.mode_changed();w.protocol('WM_DELETE_WINDOW',self.close);w.bind('<Control-o>',lambda _:self.open());w.bind('<Control-s>',lambda _:self.save())

    def mode_changed(self):
        if self.kind:return
        even=self.mode.get()=='even'
        for x in (self.start_entry,self.end_entry,self.frames_entry):x.configure(state='normal' if even else 'disabled')
        self.custom_entry.configure(state='disabled' if even else 'normal');self.invalidate()

    def invalidate(self):
        if self.kind is not None:return
        self.sheet=None;self.save_btn.configure(state='disabled');self.draw()
        if self.info is not None:self.status.set('Sampling settings changed. Create a new still sheet.')

    def _begin(self,kind):
        self.kind=kind;self.stop=Event();self.progress.configure(value=0);self.cancel_btn.configure(state='normal');self.save_btn.configure(state='disabled')
        for w in self.controls:w.configure(state='disabled')

    def _finish(self):
        self.kind=None;self.progress.configure(value=0);self.cancel_btn.configure(state='disabled')
        for w in self.controls:w.configure(state='normal')
        even=self.mode.get()=='even'
        for x in (self.start_entry,self.end_entry,self.frames_entry):x.configure(state='normal' if even else 'disabled')
        self.custom_entry.configure(state='disabled' if even else 'normal')
        self.probe_btn.configure(state='normal' if self.path is not None else 'disabled')
        self.render_btn.configure(state='normal' if self.info is not None else 'disabled')
        self.save_btn.configure(state='normal' if self.sheet is not None else 'disabled')

    def open(self,path=None):
        if self.kind:return
        if path is None:
            name=filedialog.askopenfilename(filetypes=[('Local video','*.mp4 *.mov *.m4v *.mkv *.webm *.avi *.mpg *.mpeg *.ts *.m2ts'),('All files','*')]);
            if not name:return
            path=Path(name)
        self.path=path;self.reprobe()

    def reprobe(self):
        if self.kind or self.path is None:return
        self.info=None;self.sheet=None;self.draw();self._begin('probe');self.meta.set(f'{self.path.name} · checking local video…');self.status.set('Running installed FFprobe locally…')
        path=self.path;flag=self.stop
        def worker():
            try:result=probe(path,timeout=25,cancel=flag.is_set);self.events.put(('probed',result))
            except Cancelled:self.events.put(('cancel',None))
            except Exception as exc:self.events.put(('error',str(exc)))
        self.worker=Thread(target=worker,daemon=True);self.worker.start();self.root.after(70,self.poll)

    def render(self):
        if self.kind or self.info is None:return
        try:
            cols=self.cols.get()
            if not 1<=cols<=4:raise ValueError('Choose 1–4 columns')
            info=self.info
            if self.mode.get()=='custom':times=explicit_times(info.duration,self.custom.get())
            else:times=even_times(info.duration,self.count.get(),self.start.get().strip() or '0',self.end.get().strip() or None)
        except (ValueError,tk.TclError) as exc:messagebox.showwarning('Sampling settings',str(exc));return
        self.sheet=None;self.draw();self._begin('frames');self.status.set(f'Extracting {len(times)} local still frames (no audio)…');flag=self.stop
        def worker():
            try:
                sheet=build_sheet(info,times,cols,timeout=25,cancel=flag.is_set,progress=lambda a,b:self.events.put(('progress',100*a/b)))
                self.events.put(('sheet',(sheet,len(times))))
            except Cancelled:self.events.put(('cancel',None))
            except Exception as exc:self.events.put(('error',str(exc)))
        self.worker=Thread(target=worker,daemon=True);self.worker.start();self.root.after(70,self.poll)

    def save(self):
        if self.kind or self.sheet is None:return
        name=filedialog.asksaveasfilename(defaultextension='.png',initialfile='video-frame-sheet.png',filetypes=[('New RGB PNG','*.png')]);
        if not name:return
        self._begin('writing');self.status.set('Writing new PNG…');flag=self.stop;sheet=self.sheet
        def worker():
            try:
                if flag.is_set():raise Cancelled()
                export_png(sheet,Path(name));self.events.put(('saved',None))
            except Cancelled:self.events.put(('cancel',None))
            except Exception as exc:self.events.put(('error',str(exc)))
        self.worker=Thread(target=worker,daemon=True);self.worker.start();self.root.after(70,self.poll)

    def cancel(self):
        self.stop.set();self.cancel_btn.configure(state='disabled');self.status.set('Cancel requested. Stopping local video command…')

    def poll(self):
        try:
            while True:
                what,data=self.events.get_nowait()
                if what=='progress':
                    if not self.closing:self.progress.configure(value=data)
                    continue
                if self.closing:self.root.destroy();return
                if what=='probed' and not self.stop.is_set():
                    self.info=data;self.meta.set(f'{data.path.name} · {data.width}×{data.height} · {display_time(data.duration)} duration')
                    self.start.set('0');self.end.set('');self.custom.set('');self._finish();self.status.set('Video probed. Choose a range or explicit timestamps. No audio readout.')
                elif what=='sheet' and not self.stop.is_set():
                    self.sheet,count=data;self.draw();self._finish();self.status.set(f'{count} requested still frames ready. Export creates a new PNG; source untouched.')
                elif what=='saved':self._finish();self.status.set('New RGB PNG written. Video unchanged.')
                elif what=='error':
                    self._finish();messagebox.showwarning('Local video operation failed',data);self.status.set('Operation failed. Originals unchanged.')
                    if self.info is None:self.meta.set(f'{self.path.name if self.path else "Video"} · not probed')
                else:
                    self._finish();self.status.set('Cancelled. No partial still sheet saved.')
                    if self.info is None:self.meta.set(f'{self.path.name if self.path else "Video"} · not probed')
                return
        except Empty:pass
        self.root.after(70,self.poll)

    def resize(self,_):
        if self.resize_after is not None:self.root.after_cancel(self.resize_after)
        self.resize_after=self.root.after(100,self.resize_done)

    def resize_done(self):self.resize_after=None;self.draw()

    def draw(self):
        self.canvas.delete('all');self.photo=None
        if self.sheet is None:
            self.canvas.create_text(self.canvas.winfo_width()//2,self.canvas.winfo_height()//2,text='Create a still-frame sheet to preview',fill=MUTED,font=FONT);return
        copy=self.sheet.copy();copy.thumbnail((max(30,self.canvas.winfo_width()-20),max(30,self.canvas.winfo_height()-20)),Image.Resampling.LANCZOS)
        self.photo=ImageTk.PhotoImage(copy);self.canvas.create_image(self.canvas.winfo_width()//2,self.canvas.winfo_height()//2,image=self.photo)

    def close(self):
        self.closing=True;self.stop.set()
        if self.kind:self.root.withdraw()
        else:self.root.destroy()


def launch(initial=None):
    try:w=tk.Tk()
    except tk.TclError as exc:raise RuntimeError(str(exc)) from exc
    Window(w,initial);w.mainloop();return 0

if __name__=='__main__':launch()

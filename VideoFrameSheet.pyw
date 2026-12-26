"""Windows desktop launcher, requiring Python and Pillow."""
if __name__ == '__main__':
    try:
        from videoframesheet_gui import launch
        launch()
    except ImportError as exc:
        from tkinter import Tk,messagebox
        root=Tk();root.withdraw();messagebox.showerror('VideoFrameSheet',f'Could not start: {exc}\nInstall requirements.txt first.');root.destroy()

"""Local Windows photo utility. All processing stays on this computer."""
from __future__ import annotations

import json
import os
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, ttk

from PIL import Image, ImageTk
from photo_core import (PRESETS_MM, crop_box, load_photo, output_dimensions,
                        replace_background, sample_background, save_jpeg, save_photo)


class PhotoTool:
    def __init__(self, root):
        self.root = root
        root.title("证件照换底 · 本地离线")
        root.geometry("1180x880")
        root.minsize(980, 740)
        root.configure(bg="#f4f7fb")
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.original = self.preview = self.result = None
        self.path = None
        self.source = (70, 150, 220)
        self.target = (255, 255, 255)
        self.strokes = []
        self.current_stroke = None
        self.mode = tk.StringVar(value="sample")
        self.tolerance = tk.DoubleVar(value=68)
        self.edge = tk.DoubleVar(value=2)
        self.brush = tk.DoubleVar(value=25)
        self.show_original = tk.BooleanVar(value=False)
        self.limit = tk.StringVar(value="1 MB 以内")
        self.format = tk.StringVar(value="JPG")
        self.spec = tk.StringVar(value="保留原比例 / 自动尺寸")
        self.custom_width = tk.StringVar(value="25")
        self.custom_height = tk.StringVar(value="35")
        self.dpi = tk.StringVar(value="300")
        self.fit = tk.StringVar(value="居中裁切")
        self.custom_kb = tk.StringVar(value="1000")
        self.status = tk.StringVar(value="先打开一张纯色背景照片")
        self.revision = 0
        self.debounce = None
        self.closed = False
        self.transform = None
        self.tk_image = None
        self._build_ui()
        root.protocol("WM_DELETE_WINDOW", self.close)

    def _build_ui(self):
        style = ttk.Style()
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("TFrame", background="#f4f7fb")
        style.configure("TLabel", background="#f4f7fb", foreground="#243247", font=("Microsoft YaHei UI", 10))
        style.configure("TButton", font=("Microsoft YaHei UI", 10), padding=(10, 7))
        style.configure("Accent.TButton", background="#2563eb", foreground="white")
        style.map("Accent.TButton", background=[("active", "#1d4ed8")])
        style.configure("TCheckbutton", background="#f4f7fb", font=("Microsoft YaHei UI", 10))
        style.configure("TRadiobutton", background="#f4f7fb", font=("Microsoft YaHei UI", 10))
        header = ttk.Frame(self.root, padding=(24, 18, 24, 12))
        header.pack(fill="x")
        ttk.Label(header, text="证件照换底", font=("Microsoft YaHei UI", 21, "bold")).pack(side="left")
        ttk.Label(header, text="本地处理  ·  无需联网  ·  无水印", foreground="#526477").pack(side="right")
        body = ttk.Frame(self.root, padding=(20, 0, 20, 12))
        body.pack(fill="both", expand=True)
        sidebar = ttk.Frame(body,width=300,padding=(0,0,14,0))
        sidebar.pack(side="left",fill="y")
        sidebar.pack_propagate(False)
        scroll_holder = ttk.Frame(sidebar)
        scroll_holder.pack(fill="both",expand=True)
        options = tk.Canvas(scroll_holder,bg="#f4f7fb",highlightthickness=0,width=265)
        scrollbar = ttk.Scrollbar(scroll_holder,orient="vertical",command=options.yview)
        scrollbar.pack(side="right",fill="y")
        options.pack(side="left",fill="both",expand=True)
        options.configure(yscrollcommand=scrollbar.set)
        panel = ttk.Frame(options,padding=(0,0,5,4))
        window = options.create_window((0,0),window=panel,anchor="nw")
        panel.bind("<Configure>",lambda _:options.configure(scrollregion=options.bbox("all")))
        options.bind("<Configure>",lambda e:options.itemconfigure(window,width=e.width))
        def wheel(event):
            widget = self.root.winfo_containing(event.x_root,event.y_root)
            if widget and str(widget).startswith(str(sidebar)):
                options.yview_scroll(-int(event.delta/120),"units")
        self.root.bind_all("<MouseWheel>",wheel)
        ttk.Button(panel, text="①  打开照片", style="Accent.TButton", command=self.open_photo).pack(fill="x")
        self.file_label = ttk.Label(panel, text="支持 JPG、PNG、WebP、BMP", foreground="#65758a", wraplength=235)
        self.file_label.pack(anchor="w", pady=(7, 14))
        ttk.Label(panel, text="②  选择新背景", font=("Microsoft YaHei UI", 11, "bold")).pack(anchor="w")
        swatches = ttk.Frame(panel)
        swatches.pack(fill="x", pady=(8, 5))
        for name, color in (("白底", (255,255,255)), ("蓝底", (67,142,219)), ("红底", (215,48,48))):
            tk.Button(swatches, text=name, bg="#%02x%02x%02x" % color,
                      fg="#263347" if color == (255,255,255) else "white", relief="flat", bd=1,
                      font=("Microsoft YaHei UI", 10), cursor="hand2", padx=12, pady=7,
                      command=lambda c=color: self.set_target(c)).pack(side="left", padx=(0, 5))
        ttk.Button(panel, text="自选颜色…", command=self.custom_color).pack(fill="x", pady=(2, 6))
        self.color_label = ttk.Label(panel, text="原底色：自动识别  →  新背景：#FFFFFF", font=("Microsoft YaHei UI", 9), wraplength=235)
        self.color_label.pack(anchor="w", pady=(0, 12))
        ttk.Label(panel, text="③  调整效果", font=("Microsoft YaHei UI", 11, "bold")).pack(anchor="w")
        self.tolerance_label = ttk.Label(panel, text="换底范围：68")
        self.tolerance_label.pack(anchor="w", pady=(6, 0))
        ttk.Scale(panel, from_=15, to=140, variable=self.tolerance,
                  command=lambda _: self.settings_changed()).pack(fill="x")
        self.edge_label = ttk.Label(panel, text="发丝边缘：2")
        self.edge_label.pack(anchor="w", pady=(4, 0))
        ttk.Scale(panel, from_=0, to=4, variable=self.edge,
                  command=lambda _: self.settings_changed()).pack(fill="x")
        ttk.Label(panel, text="背景有残留就调大范围；衣服被误去掉就调小。", foreground="#65758a", wraplength=230,
                  font=("Microsoft YaHei UI", 9)).pack(anchor="w", pady=(3, 10))
        tools = ttk.Frame(panel)
        tools.pack(fill="x")
        for label, value in (("取底色", "sample"), ("保留人物", "keep"), ("去背景", "remove")):
            ttk.Radiobutton(tools, text=label, variable=self.mode, value=value).pack(anchor="w", pady=1)
        ttk.Label(panel, text="点击背景取色；选画笔后在照片上拖动修补。", foreground="#65758a", wraplength=230,
                  font=("Microsoft YaHei UI", 9)).pack(anchor="w", pady=(4, 3))
        brush_row = ttk.Frame(panel)
        brush_row.pack(fill="x")
        ttk.Label(brush_row, text="笔刷").pack(side="left")
        ttk.Scale(brush_row, from_=5, to=80, variable=self.brush).pack(side="left", fill="x", expand=True)
        undo = ttk.Frame(panel)
        undo.pack(fill="x", pady=(5, 9))
        ttk.Button(undo, text="撤销一笔", command=self.undo).pack(side="left", fill="x", expand=True)
        ttk.Button(undo, text="重置修补", command=self.reset_strokes).pack(side="left", padx=(5,0), fill="x", expand=True)
        ttk.Label(panel, text="④  图片格式与尺寸", font=("Microsoft YaHei UI", 11, "bold")).pack(anchor="w", pady=(1, 6))
        format_box = ttk.Combobox(panel,textvariable=self.format,state="readonly",values=("JPG","PNG","WebP"))
        format_box.pack(fill="x",pady=(0,5))
        format_box.bind("<<ComboboxSelected>>",lambda _:self.geometry_changed())
        size_box = ttk.Combobox(panel,textvariable=self.spec,state="readonly",
                               values=("保留原比例 / 自动尺寸",*PRESETS_MM,"自定义毫米","自定义像素"))
        size_box.pack(fill="x",pady=(0,5))
        size_box.bind("<<ComboboxSelected>>",lambda _:self.preset_changed())
        dimensions = ttk.Frame(panel)
        dimensions.pack(fill="x",pady=(0,5))
        self.width_entry = ttk.Entry(dimensions,textvariable=self.custom_width,width=7,state="disabled")
        self.width_entry.pack(side="left")
        ttk.Label(dimensions,text=" × ").pack(side="left")
        self.height_entry = ttk.Entry(dimensions,textvariable=self.custom_height,width=7,state="disabled")
        self.height_entry.pack(side="left")
        self.unit_label = ttk.Label(dimensions,text=" mm")
        self.unit_label.pack(side="left")
        dpi_row = ttk.Frame(panel)
        dpi_row.pack(fill="x",pady=(0,5))
        ttk.Label(dpi_row,text="打印 DPI：").pack(side="left")
        ttk.Entry(dpi_row,textvariable=self.dpi,width=8).pack(side="left")
        ttk.Label(dpi_row,text="（默认 300）",foreground="#65758a").pack(side="left")
        fit_box = ttk.Combobox(panel,textvariable=self.fit,state="readonly",values=("居中裁切","完整保留（留边）"))
        fit_box.pack(fill="x",pady=(0,5))
        fit_box.bind("<<ComboboxSelected>>",lambda _:self.geometry_changed())
        self.geometry_label = ttk.Label(panel,text="输出原比例，优先保留原像素",foreground="#526477",wraplength=245,
                                        font=("Microsoft YaHei UI",9))
        self.geometry_label.pack(anchor="w",pady=(0,8))
        for variable in (self.custom_width,self.custom_height,self.dpi):
            variable.trace_add("write",lambda *_:self.geometry_changed())
        ttk.Label(panel,text="文件大小上限").pack(anchor="w",pady=(0,4))
        ttk.Combobox(panel, textvariable=self.limit, state="readonly",
                     values=("1 MB 以内", "500 KB 以内", "200 KB 以内","自定义 KB","不限文件大小")).pack(fill="x", pady=(0,5))
        kb_row = ttk.Frame(panel)
        kb_row.pack(fill="x",pady=(0,5))
        ttk.Label(kb_row,text="自定义上限：").pack(side="left")
        ttk.Entry(kb_row,textvariable=self.custom_kb,width=8).pack(side="left")
        ttk.Label(kb_row,text=" KB").pack(side="left")
        ttk.Label(panel,text="PNG 无损保存，过大时会提示，不会偷偷更改指定尺寸。",foreground="#65758a",wraplength=245,
                  font=("Microsoft YaHei UI",9)).pack(anchor="w",pady=(0,6))
        self.save_button = ttk.Button(sidebar, text="导出照片…", style="Accent.TButton", command=self.export, state="disabled")
        self.save_button.pack(fill="x", pady=(10, 0))
        preview_panel = ttk.Frame(body)
        preview_panel.pack(side="left", fill="both", expand=True)
        toolbar = ttk.Frame(preview_panel)
        toolbar.pack(fill="x", pady=(0, 8))
        ttk.Label(toolbar, text="照片预览", font=("Microsoft YaHei UI", 11, "bold")).pack(side="left")
        ttk.Checkbutton(toolbar, text="查看原图", variable=self.show_original, command=self.draw_preview).pack(side="right")
        self.canvas = tk.Canvas(preview_panel, bg="#e6ebf2", highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _: self.draw_preview())
        self.canvas.bind("<ButtonPress-1>", self.pointer_down)
        self.canvas.bind("<B1-Motion>", self.pointer_drag)
        self.canvas.bind("<ButtonRelease-1>", self.pointer_up)
        self.canvas.bind("<Motion>", self.pointer_move)
        self.canvas.bind("<Leave>", lambda _: self.canvas.delete("cursor"))
        ttk.Label(self.root, textvariable=self.status, padding=(22, 8), foreground="#526477").pack(fill="x")

    def _hex(self, color):
        return "#%02X%02X%02X" % tuple(color)

    def update_color_label(self):
        self.color_label.configure(text=f"原底色：{self._hex(self.source)}\n新背景：{self._hex(self.target)}")

    def open_photo(self):
        path = filedialog.askopenfilename(title="选择证件照", filetypes=[("照片", "*.jpg *.jpeg *.png *.webp *.bmp *.tif *.tiff"), ("所有文件", "*.*")])
        if path:
            self.load_path(path)

    def load_path(self, path):
        try:
            image = load_photo(path)
        except Exception as exc:
            messagebox.showerror("无法打开照片", str(exc))
            return
        self.path = Path(path)
        self.original = image
        self.preview = image.copy()
        self.preview.thumbnail((1100, 1100), Image.Resampling.LANCZOS)
        self.result = None
        self.source = sample_background(image)
        self.strokes = []
        self.show_original.set(False)
        self.file_label.configure(text=f"{self.path.name}\n{image.width} × {image.height} 像素")
        self.update_color_label()
        self.save_button.configure(state="normal")
        self.request_render()

    def set_target(self, color):
        self.target = tuple(int(v) for v in color)
        self.update_color_label()
        self.request_render()

    def custom_color(self):
        color, _ = colorchooser.askcolor(color=self._hex(self.target), title="选择新背景色")
        if color:
            self.set_target(color)

    def settings_changed(self):
        self.tolerance_label.configure(text=f"换底范围：{self.tolerance.get():.0f}")
        self.edge_label.configure(text=f"发丝边缘：{self.edge.get():.1f}")
        self.request_render()

    def preset_changed(self):
        spec = self.spec.get()
        custom = spec in ("自定义毫米","自定义像素")
        for entry in (self.width_entry,self.height_entry):
            entry.configure(state="normal" if custom else "disabled")
        if spec in PRESETS_MM:
            w,h = PRESETS_MM[spec]
            self.custom_width.set(str(w))
            self.custom_height.set(str(h))
        elif spec == "自定义像素":
            self.custom_width.set("295")
            self.custom_height.set("413")
        self.unit_label.configure(text=" px" if spec == "自定义像素" else " mm")
        self.geometry_changed()

    def dimensions(self):
        return output_dimensions(self.spec.get(),self.custom_width.get(),self.custom_height.get(),self.dpi.get())

    def geometry_changed(self):
        try:
            size,dpi = self.dimensions()
            text = (f"输出 {size[0]} × {size[1]} 像素 · {dpi} DPI\n蓝框为居中裁切范围" if size
                    else "输出原比例，文件过大时可适当缩小")
            if self.format.get() == "PNG":
                text += "\nPNG 使用无损保存"
            self.geometry_label.configure(text=text)
        except (ValueError,OverflowError):
            self.geometry_label.configure(text="请填写有效尺寸和 DPI")
        self.draw_preview()

    def flat_strokes(self):
        return [point for stroke in self.strokes for point in stroke]

    def request_render(self):
        if self.original is None:
            return
        self.revision += 1
        if self.debounce:
            self.root.after_cancel(self.debounce)
        self.debounce = self.root.after(180, self.render)

    def render(self):
        self.debounce = None
        revision = self.revision
        args = (self.preview.copy(), self.source, self.target,
                self.tolerance.get(), self.edge.get(), self.flat_strokes())
        self.status.set("正在更新预览…")
        def work():
            try:
                image, fraction = replace_background(*args)
                self._deliver(lambda: self.render_done(revision, image, fraction))
            except Exception as exc:
                text = str(exc)
                self._deliver(lambda: self.status.set("处理失败：" + text))
        self.pool.submit(work)

    def _deliver(self, callback):
        if not self.closed:
            try:
                self.root.after(0, callback)
            except (RuntimeError, tk.TclError):
                pass

    def render_done(self, revision, image, fraction):
        if revision != self.revision:
            return
        self.result = image
        if fraction < .01:
            self.status.set("没有识别到大面积背景。请选“取底色”，点击照片背景，或调大换底范围。")
        elif fraction > .88:
            self.status.set("换底范围较大。请检查人物与衣服，必要时调小范围或用“保留人物”修补。")
        else:
            self.status.set("预览已更新 · 原比例和五官保持不变 · 导出时按文件大小限制自动压缩")
        self.draw_preview()

    def draw_preview(self):
        self.canvas.delete("all")
        image = self.preview if self.show_original.get() or self.result is None else self.result
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if image is None:
            self.canvas.create_text(w/2, h/2, text="打开照片后，在这里预览换底效果\n\n适合蓝、红、白等纯色背景", fill="#65758a",
                                    font=("Microsoft YaHei UI", 13), justify="center")
            return
        scale = min(max(1,w-24)/image.width, max(1,h-24)/image.height)
        nw, nh = max(1,round(image.width*scale)), max(1,round(image.height*scale))
        self.tk_image = ImageTk.PhotoImage(image.resize((nw, nh), Image.Resampling.LANCZOS))
        x, y = (w-nw)/2, (h-nh)/2
        self.canvas.create_image(x, y, anchor="nw", image=self.tk_image)
        self.transform = (x, y, nw, nh)
        try:
            target_size,_ = self.dimensions()
            if target_size and self.fit.get() == "居中裁切":
                left,top,right,bottom = crop_box(image.size,target_size)
                self.canvas.create_rectangle(x+left/image.width*nw,y+top/image.height*nh,
                                             x+right/image.width*nw,y+bottom/image.height*nh,
                                             outline="#2563eb",width=2)
        except (ValueError,OverflowError):
            pass

    def normalized(self, event):
        if self.original is None or not self.transform:
            return None
        x, y, w, h = self.transform
        nx, ny = (event.x-x)/w, (event.y-y)/h
        if 0 <= nx < 1 and 0 <= ny < 1:
            return nx, ny
        return None

    def pointer_down(self, event):
        point = self.normalized(event)
        if point is None:
            return
        if self.mode.get() == "sample":
            x, y = point
            px, py = int(x*self.original.width), int(y*self.original.height)
            area = self.original.crop((max(0,px-3),max(0,py-3),min(self.original.width,px+4),min(self.original.height,py+4)))
            from PIL import ImageStat
            self.source = tuple(int(v) for v in ImageStat.Stat(area).median)
            self.update_color_label()
            self.request_render()
        else:
            self.current_stroke = []
            self.strokes.append(self.current_stroke)
            self.pointer_drag(event)

    def pointer_drag(self, event):
        point = self.normalized(event)
        if point is None or self.current_stroke is None:
            return
        radius = self.brush.get() / max(self.transform[2:]) / 2
        x, y = point
        self.current_stroke.append((x,y,radius,self.mode.get()))
        self.pointer_move(event)
        self.request_render()

    def pointer_up(self, _):
        self.current_stroke = None

    def pointer_move(self, event):
        self.canvas.delete("cursor")
        if self.mode.get() != "sample" and self.normalized(event) is not None:
            r = self.brush.get()/2
            color = "#00a86b" if self.mode.get() == "keep" else "#e85d5d"
            self.canvas.create_oval(event.x-r,event.y-r,event.x+r,event.y+r,outline=color,width=2,tags="cursor")

    def undo(self):
        if self.strokes:
            self.strokes.pop()
            self.request_render()

    def reset_strokes(self):
        self.strokes = []
        self.request_render()

    def export(self):
        if self.original is None:
            return
        target_name = { (255,255,255): "白底", (67,142,219): "蓝底", (215,48,48): "红底" }.get(self.target,"换底")
        fmt = self.format.get()
        extension = {"JPG":".jpg","PNG":".png","WebP":".webp"}[fmt]
        try:
            target_size,dpi = self.dimensions()
            limits = {"1 MB 以内":1_000_000,"500 KB 以内":500_000,"200 KB 以内":200_000,"不限文件大小":0}
            limit = int(float(self.custom_kb.get())*1000) if self.limit.get() == "自定义 KB" else limits[self.limit.get()]
            if self.limit.get() == "自定义 KB" and limit < 10_000:
                raise ValueError("文件大小上限至少为 10 KB")
        except (ValueError,OverflowError) as exc:
            messagebox.showwarning("请检查导出设置",str(exc))
            return
        path = filedialog.asksaveasfilename(title="保存换底照片", defaultextension=extension,filetypes=[(fmt+" 照片","*"+extension)],
                                          initialfile=self.path.stem+"_"+target_name+extension)
        if not path:
            return
        if Path(path).resolve() == self.path.resolve():
            messagebox.showwarning("请保留原图", "请选择不同的文件名，避免覆盖原始照片。")
            return
        if Path(path).suffix.lower() != extension:
            messagebox.showwarning("格式与扩展名不一致",f"当前选择 {fmt}，请使用 {extension} 后缀保存。")
            return
        args = (self.original.copy(),self.source,self.target,self.tolerance.get(),self.edge.get(),self.flat_strokes())
        fit,fill = self.fit.get(),self.target
        self.save_button.configure(state="disabled")
        self.status.set("正在导出高清照片并检查实际文件大小…")
        def work():
            try:
                image, _ = replace_background(*args)
                info = save_photo(image,path,fmt,limit,target_size,dpi,fit,fill)
                self._deliver(lambda: self.export_done(info))
            except Exception as exc:
                text = str(exc)
                def show_error():
                    self.save_button.configure(state="normal")
                    self.status.set("导出失败："+text)
                    messagebox.showerror("导出失败",text)
                self._deliver(show_error)
        self.pool.submit(work)

    def export_done(self, info):
        self.save_button.configure(state="normal")
        self.status.set(f"已导出：{info['width']} × {info['height']} 像素，{info['bytes']/1000:.1f} KB")
        messagebox.showinfo("导出成功", f"照片已保存\n\n{info['path']}\n\n{info['width']} × {info['height']} 像素\n实际大小：{info['bytes']:,} 字节\n未添加水印。")

    def close(self):
        self.closed = True
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()


def main():
    root = tk.Tk()
    if len(sys.argv) >= 3 and sys.argv[1] == "--self-check":
        root.withdraw()
        app = PhotoTool(root)
        report_path = Path(sys.argv[2]).resolve()
        results = []
        cases = iter((("JPG",".jpg"),("PNG",".png"),("WebP",".webp")))
        app.original = Image.new("RGB",(240,300),(65,140,220))
        app.preview = app.original.copy()
        app.path = report_path.with_name("synthetic-input.jpg")
        app.source = (65,140,220)
        app.spec.set("一寸 25×35 mm")
        app.preset_changed()
        app.limit.set("200 KB 以内")
        destination = [None]
        def fail(title,text):
            report_path.write_text(json.dumps({"ok":False,"error":str(title)+": "+str(text)},ensure_ascii=False),encoding="utf-8")
            app.close()
        def next_case(*_):
            if destination[0] is not None:
                with Image.open(destination[0]) as decoded:
                    results.append({"format":decoded.format,"size":list(decoded.size),
                                    "bytes":destination[0].stat().st_size})
                if results[-1]["size"] != [295,413] or results[-1]["bytes"] >= 200_000:
                    fail("验证失败",str(results[-1]))
                    return
            try:
                fmt,extension = next(cases)
            except StopIteration:
                report_path.write_text(json.dumps({"ok":True,"tk":root.tk.call("info","patchlevel"),
                    "gui_export_checks":results},ensure_ascii=False,indent=2),encoding="utf-8")
                app.close()
                return
            destination[0] = report_path.with_suffix(extension)
            app.format.set(fmt)
            app.export()
        filedialog.asksaveasfilename = lambda **_: str(destination[0])
        messagebox.showinfo = lambda *_: root.after(0,next_case)
        messagebox.showerror = fail
        messagebox.showwarning = fail
        root.after(10,next_case)
        root.after(30_000,lambda:fail("超时","界面导出未完成"))
        root.mainloop()
        return
    app = PhotoTool(root)
    if len(sys.argv) > 1 and Path(sys.argv[1]).is_file():
        root.after(100,lambda:app.load_path(sys.argv[1]))
    root.mainloop()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        messagebox.showerror("程序异常",traceback.format_exc())

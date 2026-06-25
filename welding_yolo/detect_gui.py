"""焊缝缺陷检测系统桌面 GUI 应用"""
import sys
import os
import cv2
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk
import numpy as np
from ultralytics import YOLO
from utils.visualize import draw_yolo_seg_result, CLASS_NAMES, CLASS_NAMES_CN
from models.model_manager import ModelManager

# 真正的缺陷类别（排除焊缝=3，焊缝只是定位参考）
DEFECT_CLASSES = [i for i in range(19) if i != 3]  # 0-2, 4-18，不包括焊缝


class ThumbnailFrame(ttk.Frame):
    """缩略图网格容器 - 纵向滚动"""
    THUMB_WIDTH = 120
    THUMB_HEIGHT = 90
    COLS = 10  # 每行显示数量
    
    def __init__(self, parent, on_select=None, **kwargs):
        super().__init__(parent, **kwargs)
        self.on_select = on_select
        self.thumbnails = []
        self.selected_index = -1
        
        # 创建Canvas和纵向滚动条
        self.canvas = tk.Canvas(self, bg='#1e1e2e', highlightthickness=0)
        self.scrollbar_y = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar_y.set)
        
        self.scrollbar_y.pack(side=tk.RIGHT, fill=tk.Y)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        # 创建内部框架
        self.inner_frame = ttk.Frame(self.canvas)
        self.canvas_window = self.canvas.create_window((0, 0), window=self.inner_frame, anchor=tk.NW)
        
        # 绑定事件
        self.inner_frame.bind('<Configure>', self._on_frame_configure)
        self.canvas.bind('<Configure>', self._on_canvas_configure)
        
        # 绑定鼠标滚轮（纵向滚动）
        self.canvas.bind('<MouseWheel>', self._on_mousewheel)
        
    def _on_frame_configure(self, event=None):
        """更新滚动区域"""
        self.canvas.configure(scrollregion=self.canvas.bbox('all'))
        
    def _on_canvas_configure(self, event):
        """Canvas大小变化时调整内部框架"""
        self.canvas.itemconfig(self.canvas_window, width=event.width)
        
    def _on_mousewheel(self, event):
        """鼠标滚轮纵向滚动"""
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        
    def clear(self):
        for widget in self.inner_frame.winfo_children():
            widget.destroy()
        self.thumbnails.clear()
        self.selected_index = -1
        
    def add_thumbnail(self, image_path, result_image, defect_count=0):
        """添加一个缩略图"""
        try:
            idx = len(self.thumbnails)
            row = idx // self.COLS
            col = idx % self.COLS
            
            # 加载并裁剪图片为正方形
            pil_img = Image.open(image_path).convert('RGB')
            w, h = pil_img.size
            size = min(w, h)
            left = (w - size) // 2
            top = (h - size) // 2
            pil_img = pil_img.crop((left, top, left + size, top + size))
            pil_img = pil_img.resize((self.THUMB_WIDTH - 4, self.THUMB_HEIGHT - 4), Image.Resampling.LANCZOS)
            tk_img = ImageTk.PhotoImage(pil_img)
            
            # 创建容器
            frame = tk.Frame(self.inner_frame, bg='#2a2a3e', relief=tk.RAISED, bd=1)
            frame.grid(row=row, column=col, padx=4, pady=4)
            
            # 图片
            img_label = tk.Label(frame, image=tk_img, bg='#2a2a3e')
            img_label.pack(pady=(4, 0))
            
            # 标签 - 初始状态为待检测
            status_label = tk.Label(frame, text="待检测", bg='#6c7086', fg='#1e1e2e',
                                   font=('微软雅黑', 8), pady=2)
            status_label.pack(fill=tk.X, padx=2, pady=(0, 2))
            
            info = {
                'path': image_path,
                'result_image': result_image,
                'tk_img': tk_img,
                'defect_count': defect_count,
                'result': None,
                'frame': frame,
                'label': status_label
            }
            self.thumbnails.append(info)
            
            # 点击事件
            for widget in [frame, img_label]:
                widget.bind('<Button-1>', lambda e, i=idx: self._select_thumbnail(i))
            
            return idx
        except Exception as e:
            print(f"添加缩略图失败: {e}")
            return -1
    
    def _select_thumbnail(self, idx):
        """选中缩略图"""
        if 0 <= self.selected_index < len(self.thumbnails):
            old = self.thumbnails[self.selected_index]
            old['frame'].configure(bg='#2a2a3e', relief=tk.RAISED)
            
        self.selected_index = idx
        info = self.thumbnails[idx]
        info['frame'].configure(bg='#45475a', relief=tk.SUNKEN)
        
        if self.on_select:
            self.on_select(info)
    
    def update_thumbnail(self, idx, defect_count, result_img, result):
        """更新缩略图状态"""
        if 0 <= idx < len(self.thumbnails):
            info = self.thumbnails[idx]
            info['defect_count'] = defect_count
            info['result_image'] = result_img
            info['result'] = result
            
            if defect_count > 0:
                info['label'].configure(text=f"缺陷:{defect_count}", bg='#f38ba8')
            else:
                info['label'].configure(text="无缺陷", bg='#a6e3a1')


class ImageViewer(tk.Toplevel):
    """图片查看器窗口"""
    def __init__(self, parent, image, title="图片查看"):
        super().__init__(parent)
        self.title(title)
        self.geometry("1200x900")
        self.image = image
        
        # 创建画布
        self.canvas = tk.Canvas(self, bg='#1e1e2e', highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        
        # 缩放相关
        self.scale = 1.0
        self.min_scale = 0.1
        self.max_scale = 5.0
        
        # 显示图片
        self.tk_img = None
        self.img_id = None
        self.show_image()
        
        # 绑定事件
        self.canvas.bind('<MouseWheel>', self.on_wheel)
        self.canvas.bind('<Button-3>', self.on_right_click)
        self.canvas.bind('<Double-Button-1>', self.on_double_click)
        self.canvas.bind('<Button-2>', self.on_pan_start)
        self.canvas.bind('<B2-Motion>', self.on_pan)
        
        # 拖动
        self.canvas.bind('<Button-1>', self.on_drag_start)
        self.canvas.bind('<B1-Motion>', self.on_drag)
        
    def show_image(self):
        """显示图片"""
        self.canvas.delete('all')
        
        img_rgb = cv2.cvtColor(self.image, cv2.COLOR_BGR2RGB)
        pil_img = Image.fromarray(img_rgb)
        
        new_w = int(pil_img.width * self.scale)
        new_h = int(pil_img.height * self.scale)
        pil_img = pil_img.resize((new_w, new_h), Image.Resampling.LANCZOS)
        
        self.tk_img = ImageTk.PhotoImage(pil_img)
        
        canvas_w = self.canvas.winfo_width() or 800
        canvas_h = self.canvas.winfo_height() or 600
        
        x = max(0, (canvas_w - new_w) // 2)
        y = max(0, (canvas_h - new_h) // 2)
        
        self.img_id = self.canvas.create_image(x, y, image=self.tk_img, anchor=tk.NW)
        
        # 缩放提示
        self.canvas.create_text(canvas_w // 2, 30, text=f"缩放: {self.scale:.1f}x | 滚轮缩放 | 双击全屏 | 右键保存",
                              fill='#89b4fa', font=('微软雅黑', 10), tags='hint')
    
    def on_wheel(self, event):
        """鼠标滚轮缩放"""
        delta = event.delta / 1200
        new_scale = self.scale + delta
        if self.min_scale <= new_scale <= self.max_scale:
            self.scale = new_scale
            self.show_image()
    
    def on_double_click(self, event):
        """双击重置或最大化"""
        if abs(self.scale - 1.0) < 0.1:
            # 重置为适合窗口大小
            canvas_w = self.canvas.winfo_width()
            canvas_h = self.canvas.winfo_height()
            img_h, img_w = self.image.shape[:2]
            self.scale = min(canvas_w / img_w, canvas_h / img_h) * 0.95
        else:
            self.scale = 1.0
        self.show_image()
    
    def on_right_click(self, event):
        """右键菜单"""
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="保存图片", command=self.save_image)
        menu.add_command(label="重置缩放", command=lambda: (setattr(self, 'scale', 1.0), self.show_image()))
        menu.tk_popup(event.x_root, event.y_root)
    
    def save_image(self):
        """保存图片"""
        path = filedialog.asksaveasfilename(
            title="保存图片",
            filetypes=[("JPEG图片", "*.jpg"), ("PNG图片", "*.png")],
            defaultextension=".jpg"
        )
        if path:
            cv2.imwrite(path, self.image)
            messagebox.showinfo("成功", f"已保存到:\n{path}")
    
    def on_pan_start(self, event):
        self.canvas.scan_mark(event.x, event.y)
    
    def on_pan(self, event):
        self.canvas.scan_dragto(event.x, event.y, gain=1)
    
    def on_drag_start(self, event):
        self._drag_start_x = event.x
        self._drag_start_y = event.y
    
    def on_drag(self, event):
        if hasattr(self, '_drag_start_x'):
            dx = event.x - self._drag_start_x
            dy = event.y - self._drag_start_y
            self.canvas.move('all', dx, dy)
            self._drag_start_x = event.x
            self._drag_start_y = event.y


class WeldDefectDetector:
    """焊缝缺陷检测 GUI 应用"""
    
    def __init__(self, root):
        self.root = root
        self.root.title("焊缝缺陷检测系统")
        self.root.geometry("1600x900")
        self.root.minsize(1400, 800)
        
        self.current_folder = None
        self.image_files = []
        self.selected_index = -1
        self.conf_threshold = tk.DoubleVar(value=0.15)
        self.model = None
        self.model_manager = ModelManager()  # 模型管理器
        self.tk_images = {}
        self.video_path = tk.StringVar()
        self.video_interval = tk.IntVar(value=5)
        self.video_frames_dir = None  # 临时存储视频提取的帧
        self.filter_var = tk.StringVar(value='all')  # 筛选变量: all, has_defect, no_defect
        self.all_thumbnails_data = []  # 保存所有缩略图数据，用于筛选
        
        self._create_style()
        self._create_widgets()
        self._load_model()

    def _create_style(self):
        """创建样式"""
        style = ttk.Style()
        style.theme_use('clam')
        
        style.configure('TFrame', background='#1e1e2e')
        style.configure('TLabelframe', background='#1e1e2e', bordercolor='#3d3d5c')
        style.configure('TLabelframe.Label', background='#1e1e2e', foreground='#cdd6f4', font=('微软雅黑', 10))
        style.configure('TLabel', background='#1e1e2e', foreground='#cdd6f4', font=('微软雅黑', 9))
        
        style.configure('TButton', background='#45475a', foreground='#cdd6f4',
                        borderwidth=1, focusthickness=0, padding=10, font=('微软雅黑', 9))
        style.map('TButton', background=[('active', '#585b70')])
        
        style.configure('Primary.TButton', background='#89b4fa', foreground='#1e1e2e',
                        font=('微软雅黑', 9, 'bold'), borderwidth=0, padding=(20, 10))
        style.map('Primary.TButton', background=[('active', '#74c7ec')])
        
        style.configure('Toolbar.TFrame', background='#181825')
        style.configure('TScale', background='#1e1e2e', troughcolor='#313244')
        
        self.root.configure(bg='#1e1e2e')

    def _create_widgets(self):
        # 标题栏
        title_bar = ttk.Frame(self.root, style='Toolbar.TFrame', padding=(20, 12, 20, 8))
        title_bar.pack(fill=tk.X)
        
        tk.Label(title_bar, text="焊缝缺陷检测系统", bg='#181825',
                fg='#89b4fa', font=('微软雅黑', 16, 'bold')).pack(side=tk.LEFT)
        
        self.model_label = tk.Label(title_bar, text="YOLO11n-seg", bg='#181825', fg='#a6adc8', font=('微软雅黑', 9))
        self.model_label.pack(side=tk.RIGHT)
        
        # 工具栏
        toolbar = ttk.Frame(self.root, style='Toolbar.TFrame', padding=(20, 8, 20, 8))
        toolbar.pack(fill=tk.X)
        
        ttk.Separator(self.root, orient=tk.HORIZONTAL).pack(fill=tk.X, padx=8)
        
        btn_frame = ttk.Frame(toolbar, style='Toolbar.TFrame')
        btn_frame.pack(side=tk.LEFT)
        
        ttk.Button(btn_frame, text="📁 选择图片", command=self.open_images).pack(side=tk.LEFT, padx=4)
        ttk.Button(btn_frame, text="📂 选择文件夹", command=self.open_folder).pack(side=tk.LEFT, padx=4)
        
        ttk.Separator(btn_frame, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)
        
        ttk.Label(btn_frame, text="视频:").pack(side=tk.LEFT, padx=(0, 4))
        ttk.Entry(btn_frame, textvariable=self.video_path, width=25).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text="上传视频", command=self.browse_video_file, width=6).pack(side=tk.LEFT, padx=2)
        
        ttk.Label(btn_frame, text="间隔(秒):").pack(side=tk.LEFT, padx=(12, 4))
        ttk.Spinbox(btn_frame, from_=1, to=300, textvariable=self.video_interval, width=5).pack(side=tk.LEFT, padx=2)
        
        self.extract_btn = ttk.Button(btn_frame, text="🎬 提取帧", command=self.extract_frames_from_video)
        self.extract_btn.pack(side=tk.LEFT, padx=4)
        
        self.batch_detect_btn = ttk.Button(btn_frame, text="🔄 批量检测", command=self.batch_detect)
        self.batch_detect_btn.pack(side=tk.LEFT, padx=4)
        
        self.save_all_btn = ttk.Button(btn_frame, text="💾 保存所有结果", command=self.save_all_results)
        self.save_all_btn.pack(side=tk.LEFT, padx=4)
        
        self.folder_label = tk.Label(toolbar, text="未选择文件夹", bg='#181825', fg='#6c7086', 
                                     font=('微软雅黑', 9), anchor=tk.W)
        self.folder_label.pack(side=tk.LEFT, padx=20)
        
        # 置信度
        conf_frame = ttk.Frame(toolbar, style='Toolbar.TFrame')
        conf_frame.pack(side=tk.RIGHT)
        
        # 模型切换
        self.current_version = tk.StringVar()
        self.model_combo = ttk.Combobox(conf_frame, textvariable=self.current_version,
                                        values=self.model_manager.list_versions(),
                                        state='readonly', width=8)
        self.model_combo.pack(side=tk.LEFT, padx=(0, 8))
        self.model_combo.bind('<<ComboboxSelected>>', self._on_model_change)
        
        ttk.Label(conf_frame, text="模型:").pack(side=tk.LEFT, padx=(0, 4))
        
        ttk.Separator(conf_frame, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)
        
        ttk.Label(conf_frame, text="置信度阈值:").pack(side=tk.LEFT, padx=(0, 8))
        self.conf_slider = ttk.Scale(conf_frame, from_=0.05, to=0.95, variable=self.conf_threshold,
                                     command=self.on_conf_change, orient=tk.HORIZONTAL, length=200)
        self.conf_slider.pack(side=tk.LEFT, padx=4)
        self.conf_label = ttk.Label(conf_frame, text="0.15", width=5)
        self.conf_label.pack(side=tk.LEFT)
        
        # 主内容区
        main_frame = ttk.Frame(self.root, padding=(8, 8, 8, 8))
        main_frame.pack(fill=tk.BOTH, expand=True)
        
        # 上方 - 图片列表（横向长条）
        top_panel = ttk.LabelFrame(main_frame, text=" 图片列表 ", padding=4)
        top_panel.pack(side=tk.TOP, fill=tk.X, pady=(0, 8))
        
        # 筛选区域
        filter_frame = ttk.Frame(top_panel)
        filter_frame.pack(fill=tk.X, padx=4, pady=(0, 4))
        
        ttk.Label(filter_frame, text="筛选:").pack(side=tk.LEFT, padx=(0, 8))
        filter_combo = ttk.Combobox(filter_frame, textvariable=self.filter_var, 
                                   values=['全部', '有缺陷', '无缺陷'], 
                                   state='readonly', width=12)
        filter_combo.pack(side=tk.LEFT)
        self.filter_combo = filter_combo
        
        ttk.Button(filter_frame, text="应用筛选", command=self.apply_filter).pack(side=tk.LEFT, padx=8)
        
        self.thumbnail_frame = ThumbnailFrame(top_panel, on_select=self.on_thumbnail_select)
        self.thumbnail_frame.pack(fill=tk.X, expand=True, padx=4, pady=4)
        
        # 下方 - 原始图片和检测结果（左右分布）
        bottom_frame = ttk.Frame(main_frame)
        bottom_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        
        left_panel = ttk.LabelFrame(bottom_frame, text=" 原始图片 ", padding=4)
        left_panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 4))
        
        self.original_canvas = tk.Canvas(left_panel, bg='#11111b', highlightthickness=0)
        self.original_canvas.pack(fill=tk.BOTH, expand=True)
        
        right_panel = ttk.LabelFrame(bottom_frame, text=" 检测结果 ", padding=4)
        right_panel.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(4, 0))
        
        self.result_canvas = tk.Canvas(right_panel, bg='#11111b', highlightthickness=0)
        self.result_canvas.pack(fill=tk.BOTH, expand=True)
        
        # 检测结果统计区域
        stats_panel = ttk.Frame(right_panel, padding=(8, 4, 8, 4), style='Toolbar.TFrame')
        stats_panel.pack(fill=tk.X, side=tk.BOTTOM)
        
        # 统计标签容器
        self.defect_stats_frame = ttk.Frame(stats_panel)
        self.defect_stats_frame.pack(fill=tk.X)
        
        # 各类别统计标签（初始化为空）
        self.defect_stat_labels = {}
        for cls_id in DEFECT_CLASSES:
            name = CLASS_NAMES_CN.get(cls_id, CLASS_NAMES[cls_id])
            lbl = tk.Label(self.defect_stats_frame, text=f"{name}: 0",
                          bg='#181825', fg='#cdd6f4', font=('微软雅黑', 10, 'bold'),
                          padx=12, pady=2)
            lbl.pack(side=tk.LEFT, padx=4)
            self.defect_stat_labels[cls_id] = lbl

        # 焊缝单独显示（不计入缺陷）
        self.weld_line_label = tk.Label(self.defect_stats_frame, text="焊缝: 0",
                                        bg='#181825', fg='#fab387', font=('微软雅黑', 10, 'bold'),
                                        padx=12, pady=2)
        self.weld_line_label.pack(side=tk.LEFT, padx=4)

        # 总数标签（不包括焊缝）
        self.total_stat_label = tk.Label(stats_panel, text="总计: 0",
                                        bg='#181825', fg='#89b4fa', font=('微软雅黑', 10, 'bold'),
                                        pady=4)
        self.total_stat_label.pack(fill=tk.X, pady=(4, 0))
        
        # 统计栏
        stats_frame = ttk.Frame(self.root, style='Toolbar.TFrame', padding=(20, 6, 20, 8))
        stats_frame.pack(fill=tk.X, side=tk.BOTTOM)
        
        self.stats_label = tk.Label(stats_frame, text="就绪 — 请选择文件夹开始检测",
                                    bg='#181825', fg='#a6adc8', font=('微软雅黑', 9), anchor=tk.W)
        self.stats_label.pack(fill=tk.X)
        
        # 状态栏
        status_bar = ttk.Frame(self.root, style='Toolbar.TFrame', padding=(20, 6, 20, 10))
        status_bar.pack(fill=tk.X, side=tk.BOTTOM)
        
        self.status_bar = tk.Label(status_bar, text="就绪", bg='#11111b',
                                   fg='#6c7086', font=('微软雅黑', 8), anchor=tk.W)
        self.status_bar.pack(fill=tk.X)
        
        # 绑定缩放事件
        self.original_canvas.bind('<Configure>', lambda e: self._redisplay())
        self.result_canvas.bind('<Configure>', lambda e: self._redisplay())
        self.original_canvas.bind('<Double-Button-1>', lambda e: self.open_viewer(self.original_canvas, 'original'))
        self.result_canvas.bind('<Double-Button-1>', lambda e: self.open_viewer(self.result_canvas, 'result'))
        self.original_canvas.bind('<Button-3>', lambda e: self.open_viewer(self.original_canvas, 'original'))
        self.result_canvas.bind('<Button-3>', lambda e: self.open_viewer(self.result_canvas, 'result'))

    def open_viewer(self, canvas, key):
        """打开图片查看器"""
        if key in self.tk_images:
            # 从显示的tk_image反推原始numpy数组
            if key == 'original' and 0 <= self.selected_index < len(self.thumbnail_frame.thumbnails):
                img_path = self.thumbnail_frame.thumbnails[self.selected_index]['path']
                image = cv2.imread(img_path)
            elif key == 'result' and 0 <= self.selected_index < len(self.thumbnail_frame.thumbnails):
                image = self.thumbnail_frame.thumbnails[self.selected_index]['result_image']
            else:
                return
            
            if image is not None:
                title = "原始图片" if key == 'original' else "检测结果"
                ImageViewer(self.root, image.copy(), title)

    def on_conf_change(self, value):
        self.conf_label.config(text=f"{float(value):.2f}")

    def open_images(self):
        """选择多张图片"""
        files = filedialog.askopenfilenames(
            title="选择图片",
            filetypes=[
                ("图片文件", "*.jpg *.jpeg *.png *.bmp *.webp *.JPG *.JPEG *.PNG *.BMP *.WEBP"),
                ("所有文件", "*.*")
            ]
        )
        if not files:
            return
        
        self.current_folder = None
        self.folder_label.config(text=f"📁 已选择 {len(files)} 张图片")
        
        self.image_files = list(files)
        
        # 显示缩略图
        self.thumbnail_frame.clear()
        self.all_thumbnails_data = []  # 重置保存的数据
        for img_path in self.image_files:
            self.thumbnail_frame.add_thumbnail(img_path, None, 0)
            self.all_thumbnails_data.append({
                'path': img_path,
                'result_image': None,
                'defect_count': 0,
                'result': None
            })
        
        self.stats_label.config(text=f"已加载 {len(self.image_files)} 张图片，点击「批量检测」开始")
        self.status_bar.config(text=f"已加载 {len(self.image_files)} 张图片")

    def open_folder(self):
        """打开文件夹"""
        folder = filedialog.askdirectory(title="选择包含图片的文件夹")
        if not folder:
            return
        
        self.current_folder = folder
        self.folder_label.config(text=f"📁 {folder}")
        
        # 查找图片（支持更多格式）
        self.image_files = []
        image_exts = ['.jpg', '.jpeg', '.png', '.bmp', '.webp', '.JPG', '.JPEG', '.PNG', '.BMP', '.WEBP', '.tif', '.tiff']
        try:
            for f in os.listdir(folder):
                ext = os.path.splitext(f)[1]
                if ext in image_exts:
                    self.image_files.append(os.path.join(folder, f))
        except Exception as e:
            messagebox.showerror("错误", f"读取文件夹失败: {str(e)}")
            return
        
        if not self.image_files:
            messagebox.showwarning("警告", "文件夹中没有找到图片文件")
            return
        
        # 显示缩略图
        self.thumbnail_frame.clear()
        self.all_thumbnails_data = []  # 重置保存的数据
        for img_path in self.image_files:
            self.thumbnail_frame.add_thumbnail(img_path, None, 0)
            self.all_thumbnails_data.append({
                'path': img_path,
                'result_image': None,
                'defect_count': 0,
                'result': None
            })
        
        self.stats_label.config(text=f"已加载 {len(self.image_files)} 张图片，点击「批量检测」开始")
        self.status_bar.config(text=f"已加载 {len(self.image_files)} 张图片")

    def browse_video_file(self):
        """浏览视频文件"""
        video_file = filedialog.askopenfilename(
            title="选择视频文件",
            filetypes=[("视频文件", "*.mp4 *.avi *.mov *.mkv *.flv *.wmv"), ("所有文件", "*.*")]
        )
        if video_file:
            self.video_path.set(video_file)

    def extract_frames_from_video(self):
        """从视频中提取帧"""
        video_path = self.video_path.get().strip()
        if not video_path:
            messagebox.showwarning("警告", "请先选择视频文件")
            return
        
        if not os.path.exists(video_path):
            messagebox.showerror("错误", f"视频文件不存在: {video_path}")
            return
        
        interval = self.video_interval.get()
        if interval <= 0:
            messagebox.showwarning("警告", "间隔时间必须大于0")
            return
        
        # 创建临时目录存储帧
        import tempfile
        temp_dir = tempfile.mkdtemp(prefix="welding_frames_")
        self.video_frames_dir = temp_dir
        
        try:
            cap = cv2.VideoCapture(video_path)
            if not cap.isOpened():
                messagebox.showerror("错误", f"无法打开视频文件: {video_path}")
                return
            
            fps = cap.get(cv2.CAP_PROP_FPS)
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            duration = total_frames / fps if fps > 0 else 0
            
            if duration <= 0:
                messagebox.showerror("错误", "视频时长无效")
                cap.release()
                return
            
            # 计算提取的帧数
            num_frames = max(1, int(duration / interval))
            
            self.status_bar.config(text=f"正在提取视频帧... FPS={fps:.1f}, 时长={duration:.1f}秒")
            self.root.update_idletasks()
            
            extracted_files = []
            current_time = 0.0
            
            while current_time < duration:
                frame_idx = int(current_time * fps)
                cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
                
                ret, frame = cap.read()
                if not ret:
                    break
                
                # 保存帧图片
                frame_filename = f"frame_{len(extracted_files):04d}_{int(current_time)}s.jpg"
                frame_path = os.path.join(temp_dir, frame_filename)
                
                frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                pil_img = Image.fromarray(frame_rgb)
                pil_img.save(frame_path, 'JPEG')
                
                extracted_files.append(frame_path)
                current_time += interval
            
            cap.release()
            
            if not extracted_files:
                messagebox.showwarning("警告", "未能提取任何帧")
                return
            
            # 加载提取的帧到图片列表
            self.image_files = extracted_files
            self.current_folder = None  # 视频模式，没有固定文件夹
            self.folder_label.config(text=f"🎬 视频帧 ({len(extracted_files)}张)")
            
            # 显示缩略图
            self.thumbnail_frame.clear()
            self.all_thumbnails_data = []  # 重置保存的数据
            for img_path in self.image_files:
                self.thumbnail_frame.add_thumbnail(img_path, None, 0)
                self.all_thumbnails_data.append({
                    'path': img_path,
                    'result_image': None,
                    'defect_count': 0,
                    'result': None
                })
            
            self.stats_label.config(text=f"已从视频提取 {len(extracted_files)} 张图片，间隔={interval}秒，点击「批量检测」开始")
            self.status_bar.config(text=f"视频帧提取完成: {len(extracted_files)} 张")
            
        except Exception as e:
            messagebox.showerror("错误", f"提取视频帧失败: {str(e)}")

    def apply_filter(self):
        """应用筛选条件"""
        filter_type = self.filter_var.get()
        
        # 从保存的完整数据中筛选，而不是从当前显示的缩略图中
        if filter_type == '全部':
            filtered = self.all_thumbnails_data
        elif filter_type == '有缺陷':
            filtered = [t for t in self.all_thumbnails_data if t['defect_count'] > 0]
        else:  # '无缺陷'
            filtered = [t for t in self.all_thumbnails_data if t['defect_count'] == 0]
        
        # 重新加载缩略图
        self.thumbnail_frame.clear()
        for thumb_data in filtered:
            idx = self.thumbnail_frame.add_thumbnail(
                thumb_data['path'], 
                thumb_data['result_image'], 
                thumb_data['defect_count']
            )
            # 更新检测结果和标签状态
            if idx >= 0:
                self.thumbnail_frame.thumbnails[idx]['result'] = thumb_data['result']
                if thumb_data['result'] is not None:
                    self.thumbnail_frame.update_thumbnail(
                        idx, 
                        thumb_data['defect_count'], 
                        thumb_data['result_image'], 
                        thumb_data['result']
                    )
        
        self.status_bar.config(text=f"筛选显示: {len(filtered)} 张图片")

    def on_thumbnail_select(self, info):
        """缩略图选中回调"""
        idx = self.thumbnail_frame.thumbnails.index(info)
        self.selected_index = idx
        
        # 显示原图
        original_img = cv2.imread(info['path'])
        if original_img is not None:
            self.show_image(self.original_canvas, original_img)
        
        # 显示结果
        if info['result_image'] is not None:
            self.show_image(self.result_canvas, info['result_image'])
            self.update_stats(info)
        else:
            self.result_canvas.delete("all")
            self.stats_label.config(text="该图片尚未检测")

    def batch_detect(self):
        """批量检测"""
        if not self.image_files or self.model is None:
            return
        
        self.status_bar.config(text="正在批量检测...")
        self.root.update_idletasks()
        
        total = len(self.image_files)
        detected = 0
        total_defects = 0
        total_weld_lines = 0  # 焊缝数量单独统计
        folder_stats = {}
        
        for idx, img_path in enumerate(self.image_files):
            self.status_bar.config(text=f"正在检测 {idx + 1}/{total}...")
            self.root.update_idletasks()
            
            try:
                original_img = cv2.imread(img_path)
                if original_img is None:
                    continue
                
                results = self.model(original_img, conf=self.conf_threshold.get(), verbose=False)
                result = results[0]
                result_img = draw_yolo_seg_result(original_img.copy(), result,
                                                conf_threshold=self.conf_threshold.get())
                
                # 统计真正的缺陷（排除焊缝=3）
                defect_count = 0
                defect_stats = {}
                weld_line_count = 0  # 焊缝单独统计
                if result.boxes is not None:
                    for i in range(len(result.boxes)):
                        cls_id = int(result.boxes.cls[i])
                        if cls_id == 3:  # 焊缝单独统计
                            weld_line_count += 1
                        elif cls_id in DEFECT_CLASSES:
                            defect_count += 1
                            defect_stats[cls_id] = defect_stats.get(cls_id, 0) + 1

                total_defects += defect_count
                total_weld_lines += weld_line_count  # 累计焊缝数量
                detected += 1

                # 统计时也排除焊缝，焊缝单独统计
                if result.boxes is not None and len(result.boxes) > 0:
                    for i in range(len(result.boxes)):
                        cls_id = int(result.boxes.cls[i])
                        if cls_id in DEFECT_CLASSES:
                            folder_stats[cls_id] = folder_stats.get(cls_id, 0) + 1
                        elif cls_id == 3:  # 焊缝
                            folder_stats[3] = folder_stats.get(3, 0) + 1
                
                # 更新缩略图
                self.thumbnail_frame.update_thumbnail(idx, defect_count, result_img, result)
                
                # 同时更新保存的数据
                if idx < len(self.all_thumbnails_data):
                    self.all_thumbnails_data[idx]['result_image'] = result_img
                    self.all_thumbnails_data[idx]['defect_count'] = defect_count
                    self.all_thumbnails_data[idx]['result'] = result
                
                # 选中第一张
                if idx == 0:
                    self.thumbnail_frame._select_thumbnail(0)
                
            except Exception as e:
                print(f"检测失败 {img_path}: {e}")
        
        # 统计信息
        stats_text = f"检测完成: {detected} 张图片 | 共 {total_defects} 个缺陷（不含焊缝）"
        # 先显示焊缝
        weld_count = folder_stats.get(3, 0)
        if weld_count > 0:
            stats_text += f" | 焊缝: {weld_count}"
        # 再显示其他缺陷
        for cls_id, count in sorted(folder_stats.items()):
            if cls_id != 3:  # 排除焊缝
                name = CLASS_NAMES_CN.get(cls_id, CLASS_NAMES[cls_id])
                stats_text += f" | {name}: {count}"
        
        self.stats_label.config(text=stats_text)
        self.status_bar.config(text=f"批量检测完成: {detected}/{total} 张图片")

    def update_stats(self, info):
        """更新统计信息"""
        # 重置右侧面板的统计标签
        for cls_id in DEFECT_CLASSES:
            if cls_id in self.defect_stat_labels:
                name = CLASS_NAMES_CN.get(cls_id, CLASS_NAMES[cls_id])
                self.defect_stat_labels[cls_id].config(text=f"{name}: 0", fg='#6c7086')
        self.weld_line_label.config(text="焊缝: 0", fg='#6c7086')  # 重置焊缝
        self.total_stat_label.config(text="总计: 0", fg='#6c7086')
        
        if info['defect_count'] == 0:
            self.stats_label.config(text=f"{os.path.basename(info['path'])} - 无缺陷")
            return
        
        result = info.get('result')
        if result and result.boxes is not None:
            count_map = {}
            weld_line_count = 0  # 焊缝单独统计
            total_conf = 0
            for i in range(len(result.boxes)):
                cls_id = int(result.boxes.cls[i])
                conf = float(result.boxes.conf[i])
                if cls_id == 3:  # 焊缝
                    weld_line_count += 1
                elif cls_id in DEFECT_CLASSES:
                    count_map[cls_id] = count_map.get(cls_id, 0) + 1
                    total_conf += conf

            if not count_map and weld_line_count == 0:
                self.stats_label.config(text=f"{os.path.basename(info['path'])} - 无缺陷")
                return

            # 更新右侧面板的统计标签
            total_count = 0
            for cls_id in DEFECT_CLASSES:
                name = CLASS_NAMES_CN.get(cls_id, CLASS_NAMES[cls_id])
                count = count_map.get(cls_id, 0)
                total_count += count
                color = '#a6e3a1' if count > 0 else '#6c7086'
                self.defect_stat_labels[cls_id].config(text=f"{name}: {count}", fg=color)
            # 更新焊缝标签
            weld_color = '#fab387' if weld_line_count > 0 else '#6c7086'
            self.weld_line_label.config(text=f"焊缝: {weld_line_count}", fg=weld_color)
            self.total_stat_label.config(text=f"总计: {total_count}", fg='#89b4fa')
            
            avg_conf = total_conf / len(result.boxes) if result.boxes is not None else 0
            stats_text = f"{os.path.basename(info['path'])} - 检测到 {info['defect_count']} 个缺陷 | "
            for cls_id, count in sorted(count_map.items()):
                name = CLASS_NAMES_CN.get(cls_id, CLASS_NAMES[cls_id])
                stats_text += f"{name}: {count} | "
            stats_text += f"平均置信度: {avg_conf:.2f}"
            self.stats_label.config(text=stats_text)
        else:
            self.stats_label.config(text=f"{os.path.basename(info['path'])} - 检测到 {info['defect_count']} 个缺陷")

    def save_all_results(self):
        """保存所有检测结果"""
        thumbnails = self.thumbnail_frame.thumbnails
        if not thumbnails or all(t['result_image'] is None for t in thumbnails):
            messagebox.showwarning("警告", "没有可保存的检测结果")
            return
        
        save_dir = filedialog.askdirectory(title="选择保存位置")
        if not save_dir:
            return
        
        output_dir = os.path.join(save_dir, "检测结果")
        os.makedirs(output_dir, exist_ok=True)
        
        saved = 0
        for info in thumbnails:
            if info['result_image'] is not None:
                try:
                    name, _ = os.path.splitext(os.path.basename(info['path']))
                    output_path = os.path.join(output_dir, f"{name}_result.jpg")
                    cv2.imwrite(output_path, info['result_image'])
                    saved += 1
                except Exception as e:
                    print(f"保存失败: {e}")
        
        messagebox.showinfo("成功", f"已保存 {saved} 张结果到:\n{output_dir}")

    def show_image(self, canvas, image):
        """在画布上显示图片"""
        canvas.delete("all")
        img_rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        pil_img = Image.fromarray(img_rgb)
        
        canvas_width = canvas.winfo_width() or 400
        canvas_height = canvas.winfo_height() or 300
        
        img_w, img_h = pil_img.size
        scale = min(canvas_width / img_w, canvas_height / img_h)
        new_w = int(img_w * scale)
        new_h = int(img_h * scale)
        
        pil_img = pil_img.resize((new_w, new_h), Image.Resampling.LANCZOS)
        tk_img = ImageTk.PhotoImage(pil_img)
        
        key = 'original' if canvas == self.original_canvas else 'result'
        self.tk_images[key] = tk_img
        
        x = (canvas_width - new_w) // 2
        y = (canvas_height - new_h) // 2
        canvas.create_image(x, y, image=tk_img, anchor=tk.NW)

    def _redisplay(self):
        """窗口大小变化时重新显示"""
        if 0 <= self.selected_index < len(self.thumbnail_frame.thumbnails):
            info = self.thumbnail_frame.thumbnails[self.selected_index]
            self.on_thumbnail_select(info)

    def _on_model_change(self, event=None):
        """切换模型版本"""
        version = self.current_version.get()
        if not version:
            return
        
        try:
            model_path = self.model_manager.get_model_path(version)
            if model_path and os.path.exists(model_path):
                self.model = YOLO(model_path)
                self.status_bar.config(text=f"已切换到模型: {version}")
                self.model_label.config(text=f"YOLO11n-seg | {version}")
                
                # 清除之前的检测结果
                self.thumbnail_frame.clear()
                self.all_thumbnails_data = []
                self.result_canvas.delete("all")
                self.original_canvas.delete("all")
                
                messagebox.showinfo("成功", f"已切换到模型: {version}\n请重新加载图片进行检测")
            else:
                messagebox.showerror("错误", f"模型文件不存在: {model_path}")
        except Exception as e:
            messagebox.showerror("错误", f"切换模型失败: {str(e)}")

    def _load_model(self):
        """加载模型"""
        try:
            # 使用 ModelManager 加载默认版本的模型
            model_path = self.model_manager.get_default_path()
            version = self.model_manager.get_default_version()
            
            if model_path and os.path.exists(model_path):
                self.model = YOLO(model_path)
                # 设置下拉框当前值
                self.current_version.set(version)
                self.status_bar.config(text=f"模型已加载: {version} | {os.path.basename(model_path)}")
                self.model_label.config(text=f"YOLO11n-seg | {version}")
            else:
                # 回退到旧逻辑
                base_dir = os.path.dirname(os.path.abspath(__file__))
                model_paths = [
                    os.path.join(base_dir, "weights", "best.pt"),
                    os.path.join(base_dir, "runs", "segment", "runs", "segment", "weld_defect_20260525_093811", "weights", "best.pt"),
                    os.path.join(base_dir, "yolo11n-seg.pt"),
                ]
                for path in model_paths:
                    if os.path.exists(path):
                        self.model = YOLO(path)
                        self.status_bar.config(text=f"模型已加载: {os.path.basename(path)}")
                        self.model_label.config(text=f"YOLO11n-seg | {os.path.basename(path)}")
                        self.current_version.set("v1")
                        return
                
                path = filedialog.askopenfilename(title="请选择 YOLO 模型文件", filetypes=[("YOLO 模型", "*.pt")])
                if path and os.path.exists(path):
                    self.model = YOLO(path)
                    self.status_bar.config(text=f"模型已加载: {os.path.basename(path)}")
                    self.current_version.set("custom")
        except Exception as e:
            messagebox.showerror("错误", f"加载模型失败: {str(e)}")


if __name__ == "__main__":
    root = tk.Tk()
    app = WeldDefectDetector(root)
    root.mainloop()

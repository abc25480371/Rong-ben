"""容本安装程序"""
import os, sys, shutil, ctypes, subprocess, threading
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

APP_NAME = "容本"
APP_VERSION = "1.0"

def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except:
        return False

def create_shortcut(lnk_path, target):
    ps = f'''
    $ws = New-Object -ComObject WScript.Shell
    $s = $ws.CreateShortcut("{lnk_path}")
    $s.TargetPath = "{target}"
    $s.IconLocation = "{target},0"
    $s.Description = "容本 - 密码本"
    $s.Save()
    '''
    subprocess.run(["powershell", "-Command", ps], capture_output=True)

class Installer:
    def __init__(self, root):
        self.root = root
        self.root.title(f"安装 {APP_NAME}")
        self.root.geometry("520x420")
        self.root.resizable(False, False)
        self.root.configure(bg="#ffffff")

        self.root.update_idletasks()
        w, h = 520, 420
        x = (self.root.winfo_screenwidth() - w) // 2
        y = (self.root.winfo_screenheight() - h) // 2
        self.root.geometry(f"{w}x{h}+{x}+{y}")

        self.primary = "#0d9488"
        self.primary_light = "#ccfbf1"
        self.gray_bg = "#f7f8fa"
        self.gray_text = "#666"

        # 顶部横幅
        top = tk.Frame(root, bg=self.primary, height=80)
        top.pack(fill="x")
        top.pack_propagate(False)
        tk.Label(top, text=APP_NAME, font=("Microsoft YaHei UI", 18, "bold"),
                 bg=self.primary, fg="white").pack(side="left", padx=30)
        tk.Label(top, text=f"v{APP_VERSION}", font=("Microsoft YaHei UI", 11),
                 bg=self.primary, fg="#99f6e4").pack(side="left", pady=(25,0))

        # 内容区
        body = tk.Frame(root, bg="#ffffff")
        body.pack(fill="both", expand=True, padx=40, pady=25)

        # 安装路径
        tk.Label(body, text="安装位置", font=("Microsoft YaHei UI", 10, "bold"),
                 bg="white", color="#333").pack(anchor="w")
        path_row = tk.Frame(body, bg="white")
        path_row.pack(fill="x", pady=(8, 20))
        default = str(Path(os.environ["PROGRAMFILES"]) / APP_NAME)
        self.path_var = tk.StringVar(value=default)
        tk.Entry(path_row, textvariable=self.path_var, font=("Microsoft YaHei UI", 10),
                 relief="solid", bd=1, bg=self.gray_bg).pack(side="left", fill="x", expand=True, ipady=6)
        tk.Button(path_row, text="浏览...", command=self.browse, font=("Microsoft YaHei UI", 9),
                  bg="white", fg="#333", relief="solid", bd=1, cursor="hand2",
                  activebackground=self.primary_light, padx=12).pack(side="right", padx=(10, 0))

        # 选项
        self.desktop_var = tk.BooleanVar(value=True)
        tk.Checkbutton(body, text="创建桌面快捷方式", variable=self.desktop_var,
                       font=("Microsoft YaHei UI", 10), bg="white", fg="#333",
                       activebackground="white").pack(anchor="w", pady=(0, 20))

        # 进度条
        self.progress = ttk.Progressbar(body, length=440, mode="determinate")
        self.progress.pack(fill="x", pady=(0, 8))
        self.status = tk.Label(body, text="准备安装...", font=("Microsoft YaHei UI", 9),
                               bg="white", fg=self.gray_text)
        self.status.pack(anchor="w")

        # 按钮区
        btn_row = tk.Frame(root, bg=self.gray_bg, height=60)
        btn_row.pack(fill="x", side="bottom")
        btn_row.pack_propagate(False)
        self.install_btn = tk.Button(btn_row, text="安装", command=self.install,
                                     font=("Microsoft YaHei UI", 11, "bold"),
                                     bg=self.primary, fg="white", relief="flat",
                                     cursor="hand2", activebackground="#0f766e",
                                     activeforeground="white", width=12)
        self.install_btn.pack(side="right", padx=30, pady=15)

        # 源文件
        if getattr(sys, 'frozen', False):
            self.src = Path(sys._MEIPASS) / "容本.exe"
        else:
            self.src = Path(__file__).parent / "dist" / "容本.exe"

    def browse(self):
        d = filedialog.askdirectory(initialdir=self.path_var.get())
        if d:
            self.path_var.set(d)

    def install(self):
        target = self.path_var.get().strip()
        if not target:
            messagebox.showerror("错误", "请选择安装位置")
            return
        if not self.src.exists():
            messagebox.showerror("错误", f"找不到程序文件 {self.src}")
            return
        self.install_btn.config(state="disabled", text="安装中...")
        threading.Thread(target=self.do_install, args=(target,), daemon=True).start()

    def do_install(self, target_dir):
        try:
            self.set_status("正在复制文件...", 30)
            tp = Path(target_dir)
            tp.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.src, tp / f"{APP_NAME}.exe")

            self.set_status("正在创建快捷方式...", 70)
            if self.desktop_var.get():
                desktop = Path(os.environ["USERPROFILE"]) / "Desktop"
                create_shortcut(str(desktop / f"{APP_NAME}.lnk"), str(tp / f"{APP_NAME}.exe"))

            # 开始菜单
            sm = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / APP_NAME
            sm.mkdir(parents=True, exist_ok=True)
            create_shortcut(str(sm / f"{APP_NAME}.lnk"), str(tp / f"{APP_NAME}.exe"))

            self.set_status("安装完成！", 100)
            self.root.after(800, lambda: self.done(str(tp / f"{APP_NAME}.exe")))
        except Exception as e:
            self.root.after(0, lambda: messagebox.showerror("安装失败", str(e)))
            self.root.after(0, lambda: self.install_btn.config(state="normal", text="安装"))

    def set_status(self, text, val):
        self.root.after(0, lambda: self.status.config(text=text))
        self.root.after(0, lambda: self.progress.config(value=val))

    def done(self, exe):
        if messagebox.askyesno("安装完成", f"{APP_NAME} 已安装到：\n{self.path_var.get()}\n\n是否立即启动？"):
            os.startfile(exe)
        self.root.destroy()

def main():
    if not is_admin():
        ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, " ".join(sys.argv), None, 1)
        return
    root = tk.Tk()
    Installer(root)
    root.mainloop()

if __name__ == "__main__":
    main()

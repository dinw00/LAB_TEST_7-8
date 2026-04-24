"""ПростоТекст — простой текстовый редактор.

Реализует функции, описанные в руководстве пользователя
(документ ПТЕКСТ.001-01 34 01): создание, открытие, редактирование,
поиск/замена, настройку шрифта, переключение светлой/тёмной темы,
сохранение в нескольких кодировках, строку состояния и горячие
клавиши.

Запуск:
    python prostotekst.py
    python prostotekst.py путь/к/файлу.txt

Требования: Python 3.8+.  Внешних зависимостей нет (используется
только стандартная библиотека — tkinter, os, tempfile, subprocess).
"""
from __future__ import annotations

import os
import sys
import subprocess
import tempfile
import tkinter as tk
from tkinter import filedialog, font as tkfont, messagebox, ttk

APP_NAME = "ПростоТекст"
APP_VERSION = "1.0"
DOC_ID = "ПТЕКСТ.001-01 34 01"

# Поддерживаемые форматы (для диалогов File ▸ Open/Save)
FILE_TYPES = [
    ("Текстовые файлы", "*.txt"),
    ("Журналы", "*.log"),
    ("Markdown", "*.md"),
    ("Форматированный текст", "*.rtf"),
    ("Все файлы", "*.*"),
]

# Кодировки, предлагаемые пользователю
ENCODINGS = ["utf-8", "utf-16", "cp1251"]

# Две темы интерфейса
LIGHT_THEME = {
    "bg": "#ffffff", "fg": "#111111",
    "caret": "#111111", "sel_bg": "#c6dcf5", "sel_fg": "#000000",
    "status_bg": "#ececec", "status_fg": "#333333",
}
DARK_THEME = {
    "bg": "#1e1e1e", "fg": "#e6e6e6",
    "caret": "#f2f2f2", "sel_bg": "#3a5a7a", "sel_fg": "#ffffff",
    "status_bg": "#2a2a2a", "status_fg": "#d0d0d0",
}


# ---------------------------------------------------------------- диалоги
class FindReplaceDialog(tk.Toplevel):
    """Модальный диалог поиска и замены (раздел 4.4 руководства)."""

    def __init__(self, master: "Editor", mode: str = "find"):
        super().__init__(master)
        self.master_editor = master
        self.title("Поиск" if mode == "find" else "Поиск и замена")
        self.resizable(False, False)
        self.transient(master)

        frm = ttk.Frame(self, padding=10)
        frm.grid()

        ttk.Label(frm, text="Найти:").grid(row=0, column=0, sticky="e")
        self.find_var = tk.StringVar()
        ttk.Entry(frm, textvariable=self.find_var, width=40)\
            .grid(row=0, column=1, columnspan=3, sticky="ew", padx=4, pady=2)

        ttk.Label(frm, text="Заменить на:").grid(row=1, column=0, sticky="e")
        self.replace_var = tk.StringVar()
        self.replace_entry = ttk.Entry(frm, textvariable=self.replace_var,
                                       width=40)
        self.replace_entry.grid(row=1, column=1, columnspan=3,
                                sticky="ew", padx=4, pady=2)

        self.case_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(frm, text="Учитывать регистр",
                        variable=self.case_var).grid(row=2, column=0,
                                                     columnspan=2,
                                                     sticky="w", pady=4)

        self.direction = tk.StringVar(value="down")
        ttk.Radiobutton(frm, text="Вперёд", variable=self.direction,
                        value="down").grid(row=2, column=2, sticky="w")
        ttk.Radiobutton(frm, text="Назад", variable=self.direction,
                        value="up").grid(row=2, column=3, sticky="w")

        ttk.Button(frm, text="Найти далее", command=self.find_next)\
            .grid(row=3, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Button(frm, text="Заменить", command=self.replace_one)\
            .grid(row=3, column=2, sticky="ew", pady=(8, 0))
        ttk.Button(frm, text="Заменить всё", command=self.replace_all)\
            .grid(row=3, column=3, sticky="ew", pady=(8, 0), padx=(4, 0))

        if mode == "find":
            # прячем поле замены и её кнопки
            self.replace_entry.configure(state="disabled")

        self.bind("<Return>", lambda _e: self.find_next())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.find_var_entry_focus()

    def find_var_entry_focus(self):
        # автоматически подставим текущее выделение
        sel = self.master_editor.selected_text()
        if sel:
            self.find_var.set(sel)

    # ---------- действия
    def _pattern(self) -> str:
        return self.find_var.get()

    def find_next(self):
        q = self._pattern()
        if not q:
            return
        self.master_editor.find_text(
            q,
            case_sensitive=self.case_var.get(),
            forward=(self.direction.get() == "down"),
        )

    def replace_one(self):
        q = self._pattern()
        if not q:
            return
        self.master_editor.replace_one(
            q, self.replace_var.get(),
            case_sensitive=self.case_var.get(),
            forward=(self.direction.get() == "down"),
        )

    def replace_all(self):
        q = self._pattern()
        if not q:
            return
        count = self.master_editor.replace_all(
            q, self.replace_var.get(),
            case_sensitive=self.case_var.get(),
        )
        messagebox.showinfo(APP_NAME,
                            f"Выполнено замен: {count}", parent=self)


# ---------------------------------------------------------------- главный класс
class Editor(tk.Tk):
    """Главное окно редактора."""

    def __init__(self):
        super().__init__()
        self.title(f"Без имени — {APP_NAME}")
        self.geometry("900x600")

        self._current_path: str | None = None
        self._current_encoding: str = "utf-8"
        self._theme = LIGHT_THEME
        self._modified = False

        self._build_menu()
        self._build_text_area()
        self._build_status_bar()
        self._apply_theme()
        self._bind_shortcuts()

        self.protocol("WM_DELETE_WINDOW", self.on_exit)
        self.text.edit_modified(False)
        self.text.bind("<<Modified>>", self._on_modified)
        self.text.bind("<KeyRelease>", lambda _e: self._update_status())
        self.text.bind("<ButtonRelease>", lambda _e: self._update_status())

        # стартовый файл из командной строки
        if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
            self._open_path(sys.argv[1])

    # ------------------------------------------------------------ UI build
    def _build_menu(self):
        menubar = tk.Menu(self)

        m_file = tk.Menu(menubar, tearoff=0)
        m_file.add_command(label="Создать", command=self.on_new,
                           accelerator="Ctrl+N")
        m_file.add_command(label="Открыть…", command=self.on_open,
                           accelerator="Ctrl+O")
        m_file.add_command(label="Сохранить", command=self.on_save,
                           accelerator="Ctrl+S")
        m_file.add_command(label="Сохранить как…", command=self.on_save_as,
                           accelerator="Ctrl+Shift+S")
        m_file.add_separator()
        m_file.add_command(label="Печать…", command=self.on_print,
                           accelerator="Ctrl+P")
        m_file.add_separator()
        m_file.add_command(label="Выход", command=self.on_exit,
                           accelerator="Alt+F4")
        menubar.add_cascade(label="Файл", menu=m_file)

        m_edit = tk.Menu(menubar, tearoff=0)
        m_edit.add_command(label="Отменить", command=self.on_undo,
                           accelerator="Ctrl+Z")
        m_edit.add_command(label="Повторить", command=self.on_redo,
                           accelerator="Ctrl+Y")
        m_edit.add_separator()
        m_edit.add_command(label="Вырезать", command=self.on_cut,
                           accelerator="Ctrl+X")
        m_edit.add_command(label="Копировать", command=self.on_copy,
                           accelerator="Ctrl+C")
        m_edit.add_command(label="Вставить", command=self.on_paste,
                           accelerator="Ctrl+V")
        m_edit.add_command(label="Удалить", command=self.on_delete,
                           accelerator="Del")
        m_edit.add_separator()
        m_edit.add_command(label="Выделить всё", command=self.on_select_all,
                           accelerator="Ctrl+A")
        menubar.add_cascade(label="Правка", menu=m_edit)

        m_search = tk.Menu(menubar, tearoff=0)
        m_search.add_command(label="Найти…",
                             command=lambda: self._show_find("find"),
                             accelerator="Ctrl+F")
        m_search.add_command(label="Заменить…",
                             command=lambda: self._show_find("replace"),
                             accelerator="Ctrl+H")
        menubar.add_cascade(label="Поиск", menu=m_search)

        m_view = tk.Menu(menubar, tearoff=0)
        m_view.add_command(label="Шрифт…", command=self.on_choose_font)
        self._theme_var = tk.StringVar(value="light")
        m_view.add_radiobutton(label="Светлая тема", value="light",
                               variable=self._theme_var,
                               command=self._apply_theme)
        m_view.add_radiobutton(label="Тёмная тема", value="dark",
                               variable=self._theme_var,
                               command=self._apply_theme)
        m_view.add_separator()
        self._wrap_var = tk.BooleanVar(value=True)
        m_view.add_checkbutton(label="Перенос по словам",
                               variable=self._wrap_var,
                               command=self._toggle_wrap)
        menubar.add_cascade(label="Вид", menu=m_view)

        m_enc = tk.Menu(menubar, tearoff=0)
        self._enc_var = tk.StringVar(value=self._current_encoding)
        for enc in ENCODINGS:
            m_enc.add_radiobutton(label=enc, variable=self._enc_var,
                                  value=enc,
                                  command=self._on_encoding_changed)
        menubar.add_cascade(label="Кодировка", menu=m_enc)

        m_help = tk.Menu(menubar, tearoff=0)
        m_help.add_command(label="Содержание", command=self.on_help,
                           accelerator="F1")
        m_help.add_command(label="О программе", command=self.on_about)
        menubar.add_cascade(label="Справка", menu=m_help)

        self.config(menu=menubar)

    def _build_text_area(self):
        frame = ttk.Frame(self)
        frame.pack(fill="both", expand=True)

        self._font = tkfont.Font(family="Consolas", size=12)
        self.text = tk.Text(frame, wrap="word", undo=True, maxundo=200,
                            font=self._font)
        self.text.pack(side="left", fill="both", expand=True)

        scroll = ttk.Scrollbar(frame, command=self.text.yview)
        scroll.pack(side="right", fill="y")
        self.text.configure(yscrollcommand=scroll.set)

    def _build_status_bar(self):
        self.status = ttk.Frame(self)
        self.status.pack(side="bottom", fill="x")

        self.lbl_file = ttk.Label(self.status, text="Без имени",
                                  anchor="w")
        self.lbl_file.pack(side="left", padx=8)

        self.lbl_cursor = ttk.Label(self.status, text="Стр 1, Кол 1")
        self.lbl_cursor.pack(side="right", padx=8)

        self.lbl_counts = ttk.Label(self.status, text="Строк: 1  Символов: 0")
        self.lbl_counts.pack(side="right", padx=8)

        self.lbl_enc = ttk.Label(self.status, text=self._current_encoding)
        self.lbl_enc.pack(side="right", padx=8)

    def _bind_shortcuts(self):
        # стандартные Text-биндинги доступны по умолчанию, добавим наши
        self.bind_all("<Control-n>", lambda _e: self.on_new())
        self.bind_all("<Control-N>", lambda _e: self.on_new())
        self.bind_all("<Control-o>", lambda _e: self.on_open())
        self.bind_all("<Control-O>", lambda _e: self.on_open())
        self.bind_all("<Control-s>", lambda _e: self.on_save())
        self.bind_all("<Control-S>", lambda _e: self.on_save())
        self.bind_all("<Control-Shift-S>", lambda _e: self.on_save_as())
        self.bind_all("<Control-p>", lambda _e: self.on_print())
        self.bind_all("<Control-f>", lambda _e: self._show_find("find"))
        self.bind_all("<Control-h>", lambda _e: self._show_find("replace"))
        self.bind_all("<F1>", lambda _e: self.on_help())
        # Ctrl+Y — повторить (tkinter по умолчанию использует Ctrl+Shift+Z)
        self.bind_all("<Control-y>", lambda _e: self.on_redo())
        self.bind_all("<Control-Y>", lambda _e: self.on_redo())

    # --------------------------------------------------------- тема/шрифт
    def _apply_theme(self):
        self._theme = (DARK_THEME if self._theme_var.get() == "dark"
                       else LIGHT_THEME)
        t = self._theme
        self.text.configure(bg=t["bg"], fg=t["fg"],
                            insertbackground=t["caret"],
                            selectbackground=t["sel_bg"],
                            selectforeground=t["sel_fg"])
        style = ttk.Style(self)
        try:
            style.configure("TFrame", background=t["status_bg"])
            style.configure("TLabel", background=t["status_bg"],
                            foreground=t["status_fg"])
        except tk.TclError:
            pass

    def on_choose_font(self):
        dlg = tk.Toplevel(self)
        dlg.title("Шрифт")
        dlg.resizable(False, False)
        dlg.transient(self)

        families = sorted(tkfont.families())
        ttk.Label(dlg, text="Гарнитура:").grid(row=0, column=0, sticky="e")
        fam_var = tk.StringVar(value=self._font.cget("family"))
        fam_combo = ttk.Combobox(dlg, textvariable=fam_var,
                                 values=families, width=30)
        fam_combo.grid(row=0, column=1, padx=4, pady=4)

        ttk.Label(dlg, text="Размер:").grid(row=1, column=0, sticky="e")
        size_var = tk.IntVar(value=self._font.cget("size"))
        ttk.Spinbox(dlg, from_=6, to=72, textvariable=size_var,
                    width=5).grid(row=1, column=1, sticky="w",
                                  padx=4, pady=4)

        bold_var = tk.BooleanVar(
            value=self._font.cget("weight") == "bold")
        ital_var = tk.BooleanVar(
            value=self._font.cget("slant") == "italic")
        ttk.Checkbutton(dlg, text="Полужирный",
                        variable=bold_var).grid(row=2, column=0,
                                                sticky="w", padx=4)
        ttk.Checkbutton(dlg, text="Курсив",
                        variable=ital_var).grid(row=2, column=1,
                                                sticky="w", padx=4)

        def apply_():
            self._font.configure(
                family=fam_var.get(),
                size=int(size_var.get()),
                weight="bold" if bold_var.get() else "normal",
                slant="italic" if ital_var.get() else "roman",
            )
            dlg.destroy()

        ttk.Button(dlg, text="Применить", command=apply_)\
            .grid(row=3, column=0, columnspan=2, pady=8)

    def _toggle_wrap(self):
        self.text.configure(wrap="word" if self._wrap_var.get() else "none")

    # --------------------------------------------------------- строка состояния
    def _update_status(self):
        # позиция курсора
        index = self.text.index("insert")
        line, col = index.split(".")
        col_human = int(col) + 1
        self.lbl_cursor.configure(text=f"Стр {line}, Кол {col_human}")

        # размер
        content = self.text.get("1.0", "end-1c")
        n_lines = content.count("\n") + (1 if content else 0)
        n_chars = len(content)
        self.lbl_counts.configure(
            text=f"Строк: {n_lines}  Символов: {n_chars}")

        self.lbl_enc.configure(text=self._current_encoding)

        name = (os.path.basename(self._current_path)
                if self._current_path else "Без имени")
        mark = "*" if self._modified else ""
        self.lbl_file.configure(text=f"{name}{mark}")
        self.title(f"{name}{mark} — {APP_NAME}")

    def _on_modified(self, _e=None):
        self._modified = bool(self.text.edit_modified())
        self._update_status()

    def _on_encoding_changed(self):
        self._current_encoding = self._enc_var.get()
        self._update_status()

    # --------------------------------------------------------- helpers
    def selected_text(self) -> str:
        try:
            return self.text.get("sel.first", "sel.last")
        except tk.TclError:
            return ""

    def _confirm_discard(self) -> bool:
        """Спросить, сохранять ли текущие несохранённые изменения."""
        if not self._modified:
            return True
        ans = messagebox.askyesnocancel(
            APP_NAME,
            "В текущем документе есть несохранённые изменения. "
            "Сохранить их?")
        if ans is None:
            return False
        if ans:
            return self.on_save()
        return True

    # --------------------------------------------------------- Файл
    def on_new(self):
        if not self._confirm_discard():
            return
        self.text.delete("1.0", "end")
        self.text.edit_reset()
        self._current_path = None
        self.text.edit_modified(False)
        self._modified = False
        self._update_status()

    def on_open(self):
        if not self._confirm_discard():
            return
        path = filedialog.askopenfilename(filetypes=FILE_TYPES)
        if not path:
            return
        self._open_path(path)

    def _open_path(self, path: str):
        # попытка автоопределения кодировки
        data: bytes
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError as e:
            messagebox.showerror(APP_NAME, f"Не удалось открыть файл:\n{e}")
            return
        text, enc = self._decode(data)
        if text is None:
            messagebox.showerror(APP_NAME,
                                 "Не удалось определить кодировку файла. "
                                 "Попробуйте выбрать её вручную в меню "
                                 "«Кодировка».")
            return
        self.text.delete("1.0", "end")
        self.text.insert("1.0", text)
        self.text.edit_reset()
        self.text.edit_modified(False)
        self._current_path = path
        self._current_encoding = enc
        self._enc_var.set(enc)
        self._modified = False
        self._update_status()

    @staticmethod
    def _decode(data: bytes) -> tuple[str | None, str]:
        for enc in ENCODINGS:
            try:
                return data.decode(enc), enc
            except UnicodeDecodeError:
                continue
        return None, "utf-8"

    def on_save(self) -> bool:
        if self._current_path is None:
            return self.on_save_as()
        return self._save_to(self._current_path)

    def on_save_as(self) -> bool:
        path = filedialog.asksaveasfilename(filetypes=FILE_TYPES,
                                            defaultextension=".txt")
        if not path:
            return False
        ok = self._save_to(path)
        if ok:
            self._current_path = path
            self._update_status()
        return ok

    def _save_to(self, path: str) -> bool:
        content = self.text.get("1.0", "end-1c")
        try:
            with open(path, "w", encoding=self._current_encoding,
                      errors="replace", newline="") as f:
                f.write(content)
        except OSError as e:
            messagebox.showerror(APP_NAME,
                                 f"Не удалось сохранить файл:\n{e}")
            return False
        self.text.edit_modified(False)
        self._modified = False
        self._update_status()
        return True

    def on_print(self):
        """Напечатать текущий документ средствами ОС."""
        content = self.text.get("1.0", "end-1c")
        if not content:
            messagebox.showinfo(APP_NAME, "Документ пуст.")
            return
        # записать во временный .txt и отправить на печать
        with tempfile.NamedTemporaryFile(
                "w", suffix=".txt", delete=False,
                encoding="utf-8", newline="") as tmp:
            tmp.write(content)
            tmp_path = tmp.name
        try:
            if sys.platform.startswith("win"):
                os.startfile(tmp_path, "print")  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.run(["lp", tmp_path], check=False)
            else:
                subprocess.run(["lp", tmp_path], check=False)
        except Exception as e:
            messagebox.showerror(APP_NAME,
                                 f"Не удалось отправить на печать:\n{e}")

    def on_exit(self):
        if not self._confirm_discard():
            return
        self.destroy()

    # --------------------------------------------------------- Правка
    def on_undo(self):
        try: self.text.edit_undo()
        except tk.TclError: pass

    def on_redo(self):
        try: self.text.edit_redo()
        except tk.TclError: pass

    def on_cut(self):
        try: self.text.event_generate("<<Cut>>")
        except tk.TclError: pass

    def on_copy(self):
        try: self.text.event_generate("<<Copy>>")
        except tk.TclError: pass

    def on_paste(self):
        try: self.text.event_generate("<<Paste>>")
        except tk.TclError: pass

    def on_delete(self):
        try:
            self.text.delete("sel.first", "sel.last")
        except tk.TclError:
            self.text.delete("insert")

    def on_select_all(self):
        self.text.tag_add("sel", "1.0", "end-1c")
        self.text.mark_set("insert", "1.0")
        self.text.see("insert")

    # --------------------------------------------------------- Поиск
    def _show_find(self, mode: str):
        FindReplaceDialog(self, mode=mode)

    def find_text(self, q: str, *, case_sensitive: bool, forward: bool) -> bool:
        start = self.text.index("insert")
        backwards = not forward
        idx = self.text.search(q, start, nocase=not case_sensitive,
                               backwards=backwards,
                               stopindex=("end" if forward else "1.0"))
        if not idx:
            # wrap around
            idx = self.text.search(
                q, "1.0" if forward else "end",
                nocase=not case_sensitive,
                backwards=backwards,
                stopindex=("end" if forward else "1.0"))
        if not idx:
            messagebox.showinfo(APP_NAME, f"«{q}» не найдено.")
            return False
        end_idx = f"{idx}+{len(q)}c"
        self.text.tag_remove("sel", "1.0", "end")
        self.text.tag_add("sel", idx, end_idx)
        self.text.mark_set("insert", end_idx if forward else idx)
        self.text.see(idx)
        return True

    def replace_one(self, q: str, r: str, *, case_sensitive: bool,
                    forward: bool):
        sel = self.selected_text()
        match = (q == sel) if case_sensitive else (q.lower() == sel.lower())
        if match:
            self.text.delete("sel.first", "sel.last")
            self.text.insert("insert", r)
        self.find_text(q, case_sensitive=case_sensitive, forward=forward)

    def replace_all(self, q: str, r: str, *, case_sensitive: bool) -> int:
        content = self.text.get("1.0", "end-1c")
        if case_sensitive:
            count = content.count(q)
            new = content.replace(q, r)
        else:
            import re
            pattern = re.compile(re.escape(q), re.IGNORECASE)
            count = len(pattern.findall(content))
            new = pattern.sub(lambda _m: r, content)
        if count == 0:
            return 0
        self.text.delete("1.0", "end")
        self.text.insert("1.0", new)
        return count

    # --------------------------------------------------------- Справка
    def on_about(self):
        messagebox.showinfo(
            APP_NAME,
            f"{APP_NAME} {APP_VERSION}\n"
            f"Документ: {DOC_ID}\n\n"
            f"Простой текстовый редактор с поддержкой UTF-8/UTF-16/"
            f"cp1251, поиска и замены, печати и настройки внешнего вида."
        )

    def on_help(self):
        messagebox.showinfo(
            APP_NAME,
            "Горячие клавиши:\n"
            "  Ctrl+N — создать    Ctrl+O — открыть\n"
            "  Ctrl+S — сохранить  Ctrl+Shift+S — сохранить как\n"
            "  Ctrl+P — печать     Ctrl+Z/Y — undo/redo\n"
            "  Ctrl+X/C/V — вырезать/копировать/вставить\n"
            "  Ctrl+A — выделить всё\n"
            "  Ctrl+F — найти      Ctrl+H — заменить\n"
            "  F1 — справка"
        )


# ---------------------------------------------------------------- entry
def main() -> int:
    app = Editor()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Bulk import presentation. Importing and persistence stay in the application."""
from types import SimpleNamespace

import customtkinter as ctk

from krite_ui import glyph


class BulkImportPanel(ctk.CTkFrame):
    def __init__(self, master, *, font, text, mode, on_submit, on_shortcut):
        super().__init__(master, fg_color='transparent', corner_radius=0)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self.mode = mode
        self.mode_cards = {}
        self.mode_buttons = {}

        heading = ctk.CTkFrame(self, fg_color='transparent', corner_radius=0)
        heading.grid(row=0, column=0, sticky='ew', pady=(0, 14))
        heading.columnconfigure(0, weight=1)
        ctk.CTkLabel(heading, text=text['title'], anchor='w', text_color='#f3effa',
                     font=ctk.CTkFont(font, 25, 'bold')).grid(row=0, column=0, sticky='w')
        ctk.CTkLabel(heading, text=text['subtitle'], anchor='w', text_color='#aaa4bd',
                     font=ctk.CTkFont(font, 12)).grid(row=1, column=0, sticky='w', pady=(2, 0))

        body = ctk.CTkFrame(self, fg_color='transparent', corner_radius=0)
        body.grid(row=1, column=0, sticky='nsew')
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=0, minsize=254)
        body.rowconfigure(0, weight=1)

        self.editor = ctk.CTkFrame(body, fg_color='#1c1929', corner_radius=18,
                                   border_width=1, border_color='#393249')
        self.editor.grid(row=0, column=0, sticky='nsew', padx=(0, 12))
        self.editor.columnconfigure(0, weight=1)
        self.editor.rowconfigure(1, weight=1)
        editor_heading = ctk.CTkFrame(self.editor, fg_color='transparent', corner_radius=0)
        editor_heading.grid(row=0, column=0, sticky='ew', padx=16, pady=(13, 9))
        editor_heading.columnconfigure(0, weight=1)
        ctk.CTkLabel(editor_heading, text=text['tokens'], anchor='w', text_color='#eee6ff',
                     font=ctk.CTkFont(font, 14, 'bold')).grid(row=0, column=0, sticky='w')
        self.paste = ctk.CTkButton(editor_heading, text=text['paste'], width=94, height=28,
            corner_radius=8, fg_color='#30283f', hover_color='#443556', text_color='#d9c8f4',
            border_width=1, border_color='#4a3b5f', font=ctk.CTkFont(font, 11, 'bold'),
            command=lambda: on_shortcut(SimpleNamespace(state=4, keycode=86, keysym='v')))
        self.paste.grid(row=0, column=1, sticky='e', padx=(8, 0))

        self.tokens = ctk.CTkTextbox(self.editor, height=64, width=100, corner_radius=12,
            fg_color='#14121e', text_color='#ddd3ed', border_width=1, border_color='#30283f',
            font=ctk.CTkFont('Consolas', 12), scrollbar_button_color='#4d3e64',
            scrollbar_button_hover_color='#9572cf', wrap='none')
        self.tokens.grid(row=1, column=0, sticky='nsew', padx=12, pady=(0, 10))
        self.tokens.bind('<Control-KeyPress>', on_shortcut, add='+')
        self._placeholder(self.tokens, text['empty_tokens'], font, 12, '#746785')
        editor_note = ctk.CTkFrame(self.editor, fg_color='transparent', corner_radius=0)
        editor_note.grid(row=2, column=0, sticky='ew', padx=16, pady=(0, 11))
        editor_note.columnconfigure(0, weight=1)
        ctk.CTkLabel(editor_note, text=text['line_hint'], anchor='w', height=18,
                     text_color='#9388a7', font=ctk.CTkFont(font, 10)).grid(row=0, column=0, sticky='w')
        ctk.CTkLabel(editor_note, text='Ctrl + V', height=18, text_color='#b5a2cf',
                     font=ctk.CTkFont(font, 10)).grid(row=0, column=1, sticky='e', padx=(8, 0))

        self.controls = ctk.CTkFrame(body, width=254, corner_radius=18,
            fg_color='#1c1929', border_width=1, border_color='#393249')
        self.controls.grid(row=0, column=1, sticky='nsew')
        self.controls.columnconfigure(0, weight=1)
        self.controls.rowconfigure(4, weight=1)
        ctk.CTkLabel(self.controls, text=text['mode'], anchor='w', text_color='#eee6ff',
                     font=ctk.CTkFont(font, 14, 'bold')).grid(row=0, column=0, sticky='ew',
                                                          padx=16, pady=(10, 3))
        for row, key in enumerate(('save', 'launch'), 1):
            card = ctk.CTkFrame(self.controls, corner_radius=12, fg_color='#252031',
                                border_width=1, border_color='#3a3149')
            card.grid(row=row, column=0, sticky='ew', padx=12, pady=(0, 8))
            card.columnconfigure(0, weight=1)
            radio = ctk.CTkButton(card, text=text[key], anchor='w', height=30,
                image=glyph('check'), compound='left', border_spacing=8,
                fg_color='transparent', hover_color='#3c2f50', corner_radius=8,
                text_color='#f0e7fc',font=ctk.CTkFont(font,12,'bold'),
                command=lambda value=key: mode.set(value))
            radio.grid(row=0,column=0,sticky='ew',padx=7,pady=(5,0))
            description = ctk.CTkLabel(card, text=text[key + '_hint'], anchor='w', justify='left',
                text_color='#ab9dbd', font=ctk.CTkFont(font, 10), height=18)
            description.grid(row=1, column=0, sticky='ew', padx=(38, 10), pady=(2, 6))
            card.bind('<Button-1>', lambda event, button=radio: button.invoke())
            description.bind('<Button-1>', lambda event, button=radio: button.invoke())
            self.mode_cards[key] = card
            self.mode_buttons[key] = radio

        ctk.CTkLabel(self.controls, text=text['steam_hint'], anchor='w', justify='left',
            text_color='#9f91b2', font=ctk.CTkFont(font, 10)).grid(row=3, column=0,
                sticky='ew', padx=16, pady=(0, 4))
        self.submit = ctk.CTkButton(self.controls, text=text['submit'], image=glyph('upload'),
            height=42, width=220, corner_radius=12, fg_color='#9168d6', hover_color='#ac83eb',
            text_color='#fffaff', border_width=1, border_color='#b594e5',
            font=ctk.CTkFont(font, 12, 'bold'), command=on_submit)
        self.submit.grid(row=5, column=0, sticky='ew', padx=12, pady=(0, 10))

        self.report = ctk.CTkFrame(self, corner_radius=16, fg_color='#1c1929',
                                   border_width=1, border_color='#393249')
        self.report.grid(row=2, column=0, sticky='ew', pady=(12, 0))
        self.report.columnconfigure(0, weight=1)
        report_heading = ctk.CTkFrame(self.report, fg_color='transparent', corner_radius=0)
        report_heading.grid(row=0, column=0, sticky='ew', padx=16, pady=(9, 3))
        report_heading.columnconfigure(0, weight=1)
        ctk.CTkLabel(report_heading, text=text['result'], anchor='w', height=20,
            text_color='#d7c5ed', font=ctk.CTkFont(font, 12, 'bold')).grid(row=0, column=0, sticky='w')
        ctk.CTkLabel(report_heading, text=text['limits'], height=20, text_color='#9283a5',
            font=ctk.CTkFont(font, 10)).grid(row=0, column=1, sticky='e')
        self.result = ctk.CTkTextbox(self.report, height=54, corner_radius=10,
            fg_color='#171421', text_color='#cdb9e7', font=ctk.CTkFont(font, 11),
            scrollbar_button_color='#4d3e64', scrollbar_button_hover_color='#9572cf', state='disabled')
        self.result.grid(row=1, column=0, sticky='ew', padx=10, pady=(2, 9))
        self._placeholder(self.result, text['empty_result'], font, 11, '#756784')

        self._mode_trace = mode.trace_add('write', self._style_modes)
        self._style_modes()

    @staticmethod
    def _placeholder(widget, text, font, size, color):
        label = ctk.CTkLabel(widget, text=text, text_color=color,
                            font=ctk.CTkFont(font, size), justify='center')

        def update(event=None):
            if event is not None and not widget._textbox.edit_modified():
                return
            if widget.get('1.0', 'end-1c'):
                label.place_forget()
            else:
                label.place(relx=.5, rely=.5, anchor='center')
            widget._textbox.edit_modified(False)

        label.bind('<Button-1>', lambda event: widget.focus_set())
        widget.bind('<<Modified>>', update, add='+')
        update()

    def _style_modes(self, *args):
        for key, card in self.mode_cards.items():
            selected = key == self.mode.get()
            card.configure(fg_color='#32263f' if selected else '#211d2b',
                           border_color='#a17cce' if selected else '#3a3149')
            self.mode_buttons[key].configure(
                image=glyph('check' if selected else 'enter','#dfc8ff' if selected else '#8e809f'),
                text_color='#faf5ff' if selected else '#b9aecb')

    def destroy(self):
        self.mode.trace_remove('write', self._mode_trace)
        super().destroy()

"""Bulk import split view. All import operations remain in the application."""
from types import SimpleNamespace
import customtkinter as ctk
from krite_ui import glyph
from amethyst_ui import BG,PANEL,CARD,EDGE,ACCENT,MUTED


class BulkImportPanel(ctk.CTkFrame):
    def __init__(self,master,*,font,text,mode,on_submit,on_shortcut):
        super().__init__(master,fg_color=BG,corner_radius=0)
        self.columnconfigure((0,1),weight=1,uniform='bulk')
        self.rowconfigure(2,weight=1)
        self.mode=mode;self.mode_cards={};self.mode_buttons={}
        heading=ctk.CTkFrame(self,fg_color='transparent')
        heading.grid(row=0,column=0,columnspan=2,sticky='ew',pady=(0,16))
        ctk.CTkLabel(heading,text=text['title'],font=(font,25,'bold'),text_color='#f5f1fc').pack(anchor='w')
        ctk.CTkLabel(heading,text=text['subtitle'],font=(font,12),text_color=MUTED).pack(anchor='w')
        modes=ctk.CTkFrame(self,fg_color=PANEL,corner_radius=18,border_width=1,border_color=EDGE)
        modes.grid(row=1,column=0,columnspan=2,sticky='ew',pady=(0,16))
        modes.columnconfigure((0,1),weight=1,uniform='mode')
        ctk.CTkLabel(modes,text=text['mode'],font=(font,13,'bold'),text_color='#ead5ff').grid(
            row=0,column=0,columnspan=2,sticky='w',padx=18,pady=(10,3))
        for column,key in enumerate(('save','launch')):
            card=ctk.CTkFrame(modes,corner_radius=12,fg_color=CARD,border_width=1,border_color=EDGE)
            card.grid(row=1,column=column,sticky='ew',padx=(12,6) if not column else (6,12),pady=(0,12))
            card.columnconfigure(0,weight=1)
            button=ctk.CTkButton(card,text=text[key],height=42,corner_radius=11,
                fg_color='transparent',hover_color='#513267',font=(font,12,'bold'),command=lambda k=key:mode.set(k))
            button.grid(row=0,column=0,sticky='ew',padx=1,pady=1)
            self.mode_cards[key]=card;self.mode_buttons[key]=button
        self.editor=ctk.CTkFrame(self,fg_color=PANEL,corner_radius=18,border_width=1,border_color=EDGE)
        self.editor.grid(row=2,column=0,sticky='nsew',padx=(0,8))
        self.editor.columnconfigure((0,1),weight=1);self.editor.rowconfigure(2,weight=1)
        ctk.CTkLabel(self.editor,text=text['tokens'],font=(font,17,'bold')).grid(
            row=0,column=0,columnspan=2,sticky='w',padx=18,pady=(15,12))
        self.paste=ctk.CTkButton(self.editor,text=text['paste'],height=34,corner_radius=10,
            fg_color='#38234c',hover_color='#513267',border_width=1,border_color=EDGE,
            command=lambda:on_shortcut(SimpleNamespace(state=4,keycode=86,keysym='v')))
        self.paste.grid(row=1,column=0,sticky='ew',padx=(14,5),pady=(0,12))
        clear_text='Clear' if text['title']=='Bulk import' else 'Очистить'
        self.clear=ctk.CTkButton(self.editor,text=clear_text,height=34,corner_radius=10,fg_color='#38234c',
            hover_color='#513267',border_width=1,border_color=EDGE,command=lambda:self.tokens.delete('1.0','end'))
        self.clear.grid(row=1,column=1,sticky='ew',padx=(5,14),pady=(0,12))
        self.tokens=ctk.CTkTextbox(self.editor,height=80,width=100,corner_radius=12,fg_color='#180e29',
            border_width=1,border_color=EDGE,text_color='#e5d5ff',font=('Consolas',12),wrap='none',
            scrollbar_button_color='#705080',scrollbar_button_hover_color=ACCENT)
        self.tokens.grid(row=2,column=0,columnspan=2,sticky='nsew',padx=13,pady=(0,10))
        self.tokens.bind('<Control-KeyPress>',on_shortcut,add='+')
        self._placeholder(self.tokens,text['empty_tokens'],font,12,'#9f89b5')
        ctk.CTkLabel(self.editor,text=text['line_hint'],font=(font,10),text_color=MUTED).grid(
            row=3,column=0,columnspan=2,sticky='w',padx=17,pady=(0,12))
        self.report=ctk.CTkFrame(self,fg_color=PANEL,corner_radius=18,border_width=1,border_color=EDGE)
        self.report.grid(row=2,column=1,sticky='nsew',padx=(8,0))
        self.report.columnconfigure(0,weight=1);self.report.rowconfigure(2,weight=1)
        ctk.CTkLabel(self.report,text=text['result'],font=(font,17,'bold')).grid(
            row=0,column=0,sticky='w',padx=18,pady=(15,12))
        ctk.CTkLabel(self.report,text=text['limits'],font=(font,10),text_color=MUTED).grid(
            row=1,column=0,sticky='w',padx=18,pady=(0,12))
        self.result=ctk.CTkTextbox(self.report,height=80,width=100,corner_radius=12,fg_color='#180e29',
            text_color='#d8c4e9',font=(font,12),state='disabled',wrap='word',
            scrollbar_button_color='#705080',scrollbar_button_hover_color=ACCENT)
        self.result.grid(row=2,column=0,sticky='nsew',padx=13,pady=(0,13))
        self._placeholder(self.result,text['empty_result'],font,11,'#9f89b5')
        footer=ctk.CTkFrame(self,fg_color='transparent')
        footer.grid(row=3,column=0,columnspan=2,sticky='ew',pady=(16,0))
        footer.columnconfigure(0,weight=1)
        ctk.CTkLabel(footer,text=text['steam_hint'],justify='left',font=(font,10),text_color=MUTED).grid(
            row=0,column=0,sticky='w')
        self.submit=ctk.CTkButton(footer,text=text['submit'],height=42,width=200,corner_radius=12,
            fg_color='#603783',hover_color='#744799',border_width=1,border_color='#cb8eff',
            font=(font,12,'bold'),command=on_submit)
        self.submit.grid(row=0,column=1,padx=(10,0))
        # Kept as a semantic alias for presentation checks, no separate settings column.
        self.controls=self.report
        self._mode_trace=mode.trace_add('write',self._style_modes)
        self._style_modes()

    @staticmethod
    def _placeholder(widget,text,font,size,color):
        label=ctk.CTkLabel(widget,text=text,text_color=color,font=(font,size),justify='center',wraplength=220)
        def update(event=None):
            if event is not None and not widget._textbox.edit_modified():return
            if widget.get('1.0','end-1c'):label.place_forget()
            else:label.place(relx=.5,rely=.5,anchor='center')
            widget._textbox.edit_modified(False)
        label.bind('<Button-1>',lambda _:widget.focus_set())
        widget.bind('<<Modified>>',update,add='+')
        update()
    def _style_modes(self,*args):
        for key,card in self.mode_cards.items():
            selected=key==self.mode.get()
            card.configure(fg_color='#563475' if selected else CARD,border_color='#bf87e9' if selected else EDGE)
            self.mode_buttons[key].configure(text_color='#f5f1fc' if selected else MUTED)
    def destroy(self):
        self.mode.trace_remove('write',self._mode_trace)
        super().destroy()

"""Amethyst presentation components. UI state only, no credential or network logic."""
import math
import time
import tkinter as tk
import webbrowser
from collections import Counter
from PIL import Image, ImageDraw, ImageChops, ImageTk
import customtkinter as ctk
from krite_ui import glyph, mix

BG='#100c1e'
PANEL='#201632'
CARD='#2d2044'
EDGE='#57416f'
ACCENT='#d2a4ff'
MUTED='#b8a5cd'


def rounded_avatar(source, size=256):
    im=source.convert('RGBA').resize((size,size),Image.Resampling.LANCZOS)
    mask=Image.new('L',im.size)
    ImageDraw.Draw(mask).rounded_rectangle((0,0,size-1,size-1),radius=size//9,fill=255)
    background=Image.new('RGB',im.size,PANEL)
    background.paste(im,(0,0),ImageChops.multiply(mask,im.getchannel('A')))
    return background


class ProfilePanel(ctk.CTkFrame):
    def __init__(self,parent,app,english=False):
        super().__init__(parent,width=258,corner_radius=20,fg_color=PANEL,
                         border_width=1,border_color=EDGE)
        self.app=app
        self.english=english
        self.columnconfigure(0,weight=1)
        self.rowconfigure(9,weight=1)
        self.grid_propagate(False)
        self.caption=ctk.CTkLabel(self,text='CURRENT ACCOUNT' if english else 'ТЕКУЩИЙ АККАУНТ',
                                  text_color=MUTED,font=(app.display_font,10,'bold'),anchor='w')
        self.caption.grid(row=0,column=0,sticky='ew',padx=22,pady=(24,18))
        self.avatar=ctk.CTkLabel(self,text='—',width=208,height=208,corner_radius=18,
                                fg_color='#39274b',text_color='#ddc8f3',font=(app.display_font,60,'bold'))
        self.avatar.grid(row=1,column=0,padx=24)
        self.name=ctk.CTkLabel(self,text='Steam is not running' if english else 'Steam не запущен',
                text_color='#f5f1fc',font=(app.display_font,23,'bold'),wraplength=210,anchor='w',justify='left')
        self.name.grid(row=2,column=0,sticky='ew',padx=22,pady=(19,0))
        self.login=ctk.CTkLabel(self,text='',text_color=MUTED,font=(app.display_font,12),anchor='w')
        self.login.grid(row=3,column=0,sticky='ew',padx=22,pady=(0,13))
        # ActiveProcess identifies a local session, not the remote Steam persona.
        self.state=ctk.CTkLabel(self,text='No active session' if english else 'Нет активной сессии',
                         text_color=MUTED,fg_color='#352640',corner_radius=9,height=29,
                         font=(app.display_font,11,'bold'))
        self.state.grid(row=4,column=0,sticky='w',padx=22,pady=(0,22))
        ctk.CTkFrame(self,height=1,fg_color=EDGE).grid(row=5,column=0,sticky='ew',padx=22)
        ctk.CTkLabel(self,text='SteamID64',text_color=MUTED,font=(app.display_font,11),
                     anchor='w').grid(row=6,column=0,sticky='ew',padx=22,pady=(19,2))
        self.sid=ctk.CTkLabel(self,text='—',text_color='#e5d5ff',font=('Consolas',13),anchor='w')
        self.sid.grid(row=7,column=0,sticky='ew',padx=22,pady=(0,12))
        self.copy=ctk.CTkButton(self,text='Copy SteamID' if english else 'Скопировать SteamID',
                         height=36,corner_radius=11,fg_color='#38234c',hover_color='#513267',
                         border_width=1,border_color=EDGE,command=self.copy_id,state='disabled')
        self.copy.grid(row=8,column=0,sticky='ew',padx=22)
        self.open=ctk.CTkButton(self,text='Open profile' if english else 'Открыть профиль',
                         height=40,corner_radius=11,fg_color='#38234c',hover_color='#513267',
                         border_width=1,border_color=EDGE,command=self.open_profile,state='disabled')
        self.open.grid(row=10,column=0,sticky='ew',padx=22,pady=(18,22))

    def copy_id(self):
        sid=self.app.active_sid
        if sid:
            self.app.clipboard_clear()
            self.app.clipboard_append(sid)

    def open_profile(self):
        if self.app.active_sid:
            webbrowser.open_new_tab('https://steamcommunity.com/profiles/'+self.app.active_sid)

    def update_state(self):
        sid=self.app.active_sid
        row=next((r for r in self.app.account_rows if r['steam_id']==sid),{})
        self.login.configure(text=str(row.get('login') or '')[:28])
        self.sid.configure(text=sid or '—')
        self.copy.configure(state='normal' if sid else 'disabled')
        self.open.configure(state='normal' if sid else 'disabled')
        self.state.configure(text=('Session active' if self.english else 'Сессия активна') if sid else
                             ('No active session' if self.english else 'Нет активной сессии'),
                             text_color='#a5f9de' if sid else MUTED,
                             fg_color='#174743' if sid else '#352640')


class SegmentedTabs(tk.Canvas):
    """Antialiased cached surfaces. During motion only the pill position changes."""
    def __init__(self,parent,app,command,labels,surface=BG):
        self.scale=parent._get_widget_scaling()
        super().__init__(parent,height=round(47*self.scale),highlightthickness=0,bd=0,
                         bg=surface,takefocus=True,cursor='hand2')
        self.app=app;self.command=command;self.index=0;self.position=0.
        self.labels=labels;self.surface=surface;self.geometry_key=None;self.last_index=None
        self.bind('<Configure>',lambda _:self.draw())
        self.bind('<Button-1>',self.click)
        self.bind('<Left>',lambda _:self.select(0))
        self.bind('<Right>',lambda _:self.select(1))
        self.bind('<Return>',lambda _:self.select(1-self.index))

    def draw(self):
        scale=self.master._get_widget_scaling()
        if scale!=self.scale:
            self.scale=scale
            self.configure(height=round(47*scale))
        w=self.winfo_width();s=self.scale;h=round(47*s)
        if w<20:return
        key=(w,h,s)
        pad=round(6*s)
        half=(w-2*pad)/2
        if key!=self.geometry_key:
            self.geometry_key=key
            factor=3
            base=Image.new('RGB',(w*factor,h*factor),self.surface)
            d=ImageDraw.Draw(base)
            d.rounded_rectangle((1,1,w*factor-2,h*factor-2),radius=round(14*s*factor),
                                fill=PANEL,outline=EDGE,width=max(1,round(s*factor)))
            pw=round(half);ph=h-2*pad
            pill=Image.new('RGBA',(pw*factor,ph*factor))
            ImageDraw.Draw(pill).rounded_rectangle((1,1,pw*factor-2,ph*factor-2),
                radius=round(10*s*factor),fill='#563475',outline='#bf87e9',width=max(1,round(s*factor)))
            self.base_photo=ImageTk.PhotoImage(base.resize((w,h),Image.Resampling.LANCZOS),master=self)
            self.pill_photo=ImageTk.PhotoImage(pill.resize((pw,ph),Image.Resampling.LANCZOS),master=self)
            self.delete('all')
            self.create_image(0,0,image=self.base_photo,anchor='nw')
            self.pill_item=self.create_image(pad,pad,image=self.pill_photo,anchor='nw')
            self.text_items=[self.create_text(pad+half*(i+.5),h/2,text=label,
                font=(self.app.display_font,-round(12*s),'bold')) for i,label in enumerate(self.labels)]
            self.last_index=None
        self.coords(self.pill_item,round(pad+self.position*half),pad)
        if self.last_index!=self.index:
            for i,item in enumerate(self.text_items):
                self.itemconfigure(item,fill='#f5f1fc' if i==self.index else MUTED)
            self.last_index=self.index

    def click(self,e):
        self.select(int(e.x>self.winfo_width()/2))

    def select(self,index,notify=True):
        if index==self.index:return
        self.index=index
        if notify:self.command(index)
        self.app.begin_motion()

    def step(self,dt):
        if self.position==self.index:return False
        self.position+=(self.index-self.position)*(1-math.exp(-24*dt))
        if abs(self.position-self.index)<.003:self.position=float(self.index)
        self.draw()
        return True


class SourceTabs(SegmentedTabs):
    def __init__(self,parent,app,command,english=False):
        labels=('All accounts','From bulk import') if english else ('Все аккаунты','Из массовой загрузки')
        super().__init__(parent,app,command,labels)


"""Amethyst presentation components. UI state only, no credential or network logic."""
import math
import time
import tkinter as tk
import webbrowser
from collections import Counter
from PIL import Image, ImageDraw, ImageChops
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


class SourceTabs(tk.Canvas):
    """Animated selection on one surface, with unchanged account viewport widgets."""
    def __init__(self,parent,app,command,english=False):
        self.scale=parent._get_widget_scaling()
        super().__init__(parent,height=round(47*self.scale),highlightthickness=0,bd=0,bg=BG,takefocus=True)
        self.app=app;self.command=command;self.index=0;self.position=0.;self.dirty=True
        self.labels=('All accounts','From bulk import') if english else ('Все аккаунты','Из массовой загрузки')
        self.bind('<Configure>',lambda _: self.draw())
        self.bind('<Button-1>',self.click)
        self.bind('<Left>',lambda _:self.select(0))
        self.bind('<Right>',lambda _:self.select(1))
        self.bind('<Return>',lambda _:self.select(1-self.index))

    def rounded(self,x,y,w,h,r,**style):
        self.create_polygon(x+r,y,x+w-r,y,x+w,y,x+w,y+r,x+w,y+h-r,x+w,y+h,
                            x+w-r,y+h,x+r,y+h,x,y+h,x,y+h-r,x,y+r,x,y,
                            smooth=True,splinesteps=12,**style)
    def draw(self):
        scale=self.master._get_widget_scaling()
        if scale!=self.scale:
            self.scale=scale
            self.configure(height=round(47*scale))
        w=self.winfo_width();s=self.scale;h=47*s
        if w<10:return
        self.delete('all')
        self.rounded(0,0,w,h,24*s,fill=PANEL,outline=EDGE)
        half=(w-12*s)/2
        self.rounded(6*s+self.position*half,6*s,half,h-12*s,18*s,fill='#563475',outline='#bf87e9')
        for i,label in enumerate(self.labels):
            self.create_text(6*s+half*(i+.5),h/2,text=label,fill='#f5f1fc' if i==self.index else MUTED,
                font=(self.app.display_font,-round(12*s),'bold'))
    def click(self,e):
        self.select(int(e.x>self.winfo_width()/2))
    def select(self,index):
        if index==self.index:return
        self.index=index
        self.command(index)
        self.app.begin_motion()
    def step(self,dt):
        if self.position==self.index:return False
        self.position+=(self.index-self.position)*(1-math.exp(-24*dt))
        if abs(self.position-self.index)<.003:self.position=float(self.index)
        self.draw()
        return True


class GroupOverview(ctk.CTkFrame):
    """Canvas cards, not a widget tree per group. No disk reads during animation."""
    def __init__(self,parent,app,on_open,on_new,english=False):
        super().__init__(parent,fg_color=BG,corner_radius=0)
        self.app=app;self.on_open=on_open;self.on_new=on_new;self.english=english
        self.columnconfigure(0,weight=1);self.rowconfigure(2,weight=1)
        heading=ctk.CTkFrame(self,fg_color='transparent')
        heading.grid(row=0,column=0,sticky='ew',pady=(0,15))
        heading.columnconfigure(0,weight=1)
        ctk.CTkLabel(heading,text='Groups' if english else 'Группы',font=(app.display_font,26,'bold'),
                     text_color='#f5f1fc').grid(row=0,column=0,sticky='w')
        self.create=ctk.CTkButton(heading,text='+  Create group' if english else '+  Создать группу',
                    height=40,fg_color='#603783',hover_color='#744799',border_width=1,border_color='#cb8eff',
                    command=on_new)
        self.create.grid(row=0,column=1,padx=(12,0))
        self.search=ctk.CTkEntry(self,height=40,corner_radius=12,fg_color='#180e29',border_color=EDGE,
                           placeholder_text='Search groups' if english else 'Поиск группы')
        self.search.grid(row=1,column=0,sticky='ew',pady=(0,18))
        self.search.bind('<KeyRelease>',lambda _:self.draw())
        area=ctk.CTkFrame(self,fg_color=BG,corner_radius=0)
        area.grid(row=2,column=0,sticky='nsew');area.columnconfigure(0,weight=1);area.rowconfigure(0,weight=1)
        self.canvas=tk.Canvas(area,bd=0,highlightthickness=0,bg=BG,takefocus=True)
        self.canvas.grid(row=0,column=0,sticky='nsew')
        ctk.CTkScrollbar(area,command=self.canvas.yview,fg_color=BG,
                     button_color='#664480',button_hover_color=ACCENT,width=10).grid(row=0,column=1,sticky='ns')
        self.canvas.bind('<Configure>',lambda _:self.draw())
        self.canvas.bind('<MouseWheel>',lambda e:self.canvas.yview_scroll(-int(e.delta/120)*2,'units'))
        self.canvas.bind('<Button-1>',self.click)
        self.canvas.bind('<Motion>',self.hover)
        self.canvas.bind('<Leave>',lambda _:self.set_hover(None))
        self.canvas.bind('<Return>',lambda _:self.on_open(self.entries[0][0]) if self.entries else self.on_new())
        self.groups={};self.rows=[];self.signature=None;self.entries=[];self.hovered=None
        self.offset=0.;self.animation_items=[];self.hover_levels={}

    def set_groups(self,groups,rows):
        signature=(tuple(sorted(groups.items())),tuple((r['steam_id'],r.get('group_id'),r.get('name')) for r in rows))
        if signature==self.signature:return
        self.signature=signature;self.groups=dict(groups);self.rows=list(rows);self.draw()

    def rounded(self,x,y,w,h,r,**kw):
        return self.canvas.create_polygon(x+r,y,x+w-r,y,x+w,y,x+w,y+r,x+w,y+h-r,x+w,y+h,
              x+w-r,y+h,x+r,y+h,x,y+h,x,y+h-r,x,y+r,x,y,smooth=True,splinesteps=12,**kw)

    def draw(self):
        c=self.canvas;s=self._get_widget_scaling();width=c.winfo_width()
        if width<10:return
        self.offset=0.
        c.delete('all');self.entries=[];self.hover_levels={}
        query=self.search.get().strip().casefold()
        groups=[(k,v) for k,v in sorted(self.groups.items(),key=lambda item:item[1].casefold()) if query in v.casefold()]
        groups.append((None,'New group' if self.english else 'Новая группа'))
        columns=2 if width/s>=560 else 1
        gap=16*s;cw=(width-gap*(columns-1)-4*s)/columns
        counts=Counter(r.get('group_id') for r in self.rows)
        for i,(gid,name) in enumerate(groups):
            x=(i%columns)*(cw+gap)+s;y=(i//columns)*238*s
            tag='card'+str(i)
            bg=self.rounded(x,y,cw,218*s,30*s,fill=PANEL,outline=EDGE,width=max(1,s),tags=(tag,'entry'))
            c.create_text(x+20*s,y+30*s,text=self.shorten(name,cw/s-44),fill='#f5f1fc',
                     font=(self.app.display_font,-round(20*s),'bold'),anchor='w',tags=(tag,'entry'))
            if gid is not None:
                c.create_text(x+20*s,y+62*s,text=str(counts[gid])+(' accounts' if self.english else ' аккаунтов'),
                     fill=MUTED,font=(self.app.display_font,-round(12*s)),anchor='w',tags=(tag,'entry'))
                members=[r for r in self.rows if r.get('group_id')==gid][:4]
                for n,r in enumerate(members):
                    self.rounded(x+(20+n*40)*s,y+90*s,47*s,47*s,20*s,fill=('#37616c','#754154','#405682','#665080')[n],tags=(tag,'entry'))
                    c.create_text(x+(43+n*40)*s,y+114*s,text=str(r.get('name') or r['steam_id'])[:1].upper(),
                        font=(self.app.display_font,-round(19*s),'bold'),fill='#f5f1fc',tags=(tag,'entry'))
                label='Open group' if self.english else 'Открыть группу'
            else:
                c.create_text(x+cw/2,y+112*s,text='+',fill=ACCENT,font=(self.app.display_font,-round(34*s)),tags=(tag,'entry'))
                label='Create group' if self.english else 'Создать группу'
            self.rounded(x+18*s,y+162*s,cw-36*s,38*s,18*s,fill='#38234c',outline=EDGE,tags=(tag,'entry'))
            c.create_text(x+cw/2,y+181*s,text=label,font=(self.app.display_font,-round(12*s),'bold'),
                     fill='#ead5ff',tags=(tag,'entry'))
            self.entries.append((gid,(x,y,cw,218*s),bg))
        c.configure(scrollregion=(0,0,width,math.ceil(len(groups)/columns)*238*s))
        self.hovered=None

    @staticmethod
    def shorten(text,width):
        limit=max(8,int(width/11))
        return text if len(text)<=limit else text[:limit-1]+'…'
    def hit(self,e):
        y=self.canvas.canvasy(e.y)
        return next((i for i,(_, (x,yy,w,h),_) in enumerate(self.entries) if x<=e.x<=x+w and yy<=y<=yy+h),None)
    def hover(self,e):self.set_hover(self.hit(e))
    def set_hover(self,i):
        if i==self.hovered:return
        self.hovered=i
        self.canvas.configure(cursor='hand2' if i is not None else '')
        self.app.begin_motion()
    def click(self,e):
        i=self.hit(e)
        if i is None:return
        gid=self.entries[i][0]
        if gid is None:self.on_new()
        else:self.on_open(gid)
    def reveal(self):
        self.draw()
        self.offset=12*self._get_widget_scaling()
        self.canvas.move('entry',0,self.offset)
        self.app.begin_motion()
    def step(self,dt):
        moving=False
        if self.offset:
            next_offset=self.offset*math.exp(-24*dt)
            if next_offset<.15:next_offset=0
            self.canvas.move('entry',0,next_offset-self.offset)
            self.offset=next_offset
            moving=bool(self.offset)
        for i,(_,box,item) in enumerate(self.entries):
            value=self.hover_levels.get(i,0.)
            goal=1. if i==self.hovered else 0.
            if value==goal:continue
            value+=(goal-value)*(1-math.exp(-22*dt))
            if abs(value-goal)<.01:value=goal
            self.hover_levels[i]=value
            self.canvas.itemconfigure(item,outline=mix(EDGE,ACCENT,value))
            moving=True
        return moving

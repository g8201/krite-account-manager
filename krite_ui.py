"""Presentation primitives for Krite's Violet workspace.

The sidebar only handles local navigation and the public repository link.
"""
from functools import lru_cache
from math import exp, sin
import tkinter as tk
import webbrowser
from PIL import ImageTk, Image, ImageDraw, ImageFilter, ImageChops
import customtkinter as ctk


def initial_color(sid):
    palette = ('#624389', '#29616b', '#7a4058', '#385783', '#79563c', '#346354')
    return palette[sum(map(ord, sid)) % len(palette)]


@lru_cache(maxsize=48)
def glyph(kind, ink='#e9e5f5'):
    im = Image.new('RGBA', (96, 96))
    d = ImageDraw.Draw(im)
    def line(*pts):
        d.line([(x*4,y*4) for x,y in pts], ink, 7, joint='curve')
    def circle(x,y,r):
        d.ellipse(((x-r)*4,(y-r)*4,(x+r)*4,(y+r)*4), outline=ink, width=7)
    if kind == 'branch':
        circle(6,5,2.5)
        circle(6,19,2.5)
        circle(18,5,2.5)
        line((6,8),(6,16))
        line((18,8),(18,10),(16,12),(10,12),(6,16))
    elif kind == 'person':
        circle(12, 7, 4)
        d.arc((12, 52, 84, 105), 180, 360, ink, 7)
    elif kind == 'folder':
        line((2,19),(2,5),(9,5),(12,8),(22,8),(22,19),(2,19))
    elif kind == 'upload':
        line((3,15),(3,21),(21,21),(21,15))
        line((12,16),(12,3))
        line((6,9),(12,3),(18,9))
    elif kind == 'refresh':
        d.arc((16,16,80,80), 0,315, ink,6)
        line((20,7),(20,12),(15,12))
    elif kind == 'chevron':
        line((8,10),(12,14),(16,10))
    elif kind == 'shield':
        line((12,2),(21,6),(19,15),(12,22),(5,15),(3,6),(12,2))
        line((8,11),(11,14),(16,9))
    elif kind == 'enter':
        line((2,12),(15,12))
        line((10,7),(15,12),(10,17))
        line((13,3),(21,3),(21,21),(13,21))
    elif kind == 'down':
        line((12,2),(12,15))
        line((6,10),(12,16),(18,10))
        line((4,21),(20,21))
    elif kind == 'plus':
        line((12,4),(12,20)); line((4,12),(20,12))
    elif kind == 'check':
        line((4,12),(9,17),(20,6))
    elif kind == 'warning':
        line((12,3),(22,21),(2,21),(12,3))
        line((12,9),(12,14)); circle(12,17.5,.65)
    elif kind == 'close':
        line((6,6),(18,18)); line((18,6),(6,18))
    return ctk.CTkImage(im, im, size=(17,17))


def mix(first, last, t):
    return '#' + ''.join(f'{round(a+(b-a)*t):02x}' for a,b in
                         zip(bytes.fromhex(first[1:]), bytes.fromhex(last[1:])))


class NeonMenu(tk.Canvas):
    """One Tk surface, with a cached violet glow that follows the selection."""
    def __init__(self, master, font, command):
        self.scale = s = master._get_widget_scaling()
        super().__init__(master, width=round(218*s), height=round(188*s), bd=0,
                         highlightthickness=0, bg='#201632', takefocus=True)
        self.command = command
        self.font = (font, -round(13*s), 'bold')
        self.items = []
        self.icons = []
        self.hover = None
        self.index = 0
        self.position = self.clock = 0.
        self.level = -1
        self.frames = self._frames()
        self.hover_glow = self.create_image(0,0,image=self.halo,anchor='nw',state='hidden')
        self.pill = self.create_image(0,0,image=self.frames[0],anchor='nw')
        self.bind('<Configure>',self.sync_scale)
        self.bind('<Motion>', self.motion)
        self.bind('<Leave>', lambda _: self.highlight(None))
        self.bind('<Button-1>', self.click)
        self.bind('<Up>', lambda _: self.move_by(-1))
        self.bind('<Down>', lambda _: self.move_by(1))
        self.bind('<FocusIn>',lambda _: self.itemconfigure(self.focus_mark,state='normal'))
        self.bind('<FocusOut>',lambda _: self.itemconfigure(self.focus_mark,state='hidden'))
        self.focus_mark = self.create_text(10*s,40*s,text='›',fill='#efe4ff',font=self.font,state='hidden')

    def _frames(self):
        # Supersample the small illuminated border once, never during animation.
        s = self.scale
        w,h = round(218*s),round(80*s)
        u = 3*s
        mask = Image.new('L',(w*3,h*3))
        ImageDraw.Draw(mask).rounded_rectangle((16*u,17*u,202*u,63*u),14*u,fill=255)
        edge = Image.new('L',mask.size)
        ImageDraw.Draw(edge).rounded_rectangle((16*u,17*u,202*u,63*u),14*u,
                                                outline=255,width=max(2,round(1.25*u)))
        glow = mask.filter(ImageFilter.GaussianBlur(u*5))
        tight = mask.filter(ImageFilter.GaussianBlur(u*2.4))
        # Transparent sprites can overlap while moving. An opaque rectangular
        # backing would cover the adjacent halo and produce a straight seam.
        fade = Image.new('L',mask.size,255)
        f = ImageDraw.Draw(fade)
        padding = max(1,round(5*u))
        for inset in range(padding):
            f.rectangle((inset,inset,mask.width-1-inset,mask.height-1-inset),
                        outline=round(255*inset/padding))
        def render(bright):
            im = Image.new('RGBA',mask.size)
            for ink,alpha in [
                ('#8b48ff' if bright else '#6333aa',glow.point(lambda v:round(v*.65))),
                ('#b574ff' if bright else '#7938d5',tight),
                ('#603783' if bright else '#43285d',mask),
                ('#efdfff' if bright else '#af7aff',edge)]:
                layer = Image.new('RGBA',mask.size,ink)
                layer.putalpha(alpha)
                im = Image.alpha_composite(im,layer)
            im.putalpha(ImageChops.multiply(im.getchannel('A'),fade))
            return im.resize((w,h),Image.Resampling.LANCZOS)
        low, high = render(False),render(True)
        halo = low.copy()
        halo.putalpha(halo.getchannel('A').point(lambda v:round(v*.45)))
        self.halo = ImageTk.PhotoImage(halo,master=self)
        return [ImageTk.PhotoImage(Image.blend(low,high,i/23),master=self) for i in range(24)]

    def add(self,name):
        i = len(self.items)
        s = self.scale
        y = (40+54*i)*s
        photo = glyph(('person','upload','folder')[i],'#e1d1ff').create_scaled_photo_image(s,'dark')
        self.icons.append(self.create_image(39*s,y,image=photo))
        text = self.create_text(58*s,y,text=name,font=self.font,fill='#b9afce',anchor='w')
        self.items.append((name, photo, text, 0.))

    def sync_scale(self,event=None):
        scale=self.master._get_widget_scaling()
        if scale==self.scale:return
        self.scale=scale
        self.configure(width=round(218*scale),height=round(188*scale))
        self.font=(self.font[0],-round(13*scale),'bold')
        self.frames=self._frames()
        self.itemconfigure(self.hover_glow,image=self.halo)
        self.itemconfigure(self.pill,image=self.frames[max(0,self.level)])
        self.coords(self.pill,0,round(54*self.position*scale))
        self.coords(self.focus_mark,10*scale,(40+54*self.position)*scale)
        self.itemconfigure(self.focus_mark,font=self.font)
        for i,(name,photo,text,value) in enumerate(self.items):
            photo=glyph(('person','upload','folder')[i],'#e1d1ff').create_scaled_photo_image(scale,'dark')
            self.itemconfigure(self.icons[i],image=photo)
            self.coords(self.icons[i],39*scale,(40+54*i)*scale)
            self.itemconfigure(text,font=self.font)
            self.coords(text,(58+3*value)*scale,(40+54*i)*scale)
            self.items[i]=name,photo,text,value
        self.update_hover()

    def hit(self,event):
        x,y = event.x/self.scale,event.y/self.scale
        i = round((y-40)/54)
        if 0<=i<len(self.items) and 16<=x<=202 and abs(y-40-54*i)<=23:
            return i

    def motion(self,event):
        self.highlight(self.hit(event))

    def highlight(self,i):
        if self.hover != i:
            self.hover = i
            self.configure(cursor='hand2' if i is not None else '')
            self.update_hover()

    def update_hover(self):
        if self.hover is None or self.hover == self.index:
            self.itemconfigure(self.hover_glow,state='hidden')
        else:
            self.coords(self.hover_glow,0,round(self.hover*54*self.scale))
            self.itemconfigure(self.hover_glow,state='normal')

    def click(self,event):
        i = self.hit(event)
        if i is not None:
            self.command(self.items[i][0])

    def move_by(self,delta):
        self.command(self.items[(self.index+delta)%len(self.items)][0])
        self.focus_set()
        return 'break'

    def step(self,dt):
        self.clock += dt
        if self.position != self.index:
            self.position += (self.index-self.position)*(1-exp(-25*dt))
            if abs(self.position-self.index)<.002:
                self.position = self.index
            y = round(54*self.position*self.scale)
            self.coords(self.pill,0,y)
            self.coords(self.focus_mark,10*self.scale,y+40*self.scale)
        level = round(11.5*(1+sin(self.clock*2.2)))
        if level != self.level:
            self.level = level
            self.itemconfigure(self.pill,image=self.frames[level])
        for i,(name,photo,text,value) in enumerate(self.items):
            goal = 1. if i==self.index else .86 if i==self.hover else 0.
            if value == goal:
                continue
            value += (goal-value)*(1-exp(-22*dt))
            if abs(value-goal)<.005:
                value = goal
            self.itemconfigure(text,fill=mix('#b9afce','#ffffff',value))
            self.coords(text,(58+3*value)*self.scale,(40+54*i)*self.scale)
            self.items[i] = name,photo,text,value


class Navigation(ctk.CTkFrame):
    """Violet sidebar. Keep the outgoing page painted until its replacement is ready."""
    def __init__(self, owner, repository, english=False):
        super().__init__(owner, fg_color=owner.BG, corner_radius=0)
        self.owner = owner
        self.pages = {}
        self.active = None
        self.columnconfigure(1, weight=1)
        self.columnconfigure(2, weight=0)
        self.rowconfigure(0, weight=1)
        font = owner.display_font
        self.bar = bar = ctk.CTkFrame(self, width=218, fg_color='#201632', corner_radius=20)
        bar.grid(row=0, column=0, sticky='ns',padx=(14,0),pady=14)
        bar.grid_propagate(False)
        bar.columnconfigure(0, weight=1)
        bar.rowconfigure(5, weight=1)
        self.body = ctk.CTkFrame(self, fg_color=owner.BG, corner_radius=0)
        self.body.grid(row=0, column=1, sticky='nsew', padx=18, pady=(20,14))
        self.body.grid_propagate(False)
        self.body.rowconfigure(0, weight=1)
        self.body.columnconfigure(0, weight=1)
        self.profile_host=ctk.CTkFrame(self,width=258,fg_color=self.owner.BG,corner_radius=0)
        self.profile_host.grid(row=0,column=2,sticky='ns',padx=(0,16),pady=(14,14))
        self.profile_host.grid_propagate(False)
        self.profile_host.columnconfigure(0,weight=1)
        self.profile_host.rowconfigure(0,weight=1)


        self.brand_icon = ctk.CTkLabel(bar, text='', image=owner.app_icon_image, width=46, height=46)
        self.brand_icon.grid(row=0, column=0, sticky='w', padx=20, pady=(23,24))
        wordmark = ctk.CTkFrame(bar, fg_color='transparent')
        wordmark.grid(row=0, column=0, sticky='w', padx=(78,0))
        ctk.CTkLabel(wordmark, text='Krite', height=29, text_color='#faf7ff',
                     font=ctk.CTkFont(font,24,'bold')).pack(anchor='w')
        self.version = ctk.CTkLabel(wordmark, text='', height=16, text_color='#b4a8cf',
                                    font=ctk.CTkFont(font,11))
        self.version.pack(anchor='w')
        ctk.CTkLabel(bar, text='M E N U' if english else 'М Е Н Ю', height=20,
                     text_color='#a198b6',font=ctk.CTkFont(font,10,'bold')).grid(
                     row=1,column=0,sticky='w',padx=24,pady=(4,7))
        self.menu = NeonMenu(bar,font,self.set)
        self.menu.grid(row=2,column=0,sticky='ew')
        self.github = ctk.CTkButton(bar, text='GitHub', image=glyph('branch','#ddd1fa'),
                     height=39, corner_radius=11, font=ctk.CTkFont(font,13,'bold'),
                     text_color='#ede7ff',fg_color='#302940', hover_color='#43385c',
                     command=lambda: webbrowser.open_new_tab('https://github.com/' + repository))
        self.github.grid(row=8, column=0, sticky='ew', padx=14, pady=(0,20))

    def add(self, name):
        i = len(self.pages)
        page = ctk.CTkFrame(self.body, fg_color=self.owner.BG, corner_radius=0)
        self.pages[name] = page
        self.menu.add(name)
        self.owner.bind(f'<Alt-KeyPress-{i+1}>',lambda _: self.set(name),add='+')
        if self.active is None:
            self.set(name)
            self.step(1.)
        return page

    def set(self, name):
        if name == self.active:
            return
        page = self.pages[name]
        previous = self.active
        self.active = name
        self.menu.index = tuple(self.pages).index(name)
        self.menu.update_hover()
        # Map the incoming widgets behind the old page. Only then change the
        # stacking order and unmap the old controls to exclude them from Tab.
        if previous is not None:
            page.lower(self.pages[previous])
        page.grid(row=0,column=0,sticky='nsew')
        if previous is not None:
            self.owner.focus_set()
            page.update_idletasks()
            page.lift()
            self.pages[previous].grid_remove()
        if hasattr(self,'on_change'):
            self.on_change()

    def step(self,dt):
        self.menu.step(dt)

    def get(self):
        return self.active

    def tab(self,name):
        return self.pages[name]

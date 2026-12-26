"""Presentation primitives for Krite's Nova workspace.

No application actions or persistent state are owned by this module.
"""
from functools import lru_cache
from math import exp
from PIL import Image, ImageDraw, ImageFilter, ImageChops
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
    if kind == 'person':
        circle(12, 7, 4)
        d.arc((12, 52, 84, 105), 180, 360, ink, 7)
    elif kind == 'folder':
        line((2,19),(2,5),(9,5),(12,8),(22,8),(22,19),(2,19))
    elif kind == 'upload':
        line((3,15),(3,21),(21,21),(21,15))
        line((12,16),(12,3))
        line((6,9),(12,3),(18,9))
    elif kind == 'refresh':
        d.arc((12,12,84,84), 42,327, ink,7)
        line((21,2),(21,8),(15,8))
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


@lru_cache(maxsize=1)
def aurora():
    """Static translucent-looking light field; no render loop or network."""
    w,h = 900,200
    im = Image.new('RGB',(w,h),'#1c1929')
    overlay = Image.new('RGB',(w,h))
    d = ImageDraw.Draw(overlay)
    d.ellipse((80,-200,730,165), fill='#3f2361')
    d.ellipse((360,58,1050,270), fill='#17354f')
    im = ImageChops.add(im,overlay.filter(ImageFilter.GaussianBlur(92)))
    d = ImageDraw.Draw(im,'RGBA')
    for i in range(6):
        d.ellipse((220+i*37,-180+i*13,1010+i*26,260+i*16),
                  outline=(162,130,255,18-i*2),width=2)
    fade=Image.new('L',(w,h))
    fade.putdata([round(255*min(1,x/150,(w-1-x)/150,y/45,(h-1-y)/45)**1.6)
                  for y in range(h) for x in range(w)])
    return Image.composite(im,Image.new('RGB',(w,h),'#1c1929'),fade)


class Navigation(ctk.CTkFrame):
    """Persistent workspace pages and an animated sidebar selection indicator."""
    def __init__(self, owner):
        super().__init__(owner, fg_color='transparent', corner_radius=0)
        self.owner = owner
        self.pages, self.buttons = {}, {}
        self.active = None
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        self.bar = ctk.CTkFrame(self, width=208, fg_color='#171624', corner_radius=18,
                               border_width=1, border_color='#343044')
        self.bar.grid(row=0, column=0, sticky='ns', padx=(0,14))
        self.bar.grid_propagate(False)
        self.bar.columnconfigure(0, weight=1)
        self.body = ctk.CTkFrame(self, fg_color='transparent', corner_radius=0)
        self.body.grid(row=0,column=1,sticky='nsew')
        self.body.rowconfigure(0,weight=1)
        self.body.columnconfigure(0,weight=1)
        self.rail = ctk.CTkFrame(self.bar,width=3,height=29,corner_radius=2,fg_color='#bf9dff')
        self.marker_y = self.marker_target = 19.
        self.rail.place(x=7,y=self.marker_y)
        self.footer = ctk.CTkFrame(self.bar,fg_color='#211e31',corner_radius=13,
                                   border_color='#39334d',border_width=1)
        self.footer.place(relx=.5,rely=1,anchor='s',relwidth=.87,y=-14)
        self.version = ctk.CTkLabel(self.footer,text='',text_color='#a8a0c0',
                                     font=ctk.CTkFont(owner.display_font,11))
        self.version.pack(padx=9,pady=8)
        self.rail.lift()

    def add(self, name):
        i = len(self.pages)
        key = ('person','upload','folder')[i]
        page = ctk.CTkFrame(self.body, fg_color='transparent', corner_radius=0)
        self.pages[name] = page
        button = ctk.CTkButton(self.bar, text=name, height=43, width=181, corner_radius=11,
                               image=glyph(key,'#b6a9d2'), compound='left', anchor='w',
                               border_spacing=9, font=ctk.CTkFont(self.owner.display_font,12,'bold'),
                               fg_color='transparent',text_color=self.owner.MUTED,
                               hover_color='#2b273c', command=lambda: self.set(name))
        button.grid(row=i,column=0,sticky='ew',padx=(13,10),pady=(12 if i == 0 else 5,0))
        self.buttons[name] = button
        if self.active is None:
            self.set(name)
        self.rail.lift()
        return page

    def set(self, name):
        if name == self.active:
            return
        if name not in self.pages:
            raise KeyError(name)
        if self.active is not None:
            self.pages[self.active].grid_forget()
            self.buttons[self.active].configure(fg_color='transparent',text_color=self.owner.MUTED)
        self.active = name
        self.buttons[name].configure(fg_color='#403353',text_color='#f8f2ff')
        i = tuple(self.pages).index(name)
        self.marker_target = 19+48*i
        self.pages[name].grid(row=0,column=0,sticky='nsew')
        self.rail.lift()
        if hasattr(self,'on_change'):
            self.on_change()

    def step(self,dt):
        delta = self.marker_target - self.marker_y
        if abs(delta) < .15:
            if delta:
                self.marker_y = self.marker_target
                self.rail.place_configure(y=self.marker_y)
            return
        self.marker_y += delta*(1-exp(-20*dt))
        self.rail.place_configure(y=self.marker_y)

    def get(self):
        return self.active

    def tab(self,name):
        return self.pages[name]

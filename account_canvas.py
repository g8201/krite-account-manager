"""A single native display surface for the account viewport.

Rows are canvas items, never child windows. Scrolling moves the backing store;
only offscreen slots are rebound. No files, HTTP, or image decoding in paint().
"""
import math
import time
import tkinter as tk
import tkinter.font as tkfont
import customtkinter as ctk


def row_layout(width, scale):
    """Shared draw/hit geometry; all controls use the same row center."""
    delete = width - 46 * scale
    pin = delete - 38 * scale
    enter = pin - 94 * scale
    return dict(select=22 * scale, avatar=44 * scale, text=100 * scale,
                token=enter - 128 * scale, enter=enter, pin=pin, delete=delete)


class AccountCanvas(ctk.CTkFrame):
    def __init__(self, parent, app, **ignored):
        super().__init__(parent, fg_color=app.BG, corner_radius=0)
        self.app=app
        self.columnconfigure(0,weight=1)
        self.rowconfigure(0,weight=1)
        self.canvas=tk.Canvas(self,bg=app.BG,highlightthickness=0,bd=0,yscrollincrement=1,takefocus=True)
        self.canvas.grid(row=0,column=0,sticky='nsew')
        self._parent_canvas=self.canvas
        self.bar=ctk.CTkScrollbar(self,command=self.scroll,width=10,fg_color=app.BG,
                                 button_color='#483e59',button_hover_color='#a98bef')
        self.bar.grid(row=0,column=1,sticky='ns',padx=(3,0))
        self.canvas.configure(yscrollcommand=self.scrolled)
        self.canvas.bind('<Configure>',self.resize)
        self.canvas.bind('<MouseWheel>',self.wheel)
        self.canvas.bind('<Button-3>',self.token_info)
        self.canvas.bind('<Button-4>',lambda e:self.wheel_delta(120))
        self.canvas.bind('<Button-5>',lambda e:self.wheel_delta(-120))
        self.canvas.bind('<Motion>',self.motion)
        self.canvas.bind('<Leave>',self.leave)
        self.canvas.bind('<Button-1>',self.press)
        self.canvas.bind('<ButtonRelease-1>',self.release)
        self.canvas.bind('<Return>',lambda _:self.activate('enter'))
        self.canvas.bind('<Delete>',lambda _:self.activate('delete'))
        self.canvas.bind('<Up>',lambda _:self.focus_row(-1))
        self.canvas.bind('<Down>',lambda _:self.focus_row(1))
        self.canvas.bind('<space>',lambda _:self.activate('pin'))
        self.rows=[]; self.index={}; self.slots=[]; self.visible={}
        self.signature=None; self.layout=None; self.fonts={}; self.fit_cache={}
        self.target=None; self.drag_offset=None; self.viewport_callback=None
        self.content_height=1; self.hover=None; self.down=None; self.focused=None
        self.paint_ms=[]; self.scroll_frames=[]; self.moves={}; self.move_started=0
        self.dirty=True; self.last_range=None
        self.last_scale=self.scale()
        self.empty=self.canvas.create_text(0,0,text='',fill=app.MUTED,anchor='n')

    def scale(self):
        return self._get_widget_scaling()

    def set_rows(self, rows, animate=False):
        rows=list(rows)
        signature=tuple((r['steam_id'],r.get('name'),r.get('login'),r.get('pinned'),r.get('group_id'),r.get('source'),r.get('result')) for r in rows)
        active=self.app.account_signature[1] if self.app.account_signature else 0
        signature=(signature,active,tuple(sorted(self.app.group_names.items())))
        if signature==self.signature:
            return
        previous={s['sid']:s['y'] for s in self.slots if s['sid'] is not None}
        self.signature=signature; self.rows=rows; self.index={r['steam_id']:i for i,r in enumerate(rows)}
        self.content_height=max(1,round(len(rows)*80*self.scale()))
        self.canvas.configure(scrollregion=(0,0,1,self.content_height))
        self.moves={sid:(old,(self.index[sid]*80+4)*self.scale()) for sid,old in previous.items()
                    if animate and sid in self.index and abs(old-(self.index[sid]*80+4)*self.scale())<self.canvas.winfo_height()}
        self.move_started=time.perf_counter()
        self.dirty=True
        self.last_range=None
        self.paint()

    def resize(self,event=None):
        scale=self.scale()
        if scale!=self.last_scale:
            logical_top=self.canvas.canvasy(0)/self.last_scale
            self.last_scale=scale
            self.content_height=max(1,round(len(self.rows)*80*scale))
            self.target=None
            self.moves={}
            self.canvas.configure(scrollregion=(0,0,1,self.content_height))
            self.canvas.yview_moveto(logical_top/max(1,len(self.rows)*80))
        self.layout=None; self.dirty=True; self.paint()

    def scrolled(self,first,last):
        self.bar.set(first,last)
        self.paint()

    def scroll(self,*args):
        self.target=None; self.moves={}
        self.canvas.yview(*args)

    def reset_scroll(self):
        self.target=None; self.moves={}

    def wheel(self,event):
        return self.wheel_delta(event.delta)

    def wheel_delta(self,delta):
        if not delta: return 'break'
        self.moves={}
        top,bottom=self.canvas.yview()
        if bottom-top>=1: return 'break'
        base=top if self.target is None else self.target
        self.target=max(0,min(1-(bottom-top),base-delta/120*76*self.scale()/self.content_height))
        return 'break'

    def step(self,dt):
        moving=self.target is not None
        if moving:
            top,bottom=self.canvas.yview()
            goal=min(self.target,max(0,1-(bottom-top)))
            distance=goal-top
            if abs(distance)*self.content_height<.7:
                value=goal; self.target=None; self.dirty=True
            else:
                value=top+distance*(1-math.exp(-22*dt))
            self.canvas.yview_moveto(value)
            self.scroll_frames.append(time.perf_counter())
            if len(self.scroll_frames)>1200: del self.scroll_frames[:600]
        if self.moves:
            self.dirty=True
            if time.perf_counter()-self.move_started>=.22: self.moves={}
        self.paint()
        return moving or bool(self.moves)

    def new_slot(self):
        c=self.canvas
        tag='row'+str(len(self.slots))
        s={'tag':tag,'sid':None,'y':0,'model':None,'photo':None,'hover':False}
        for key in ('card','avatar_bg','enter_bg','pin_bg','delete_bg','token_bg','state_bg','select_bg'):
            s[key]=c.create_polygon(0,0,0,0,0,0,smooth=True,splinesteps=10,fill=self.app.CARD,outline='',tags=tag)
        s['image']=c.create_image(0,0,anchor='nw',tags=tag)
        for key in ('initial','title','detail','enter','delete','token','state','select'):
            s[key]=c.create_text(0,0,text='',anchor='w' if key in ('title','detail') else 'center',tags=tag)
        s['pin']=c.create_image(0,0,tags=tag)
        self.slots.append(s)
        return s

    def rounded(self,item,x,y,w,h,r,**kw):
        r=min(r*1.7,w/2,h/2)
        self.canvas.coords(item,x+r,y,x+w-r,y,x+w,y,x+w,y+r,x+w,y+h-r,x+w,y+h,x+w-r,y+h,x+r,y+h,x,y+h,x,y+h-r,x,y+r,x,y)
        if kw: self.canvas.itemconfigure(item,**kw)

    def clipped(self,text,width,font):
        key=(text,width,str(font))
        if key in self.fit_cache: return self.fit_cache[key]
        if font.measure(text)<=width: result=text
        else:
            lo,hi=0,len(text)
            while lo<hi:
                mid=(lo+hi+1)//2
                if font.measure(text[:mid]+'…')<=width: lo=mid
                else: hi=mid-1
            result=text[:lo]+'…'
        if len(self.fit_cache)>4000: self.fit_cache.clear()
        self.fit_cache[key]=result
        return result

    def paint(self):
        if not self.winfo_exists() or not self.canvas.winfo_ismapped(): return
        started=time.perf_counter()
        c=self.canvas; scale=self.scale(); w=c.winfo_width(); h=c.winfo_height()
        if w<2 or h<2: return
        step=80*scale
        first=max(0,int(c.canvasy(0)//step)-5)
        last=min(len(self.rows),math.ceil((c.canvasy(0)+h)/step)+6)
        geometry=(round(w),round(scale,3))
        view=(first,last,geometry)
        if self.last_range==view and not self.dirty: return
        if geometry!=self.layout:
            self.layout=geometry; self.fit_cache.clear()
            self.fonts={key:tkfont.Font(family=self.app.display_font,size=-round(size*scale),weight=weight)
                        for key,size,weight in [('title',15,'bold'),('detail',11,'normal'),('button',11,'bold'),('initial',20,'bold'),('symbol',18,'normal')]}
        needed={r['steam_id'] for r in self.rows[first:last]}
        retained={s['sid']:s for s in self.slots if s['sid'] in needed}
        free=[s for s in self.slots if s['sid'] not in needed]
        for s in free: s['sid']=None
        visible={}
        for i in range(first,last):
            row=self.rows[i]; sid=row['steam_id']
            slot=retained.get(sid)
            if slot is None: slot=free.pop() if free else self.new_slot()
            slot['sid']=sid
            y=(i*80+4)*scale
            if sid in self.moves:
                t=min(1,(time.perf_counter()-self.move_started)/.22)
                y0,y1=self.moves[sid]; y=y0+(y1-y0)*(1-(1-t)**3)
            self.draw(slot,row,y,w,scale,geometry)
            visible[sid]=slot
        for s in self.slots:
            if s['sid'] not in needed:
                c.itemconfigure(s['tag'],state='hidden'); s['sid']=None
                s['model']=None  # A hidden pooled row must be fully shown on reuse.
        self.visible=visible
        self.app.tiles=visible  # identity map for selection, cache retention, diagnostics
        self.last_range=view; self.dirty=False
        c.coords(self.empty,w/2,50*scale)
        c.itemconfigure(self.empty,text='' if self.rows else ('No saved accounts' if self.app.LANGUAGE_UI=='en' else 'Нет сохранённых аккаунтов'),font=self.fonts['title'])
        self.paint_ms.append((time.perf_counter()-started)*1000)
        if len(self.paint_ms)>1000: del self.paint_ms[:500]
        for sid in needed:
            if sid not in self.app.avatar_images and sid not in self.app.disk_pending:
                self.app.request_avatar(sid)

    def draw(self,s,row,y,width,scale,geometry):
        c=self.canvas; a=self.app; sid=row['steam_id']
        picture=a.avatar_images.get(sid)
        # Freeze a row's current picture during a gesture; never blank it for refresh.
        if self.target is not None and s.get('model') and s['model'][0]==sid:
            picture=s.get('picture')
        s['picture']=picture
        active=(int(sid)&0xffffffff)==(a.account_signature[1] if a.account_signature else 0)
        hover=sid==self.hover
        selected=sid in a.selected_sids
        native=row.get('source')=='steam'
        badge=('Steam','#2c3041','#bbbed1') if native else a.token_badge(sid)
        name=' '.join(str(row.get('name') or row.get('login') or sid).split())
        detail=a.account_detail(row)
        model=(sid,name,detail,row.get('pinned'),row.get('result'),picture,active,hover,badge,geometry,selected,native)
        if s['model']==model:
            delta=y-s['y']
            if delta: c.move(s['tag'],0,delta)
            s['y']=y
            return
        c.itemconfigure(s['tag'],state='normal')
        x=2*scale; w=width-5*scale; height=70*scale
        border=a.ACCENT if selected else a.GLOW if hover else a.ACCENT if active else '#665082' if row.get('pinned') else a.EDGE
        bg=a.CARD_HOVER if hover else a.ACTIVE_CARD if active else a.CARD
        self.rounded(s['card'],x,y,w,height,12*scale,fill=bg,outline=border,width=max(1,scale))
        layout=row_layout(width,scale)
        center=y+35*scale
        self.rounded(s['select_bg'],layout['select']-8*scale,center-8*scale,16*scale,16*scale,4*scale,
                     fill=a.ACCENT if selected else bg,outline=a.ACCENT if selected else a.MUTED,width=max(1,scale))
        c.coords(s['select'],layout['select'],center)
        c.itemconfigure(s['select'],text='✓' if selected else '',fill=a.TEXT,font=self.fonts['button'])
        self.rounded(s['avatar_bg'],layout['avatar'],y+14*scale,42*scale,42*scale,10*scale,fill=a.avatar_color(sid))
        c.coords(s['image'],layout['avatar'],y+14*scale)
        s['photo']=picture.create_scaled_photo_image(scale,'dark') if picture else None
        c.itemconfigure(s['image'],image=s['photo'] or '')
        c.coords(s['initial'],layout['avatar']+21*scale,center)
        c.itemconfigure(s['initial'],text='' if picture else name[:1].upper(),fill=a.TEXT,font=self.fonts['initial'])
        # Fixed controls, remaining width is measured before shortening the name.
        action=layout['enter']; tokenx=layout['token']
        for key,text,yy,font,ink in [('title',name,y+25*scale,'title',a.TEXT),('detail',detail,y+46*scale,'detail',a.MUTED)]:
            c.coords(s[key],layout['text'],yy)
            c.itemconfigure(s[key],text=self.clipped(text,max(10,tokenx-layout['text']-12*scale),self.fonts[font]),font=self.fonts[font],fill=ink)
        english=a.LANGUAGE_UI=='en'
        for key,left,bw,label,ink,fill in [('enter',action,84,'Sign in' if english else 'Войти','#eee2ff','#49375f'),
                   ('pin',layout['pin'],30,'◆' if row.get('pinned') else '◇','#d9c2ff','#403050' if row.get('pinned') else bg),
                   ('delete',layout['delete'],30,'×','#c2afcf',bg)]:
            self.rounded(s[key+'_bg'],left,y+18*scale,bw*scale,34*scale,8*scale,fill=fill)
            c.coords(s[key],left+bw*scale/2,y+35*scale)
            if key=='pin':
                s['pin_photo']=a.pin_icons[bool(row.get('pinned'))].create_scaled_photo_image(scale,'dark')
                c.itemconfigure(s[key],image=s['pin_photo'])
            else:
                c.itemconfigure(s[key],text=label,fill=ink,font=self.fonts['button' if key=='enter' else 'symbol'])
        state=('●  Active' if english else '●  Сейчас') if active else ('Invalid' if english else 'Невалид') if row.get('result')=='invalid' else ''
        by=y+(48 if state else 35)*scale
        self.rounded(s['token_bg'],tokenx,by-11*scale,112*scale,22*scale,7*scale,fill=badge[1])
        c.coords(s['token'],tokenx+56*scale,by)
        c.itemconfigure(s['token'],text=badge[0],fill=badge[2],font=self.fonts['button'])
        self.rounded(s['state_bg'],tokenx,y+11*scale,112*scale,22*scale,7*scale,fill='#193b38' if active else '#492534')
        c.coords(s['state'],tokenx+56*scale,y+22*scale)
        c.itemconfigure(s['state'],text=state,fill='#a9e6cb' if active else '#f2b5c7',font=self.fonts['button'],state='normal' if state else 'hidden')
        c.itemconfigure(s['state_bg'],state='normal' if state else 'hidden')
        s.update(model=model,y=y)

    def invalidate(self,sid=None):
        if sid is None or sid in self.visible:
            self.dirty=True

    def hit(self,event):
        y=self.canvas.canvasy(event.y); scale=self.scale()
        slot=next((s for s in self.visible.values() if s['y']<=y<=s['y']+70*scale),None)
        if slot is None: return None
        sid=slot['sid']; x=event.x; w=self.canvas.winfo_width()
        layout=row_layout(w,scale)
        if sid not in self.index: return None
        native=self.rows[self.index[sid]].get('source')=='steam'
        op='delete' if layout['delete']<=x<layout['delete']+30*scale else 'pin' if layout['pin']<=x<layout['pin']+30*scale else 'enter' if layout['enter']<=x<layout['enter']+84*scale else 'token' if not native and layout['token']<=x<layout['token']+112*scale else 'row'
        return sid,op

    def motion(self,event):
        hit=self.hit(event); sid=hit[0] if hit else None
        if sid!=self.hover:
            self.hover=sid; self.dirty=True
        self.canvas.configure(cursor='hand2' if hit and hit[1]!='row' else '')

    def leave(self,event=None):
        self.hover=None; self.dirty=True

    def press(self,event):
        self.down=self.hit(event); self.canvas.focus_set()
        if self.down: self.focused=self.down[0]

    def release(self,event):
        hit=self.hit(event)
        if hit and hit==self.down: self.invoke(*hit)
        self.down=None

    def activate(self,op):
        if self.focused in self.index: self.invoke(self.focused,op)

    def token_info(self,event):
        hit=self.hit(event)
        if hit and hit[1]=='token':self.app.token_details(hit[0])

    def invoke(self,sid,op):
        if sid not in self.index: return
        if op=='enter': self.app.account_action(sid)
        elif op=='delete': self.app.account_action(sid,True)
        elif op=='pin': self.app.toggle_pin(sid)
        elif op=='token' and self.rows[self.index[sid]].get('source')!='steam': self.app.check_tokens((sid,))
        elif op=='row': self.app.toggle_account_selection(sid)

    def focus_row(self,delta):
        if not self.rows: return
        i=max(0,min(len(self.rows)-1,self.index.get(self.focused,0)+delta))
        self.focused=self.rows[i]['steam_id']; self.hover=self.focused; self.dirty=True
        y=i*80*self.scale(); top=self.canvas.canvasy(0); h=self.canvas.winfo_height()
        if y<top: self.canvas.yview_moveto(y/self.content_height)
        elif y+80*self.scale()>top+h: self.canvas.yview_moveto((y+80*self.scale()-h)/self.content_height)

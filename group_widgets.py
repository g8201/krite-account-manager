"""Native group rows and a themed popup selector; no per-account child windows."""
import math
import tkinter as tk
import tkinter.font as tkfont
import customtkinter as ctk


class GroupList(ctk.CTkFrame):
    def __init__(self,parent,app):
        super().__init__(parent,fg_color='transparent',corner_radius=0)
        self.app=app; self.rows=[]; self.slots=[]; self.selected=None; self.signature=None
        self.layout=None; self.target=None
        self.columnconfigure(0,weight=1); self.rowconfigure(0,weight=1)
        self.canvas=tk.Canvas(self,bg=app.CARD,highlightthickness=0,bd=0,yscrollincrement=1)
        self.canvas.grid(row=0,column=0,sticky='nsew')
        self._parent_canvas=self.canvas
        self.bar=ctk.CTkScrollbar(self,width=10,command=self.scroll,fg_color=app.CARD,
                                 button_color='#493e59',button_hover_color=app.ACCENT)
        self.bar.grid(row=0,column=1,sticky='ns')
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.canvas.bind('<Configure>',lambda _:self.draw())
        self.canvas.bind('<MouseWheel>',lambda e:self.wheel(e.delta))
        self.canvas.bind('<Button-4>',lambda _:self.wheel(120))
        self.canvas.bind('<Button-5>',lambda _:self.wheel(-120))
        self.canvas.bind('<Button-1>',self.click)
        self.empty=self.canvas.create_text(0,0,text='',fill=app.MUTED,anchor='n',width=200)
        for i in range(24):
            tag='g'+str(i)
            slot=dict(tag=tag,sid=None,photo=None,model=None)
            slot['card']=self.canvas.create_polygon(0,0,1,1,2,2,smooth=True,splinesteps=12,fill='#180e29',outline=app.EDGE,tags=tag)
            slot['image']=self.canvas.create_image(0,0,anchor='nw',tags=tag)
            for key in ('initial','name','sidtext','detail'):
                slot[key]=self.canvas.create_text(0,0,text='',anchor='w',tags=tag)
            self.canvas.itemconfigure(tag,state='hidden');self.slots.append(slot)

    def set_rows(self,rows,empty,reset=False):
        self.rows=list(rows);self.empty_text=empty
        self.signature=tuple((r['steam_id'],r.get('name'),self.app.account_detail(r)) for r in rows)
        if reset:self.target=None;self.canvas.yview_moveto(0)
        self.draw()
        for row in self.rows:self.app.request_avatar(row['steam_id'])

    def scroll(self,*args):
        self.target=None;self.canvas.yview(*args)

    def wheel(self,delta):
        top,bottom=self.canvas.yview()
        if bottom-top>=1:return 'break'
        base=top if self.target is None else self.target
        total=max(1,len(self.rows)*78*self._get_widget_scaling())
        self.target=max(0,min(1-(bottom-top),base-delta/120*70*self._get_widget_scaling()/total))
        return 'break'

    def step(self,dt):
        if self.target is None:return False
        top,bottom=self.canvas.yview()
        goal=min(self.target,max(0,1-(bottom-top)))
        if abs(goal-top)*max(1,len(self.rows)*78*self._get_widget_scaling())<.7:
            value=goal;self.target=None
        else:value=top+(goal-top)*(1-math.exp(-22*dt))
        self.canvas.yview_moveto(value)
        return True

    def select(self,sid):
        if sid==self.selected:return
        self.selected=sid;self.draw()

    def avatar_changed(self,sid):
        if any(r['steam_id']==sid for r in self.rows):self.draw()

    def draw(self):
        if not self.winfo_exists():return
        c=self.canvas;s=self._get_widget_scaling();width=max(c.winfo_width(),self.winfo_width()-14*s,100*s)
        geometry=(round(width),s)
        if geometry!=self.layout:
            self.layout=geometry
            self.fonts={k:tkfont.Font(family=self.app.display_font,size=-round(size*s),weight=weight)
                        for k,size,weight in [('name',13,'bold'),('small',10,'normal'),('initial',20,'bold')]}
        c.configure(scrollregion=(0,0,1,max(1,round(len(self.rows)*78*s))))
        for slot,row in zip(self.slots,self.rows):
            sid=row['steam_id'];picture=self.app.avatar_images.get(sid)
            name=' '.join(str(row.get('name') or sid).split());detail=self.app.account_detail(row)
            model=(sid,name,detail,picture,self.selected==sid,geometry)
            if slot['model']==model:continue
            i=self.slots.index(slot);y=(i*78+2)*s
            c.itemconfigure(slot['tag'],state='normal')
            x,w,h,r=2*s,width-5*s,72*s,20*s
            c.coords(slot['card'],x+r,y,x+w-r,y,x+w,y,x+w,y+r,x+w,y+h-r,x+w,y+h,
                     x+w-r,y+h,x+r,y+h,x,y+h,x,y+h-r,x,y+r,x,y)
            c.itemconfigure(slot['card'],fill=self.app.ACTIVE_CARD if sid==self.selected else '#180e29',
                            outline=self.app.ACCENT if sid==self.selected else self.app.EDGE,width=max(1,s))
            c.coords(slot['image'],12*s,y+15*s)
            slot['photo']=picture.create_scaled_photo_image(s,'dark') if picture else None
            c.itemconfigure(slot['image'],image=slot['photo'] or '')
            c.coords(slot['initial'],23*s,y+36*s)
            c.itemconfigure(slot['initial'],text='' if picture else name[:1].upper(),font=self.fonts['initial'],fill=self.app.MUTED)
            for key,text,dy,font,color in [('name',name,20,'name',self.app.TEXT),('sidtext',sid,37,'small',self.app.MUTED),
                                         ('detail',detail,54,'small',self.app.MUTED)]:
                # Native canvas text cannot exceed the column or push buttons around.
                available=max(1,width-80*s);f=self.fonts[font]
                if f.measure(text)>available:
                    lo,hi=0,len(text)
                    while lo<hi:
                        mid=(lo+hi+1)//2
                        if f.measure(text[:mid]+'…')<=available:lo=mid
                        else:hi=mid-1
                    text=text[:lo]+'…'
                c.coords(slot[key],65*s,y+dy*s)
                c.itemconfigure(slot[key],text=text,font=f,fill=color)
            slot.update(sid=sid,model=model)
        for slot in self.slots[len(self.rows):]:
            if slot['sid'] is not None:c.itemconfigure(slot['tag'],state='hidden')
            slot.update(sid=None,model=None)
        c.coords(self.empty,width/2,30*s)
        c.itemconfigure(self.empty,text='' if self.rows else getattr(self,'empty_text',''),font=self.fonts['small'],width=max(40,width-20*s))

    def click(self,event):
        index=int(self.canvas.canvasy(event.y)//(78*self._get_widget_scaling()))
        if 0<=index<len(self.rows):self.app.choose_group_account(self.rows[index]['steam_id'])


class GroupPicker(ctk.CTkFrame):
    """A bounded canvas popup, instead of the Windows-native Tk Menu."""
    def __init__(self,parent,values,command=None,width=180,height=36,**style):
        self.values=list(values);self.value=self.values[0] if self.values else ''
        self.command=command;self.popup=None;self.owner_bind=None;self.items=[];self.active=0
        self.surface=style.get('dropdown_fg_color','#201e2d')
        self.hover_color=style.get('dropdown_hover_color','#403353')
        self.ink=style.get('dropdown_text_color','#f3effa')
        fg=style.get('fg_color','#2c283c')
        font=style.get('font',None)
        super().__init__(parent,width=width,height=height,corner_radius=0,fg_color='transparent')
        self.columnconfigure(0,weight=1);self.rowconfigure(0,weight=1)
        self.grid_propagate(False)
        self.face=ctk.CTkButton(self,text=self.value,anchor='w',height=height,width=width,corner_radius=style.get('corner_radius',11),
                               border_width=1,border_color='#514260',fg_color=fg,
                               hover_color=style.get('button_hover_color','#49375f'),text_color=self.ink,
                               command=self.open,**({'font':font} if font else {}))
        self.face.grid(row=0,column=0,sticky='nsew')
        from krite_ui import glyph
        self.arrow=ctk.CTkLabel(self,text='',image=glyph('chevron','#ddc1f4'),width=20,height=20,fg_color=fg)
        hover=style.get('button_hover_color','#513267')
        for widget in (self.face,self.arrow):
            widget.bind('<Enter>',lambda _:self.arrow.configure(fg_color=hover),add='+')
            widget.bind('<Leave>',lambda _:self.arrow.configure(fg_color=fg),add='+')
        self.arrow.place(relx=1,rely=.5,x=-14,anchor='center')
        self.arrow.bind('<Button-1>',lambda _:self.open())
        self.face.bind('<KeyPress-Down>',lambda _:self.open())
        self.face.bind('<space>',lambda _:self.open())
        self.bind('<Unmap>',lambda _:self.close_popup(),add='+')

    def get(self):return self.value

    def set(self,value):
        self.value=value
        # Keep the arrow separate, leaving enough room at the text's right edge.
        self.face.configure(text=value)

    def cget(self,name):
        if name=='values':return list(self.values)
        if name=='command':return self.command
        return super().cget(name)

    def configure(self,**kw):
        if 'values' in kw:
            self.values=list(kw.pop('values'));self.close_popup()
        if 'command' in kw:self.command=kw.pop('command')
        if kw:super().configure(**kw)

    def open(self):
        if self.popup is not None:
            self.close_popup();return
        if not self.values:return
        scale=self._get_widget_scaling();row=max(24,round(34*scale))
        width=max(140,self.winfo_width());height=min(len(self.values),8)*row+26
        x=self.winfo_rootx();y=self.winfo_rooty()+self.winfo_height()+5
        x=max(0,min(x,self.winfo_screenwidth()-width-6))
        if y+height>self.winfo_screenheight()-28:
            y=max(4,self.winfo_rooty()-height-5)
        p=tk.Toplevel(self.winfo_toplevel(),bg='#010203')
        if p.tk.call('tk','windowingsystem')=='win32':p.attributes('-transparentcolor','#010203')
        p.withdraw();p.overrideredirect(True);p.transient(self.winfo_toplevel())
        p.attributes('-topmost',True)
        p.geometry(f'{width}x{height}+{x}+{y}')
        self.popup=p;self.row_height=row;self.popup_width=width
        frame=ctk.CTkFrame(p,fg_color=self.surface,bg_color='#010203',corner_radius=15,
                          border_width=1,border_color='#73528e')
        frame.pack(fill='both',expand=True)
        canvas=tk.Canvas(frame,bg=self.surface,highlightthickness=0,bd=0,takefocus=True)
        canvas.pack(side='left',fill='both',expand=True,padx=8,pady=8)
        bar=ctk.CTkScrollbar(frame,width=10,command=canvas.yview,fg_color=self.surface,
                              button_color='#5a456e',button_hover_color='#a990ff')
        if len(self.values)>8:bar.pack(side='right',fill='y')
        canvas.configure(yscrollcommand=bar.set,scrollregion=(0,0,1,len(self.values)*row+10))
        self.popup_canvas=canvas
        self.active=self.values.index(self.value) if self.value in self.values else 0
        font=tkfont.Font(family=getattr(self.winfo_toplevel(),'display_font','Segoe UI'),size=-round(12*scale))
        self.items=[]
        for i,name in enumerate(self.values):
            xx,yy,ww,hh=2,3+i*row,width-35,row-2
            rr=8
            rect=canvas.create_polygon(xx+rr,yy,xx+ww-rr,yy,xx+ww,yy,xx+ww,yy+rr,
                xx+ww,yy+hh-rr,xx+ww,yy+hh,xx+ww-rr,yy+hh,xx+rr,yy+hh,xx,yy+hh,
                xx,yy+hh-rr,xx,yy+rr,xx,yy,smooth=True,splinesteps=10,
                fill=self.hover_color if i==self.active else self.surface,outline='')
            text=name
            while font.measure(text)>width-40*scale and len(text)>2:text=text[:-2]+'…'
            canvas.create_text(13*scale,5+(i+.5)*row,text=text,anchor='w',font=font,fill=self.ink)
            self.items.append(rect)
        self.popup_font=font
        canvas.bind('<Motion>',self.highlight)
        canvas.bind('<ButtonRelease-1>',self.pick)
        canvas.bind('<MouseWheel>',lambda e:canvas.yview_scroll(-int(e.delta/120),'units'))
        canvas.bind('<Button-4>',lambda _:canvas.yview_scroll(-1,'units'))
        canvas.bind('<Button-5>',lambda _:canvas.yview_scroll(1,'units'))
        canvas.bind('<Up>',lambda _:self.move(-1))
        canvas.bind('<Down>',lambda _:self.move(1))
        canvas.bind('<Return>',lambda _:self.choose(self.active))
        p.bind('<Escape>',lambda _:self.close_popup())
        p.bind('<ButtonPress-1>',self.outside)
        p.bind('<FocusOut>',lambda _:p.after_idle(self.focus_lost))
        self.owner_bind=self.winfo_toplevel().bind('<Configure>',self.owner_moved,add='+')
        p.deiconify();p.grab_set();canvas.focus_set()
        canvas.yview_moveto(max(0,(self.active-3)*row)/(len(self.values)*row+10))

    def owner_moved(self,event):
        if event.widget is self.winfo_toplevel():self.close_popup()

    def outside(self,event):
        if self.popup is not None:
            p=self.popup
            if not (p.winfo_rootx()<=event.x_root<p.winfo_rootx()+p.winfo_width() and
                    p.winfo_rooty()<=event.y_root<p.winfo_rooty()+p.winfo_height()):
                self.close_popup()

    def focus_lost(self):
        if self.popup is None:return
        focus=self.popup.focus_get()
        if focus is None or focus.winfo_toplevel() is not self.popup:self.close_popup()

    def highlight(self,event):
        i=int((self.popup_canvas.canvasy(event.y)-5)//self.row_height)
        if 0<=i<len(self.values):self.mark(i)

    def mark(self,index):
        if self.items:
            self.popup_canvas.itemconfigure(self.items[self.active],fill=self.surface)
            self.active=index
            self.popup_canvas.itemconfigure(self.items[self.active],fill=self.hover_color)

    def move(self,delta):
        self.mark(max(0,min(len(self.values)-1,self.active+delta)))
        self.popup_canvas.yview_moveto(max(0,(self.active-3)*self.row_height)/(len(self.values)*self.row_height+10))

    def pick(self,event):
        i=int((self.popup_canvas.canvasy(event.y)-5)//self.row_height)
        if 0<=i<len(self.values):self.choose(i)

    def choose(self,index):
        value=self.values[index]
        self.set(value);self.close_popup()
        if self.command:self.command(value)

    def close_popup(self):
        if self.owner_bind:
            self.winfo_toplevel().unbind('<Configure>',self.owner_bind)
            self.owner_bind=None
        if self.popup:
            p=self.popup;self.popup=None
            try:p.grab_release();p.destroy()
            except tk.TclError:pass

    def destroy(self):
        self.close_popup()
        super().destroy()

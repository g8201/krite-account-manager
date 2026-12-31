"""Synthetic GUI regression for source tabs, centering, drawer and runtime language."""
import os
import subprocess
import sys
import unittest
from pathlib import Path

class AmethystUI(unittest.TestCase):
    @unittest.skipUnless(sys.platform=='win32','requires a Windows desktop')
    def test_runtime_language_and_source_filter(self):
        subprocess.run([sys.executable,__file__,'--ui'],check=True,timeout=45)

def review():
    import tempfile,time
    from contextlib import ExitStack
    from unittest.mock import patch
    from PIL import Image
    import app,app_en,krite_ui,launcher,preferences,traceback
    with tempfile.TemporaryDirectory() as folder,ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ,LOCALAPPDATA=folder))
        steam=Path(folder)/'Steam';(steam/'config').mkdir(parents=True)
        store=app.Accounts(steam,Path(folder)/'accounts.json')
        rows=[dict(steam_id=str(76561198000000000+i),name='Profile '+str(i),login='test'+str(i),
                   source='bulk' if i%2 else 'steam',group_id='',pinned=False) for i in range(6)]
        store.save(dict(accounts={r['steam_id']:r for r in rows},groups={'g':'Test group'},removed=[]))
        for module in (app,app_en):
            for name,value in [('steam_root',lambda:steam),('Accounts',lambda *a,**k:store),
                    ('DiscordPresence.run',lambda *a:None),('active_session',lambda:(0,0)),
                    ('App.check_updates',lambda *a:None),('App.auto_restore_steam_preferences',lambda *a:None)]:
                stack.enter_context(patch.object(module if '.' not in name else getattr(module,name.split('.')[0]),
                                   name.split('.')[-1],side_effect=value))
            stack.enter_context(patch.object(module,'public_download',side_effect=AssertionError('No network in GUI test')))
            stack.enter_context(patch.object(module,'launch_external',side_effect=AssertionError('No Steam in GUI test')))
        ui=app.App();errors=[];ui.report_callback_exception=lambda *a:errors.append(''.join(traceback.format_exception(*a)))
        def pump(root,ms=220):
            root.after(ms,root.quit);root.mainloop()
            assert not errors,errors
        try:
            pump(ui,1000)
            ui.source_tabs.select(1);pump(ui)
            assert len(ui.shown_rows)==3
            assert all(r.get('source')=='bulk' for r in ui.shown_rows)
            base_image=ui.source_tabs.base_photo
            ui.source_tabs.select(0)
            for _ in range(8):ui.source_tabs.step(.007)
            assert ui.source_tabs.base_photo is base_image
            assert ui.source_tabs.tk.call(str(base_image),'get',0,0)==(16,12,30)
            ui.source_tabs.select(1)
            pump(ui)
            ui.set_status('Synthetic progress','progress')
            pump(ui)
            scale=ui.status._get_widget_scaling()
            assert ui.toast.winfo_width()<=round(384*scale)+1
            assert ui.toast.winfo_height()<round(135*scale)
            ui.dismiss_toast()
            ui.withdraw()
            ui.set_status('Background progress','progress')
            pump(ui,200)
            assert ui.motion_timer is not None
            ui.dismiss_toast()
            assert ui.motion_timer is None
            ui.deiconify()
            pump(ui)
            slot=next(iter(ui.account_list.visible.values()))
            coords=ui.account_list.canvas.coords(slot['select_bg'])
            assert abs((min(coords[1::2])+max(coords[1::2]))/2 - (slot['y']+35*ui.account_list.scale()))<1
            baseline=(ui.account_list.winfo_width(),ui.account_list.winfo_height())
            for _ in range(4):ui.toggle_tokenbar();pump(ui,350)
            assert not ui.token_bar.winfo_ismapped()
            assert baseline==(ui.account_list.winfo_width(),ui.account_list.winfo_height())
            for scale in (1.,1.25,1.5):
                import customtkinter as ctk
                ctk.set_widget_scaling(scale);ctk.set_window_scaling(scale)
                ui.geometry('1100x720');pump(ui,300)
                assert ui.token_bar.master is ui.tabs.profile_host
                assert ui.tabs.menu.scale==scale
                assert tuple(ui.tabs.pages)==('Аккаунты','Массовая загрузка')
                assert not hasattr(ui,'group_filter')
            ui.bulk_tokens.insert('1.0','synthetic test input')
            ui.bulk_mode.set('launch')
            ui.token.insert(0,'synthetic')
            ui.source_tabs.select(1);pump(ui)
            ui.switch_language()
            assert preferences.load_language()=='en'
            state=ui.language_state
        finally:
            if not getattr(ui,'language_request',None):ui.close()
        krite_ui.glyph.cache_clear()
        ui=app_en.App();ui.report_callback_exception=lambda *a:errors.append(''.join(traceback.format_exception(*a)))
        try:
            launcher.restore_ui(ui,state)
            pump(ui,700)
            assert ui.bulk_tokens.get('1.0','end-1c')=='synthetic test input'
            assert ui.bulk_mode.get()=='launch'
            assert ui.token.get()=='synthetic'
            assert ui.source_tabs.index==1
            assert ui.tabs.get()=='Accounts'
            assert ui.profile_panel.caption.cget('text')=='CURRENT ACCOUNT'
            assert not errors,errors
        finally:ui.close()
if __name__=='__main__':
    if '--ui' in sys.argv:review()
    else:unittest.main()

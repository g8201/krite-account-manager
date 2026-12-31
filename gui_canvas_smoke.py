"""Exercise the actual native viewport with 1000 synthetic profiles and no client activity."""
import os
import time
import tempfile
from pathlib import Path
from contextlib import ExitStack
from unittest.mock import patch
from types import SimpleNamespace
from statistics import median
from PIL import Image
import app
import customtkinter as ctk


def check(out=None):
    errors=[]
    with tempfile.TemporaryDirectory() as temp,ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ,LOCALAPPDATA=temp))
        folder=Path(temp)/'krite-token-login'/'avatars'
        folder.mkdir(parents=True)
        rows=[dict(steam_id=str(76561198000000000+i),name=f'Profile {i:04d}',
                   login=f'user{i}',group_id='',pinned=i<3) for i in range(1000)]
        sample=Image.new('RGB',(84,84),'#b09acc')
        for row in rows: sample.save(folder/(row['steam_id']+'.png'))
        steam=Path(temp)/'Steam'
        (steam/'config').mkdir(parents=True)
        store=app.Accounts(steam,Path(temp)/'accounts.json')
        store.save(dict(accounts={r['steam_id']:r for r in rows},groups={},removed=[]))
        stack.enter_context(patch('app.steam_root',return_value=store.root))
        stack.enter_context(patch('app.Accounts',return_value=store))
        stack.enter_context(patch('app.DiscordPresence.run'))
        stack.enter_context(patch('app.active_session',return_value=(0,0)))
        stack.enter_context(patch('app.App.check_updates'))
        stack.enter_context(patch('app.App.auto_restore_steam_preferences'))
        stack.enter_context(patch('app.public_download',side_effect=AssertionError('no HTTP in UI smoke')))
        launch=stack.enter_context(patch('app.launch_external',side_effect=AssertionError('no Steam in UI smoke')))
        root=app.App()
        root.report_callback_exception=lambda *args:errors.append(args)
        def pump(ms):
            root.after(ms,root.quit);root.mainloop()
            assert not errors,errors
        def ready(predicate,seconds=8):
            end=time.monotonic()+seconds
            while not predicate() and time.monotonic()<end: pump(30)
            assert predicate()
        try:
            ready(lambda:root.winfo_ismapped() and len(root.account_list.visible)>0)
            view=root.account_list;c=view.canvas
            first=rows[0]['steam_id']
            assert first in root.avatar_images,'First mapped frame must have warm local avatar'
            assert all(s['photo'] is not None for sid,s in view.visible.items() if view.index[sid]<6)
            ready(lambda:len(root.disk_seen)==1000)
            # Hidden pooled rows must reappear even with identical cached models.
            view=root.account_list
            view.set_rows([])
            view.set_rows(root.shown_rows)
            for slot in view.visible.values():
                assert view.canvas.itemcget(slot['card'],'state') != 'hidden'
            root.refresh_accounts()
            pump(100)
            first_picture=root.avatar_images[first]
            first_photo=view.visible[first]['photo']
            nodes=tuple(c.winfo_children())
            assert not nodes,'Canvas must not contain embedded child row windows'
            assert not c.find_withtag('window')
            samples=[];positions=[]
            root.frame_intervals.clear();view.paint_ms.clear();view.scroll_frames.clear()
            def gesture(count=0):
                if count<32:
                    view.wheel(SimpleNamespace(delta=-120))
                    root.after(90,lambda:gesture(count+1))
            gesture()
            def sample_tick():
                samples.append(time.perf_counter());positions.append(c.canvasy(0))
                if len(samples)<210:root.after(16,sample_tick)
            sample_tick();pump(3700)
            assert positions[-1]>1000,positions[-1]
            assert len(set(positions))>100, 'Actual scroll positions must change across frames'
            assert tuple(c.winfo_children())==nodes
            assert len(view.slots)<32,len(view.slots)
            deltas=[(b-a)*1000 for a,b in zip(view.scroll_frames,view.scroll_frames[1:])]
            p95=sorted(deltas)[int(len(deltas)*.95)]
            print(f'1000 profiles: actual scroll median={median(deltas):.2f} ms p95={p95:.2f} ms; native paint p95={sorted(view.paint_ms)[int(len(view.paint_ms)*.95)]:.2f} ms; {len(view.slots)} pooled rows',flush=True)
            assert median(deltas)<24 and p95<45,(median(deltas),p95)
            # Direct thumb jumps cannot expose a previous account's photo/name or start I/O.
            original_count=len(view.slots)
            with patch.object(root.avatars,'local',side_effect=AssertionError('disk read during paint')):
                for fraction in (.9,.2,1,0):
                    view.scroll('moveto',fraction);pump(80)
                    for sid,slot in view.visible.items():
                        assert slot['model'][0]==sid
                        assert slot['photo'] is root.avatar_images[sid].create_scaled_photo_image(view.scale(),'dark')
            assert len(view.slots)==original_count
            assert root.avatar_images[first] is first_picture
            assert view.visible[first]['photo'] is first_photo
            root.remember_picture(first,root.avatar_images[first].cget('light_image').copy())
            assert root.avatar_images[first] is first_picture
            root.request_avatar(first,force=True)
            pump(120)
            assert root.avatar_images[first] is first_picture
            before=dict(view.visible)
            root.tabs.set('Группы');pump(180)
            root.group_name.delete(0,'end')
            root.group_action('create');pump(100)
            assert root.toast_title.cget('text')=='Группы',root.toast_title.cget('text')
            assert '1–60' in root.toast_detail.cget('text')
            assert root.toast_title.cget('text')!='Ошибка входа'
            root.set_status('Network unavailable','error')
            assert root.toast_title.cget('text') == 'Не удалось выполнить действие'
            root.dismiss_toast()
            root.tabs.set('Аккаунты');pump(180)
            assert all(view.visible[sid] is slot for sid,slot in before.items())
            assert root.avatar_images[first] is first_picture
            # Header follows the observed active SteamID, including late picture delivery.
            with patch('app.active_session',return_value=(5,int(first)&0xffffffff)):
                root.refresh_accounts();pump(60)
                assert root.current_account.cget('text') == 'Profile 0000'
                assert root.current_avatar.cget('image') is root.session_picture
                assert root.session_picture.cget('light_image').size == (256,256)
            with patch('app.active_session',return_value=(5,int(rows[1]['steam_id'])&0xffffffff)):
                root.refresh_accounts();pump(50)
                assert root.current_account.cget('text') == 'Profile 0001'
            with patch('app.active_session',return_value=(0,0)):
                root.refresh_accounts();pump(50)
                assert root.current_avatar.cget('image') is None
                assert root.current_account.cget('text') == 'Steam не запущен'
            assert root.brand_icon.cget('image') is root.app_icon_image
            # The overlay must never resize or rebase the account viewport.
            baseline=(c.winfo_height(),c.canvasy(0),id(view.visible[first]))
            root.frame_intervals.clear()
            root.toggle_tokenbar()
            opening=[]
            for _ in range(18):
                pump(16)
                if root.token_bar.winfo_ismapped():opening.append(root.token_bar.winfo_x())
                assert (c.winfo_height(),c.canvasy(0),id(view.visible[first])) == baseline
            assert root.token_open and root.token_bar.winfo_viewable()
            assert len(set(opening))>5
            overlay_intervals=root.frame_intervals[:]
            overlay_p95=sorted(overlay_intervals)[int(len(overlay_intervals)*.95)]*1000
            print(f'Token overlay: {len(set(opening))} distinct positions, p95 frame interval={overlay_p95:.2f} ms',flush=True)
            assert overlay_p95<45,overlay_p95
            root.toggle_tokenbar();pump(320)
            assert not root.token_bar.winfo_ismapped()
            root.toggle_tokenbar();pump(45);root.toggle_tokenbar();pump(45);root.toggle_tokenbar();pump(350)
            assert root.token_open and root.token_bar.winfo_viewable()
            root.toggle_tokenbar();pump(350)
            assert not root.token_bar.winfo_ismapped()
            # Groups already have row models and photo objects before first map.
            groups=root.group_lists
            before_slots=[tuple(id(slot) for slot in g.slots) for g in groups]
            assert groups[0].rows
            changes=[]
            for _ in range(5):
                started=time.perf_counter()
                root.tabs.set('Группы');root.update_idletasks()
                changes.append((time.perf_counter()-started)*1000)
                assert not groups[0].canvas.winfo_children()
                assert tuple(id(slot) for slot in groups[0].slots)==before_slots[0]
                root.tabs.set('Аккаунты');root.update_idletasks()
            print(f'Groups tab map: median={median(changes):.2f} ms, max={max(changes):.2f} ms; token overlay leaves viewport unchanged',flush=True)
            assert max(changes)<90,changes
            root.tabs.set('Группы');pump(50)
            root.open_group(next(iter(root.group_names),None));pump(100)
            picker=root.group_pick
            picker.configure(values=['Group '+str(i) for i in range(30)])
            picker.set('Group 0');picker.open();pump(70)
            assert picker.popup and picker.popup.winfo_viewable()
            assert picker.popup_canvas.cget('background') == root.CARD
            picker.move(1);picker.move(1)
            with patch.object(picker,'command') as command:
                picker.choose(2)
                command.assert_called_once_with('Group 2')
            assert picker.get() == 'Group 2' and picker.popup is None
            picker.open();pump(50);root.tabs.set('Аккаунты');pump(50)
            assert picker.popup is None
            root.refresh_groups_ui()
            root.toggle_pin(rows[4]['steam_id']);pump(350)
            assert not view.moves
            for scale in (1,1.25,1.5,2):
                ctk.set_widget_scaling(scale);ctk.set_window_scaling(scale)
                root.geometry('1000x700+0+0');pump(280)
                assert len(view.visible)>0
                assert view.content_height == round(len(view.rows)*80*scale)
                view.scroll('moveto',1);pump(50)
                assert view.rows[-1]['steam_id'] in view.visible, 'DPI must retain the entire scroll range'
                view.scroll('moveto',0);pump(50)
                for sid,slot in view.visible.items():
                    assert slot['photo'].width()==round(42*scale)
            ctk.set_widget_scaling(1);ctk.set_window_scaling(1)
            root.geometry('1180x760+0+0');pump(300)
            # Pointer actions resolve against current data, never against a recycled closure.
            sid=next(iter(view.visible));row_index=view.index[sid]
            c.yview_moveto(row_index*80/view.content_height);pump(50)
            event=SimpleNamespace(x=c.winfo_width()-140,y=35)
            resolved=view.hit(event)
            with patch.object(root,'account_action') as action:
                view.press(event);view.release(event)
                action.assert_called_once_with(resolved[0])
            if out:
                import subprocess
                subprocess.run(['import','-display',os.environ['DISPLAY'],'-window','root','-crop',
                                f'{root.winfo_width()}x{root.winfo_height()}+{root.winfo_rootx()}+{root.winfo_rooty()}',out],check=True)
            launch.assert_not_called()
            print('PASS: cold disk warm-up, cached images, zero row windows, recycling, thumb, groups error context, DPI, pin and current-row clicks',flush=True)
        finally:root.close()


if __name__=='__main__':
    import sys
    check(sys.argv[1] if len(sys.argv)>1 else None)

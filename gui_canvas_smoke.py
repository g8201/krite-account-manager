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

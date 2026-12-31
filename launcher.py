"""Single bilingual executable. Language changes rebuild the UI after workers stop."""
from preferences import load_language

def restore_ui(root,state):
    root.geometry(state['geometry'])
    root.bulk_tokens.insert('1.0',state['bulk'])
    root.bulk_mode.set(state['mode'])
    root.token.insert(0,state['token'])
    root.search.insert(0,state['query'])
    root.pinned_only=state['pinned']
    root.source_tabs.index=state['source']
    root.source_tabs.position=float(state['source'])
    root.source_tabs.draw()
    root.tabs.set(tuple(root.tabs.pages)[state['page']])
    root.render_accounts()

def run():
    language=load_language()
    state=None
    while True:
        import krite_ui
        krite_ui.glyph.cache_clear()
        if language=='en':
            from app_en import App
        else:
            from app import App
        root=App()
        if state:restore_ui(root,state)
        root.mainloop()
        request=getattr(root,'language_request',None)
        if not request:break
        language=request
        state=root.language_state
        del root
        import gc
        gc.collect()
if __name__=='__main__':
    run()

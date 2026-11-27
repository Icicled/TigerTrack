"""Shared Streamlit UI. Saved chats and stateless evaluation are separate."""
from __future__ import annotations
from src.app_safety import (MAX_INPUT_CHARS, PUBLIC_CHAT_NOTICE, ENHANCED_NOTICE,
                            SHORT_PRIVACY_NOTICE, SHORT_ENHANCED_NOTICE)
from src.input_guard import check_input
from src.semantic_safety import safety_stopped, SAFETY_MESSAGES, HISTORY_EXCLUDED_STATUSES
from .presentation import build_presentation

# Static styling only; never interpolate user or model strings into HTML/CSS.
STYLE = '''<style>
.stApp {background:#121212;color:#f4f4f4; color-scheme:dark;}
[data-testid="stSidebar"] {background:#202020;color:#f4f4f4;border-right:1px solid #393939;}
[data-testid="stHeader"] {background:#121212;}
.stApp h1,.stApp h2,.stApp h3 {color:#ffbf19;}
.stApp [data-testid="stMarkdownContainer"] p,.stApp label,.stApp [data-testid="stCaptionContainer"] p {color:#e0e0e0;}
.stApp [data-testid="stMainBlockContainer"] {max-width:1050px;}
.stApp [data-testid="stChatMessage"] {background:#1b1b1b;border:1px solid #363636;border-radius:14px;padding:1rem;}
.stApp button[kind="primary"] {background:#ffbf19;color:#161616;border:1px solid #ffbf19;font-weight:700;}
.stApp button[kind="primary"] p {color:#161616;}
.stApp button[kind="secondary"] {background:#292929;color:#f4f4f4;border-color:#5b5b5b;}
.stApp [data-baseweb="select"] > div,.stApp [data-baseweb="input"],.stApp textarea,.stApp input {background:#272727;color:#f4f4f4;}
.stApp [data-testid="stExpander"] details {border-color:#474747; background:#202020;color:#f4f4f4;}
.stApp [data-testid="stBottomBlockContainer"] {background:#121212;}
/* Gold focus/submit is a normal action, not an error. Scope to chat input. */
.stApp [data-testid="stChatInput"] {background:#272727;}
/* Streamlit/BaseWeb versions place the focus ring on different wrappers.
   Match the focused wrapper chain, including the outer chat input container. */
.stApp [data-testid="stChatInput"]:focus-within:not(:has([aria-invalid="true"])),
.stApp [data-testid="stChatInputContainer"]:focus-within:not(:has([aria-invalid="true"])),
.stApp [data-testid="stChatInput"]:focus-within:not(:has([aria-invalid="true"])) > div,
.stApp [data-testid="stChatInput"]:not(:has([aria-invalid="true"])) div:focus-within,
.stApp [data-testid="stChatInput"]:not(:has([aria-invalid="true"])) [data-baseweb="textarea"],
.stApp [data-testid="stChatInput"]:not(:has([aria-invalid="true"])) [data-baseweb="textarea"] > div,
.stApp [data-testid="stChatInput"] textarea:focus:not([aria-invalid="true"]) {
    border-color:#ffbf19 !important;
    outline-color:#ffbf19 !important;
    box-shadow:none !important;
}
/* No human avatar; retain the message's accessible role and text. */
.stApp [data-testid="stChatMessageAvatarUser"] {display:none !important;}
/* The assistant uses Streamlit's custom emoji avatar, not the built-in robot. */
.stApp [data-testid="stChatMessageAvatarCustom"],
.stApp [data-testid="stChatMessageAvatarEmoji"],
.stApp [data-testid="stChatMessage"] > div:first-child:not([data-testid="stChatMessageContent"]):not([data-testid="stChatMessageAvatarUser"]) {
    background:transparent !important; border:0 !important; box-shadow:none !important; border-radius:0 !important;
    display:flex; align-items:center; justify-content:center;
    width:2.5rem !important; height:2.5rem !important; flex-shrink:0;
    font-size:2rem !important; line-height:1.2 !important;
}
.stApp [data-testid="stChatMessageAvatarCustom"] > *,
.stApp [data-testid="stChatMessageAvatarEmoji"] > * {
    font-size:inherit !important; background:transparent !important;
    border:0 !important; box-shadow:none !important;
}
.stApp [data-testid="stChatInput"] button:not(:disabled) {
    background:#ffbf19 !important; color:#161616 !important; border-color:#ffbf19 !important;
}
.stApp [data-testid="stChatInput"] button:not(:disabled):hover {background:#ffd35b !important;}
.stApp [data-testid="stChatInput"] button:focus-visible {outline:2px solid #ffbf19; outline-offset:2px;}
.stApp [data-testid="stChatInput"] button:not(:disabled) svg {color:#161616 !important;}
/* User bubbles: right-aligned container, left-aligned plain text. The
   built-in user avatar remains in the DOM but is hidden above. */
.stApp [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
    width:fit-content !important; max-width:82%; min-width:0;
    margin-left:auto !important; margin-right:0 !important;
    align-self:flex-end; background:#ffbf19; color:#161616;
    border-color:#ffbf19; border-radius:18px; padding:.75rem 1rem;
}
.stApp [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) [data-testid="stChatMessageContent"] {
    min-width:0; width:auto; text-align:left;
}
.stApp [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) [data-testid="stText"],
.stApp [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) [data-testid="stText"] *,
.stApp [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) [data-testid="stMarkdownContainer"] p {
    color:#161616 !important; white-space:pre-wrap !important;
    overflow-wrap:anywhere; text-align:left;
}
/* A flex parent may stretch the element wrapper, but not the bubble itself. */
@media (max-width:600px) {
    .stApp [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {max-width:94%;}
}
/* Saved conversation rows only; do not restyle unrelated sidebar actions. */
[data-testid="stSidebar"] [data-testid="stVerticalBlock"][class*="st-key-"][class*="chat_list"],
[data-testid="stSidebar"] [class*="st-key-"][class*="chat_list"] [data-testid="stVerticalBlock"] {gap:.35rem;}
[data-testid="stSidebar"] [class*="chat_pick_"] button {
    justify-content:flex-start !important; text-align:left !important;
    border:1px solid transparent; background:transparent; color:#f4f4f4;
    border-radius:8px; min-height:2.1rem; padding:.35rem .55rem;
}
[data-testid="stSidebar"] [class*="chat_pick_"] button > div,
[data-testid="stSidebar"] [class*="chat_pick_"] button [data-testid="stMarkdownContainer"] {
    width:100%; text-align:left !important; justify-content:flex-start !important;
}
[data-testid="stSidebar"] [class*="chat_pick_"] button p {color:#f4f4f4; text-align:left !important; overflow-wrap:anywhere;}
[data-testid="stSidebar"] [class*="chat_pick_"] button:hover {background:#33312b;border-color:#5b5140;}
[data-testid="stSidebar"] [class*="chat_pick_"] button[kind="primary"] {background:#39352a;border-color:#ffbf19;}
[data-testid="stSidebar"] [class*="chat_pick_"] button[kind="primary"] p {color:#ffbf19;}
[data-testid="stSidebar"] [class*="chat_row_"] [data-testid="stPopoverButton"] {
    min-width:0; min-height:2.1rem; padding:.2rem; background:transparent; border:1px solid transparent;
}
[data-testid="stSidebar"] [class*="chat_row_"] [data-testid="stPopoverButton"]:hover,
[data-testid="stSidebar"] [class*="chat_row_"] [data-testid="stPopoverButton"]:focus-visible {background:#33312b;border-color:#ffbf19;}
[data-testid="stSidebar"] [class*="chat_row_"] [data-testid="stPopoverButton"] [data-testid="stIconMaterial"] {display:none;}
/* Starter suggestions are ordinary native buttons, not HTML links. */
.stApp [class*="starter_prompt_"] button {
    justify-content:flex-start; text-align:left; border-color:#494949;
    background:#1b1b1b; border-radius:12px; padding:.65rem .9rem;
}
.stApp [class*="starter_prompt_"] button [data-testid="stMarkdownContainer"] {
    width:100%; text-align:left;
}
.stApp [class*="starter_prompt_"] button p {text-align:left; color:#f4f4f4;}
.stApp [class*="starter_prompt_"] button:hover,
.stApp [class*="starter_prompt_"] button:focus-visible {border-color:#ffbf19; background:#39352a;}
</style>'''


def _plain_button_label(title):
    # Streamlit supports Markdown in button labels. Render saved titles literally.
    import re
    return re.sub(r"([\\`*_{}\[\]()#!|~$<>])", r"\\\1", str(title)).replace('\n',' ').replace('\r',' ')


def render_answer(st, message, debug):
    view = message.get('presentation')
    if not isinstance(view,dict) or view.get('version') != 1:
        # Prior databases contain text only. Keep them readable without inventing
        # structured evidence or rerunning the question.
        content = message.get('content','')
        if '**Catalog course description:**' in content:
            lead=content.split('**Catalog course description:**',1)[0]
            summary='\n\n'.join(p for p in lead.split('\n\n') if not p.startswith('Evaluated conditions:'))
            citations=[p for p in content.split('\n\n') if p.startswith('Source: ')]
            st.markdown(summary+'\n\n'+'\n\n'.join(citations))
            with st.expander('Original saved response'):
                st.markdown(content)
        else:
            st.markdown(content)
        return
    st.markdown(view['summary'])
    if view.get('fallback_notice'):
        st.caption(view['fallback_notice'])
    if view.get('citation_warning_notice'):
        st.caption(view['citation_warning_notice'])
    for line in view.get('verified_status', []):
        st.caption('Rule-engine check: ' + line)
    # Evidence is optional; an unsuccessful lookup has no source to display.
    catalog = view.get('catalog_evidence') or []
    transfer = view.get('transfer_evidence') or []
    if catalog or transfer:
        with st.expander({'retrieved':'Retrieved catalog evidence', 'transfer_candidate':'Retrieved transfer evidence'}.get(view.get('evidence_kind'), 'Verified academic result and evidence')):
            if view.get('verified_result'):
                st.markdown(view['verified_result'])
            if catalog:
                st.markdown('**Catalog evidence**')
                for i, source in enumerate(catalog):
                    if i: st.divider()
                    st.markdown('**'+source['course']+'**')
                    st.caption(source['citation'])
                    st.text(source['text'])
                if any(source.get('notice') for source in catalog):
                    st.caption('Retrieved candidate evidence; not a verified academic determination.')
            if transfer:
                st.caption('CCBC transfer equivalency workbook — source rows')
                st.dataframe(transfer,hide_index=True)
                if view.get('evidence_kind') == 'transfer_candidate':
                    st.caption('Workbook notes may describe conditional or combined mappings; a mention alone is not a confirmed equivalency.')
    if debug:
        with st.expander('Developer diagnostics'):
            st.json(view.get('diagnostics',{}))


def stateless_turn(question, mode, *, on_safety_clear=None):
    from src.academic_pipeline import ask_enhanced, build_user_summary
    from src.enhanced import ask_fully_enhanced
    options = {'on_safety_clear': on_safety_clear} if on_safety_clear is not None else {}
    payload = ask_enhanced(question, **options) if mode == 'enhanced' else ask_fully_enhanced(question, **options)
    status = payload.get('result',{}).get('status')
    if safety_stopped(payload):
        return {'payload':payload,'answer':SAFETY_MESSAGES[status],'saved':False}
    if status == 'ERROR' or payload.get('route',{}).get('safety_status') != 'CLEAR':
        raise RuntimeError('Request unsuccessful')
    answer = build_user_summary(payload) if mode == 'enhanced' else payload['final_answer']
    return {'payload':payload,'answer':answer,'saved':status not in HISTORY_EXCLUDED_STATUSES}


def submit(st, question, mode, store, cid, history):
    decision=check_input(question)
    if not decision.allowed:
        st.warning(decision.message)
        return
    # Reserve the bubble above a separate progress slot. Semantic screening
    # must finish before any submitted text is echoed.
    user_slot = st.empty()
    progress_slot = st.empty()
    shown = False

    def show_progress(message):
        with progress_slot.container():
            st.caption(message)

    def show_question():
        nonlocal shown
        if not shown:
            with user_slot.container():
                with st.chat_message('user'): st.text(question)
            shown = True
            show_progress('Checking academic evidence…')

    try:
        show_progress('Checking safety…')
        if store is None:
            out=stateless_turn(question, mode, on_safety_clear=show_question)
        else:
            from src.memory.workflow import run_conversation_turn
            out=run_conversation_turn(store,cid,question,on_safety_clear=show_question)
        payload=out['payload']; status=payload.get('result',{}).get('status')
        if safety_stopped(payload):
            user_slot.empty()
            st.warning(SAFETY_MESSAGES[status]); return
        if status == 'ERROR' or payload.get('route',{}).get('safety_status') != 'CLEAR':
            user_slot.empty()
            st.error('TigerTrack could not process this request.'); return
        if not out['saved']:
            show_question()
            with st.chat_message('assistant',avatar='🐯'):
                render_answer(st,{'content':out['answer'],'presentation':build_presentation(payload,out['answer'])},st.session_state.get('show_debug',False))
            return
        view=build_presentation(payload,out['answer'])
        pair=[{'role':'user','content':question},{'role':'assistant','content':out['answer'],'presentation':view}]
        if store is None: history.extend(pair)
        # In persistent mode the database is authoritative.
        show_question()
    except Exception:
        st.error('TigerTrack could not process or save this request. Please try again.'); return
    finally:
        progress_slot.empty()
    with st.chat_message('assistant',avatar='🐯'): render_answer(st,pair[1],st.session_state.get('show_debug',False))
    return True


def render_conversation_row(st, store, row, selected, prefix):
    """Manage a specific saved chat, not implicitly the currently open chat."""
    identifier=row['conversation_id']
    with st.container(key=prefix+'chat_row_'+identifier):
        title_col, menu_col=st.columns([5,1],gap=None,vertical_alignment='center')
        with title_col:
            if st.button(_plain_button_label(row['title']),key=prefix+'chat_pick_'+identifier,
                         type='primary' if identifier==selected else 'secondary',width='stretch'):
                if identifier!=selected:
                    st.session_state[prefix+'selected']=identifier
                    st.rerun()
        with menu_col:
            # Native popover works without custom JavaScript and remains accessible
            # on touchscreens. Inner widget/form keys are unique even for duplicate titles.
            with st.popover('⋯',help='Manage this conversation',use_container_width=True):
                st.caption(_plain_button_label(row['title']))
                with st.form(prefix+'rename_'+identifier):
                    title=st.text_input('Rename (academic title only)',value=row['title'],max_chars=80,
                                        key=prefix+'title_'+identifier)
                    if st.form_submit_button('Rename'):
                        try: store.rename(identifier,title)
                        except ValueError: st.warning('Use a short, non-private academic title.')
                        else: st.rerun()
                if st.button('Reset academic context',key=prefix+'reset_'+identifier):
                    store.reset_context(identifier); st.rerun()
                st.caption('Reset keeps previous messages but clears inherited academic context.')
                # Form submission checks explicit consent for this particular chat.
                # clear_on_submit prevents an old checkbox from authorizing a later action.
                with st.form(prefix+'delete_form_'+identifier,clear_on_submit=True):
                    confirm=st.checkbox('Confirm deletion of this chat',key=prefix+'confirm_'+identifier)
                    if st.form_submit_button('Delete conversation'):
                        if not confirm:
                            st.warning('Confirm deletion before deleting this conversation.')
                        else:
                            store.delete(identifier)
                            if st.session_state.get(prefix+'selected')==identifier:
                                st.session_state.pop(prefix+'selected',None)
                            st.rerun()


STARTER_PROMPTS = (
    'What are the prerequisites for CIS 368?',
    'I completed COSC 236 and MATH 273. Can I take COSC 237?',
    'What CCBC courses transfer to COSC 175?',
)


def render_starter_prompts(st, prefix):
    """Return a clicked prompt; submission stays in the normal chat path."""
    st.markdown('### What would you like to check?')
    selected = None
    for i, example in enumerate(STARTER_PROMPTS):
        if st.button(example, key=prefix+'starter_prompt_'+str(i), width='stretch'):
            selected = example
    return selected


def run_app(mode):
    import streamlit as st
    from src.memory.database import ConversationStore
    name='Enhanced' if mode=='enhanced' else 'Fully enhanced'
    st.set_page_config(page_title=f'TigerTrack | {name}',page_icon='🐯',layout='wide')
    st.markdown(STYLE,unsafe_allow_html=True)
    state=st.session_state
    # Never migrate previously unscreened or unrelated session history to TinyDB.
    state.pop('messages',None)
    if state.get('tt_ui_mode') != mode:
        state['tt_ui_mode']=mode; state['screened_messages']=[]
    history=state.setdefault('screened_messages',[])
    store=None; cid=None; available=True
    prefix='tt_'+mode+'_'
    with st.sidebar:
        st.title('🐯 TigerTrack')
        st.caption(name+' · Information Systems')
        stateless=st.toggle('Stateless evaluation mode',value=False,key=prefix+'stateless',help='Independent questions. No database access or inherited context.')
        if stateless:
            st.caption('Independent questions · temporary display only')
            if st.button('Clear evaluation display',key=prefix+'clear'):
                history.clear(); st.rerun()
        else:
            try:
                store=ConversationStore(mode)
                rows=store.list()
                if st.button('＋ New chat',type='primary',key=prefix+'new'):
                    state[prefix+'selected']=store.create(); st.rerun()
                if not rows:
                    state[prefix+'selected']=store.create(); rows=store.list()
                ids=[r['conversation_id'] for r in rows]
                selected=state.get(prefix+'selected')
                if selected not in ids: selected=ids[0]
                cid=selected
                state[prefix+'selected']=cid
                st.caption('Saved conversations')
                with st.container(key=prefix+'chat_list'):
                    for row in rows:
                        render_conversation_row(st,store,row,cid,prefix)
                history=store.get(cid)['messages']
            except Exception:
                available=False; st.error('Local conversation storage unavailable. Switch to stateless mode or check the installation.')
        state['show_debug']=st.toggle('Developer diagnostics',value=False,key=prefix+'debug')
        if state['show_debug'] and cid is not None and available:
            with st.expander('Conversation diagnostics'):
                st.json({'conversation_id':cid,'mode':mode})
        # Keep actionable availability warnings, not the routine status panel.
        from src.rag.config import INDEX_FILE
        if not INDEX_FILE.is_file():
            st.warning('Catalog vector index is missing. Catalog answers may be unavailable.')
        with st.expander('Privacy & academic limitations'):
            st.caption(PUBLIC_CHAT_NOTICE); st.caption(ENHANCED_NOTICE)
            st.caption('Saved chats are plaintext on this computer. Single local operator only; use synthetic or approved data.')
            st.caption('Scope refusals that pass safety screening are saved locally without changing academic context.')
            if mode == 'fully_enhanced':
                st.caption('For safe conversational, advising and scope replies, up to two recent screened user questions from the current saved chat may also be sent to the external AI service. Saved scope refusals are not reused as prior context. Reset academic context does not clear chat history; use a new chat for a fresh conversation.')
    st.title('TigerTrack')
    st.caption('Towson University · Information Systems academic assistant · '+name)
    st.caption(SHORT_PRIVACY_NOTICE)
    st.caption(SHORT_ENHANCED_NOTICE)
    if not available: return
    starter_slot = None
    starter_question = None
    if not history:
        starter_slot = st.empty()
        with starter_slot.container():
            starter_question = render_starter_prompts(st, prefix)
    for message in history:
        if message.get('role') not in ('user','assistant'): continue
        with st.chat_message(message['role'], **({'avatar':'🐯'} if message['role']=='assistant' else {})):
            if message['role']=='user': st.text(message['content'])
            else: render_answer(st,message,state['show_debug'])
    question=st.chat_input('Ask about academic requirements or CCBC transfer credits…',max_chars=MAX_INPUT_CHARS)
    if question is None:
        question = starter_question
    if question is not None:
        # Clear the entire empty-chat panel before even the local safety check.
        if starter_slot is not None:
            starter_slot.empty()
        saved=submit(st,question,mode,store,cid,history)
        if saved and (store is not None or starter_question is not None): st.rerun()
        # For a blocked/failed first turn, starters return on the next rerun.
        # Do not rerun here: that would erase the safety/error notice.

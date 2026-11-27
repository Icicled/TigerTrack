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
.stApp [data-testid="stChatInput"] {background:#272727;}
</style>'''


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
    for line in view.get('verified_status', []):
        st.caption('Rule-engine check: ' + line)
    # Evidence is optional; an unsuccessful lookup has no source to display.
    catalog = view.get('catalog_evidence') or []
    transfer = view.get('transfer_evidence') or []
    if catalog or transfer:
        with st.expander('Retrieved catalog evidence' if view.get('evidence_kind') == 'retrieved' else 'Verified academic result and evidence'):
            if view.get('verified_result'):
                st.markdown(view['verified_result'])
            if catalog:
                st.markdown('**Catalog evidence**')
                for source in catalog:
                    st.markdown('**'+source['course']+'**')
                    st.caption(source['citation'])
                    st.text(source['text'])
                    if source.get('notice'): st.caption(source['notice'])
            if transfer:
                st.caption('CCBC transfer equivalency workbook — source rows')
                st.dataframe(transfer,hide_index=True)
    if debug:
        with st.expander('Developer diagnostics'):
            st.json(view.get('diagnostics',{}))


def stateless_turn(question, mode):
    from src.enhanced import ask_enhanced, build_user_summary
    from src.enhanced_llm import ask_fully_enhanced
    payload = ask_enhanced(question) if mode == 'enhanced' else ask_fully_enhanced(question)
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
    try:
        with st.spinner('Checking academic evidence…'):
            if store is None:
                out=stateless_turn(question, mode)
            else:
                from src.memory.workflow import run_conversation_turn
                out=run_conversation_turn(store,cid,question)
            payload=out['payload']; status=payload.get('result',{}).get('status')
            if safety_stopped(payload):
                st.warning(SAFETY_MESSAGES[status]); return
            if status == 'ERROR' or payload.get('route',{}).get('safety_status') != 'CLEAR':
                st.error('TigerTrack could not process this request.'); return
            if not out['saved']:
                st.markdown(out['answer']); return
            view=build_presentation(payload,out['answer'])
            pair=[{'role':'user','content':question},{'role':'assistant','content':out['answer'],'presentation':view}]
            if store is None: history.extend(pair)
    except Exception:
        st.error('TigerTrack could not process or save this request. Please try again.'); return
    # In persistent mode the database is authoritative; don't append a second copy.
    with st.chat_message('user'): st.text(question)
    with st.chat_message('assistant'): render_answer(st,pair[1],st.session_state.get('show_debug',False))
    return True


def run_app(mode):
    import streamlit as st
    from src.request_parser import DEFAULT_PARSER_MODEL
    from src.response_generator import DEFAULT_RESPONSE_MODEL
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
                labels={r['conversation_id']:r['title']+' · '+r['conversation_id'][:6] for r in rows}
                selected=state.get(prefix+'selected')
                if selected not in ids: selected=ids[0]
                # Key changes on a programmatic selection, ensuring New selects the new chat.
                cid=st.selectbox('Saved conversations',ids,index=ids.index(selected),format_func=lambda x:labels[x],key=prefix+'pick_'+selected)
                state[prefix+'selected']=cid
                with st.expander('Manage conversation'):
                    with st.form(prefix+'rename_'+cid):
                        title=st.text_input('Rename (academic title only)',value='',max_chars=80)
                        if st.form_submit_button('Rename'):
                            try: store.rename(cid,title)
                            except ValueError: st.warning('Use a short, non-private academic title.')
                            else: st.rerun()
                    if st.button('Reset academic context',key=prefix+'reset_'+cid):
                        store.reset_context(cid); st.rerun()
                    st.caption('Reset keeps previous messages but clears inherited academic context.')
                    confirm=st.checkbox('Confirm deletion of this chat',key=prefix+'confirm_'+cid)
                    if st.button('Delete conversation',disabled=not confirm,key=prefix+'delete_'+cid):
                        store.delete(cid); state.pop(prefix+'selected',None); st.rerun()
                history=store.get(cid)['messages']
            except Exception:
                available=False; st.error('Local conversation storage unavailable. Switch to stateless mode or check the installation.')
        state['show_debug']=st.toggle('Developer diagnostics',value=False,key=prefix+'debug')
        with st.expander('System status'):
            st.success('Structured parser, safety and transfer services')
            from src.rag.config import INDEX_FILE
            if INDEX_FILE.is_file():
                st.success('Catalog vector index present')
                st.caption('Prerequisites, degree requirements and policies use retrieved passages.')
            else:
                st.info('Catalog RAG is connected; awaiting the completed vector index.')
            if mode == 'enhanced':
                st.caption('Evidence-only diagnostic mode. Use Fully enhanced for Gemini-generated catalog answers.')
            st.caption('Parser: '+DEFAULT_PARSER_MODEL)
            if mode=='fully_enhanced': st.caption('Response model: '+DEFAULT_RESPONSE_MODEL)
        with st.expander('Privacy & academic limitations'):
            st.caption(PUBLIC_CHAT_NOTICE); st.caption(ENHANCED_NOTICE)
            st.caption('Saved chats are plaintext on this computer. Single local operator only; use synthetic or approved data.')
            if mode == 'fully_enhanced':
                st.caption('For safe advising and scope replies, up to two recent screened user questions from the current saved chat may also be sent to the external AI service. Reset academic context does not clear chat history; use a new chat for a fresh conversation.')
    st.title('TigerTrack')
    st.caption('Towson University · Information Systems academic assistant · '+name)
    st.caption(SHORT_PRIVACY_NOTICE)
    st.caption(SHORT_ENHANCED_NOTICE)
    if not available: return
    if not history:
        st.markdown('### What would you like to check?')
        for example in ('What are the prerequisites for CIS 368?', 'I completed COSC 236 and MATH 273. Can I take COSC 237?', 'What CCBC courses transfer to COSC 175?'):
            st.caption(example)
    for message in history:
        if message.get('role') not in ('user','assistant'): continue
        with st.chat_message(message['role']):
            if message['role']=='user': st.text(message['content'])
            else: render_answer(st,message,state['show_debug'])
    question=st.chat_input('Ask about academic requirements or CCBC transfer credits…',max_chars=MAX_INPUT_CHARS)
    if question is not None:
        saved=submit(st,question,mode,store,cid,history)
        if saved and store is not None: st.rerun()

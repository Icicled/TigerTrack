"""TinyDB document storage. One local operator/process per mode; no accounts."""
from __future__ import annotations
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from uuid import uuid4
from .context import AcademicContext, normalize_context

ROOT = Path(__file__).resolve().parents[2]
MODES = ('enhanced','fully_enhanced')
_LOCK = RLock()  # serializes opens/updates within this process only
MAX_TURNS = 100

class ConversationChanged(RuntimeError):
    pass

class ConversationStore:
    def __init__(self, mode='enhanced', directory=None, *, db_factory=None):
        if mode not in MODES:
            raise ValueError('Unknown conversation mode.')
        self.mode = mode
        self.path = Path(directory or ROOT/'data'/'local'/'memory') / f'{mode}.json'
        self.path.parent.mkdir(parents=True,exist_ok=True)
        if db_factory is None:
            from tinydb import TinyDB
            db_factory = TinyDB
        self._factory = db_factory

    def _open(self):
        return self._factory(str(self.path), encoding='utf-8', ensure_ascii=False)

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat()

    def _find(self, table, conversation_id):
        rows = [r for r in table.all() if r.get('conversation_id') == conversation_id and r.get('mode') == self.mode]
        if len(rows)!=1:
            raise KeyError('Conversation not found.')
        return rows[0]

    def create(self):
        identifier=uuid4().hex
        now=self._now()
        with _LOCK, self._open() as db:
            db.table('conversations').insert(dict(conversation_id=identifier,mode=self.mode,
                title='New conversation',created_at=now,updated_at=now,revision=0,
                context=AcademicContext().model_dump(),messages=[]))
        return identifier

    def get(self, conversation_id):
        with _LOCK, self._open() as db:
            return deepcopy(dict(self._find(db.table('conversations'),conversation_id)))

    def list(self):
        with _LOCK, self._open() as db:
            rows=[{k:r[k] for k in ('conversation_id','title','updated_at','created_at')} for r in db.table('conversations').all() if r.get('mode')==self.mode]
        return sorted(rows,key=lambda r:r['updated_at'],reverse=True)

    def delete(self, conversation_id):
        with _LOCK, self._open() as db:
            t=db.table('conversations'); row=self._find(t,conversation_id)
            t.remove(doc_ids=[row.doc_id])

    def rename(self, conversation_id, title):
        from src.input_guard import check_input
        if not isinstance(title, str) or not title.strip() or len(title) > 80 or not check_input(title).allowed or any(c in title for c in '\r\n\t'):
            raise ValueError('Use a short non-private academic title.')
        with _LOCK, self._open() as db:
            t=db.table('conversations'); row=self._find(t,conversation_id)
            t.update(dict(title=title.strip(),revision=row['revision']+1,updated_at=self._now()),doc_ids=[row.doc_id])

    def reset_context(self, conversation_id):
        with _LOCK, self._open() as db:
            t=db.table('conversations'); row=self._find(t,conversation_id)
            t.update(dict(context=AcademicContext().model_dump(),revision=row['revision']+1,updated_at=self._now()),doc_ids=[row.doc_id])

    def append_turn(self, conversation_id, revision, question, answer, context, *, payload):
        # Enforce at storage boundary too. Only the workflow should call this.
        from src.input_guard import check_input
        from src.semantic_safety import HISTORY_EXCLUDED_STATUSES
        route=payload.get('route',{}); result=payload.get('result',{})
        if not check_input(question).allowed or route.get('safety_status')!='CLEAR' or not isinstance(result,dict) or result.get('status') in HISTORY_EXCLUDED_STATUSES | {'ERROR', None}:
            raise ValueError('Rejected turns cannot be saved.')
        if not isinstance(answer,str) or not answer.strip():
            raise ValueError('An answer is required.')
        from src.ui.presentation import build_presentation
        presentation=build_presentation(payload,answer)
        # Referral text is retained, but its route must not become academic memory.
        validated=AcademicContext() if result.get('status') == 'ADVISOR_REQUIRED' else (normalize_context(context) or AcademicContext())
        with _LOCK, self._open() as db:
            t=db.table('conversations'); row=self._find(t,conversation_id)
            if row['revision']!=revision:
                raise ConversationChanged('Conversation changed; retry the question.')
            now=self._now()
            local_only = result.get('status') == 'OUT_OF_SCOPE'
            if local_only:
                # Do not trust a supplied replacement snapshot for a scope refusal.
                validated = normalize_context(row['context'])
            flags = {'local_transcript_only': True} if local_only else {}
            messages=(row['messages']+ [dict(role='user',content=question,created_at=now,**flags),dict(role='assistant',content=answer,created_at=now,presentation=presentation,**flags)])[-2*MAX_TURNS:]
            title=row['title']
            if not row['messages'] and title == 'New conversation':
                from .titles import safe_generated_title, fallback_title
                title = ('Scope clarification' if local_only else
                         (safe_generated_title(payload.get('conversation_title'), question)
                          or fallback_title(route, validated, result)))
            t.update(dict(messages=messages,context=validated.model_dump(),title=title,
                          revision=revision+1,updated_at=now),doc_ids=[row.doc_id])

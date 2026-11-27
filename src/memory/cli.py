"""Local test console. Do not enter real education records or identifiers."""
import argparse
import json
from .database import ConversationStore


def main():
    p=argparse.ArgumentParser(description='TigerTrack local classroom memory console')
    p.add_argument('--mode',choices=['enhanced','fully_enhanced'],default='enhanced')
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument('--new',action='store_true');g.add_argument('--list',action='store_true')
    g.add_argument('--chat',metavar='ID');g.add_argument('--show',metavar='ID')
    g.add_argument('--delete',metavar='ID');g.add_argument('--reset-context',metavar='ID')
    a=p.parse_args(); store=ConversationStore(a.mode)
    if a.new: print(store.create())
    elif a.list: print(json.dumps(store.list(),indent=2))
    elif a.show: print(json.dumps(store.get(a.show),indent=2,ensure_ascii=False))
    elif a.delete: store.delete(a.delete);print('Conversation deleted from local store.')
    elif a.reset_context: store.reset_context(a.reset_context);print('Academic context reset; messages retained.')
    else:
        from .workflow import run_conversation_turn
        store.get(a.chat)
        print('Synthetic or instructor-approved data only. Type /exit to leave.')
        while True:
            try: question=input('\nYou: ')
            except (EOFError,KeyboardInterrupt): break
            if question.strip()=='/exit': break
            try:
                out=run_conversation_turn(store,a.chat,question)
                print('\nTigerTrack:',out['answer'])
                print('\nSaved:',out['saved'])
            except Exception:
                print('TigerTrack could not complete or save this turn. Please retry.')

if __name__=='__main__': main()
